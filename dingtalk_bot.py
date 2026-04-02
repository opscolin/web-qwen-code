"""
DingTalk Stream Bot Integration for Qwen Chat
Uses official dingtalk_stream SDK with WebSocket connection
Reference: demo.py in the same directory
"""
import asyncio
import logging
import os
import subprocess
import threading
import requests
from datetime import datetime
from typing import Dict, List, Optional
import dingtalk_stream
from dingtalk_stream import AckMessage

# API base URL - configurable via environment variable
API_BASE_URL = os.getenv("API_BASE_URL", "http://localhost:8012")


class SyncQwenClient:
    """Synchronous Qwen client for use in DingTalk bot"""
    
    def __init__(self, mode: str = "cli", allowed_mcp_servers: List[str] = None):
        self.mode = mode
        self.allowed_mcp_servers = allowed_mcp_servers or []
        self.logger = logging.getLogger("sync_qwen_client")
    
    def chat(self, messages: List[Dict]) -> str:
        """Send chat request and get response (synchronous)"""
        context = self._build_context(messages)
        
        # Debug: log the context
        self.logger.debug(f"Chat context: {context[:200]}...")
        
        if self.mode == "cli":
            return self._run_qwen_cli(context)
        else:
            return self._call_qwen_api(context)
    
    def _build_context(self, messages: List[Dict]) -> str:
        """Build conversation context from messages"""
        if not messages:
            # If no messages, return a simple greeting
            return "User: Hello"
        
        context_parts = []
        for msg in messages:
            role = msg.get("role", "user")
            content = msg.get("content", "")
            if not content:
                continue
            if role == "system":
                context_parts.append(f"System: {content}")
            elif role == "user":
                context_parts.append(f"User: {content}")
            elif role == "assistant":
                context_parts.append(f"Assistant: {content}")
        
        # Ensure we have at least some content
        if not context_parts:
            return "User: Hello"
        
        return "\n\n".join(context_parts)
    
    def _run_qwen_cli(self, context: str) -> str:
        """Execute qwen CLI command (synchronous)"""
        # Validate context before running
        if not context or not context.strip():
            raise ValueError("Context cannot be empty")
        
        cmd = ["qwen", "-y", "-i"]
        
        if self.allowed_mcp_servers:
            for server in self.allowed_mcp_servers:
                cmd.extend(["--allowed-mcp-server-names", server])
        
        self.logger.debug(f"Running command: {' '.join(cmd)}")
        self.logger.debug(f"Input length: {len(context)} bytes")
        
        try:
            # Use subprocess.run with explicit input handling
            result = subprocess.run(
                cmd,
                input=context,  # Pass as string, let subprocess handle encoding
                capture_output=True,
                text=True,  # Use text mode for automatic encoding
                timeout=120
            )
            
            self.logger.debug(f"Return code: {result.returncode}")
            self.logger.debug(f"Stderr: {result.stderr[:200] if result.stderr else 'None'}")
            
            if result.returncode != 0:
                error_msg = result.stderr or "Unknown error"
                raise Exception(f"qwen CLI error (code {result.returncode}): {error_msg}")
            
            output = result.stdout.strip()
            
            if not output:
                self.logger.warning("qwen CLI returned empty output")
                return "Sorry, I received your message but have no response."
            
            return output
            
        except subprocess.TimeoutExpired:
            raise Exception("qwen CLI timeout after 120 seconds")
        except FileNotFoundError:
            raise Exception("qwen command not found. Please install it first.")
        except Exception as e:
            self.logger.error(f"CLI execution error: {e}")
            raise
    
    def _call_qwen_api(self, context: str) -> str:
        """Call Qwen API (synchronous)"""
        raise NotImplementedError("API mode not implemented for sync client")


