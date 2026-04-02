from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
import os
import asyncio
import logging
from urllib.parse import quote_plus
from pathlib import Path
from dotenv import load_dotenv

from session_manager import RedisSessionManager
from qwen_client import QwenCodeClient
from qwen_cli_client import QwenCLIClient
from routes import router

load_dotenv()

# Configure logging
logging.basicConfig(
    level=logging.DEBUG,  # Changed to DEBUG for more details
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger("qwen_chat")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup and shutdown events"""
    # Get configuration
    mode = os.getenv("QWEN_MODE", "cli").lower()  # "cli" or "api"
    
    # Redis configuration
    redis_url = os.getenv(
        "REDIS_URL",
        f"redis://:{quote_plus(os.getenv('REDIS_PASSWD', 'Rdes$paed'))}@{os.getenv('REDIS_HOST', 'localhost')}:{os.getenv('REDIS_PORT', 6379)}/{os.getenv('REDIS_DB', 0)}"
    )
    session_ttl = int(os.getenv("SESSION_TTL", 3600))
    
    # Initialize session manager
    app.state.session_manager = RedisSessionManager(redis_url, session_ttl)
    app.state.mode = mode
    
    # Initialize Qwen client
    if mode == "cli":
        # CLI mode - use local qwen command
        cli_model = os.getenv("QWEN_CLI_MODEL")
        allowed_mcp_servers = [s.strip() for s in os.getenv("QWEN_ALLOWED_MCP_SERVERS", "").split(",") if s.strip()]
        
        app.state.qwen_cli_client = QwenCLIClient(model=cli_model, allowed_mcp_servers=allowed_mcp_servers)
        app.state.qwen_client = app.state.qwen_cli_client
        
        # Test CLI connection
        try:
            cli_available = await app.state.qwen_cli_client.test_connection()
            if cli_available:
                logger.info("✓ Qwen CLI is available")
            else:
                logger.warning("✗ Qwen CLI not found - some features may not work")
            
            # Test MCP servers
            if allowed_mcp_servers:
                mcp_results = await app.state.qwen_cli_client.test_mcp_servers()
                for server, ok in mcp_results.items():
                    status = "✓" if ok else "✗"
                    logger.info(f"{status} MCP server '{server}': {'Connected' if ok else 'Not available'}")
        except Exception as e:
            logger.error(f"✗ Qwen CLI test failed: {e}")
            
    else:
        # API mode - use Qwen API
        app.state.qwen_api_client = QwenCodeClient(
            api_key=os.getenv("QWEN_API_KEY", ""),
            base_url=os.getenv("QWEN_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1"),
            model=os.getenv("QWEN_MODEL", "qwen-plus")
        )
        app.state.qwen_client = app.state.qwen_api_client
        logger.info(f"✓ Qwen API mode enabled (model: {os.getenv('QWEN_MODEL', 'qwen-plus')})")
    
    # Start bot servers if enabled
    app.state.bot_processes = []  # For multiprocessing
    app.state.bot_instances = []  # For threading (DingTalk)
    
    # DingTalk bot
    if os.getenv("DINGTALK_ENABLED", "false").lower() == "true":
        try:
            from dingtalk_bot import DingTalkStreamBot, SyncQwenClient
            
            # Create sync Qwen client for DingTalk bot
            allowed_mcp_servers = [s.strip() for s in os.getenv("QWEN_ALLOWED_MCP_SERVERS", "").split(",") if s.strip()]
            sync_qwen_client = SyncQwenClient(mode="cli", allowed_mcp_servers=allowed_mcp_servers)
            
            dingtalk_config = {
                "client_id": os.getenv("DINGTALK_CLIENT_ID", ""),
                "client_secret": os.getenv("DINGTALK_CLIENT_SECRET", ""),
                "bot_name": os.getenv("DINGTALK_BOT_NAME", "Qwen Bot")
            }
            
            dingtalk_bot = DingTalkStreamBot(
                dingtalk_config,
                qwen_client=sync_qwen_client
            )
            
            # Start DingTalk bot in background thread
            await dingtalk_bot.start()
            app.state.bot_instances.append(("DingTalk", dingtalk_bot))
            logger.info(f"✓ DingTalk bot started")
            
        except ImportError as e:
            logger.error(f"✗ DingTalk bot import failed (pip install dingtalk-stream): {e}")
        except Exception as e:
            logger.error(f"✗ DingTalk bot failed to start: {e}")
    
    # Feishu bot
    if os.getenv("FEISHU_ENABLED", "false").lower() == "true":
        try:
            from feishu_bot import run_feishu_bot
            import multiprocessing

            # Get Qwen configuration
            qwen_mode = os.getenv("QWEN_MODE", "cli").lower()
            allowed_mcp_servers = [s.strip() for s in os.getenv("QWEN_ALLOWED_MCP_SERVERS", "").split(",") if s.strip()]

            # API base URL - configurable via environment variable
            api_base_url = os.getenv("API_BASE_URL", "http://localhost:8012")

            # Start Feishu bot in separate process
            feishu_process = multiprocessing.Process(
                target=run_feishu_bot,
                kwargs={
                    "app_id": os.getenv("FEISHU_APP_ID", ""),
                    "app_secret": os.getenv("FEISHU_APP_SECRET", ""),
                    "session_manager_url": api_base_url,
                    "qwen_client_url": api_base_url,
                    "bot_name": os.getenv("FEISHU_BOT_NAME", "Qwen Bot"),
                    "log_level": "INFO",
                    "qwen_mode": qwen_mode,
                    "allowed_mcp_servers": allowed_mcp_servers,
                    "log_dir": "logs"  # Use unified logs directory
                },
                daemon=True
            )
            feishu_process.start()
            app.state.bot_processes.append(("Feishu", feishu_process))
            logger.info(f"✓ Feishu bot started (WebSocket mode, separate process)")
            
        except ImportError as e:
            logger.error(f"✗ Feishu bot import failed (pip install lark-oapi): {e}")
        except Exception as e:
            logger.error(f"✗ Feishu bot failed to start: {e}")
    
    yield
    
    # Shutdown
    logger.info("Shutting down...")
    await app.state.session_manager.close()
    
    # Stop bot servers
    for bot_name, bot in app.state.bot_instances:
        try:
            if hasattr(bot, 'stop'):
                bot.stop()
            logger.info(f"✓ {bot_name} bot stopped")
        except Exception as e:
            logger.error(f"Error stopping {bot_name}: {e}")
    
    # Terminate bot processes
    for bot_name, process in app.state.bot_processes:
        try:
            if process.is_alive():
                process.terminate()
                process.join(timeout=3)
            logger.info(f"✓ {bot_name} bot process terminated")
        except Exception as e:
            logger.error(f"Error stopping {bot_name} process: {e}")


app = FastAPI(title="Qwen Chat App", lifespan=lifespan)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Static files and templates
BASE_DIR = Path(__file__).parent
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
templates = Jinja2Templates(directory=BASE_DIR / "templates")

# API routes
app.include_router(router, prefix="/api")


@app.get("/")
async def home(request: Request):
    """Render home page"""
    return templates.TemplateResponse("index.html", {"request": request})


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8012)
