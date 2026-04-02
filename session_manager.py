import redis.asyncio as aioredis
import json
from typing import List, Optional, Dict
from datetime import datetime
import uuid


class RedisSessionManager:
    """Manage chat sessions stored in Redis"""
    
    def __init__(self, redis_url: str = "redis://localhost:6379/0", session_ttl: int = 3600):
        self.redis = aioredis.from_url(redis_url, decode_responses=True)
        self.session_ttl = session_ttl
        self.session_prefix = "qwen_session:"
        self.session_list_key = "qwen_sessions:list"
    
    async def create_session(self, title: Optional[str] = None) -> str:
        """Create a new chat session"""
        session_id = str(uuid.uuid4())
        now = datetime.utcnow().isoformat()
        
        session_data = {
            "session_id": session_id,
            "title": title or f"Chat {now[:16]}",
            "created_at": now,
            "updated_at": now,
            "messages": "[]"  # Store as JSON string
        }
        
        # Store session data
        await self.redis.hset(f"{self.session_prefix}{session_id}", mapping=session_data)
        await self.redis.expire(f"{self.session_prefix}{session_id}", self.session_ttl)
        
        # Add to session list (sorted by updated_at)
        await self.redis.zadd(self.session_list_key, {session_id: datetime.utcnow().timestamp()})
        
        return session_id
    
    async def get_session(self, session_id: str) -> Optional[Dict]:
        """Get session info"""
        session_data = await self.redis.hgetall(f"{self.session_prefix}{session_id}")
        if not session_data:
            return None
        return session_data
    
    async def get_all_sessions(self) -> List[Dict]:
        """Get all sessions sorted by updated time"""
        session_ids = await self.redis.zrevrange(self.session_list_key, 0, -1)
        sessions = []
        
        for sid in session_ids:
            data = await self.get_session(sid)
            if data:
                sessions.append({
                    "session_id": data["session_id"],
                    "title": data["title"],
                    "created_at": data["created_at"],
                    "updated_at": data["updated_at"],
                    "message_count": len(json.loads(data.get("messages", "[]")))
                })
        
        return sessions
    
    async def update_session_title(self, session_id: str, title: str) -> bool:
        """Update session title"""
        key = f"{self.session_prefix}{session_id}"
        exists = await self.redis.exists(key)
        if not exists:
            return False
        
        await self.redis.hset(key, "title", title)
        await self.redis.expire(key, self.session_ttl)
        return True
    
    async def add_message(self, session_id: str, role: str, content: str) -> bool:
        """Add a message to the session"""
        key = f"{self.session_prefix}{session_id}"
        exists = await self.redis.exists(key)
        if not exists:
            return False
        
        # Get existing messages
        messages_str = await self.redis.hget(key, "messages")
        messages = json.loads(messages_str) if messages_str else []
        
        # Add new message with timestamp
        message = {
            "role": role,
            "content": content,
            "timestamp": datetime.utcnow().isoformat()
        }
        messages.append(message)
        
        # Update session
        pipe = self.redis.pipeline()
        pipe.hset(key, "messages", json.dumps(messages))
        pipe.hset(key, "updated_at", datetime.utcnow().isoformat())
        pipe.expire(key, self.session_ttl)
        await pipe.execute()
        
        # Update session list timestamp
        await self.redis.zadd(self.session_list_key, {session_id: datetime.utcnow().timestamp()})
        
        return True
    
    async def get_messages(self, session_id: str) -> List[Dict]:
        """Get all messages in a session"""
        key = f"{self.session_prefix}{session_id}"
        messages_str = await self.redis.hget(key, "messages")
        return json.loads(messages_str) if messages_str else []
    
    async def delete_session(self, session_id: str) -> bool:
        """Delete a session"""
        key = f"{self.session_prefix}{session_id}"
        exists = await self.redis.exists(key)
        if not exists:
            return False

        # Use individual commands instead of pipeline because some Redis servers
        # don't support DEL in pipeline mode
        try:
            # UNLINK is the async version of DEL (Redis 4.0+)
            await self.redis.unlink(key)
            await self.redis.zrem(self.session_list_key, session_id)
            return True
        except Exception as e:
            # Fallback to EXPIRE(0) if UNLINK is not available
            await self.redis.expire(key, 0)
            await self.redis.zrem(self.session_list_key, session_id)
            return True
    
    async def close(self):
        """Close Redis connection"""
        await self.redis.close()
