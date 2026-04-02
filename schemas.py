from pydantic import BaseModel
from typing import Optional, List
from datetime import datetime


class Message(BaseModel):
    """Chat message model"""
    role: str  # "user", "assistant", or "system"
    content: str
    timestamp: Optional[str] = None


class ChatMessage(BaseModel):
    """Single chat message request"""
    message: str


class ChatResponse(BaseModel):
    """Chat response model"""
    session_id: str
    response: str
    created_at: str


class SessionInfo(BaseModel):
    """Session metadata"""
    session_id: str
    title: str
    created_at: str
    updated_at: str
    message_count: int


class CreateSessionRequest(BaseModel):
    """Request to create a new session"""
    title: Optional[str] = None


class UpdateSessionRequest(BaseModel):
    """Request to update session title"""
    title: str
