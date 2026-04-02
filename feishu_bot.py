"""
Feishu (Lark) Bot Integration for Qwen Chat
Uses official lark_oapi SDK with WebSocket connection
Reference: demo_feishu_v3.py in the same directory

IMPORTANT: Must run in a SEPARATE PROCESS, not thread!
The lark_oapi SDK needs a clean event loop without any running loop.
"""
import multiprocessing
import logging
from datetime import datetime
from typing import Dict
import requests
import sys
import os
import json

try:
    import lark_oapi as lark
    LARK_AVAILABLE = True
except ImportError:
    lark = None
    LARK_AVAILABLE = False

# Import unified logger
from logger import ChatLogger


class FeishuBotProcess:
    """Feishu Bot runner - designed to run in separate process"""
    
    def __init__(self, app_id: str, app_secret: str, session_manager_url: str,
                 qwen_client_url: str, bot_name: str, log_level: str,
                 qwen_mode: str = "cli", allowed_mcp_servers: list = None,
                 log_dir: str = "logs/feishu"):
        self.app_id = app_id
        self.app_secret = app_secret
        self.session_manager_url = session_manager_url
        self.qwen_client_url = qwen_client_url
        self.bot_name = bot_name
        self.log_level = getattr(lark, log_level, lark.LogLevel.INFO) if LARK_AVAILABLE else lark.LogLevel.INFO
        self.qwen_mode = qwen_mode
        self.allowed_mcp_servers = allowed_mcp_servers or []
        self.log_dir = log_dir
        
        self.sessions: Dict[str, str] = {}
        self.logger = None
        self.chat_logger = None  # Unified chat logger
        self.api_client = None  # Separate client for sending messages
        self.qwen_client = None  # Qwen client for getting responses
        self._processed_messages: set = set()  # Track processed message IDs to avoid duplicates
    
    def setup_logging(self):
        """Setup logging for this process"""
        # Create logs directory
        os.makedirs(self.log_dir, exist_ok=True)
        
        # Initialize unified chat logger
        self.chat_logger = ChatLogger(
            log_dir=self.log_dir,
            max_bytes=10*1024*1024,  # 10MB
            backup_count=30  # Keep 30 backup files
        )
        
        # Setup root logger for general application logs
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setLevel(logging.INFO)
        console_formatter = logging.Formatter(
            '[FeishuBot] [%(asctime)s] [%(levelname)s] %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S'
        )
        console_handler.setFormatter(console_formatter)
        
        # General file handler
        file_handler = logging.FileHandler(
            os.path.join(self.log_dir, 'feishu_bot.log'),
            encoding='utf-8'
        )
        file_handler.setLevel(logging.DEBUG)
        file_formatter = logging.Formatter(
            '[%(asctime)s] [%(levelname)s] [%(filename)s:%(lineno)d] %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S'
        )
        file_handler.setFormatter(file_formatter)
        
        # Setup root logger
        self.logger = logging.getLogger("feishu_bot_process")
        self.logger.setLevel(logging.DEBUG)
        self.logger.addHandler(console_handler)
        self.logger.addHandler(file_handler)
        
        self.logger.info(f"Logging initialized. Logs directory: {self.log_dir}")
        self.logger.info(f"Using unified chat logger for messages and errors")
    
    def setup_qwen_client(self):
        """Setup Qwen client for getting responses"""
        try:
            # Import and create sync Qwen client
            from dingtalk_bot import SyncQwenClient
            self.qwen_client = SyncQwenClient(
                mode=self.qwen_mode,
                allowed_mcp_servers=self.allowed_mcp_servers
            )
            self.logger.info(f"Qwen client initialized (mode={self.qwen_mode})")
        except Exception as e:
            self.logger.error(f"Failed to initialize Qwen client: {e}")
    
    def _do_p2_im_message_receive_v1(self, data: lark.im.v1.P2ImMessageReceiveV1) -> None:
        """Handle P2 IM Message Receive V1 event (v2.0 schema)"""
        try:
            event = data.event
            message = event.message
            sender = event.sender

            conversation_id = message.chat_id
            message_id = message.message_id
            text = message.content
            sender_id = sender.sender_id.user_id if sender.sender_id else "unknown"
            
            # Get event timestamp for debugging
            import datetime
            event_time = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S.%f')[:-3]

            # Parse content (it's JSON string)
            import json
            try:
                content_data = json.loads(text)
                text = content_data.get("text", "")
            except:
                pass

            if not text:
                return

            # Log detailed message info for debugging
            self.logger.info(f"=== Message Received ===")
            self.logger.info(f"Time: {event_time}")
            self.logger.info(f"Message ID: {message_id}")
            self.logger.info(f"Conversation ID: {conversation_id}")
            self.logger.info(f"Sender ID: {sender_id}")
            self.logger.info(f"Text: {text[:100]}...")
            self.logger.info(f"Processed IDs in set: {len(self._processed_messages)}")

            # Check for duplicate message
            if message_id in self._processed_messages:
                self.logger.warning(f"⚠️ DUPLICATE MESSAGE DETECTED! Ignoring: {message_id}")
                return
            
            # Mark as processed
            self._processed_messages.add(message_id)
            self.logger.info(f"Message marked as processed. Set size: {len(self._processed_messages)}")

            self.logger.info(f"Processing message from {sender_id}...")
            self._process_message(conversation_id, sender_id, text, message_id)

        except Exception as e:
            self.logger.error(f"Error in P2 handler: {e}", exc_info=True)

    def _do_message_event(self, data: lark.CustomizedEvent) -> None:
        """Handle Customized Event (v1.0 schema)"""
        try:
            event = data.event
            message = event.get("message", {})
            sender = event.get("sender", {})

            conversation_id = message.get("chat_id", "")
            message_id = message.get("message_id", "")
            text = message.get("content", "")
            sender_id = sender.get("sender_id", {}).get("user_id", "unknown")

            # Parse content (it's JSON string)
            import json
            try:
                content_data = json.loads(text)
                text = content_data.get("text", "")
            except:
                pass

            if not text:
                return

            # Check for duplicate message
            if message_id in self._processed_messages:
                self.logger.debug(f"Duplicate message ignored: {message_id}")
                return
            
            # Mark as processed
            self._processed_messages.add(message_id)

            self.logger.info(f"Message from {sender_id}: {text[:50]}...")
            self._process_message(conversation_id, sender_id, text, message_id)

        except Exception as e:
            self.logger.error(f"Error in customized event handler: {e}", exc_info=True)
    
    def _process_message(self, conversation_id: str, sender_id: str, text: str, message_id: str = None) -> None:
        """Process incoming message (synchronous)"""
        start_time = datetime.now()
        session_id = None
        
        try:
            # Handle /new command
            if text == "/new":
                self.sessions.pop(conversation_id, None)
                self._send_message(conversation_id, "🆕 New chat session created! Start asking me anything.")
                self.chat_logger.log_message(
                    source="feishu",
                    sender_id=sender_id,
                    question=text,
                    response="🆕 New chat session created!",
                    command="new",
                    message_id=message_id
                )
                return
            
            # Get or create session
            session_id = self._get_or_create_session(conversation_id)
            if not session_id:
                self._send_message(conversation_id, "Sorry, failed to create session.")
                self.chat_logger.log_message(
                    source="feishu",
                    sender_id=sender_id,
                    question=text,
                    error="Failed to create session",
                    message_id=message_id
                )
                return
            
            # Send typing indicator
            self._send_message(conversation_id, "🤔 Thinking...")
            
            # Get conversation history
            messages = self._get_messages(session_id)
            
            # Add user message
            messages.append({"role": "user", "content": text})
            
            # Save user message to session
            self._save_message(session_id, "user", text)
            
            # Get response from Qwen
            if self.qwen_client:
                try:
                    response_text = self.qwen_client.chat(messages)
                    self.logger.info(f"Qwen response: {response_text[:100]}...")
                except Exception as e:
                    self.logger.error(f"Qwen chat error: {e}")
                    response_text = f"Error calling Qwen: {str(e)}"
            else:
                response_text = "Qwen client not initialized"
                self.logger.error(response_text)
            
            if response_text:
                self._save_message(session_id, "assistant", response_text)
                self._send_message(conversation_id, response_text)
                
                # Log successful message processing
                elapsed_time = (datetime.now() - start_time).total_seconds()
                self.chat_logger.log_message(
                    source="feishu",
                    sender_id=sender_id,
                    question=text,
                    response=response_text,
                    session_id=session_id,
                    message_id=message_id,
                    elapsed_seconds=elapsed_time
                )
            else:
                self._send_message(conversation_id, "Sorry, no response generated.")
                self.chat_logger.log_message(
                    source="feishu",
                    sender_id=sender_id,
                    question=text,
                    error="No response generated",
                    message_id=message_id
                )

        except Exception as e:
            self.logger.error(f"Error processing message: {e}", exc_info=True)
            error_msg = f"Error: {str(e)}"
            try:
                self._send_message(conversation_id, error_msg)
            except:
                pass
            
            # Log error
            self.chat_logger.log_message(
                source="feishu",
                sender_id=sender_id,
                question=text,
                error=str(e),
                session_id=session_id,
                message_id=message_id,
                elapsed_seconds=(datetime.now() - start_time).total_seconds()
            )
    
    def _get_or_create_session(self, conversation_id: str) -> str:
        """Get existing session or create new one"""
        session_id = self.sessions.get(conversation_id)
        
        if not session_id:
            try:
                response = requests.post(
                    f"{self.session_manager_url}/api/sessions",
                    json={"title": f"Feishu Chat {datetime.now().strftime('%m-%d %H:%M')}"},
                    timeout=10
                )
                if response.status_code == 200:
                    result = response.json()
                    session_id = result["session_id"]
                    self.sessions[conversation_id] = session_id
                    self.logger.info(f"Created new session: {session_id}")
            except Exception as e:
                self.logger.error(f"Failed to create session: {e}")
        
        return session_id
    
    def _get_messages(self, session_id: str) -> list:
        """Get messages from session"""
        try:
            response = requests.get(
                f"{self.session_manager_url}/api/sessions/{session_id}",
                timeout=10
            )
            if response.status_code == 200:
                return response.json().get("messages", [])
        except Exception as e:
            self.logger.error(f"Failed to get messages: {e}")
        return []
    
    def _save_message(self, session_id: str, role: str, content: str):
        """Save message to session"""
        try:
            requests.post(
                f"{self.session_manager_url}/api/sessions/{session_id}/messages",
                json={"role": role, "content": content},
                timeout=10
            )
        except Exception as e:
            self.logger.error(f"Failed to save message: {e}")
    
    def _send_message(self, conversation_id: str, text: str) -> bool:
        """Send message to Feishu"""
        try:
            import json
            content = json.dumps({"text": text})
            
            # Create request body
            request_body = lark.im.v1.CreateMessageRequestBody.builder() \
                .receive_id(conversation_id) \
                .content(content) \
                .msg_type("text") \
                .build()
            
            # Create request
            request = lark.im.v1.CreateMessageRequest.builder() \
                .request_body(request_body) \
                .receive_id_type("chat_id") \
                .build()
            
            # Send message using API client
            response = self.api_client.im.v1.message.create(request)
            
            if response.code == 0:
                self.logger.debug(f"Sent message: {text[:50]}...")
                return True
            else:
                self.logger.error(f"Failed to send message: {response.msg}")
                return False
        except Exception as e:
            self.logger.error(f"Error sending message: {e}")
            return False
    
    def run(self):
        """Run the bot (called in separate process)"""
        self.setup_logging()
        self.setup_qwen_client()  # Initialize Qwen client
        
        try:
            # Create API client for sending messages
            self.api_client = lark.Client.builder() \
                .app_id(self.app_id) \
                .app_secret(self.app_secret) \
                .log_level(self.log_level) \
                .build()
            
            # Create event handler
            event_handler = lark.EventDispatcherHandler.builder("", "") \
                .register_p2_im_message_receive_v1(self._do_p2_im_message_receive_v1) \
                .register_p1_customized_event("im.message.receive_v1", self._do_message_event) \
                .build()
            
            # Create WebSocket client
            self.client = lark.ws.Client(
                self.app_id,
                self.app_secret,
                event_handler=event_handler,
                log_level=self.log_level
            )
            
            self.logger.info(f"Starting Feishu bot for {self.bot_name}...")
            
            # Start the client (blocking call)
            # This runs in a separate process with its own clean event loop
            self.client.start()
            
        except Exception as e:
            self.logger.error(f"Feishu bot error: {e}", exc_info=True)


def run_feishu_bot(app_id: str, app_secret: str, session_manager_url: str,
                   qwen_client_url: str, bot_name: str, log_level: str = "INFO",
                   qwen_mode: str = "cli", allowed_mcp_servers: list = None,
                   log_dir: str = "logs/feishu"):
    """Helper function to run Feishu bot in separate process"""
    bot = FeishuBotProcess(app_id, app_secret, session_manager_url, qwen_client_url, bot_name, log_level,
                           qwen_mode=qwen_mode, allowed_mcp_servers=allowed_mcp_servers, log_dir=log_dir)
    bot.run()


if LARK_AVAILABLE:
    # Start bot when this module is run directly
    if __name__ == "__main__":
        import os
        # API base URL - configurable via environment variable
        api_base_url = os.getenv("API_BASE_URL", "http://localhost:8012")
        run_feishu_bot(
            app_id=os.getenv("FEISHU_APP_ID", ""),
            app_secret=os.getenv("FEISHU_APP_SECRET", ""),
            session_manager_url=api_base_url,
            qwen_client_url=api_base_url,
            bot_name=os.getenv("FEISHU_BOT_NAME", "Qwen Bot"),
            log_level=os.getenv("FEISHU_LOG_LEVEL", "INFO")
        )
