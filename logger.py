"""
Unified Logging Module for Qwen Chat App
Supports: Web, DingTalk, Feishu
Features: Rotating file handlers, separate error logging, JSON format
"""
import logging
import os
from logging.handlers import RotatingFileHandler
from datetime import datetime
import json


class ChatLogger:
    """Unified logger for all chat sources"""
    
    def __init__(self, log_dir: str = "logs", max_bytes: int = 10*1024*1024, backup_count: int = 30):
        """
        Initialize unified logger
        
        Args:
            log_dir: Directory to store log files
            max_bytes: Maximum size of each log file (default 10MB)
            backup_count: Number of backup files to keep (default 30)
        """
        self.log_dir = log_dir
        self.max_bytes = max_bytes
        self.backup_count = backup_count
        
        # Create logs directory
        os.makedirs(log_dir, exist_ok=True)
        
        # Message logger - records all chat messages
        self.msg_logger = logging.getLogger('qwen_chat.messages')
        self.msg_logger.setLevel(logging.INFO)
        self.msg_logger.propagate = False
        
        # Error logger - records all errors
        self.error_logger = logging.getLogger('qwen_chat.errors')
        self.error_logger.setLevel(logging.ERROR)
        self.error_logger.propagate = False
        
        # General logger - records all application logs
        self.general_logger = logging.getLogger('qwen_chat.general')
        self.general_logger.setLevel(logging.DEBUG)
        self.general_logger.propagate = False
        
        self._setup_handlers()
    
    def _setup_handlers(self):
        """Setup all log handlers"""
        
        # ===== Message Log Handlers =====
        # Text format handler
        msg_file_handler = RotatingFileHandler(
            os.path.join(self.log_dir, 'messages.log'),
            maxBytes=self.max_bytes,
            backupCount=self.backup_count,
            encoding='utf-8'
        )
        msg_file_handler.setLevel(logging.INFO)
        msg_formatter = logging.Formatter(
            '[%(asctime)s] %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S'
        )
        msg_file_handler.setFormatter(msg_formatter)
        self.msg_logger.addHandler(msg_file_handler)
        
        # JSON format handler
        json_handler = RotatingFileHandler(
            os.path.join(self.log_dir, 'messages.jsonl'),
            maxBytes=self.max_bytes,
            backupCount=self.backup_count,
            encoding='utf-8'
        )
        json_handler.setLevel(logging.INFO)
        json_handler.setFormatter(logging.Formatter('%(message)s'))
        self.msg_logger.addHandler(json_handler)
        
        # ===== Error Log Handlers =====
        error_file_handler = RotatingFileHandler(
            os.path.join(self.log_dir, 'errors.log'),
            maxBytes=self.max_bytes,
            backupCount=self.backup_count,
            encoding='utf-8'
        )
        error_file_handler.setLevel(logging.ERROR)
        error_formatter = logging.Formatter(
            '[%(asctime)s] [%(levelname)s] [%(filename)s:%(lineno)d] %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S'
        )
        error_file_handler.setFormatter(error_formatter)
        self.error_logger.addHandler(error_file_handler)
        
        # ===== General Log Handlers =====
        general_file_handler = RotatingFileHandler(
            os.path.join(self.log_dir, 'app.log'),
            maxBytes=self.max_bytes,
            backupCount=self.backup_count,
            encoding='utf-8'
        )
        general_file_handler.setLevel(logging.DEBUG)
        general_formatter = logging.Formatter(
            '[%(asctime)s] [%(levelname)s] [%(name)s] [%(filename)s:%(lineno)d] %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S'
        )
        general_file_handler.setFormatter(general_formatter)
        self.general_logger.addHandler(general_file_handler)
        
        # Console handler for general logs
        console_handler = logging.StreamHandler()
        console_handler.setLevel(logging.INFO)
        console_formatter = logging.Formatter(
            '[%(asctime)s] [%(levelname)s] %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S'
        )
        console_handler.setFormatter(console_formatter)
        self.general_logger.addHandler(console_handler)
    
    def log_message(self, source: str, sender_id: str, question: str,
                    response: str = None, error: str = None, **extra_data):
        """
        Log a chat message
        
        Args:
            source: Message source ("web", "dingtalk", "feishu")
            sender_id: User/sender identifier
            question: User's question
            response: Bot's response (optional)
            error: Error message if any (optional)
            **extra_data: Additional data to log
        """
        timestamp = datetime.now().isoformat()
        
        log_data = {
            "timestamp": timestamp,
            "source": source,
            "sender_id": sender_id,
            "question": question,
            "response": response,
            "error": error,
        }
        
        # Merge extra data
        log_data.update(extra_data)
        
        # Format for human reading
        msg_parts = [
            f"SOURCE={source.upper()}",
            f"SENDER={sender_id}",
            f"QUESTION: {question[:200]}"
        ]
        
        if response:
            msg_parts.append(f"RESPONSE: {response[:200]}")
        
        if error:
            msg_parts.append(f"ERROR: {error}")
        
        human_msg = " | ".join(msg_parts)
        
        # Log to message logger
        if error:
            self.msg_logger.warning(human_msg)
            # Log full error details to error logger
            self.error_logger.error(
                f"Message processing error from {source}: {json.dumps(log_data, ensure_ascii=False, indent=2)}"
            )
        else:
            self.msg_logger.info(human_msg)
        
        # Log as JSON (one line per message)
        self.msg_logger.info(json.dumps(log_data, ensure_ascii=False))
    
    def log_error(self, error: Exception, context: str = None, **extra_data):
        """
        Log an error
        
        Args:
            error: Exception object
            context: Context description
            **extra_data: Additional data to log
        """
        log_data = {
            "timestamp": datetime.now().isoformat(),
            "error_type": type(error).__name__,
            "error_message": str(error),
            "context": context,
        }
        log_data.update(extra_data)
        
        self.error_logger.error(json.dumps(log_data, ensure_ascii=False, indent=2))
    
    def log_general(self, level: str, message: str, **extra_data):
        """
        Log a general message
        
        Args:
            level: Log level ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")
            message: Log message
            **extra_data: Additional data to log
        """
        log_func = getattr(self.general_logger, level.lower(), self.general_logger.info)
        
        if extra_data:
            message += f" | {json.dumps(extra_data, ensure_ascii=False)}"
        
        log_func(message)
    
    def get_logger(self, name: str) -> logging.Logger:
        """
        Get a child logger
        
        Args:
            name: Logger name
            
        Returns:
            Logger instance
        """
        return logging.getLogger(f'qwen_chat.{name}')


# Global instance (lazy initialization)
_chat_logger = None


def get_chat_logger() -> ChatLogger:
    """Get or create global ChatLogger instance"""
    global _chat_logger
    if _chat_logger is None:
        _chat_logger = ChatLogger()
    return _chat_logger