class QwenChatbotHandler(dingtalk_stream.ChatbotHandler):
    """Chatbot handler that integrates with Qwen Chat sessions
    
    IMPORTANT: process() MUST be async because dingtalk_stream awaits it!
    """
    
    def __init__(self, qwen_client: SyncQwenClient, logger=None):
        super().__init__()
        self.qwen_client = qwen_client
        self.logger = logger or logging.getLogger(__name__)
        self.sessions: Dict[str, str] = {}
    
    async def process(self, callback: dingtalk_stream.CallbackMessage) -> tuple:
        """Process incoming message - ASYNC method (required by SDK)"""
        try:
            incoming_message = dingtalk_stream.ChatbotMessage.from_dict(callback.data)
            
            conversation_id = incoming_message.conversation_id
            sender_id = incoming_message.sender_id
            text = incoming_message.text.content.strip() if incoming_message.text else ""
            
            self.logger.info(f"Received message from {sender_id}: conversation={conversation_id}, text='{text[:50]}...'")
            
            if not text:
                self.logger.warning("Empty message received, ignoring")
                return AckMessage.STATUS_OK, 'OK'
            
            # Handle /new command
            if text == "/new":
                self.sessions.pop(conversation_id, None)
                self.reply_markdown(
                    "🆕 New Chat",
                    "New chat session created! Start asking me anything.",
                    incoming_message
                )
                return AckMessage.STATUS_OK, 'OK'
            
            # Get or create session
            session_id = await self._get_or_create_session(conversation_id)
            if not session_id:
                self.reply_text("Sorry, failed to create session.", incoming_message)
                return AckMessage.STATUS_OK, 'OK'
            
            # Send typing indicator
            self.reply_text("🤔 Thinking...", incoming_message)

            # Get conversation history
            messages = await self._get_messages(session_id)

            # Add current message to history (for Qwen)
            messages.append({"role": "user", "content": text})

            # Save user message to Redis (for web UI)
            self._add_message(session_id, "user", text)

            self.logger.info(f"Sending {len(messages)} messages to Qwen")

            # Get response from Qwen - run sync method in executor
            try:
                loop = asyncio.get_event_loop()
                response_text = await loop.run_in_executor(
                    None,
                    lambda: self.qwen_client.chat(messages)
                )

                self.logger.info(f"Got response: {response_text[:100]}...")

                if response_text:
                    # Save assistant response to Redis
                    self._add_message(session_id, "assistant", response_text)
                    self.reply_markdown("Qwen Response", response_text, incoming_message)
                else:
                    self.reply_text("Sorry, no response generated.", incoming_message)

            except Exception as e:
                self.logger.error(f"Qwen API error: {e}", exc_info=True)
                self.reply_text(f"Error: {str(e)}", incoming_message)
            
            return AckMessage.STATUS_OK, 'OK'
            
        except Exception as e:
            self.logger.error(f"Error processing message: {e}", exc_info=True)
            return AckMessage.STATUS_OK, 'OK'
    
    async def _get_or_create_session(self, conversation_id: str) -> Optional[str]:
        """Get existing session or create new one (async wrapper)"""
        session_id = self.sessions.get(conversation_id)

        if not session_id:
            try:
                loop = asyncio.get_event_loop()
                response = await loop.run_in_executor(
                    None,
                    lambda: requests.post(
                        f"{API_BASE_URL}/api/sessions",
                        json={"title": f"DingTalk Chat {datetime.now().strftime('%m-%d %H:%M')}"},
                        timeout=10
                    )
                )
                if response.status_code == 200:
                    result = response.json()
                    session_id = result["session_id"]
                    self.sessions[conversation_id] = session_id
                    self.logger.info(f"Created new session: {session_id}")
            except Exception as e:
                self.logger.error(f"Failed to create session: {e}")

        return session_id
    
    async def _get_messages(self, session_id: str) -> list:
        """Get messages from session (async wrapper)"""
        try:
            loop = asyncio.get_event_loop()
            response = await loop.run_in_executor(
                None,
                lambda: requests.get(
                    f"{API_BASE_URL}/api/sessions/{session_id}",
                    timeout=10
                )
            )
            if response.status_code == 200:
                result = response.json()
                return result.get("messages", [])
        except Exception as e:
            self.logger.error(f"Failed to get messages: {e}")
        return []
    
    def _add_message(self, session_id: str, role: str, content: str):
        """Add message to session (synchronous - save to backend)"""
        try:
            # Use the new save_message endpoint
            response = requests.post(
                f"{API_BASE_URL}/api/sessions/{session_id}/messages",
                json={"role": role, "content": content},
                timeout=10
            )
            if response.status_code == 200:
                self.logger.debug(f"Saved {role} message to session {session_id}")
            else:
                self.logger.warning(f"Failed to save message: {response.status_code}")
        except Exception as e:
            self.logger.error(f"Failed to save message: {e}")


class DingTalkStreamBot:
    """DingTalk Stream Bot using WebSocket connection"""
    
    def __init__(self, config: Dict, qwen_client: SyncQwenClient = None):
        self.client_id = config.get("client_id", "")
        self.client_secret = config.get("client_secret", "")
        self.bot_name = config.get("bot_name", "Qwen Bot")
        self.qwen_client = qwen_client or SyncQwenClient(mode="cli")
        self.client = None
        self.handler = None
        self._running = False
        self._thread = None
    
    def _run_client(self):
        """Run dingtalk client in a separate thread"""
        try:
            credential = dingtalk_stream.Credential(self.client_id, self.client_secret)
            self.client = dingtalk_stream.DingTalkStreamClient(credential)
            
            self.handler = QwenChatbotHandler(
                self.qwen_client,
                logging.getLogger("dingtalk_bot")
            )
            
            self.client.register_callback_handler(
                dingtalk_stream.chatbot.ChatbotMessage.TOPIC,
                self.handler
            )
            
            self._running = True
            logging.info(f"Starting DingTalk bot for {self.bot_name}...")
            
            self.client.start_forever()
            
        except Exception as e:
            logging.error(f"DingTalk bot error: {e}", exc_info=True)
            self._running = False
    
    async def start(self):
        """Start the DingTalk stream bot in a background thread"""
        if not self.client_id or not self.client_secret:
            raise ValueError("DingTalk client_id and client_secret required")
        
        self._thread = threading.Thread(target=self._run_client, daemon=True)
        self._thread.start()
        
        import asyncio
        await asyncio.sleep(2)
        
        if self._running:
            logging.info("DingTalk bot started successfully")
        else:
            logging.error("Failed to start DingTalk bot")
    
    def stop(self):
        """Stop the bot"""
        self._running = False
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1)
