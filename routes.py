import json
from fastapi import APIRouter, HTTPException, Depends, Request
from fastapi.responses import StreamingResponse
from typing import List
from schemas import (
    ChatMessage,
    SessionInfo,
    CreateSessionRequest,
    UpdateSessionRequest
)
from session_manager import RedisSessionManager

router = APIRouter()


def get_session_manager(request: Request) -> RedisSessionManager:
    """Dependency for session manager"""
    return request.app.state.session_manager


def get_qwen_client(request: Request):
    """Dependency for Qwen client (returns appropriate client based on mode)"""
    mode = request.app.state.mode
    if mode == "cli":
        return request.app.state.qwen_cli_client
    else:
        return request.app.state.qwen_api_client


@router.post("/sessions", response_model=dict)
async def create_session(
    request: CreateSessionRequest,
    session_manager: RedisSessionManager = Depends(get_session_manager)
):
    """Create a new chat session"""
    session_id = await session_manager.create_session(request.title)
    return {"session_id": session_id}


@router.get("/sessions", response_model=List[SessionInfo])
async def list_sessions(
    session_manager: RedisSessionManager = Depends(get_session_manager)
):
    """List all chat sessions"""
    sessions = await session_manager.get_all_sessions()
    return sessions


@router.get("/sessions/{session_id}", response_model=dict)
async def get_session(
    session_id: str,
    request: Request,
    session_manager: RedisSessionManager = Depends(get_session_manager)
):
    """Get session details"""
    session = await session_manager.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    
    messages = await session_manager.get_messages(session_id)
    return {
        "session_id": session["session_id"],
        "title": session["title"],
        "created_at": session["created_at"],
        "updated_at": session["updated_at"],
        "messages": messages
    }


@router.put("/sessions/{session_id}")
async def update_session(
    session_id: str,
    request: UpdateSessionRequest,
    session_manager: RedisSessionManager = Depends(get_session_manager)
):
    """Update session title"""
    success = await session_manager.update_session_title(session_id, request.title)
    if not success:
        raise HTTPException(status_code=404, detail="Session not found")
    return {"status": "updated"}


@router.delete("/sessions/{session_id}")
async def delete_session(
    session_id: str,
    session_manager: RedisSessionManager = Depends(get_session_manager)
):
    """Delete a session"""
    success = await session_manager.delete_session(session_id)
    if not success:
        raise HTTPException(status_code=404, detail="Session not found")
    return {"status": "deleted"}


@router.post("/sessions/{session_id}/chat")
async def chat(
    session_id: str,
    request: ChatMessage,
    stream: bool = True,
    session_manager: RedisSessionManager = Depends(get_session_manager),
    qwen_client=Depends(get_qwen_client)
):
    """Send a message and get response (with optional streaming)"""
    import logging
    logger = logging.getLogger("qwen_chat_routes")
    
    # Check session exists
    session = await session_manager.get_session(session_id)
    if not session:
        logger.error(f"Session {session_id} not found")
        raise HTTPException(status_code=404, detail="Session not found")

    # Add user message
    await session_manager.add_message(session_id, "user", request.message)

    # Get conversation history
    messages = await session_manager.get_messages(session_id)
    
    logger.info(f"Chat request for session {session_id}, {len(messages)} messages in history")

    if stream:
        # Streaming response
        async def generate():
            full_response = ""
            try:
                logger.info(f"Starting stream for session {session_id}")
                async for chunk in qwen_client.chat_stream(messages):
                    full_response += chunk
                    # Send SSE format
                    yield f"data: {json.dumps({'chunk': chunk})}\n\n"

                # Send completion signal
                yield f"data: {json.dumps({'done': True})}\n\n"
                logger.info(f"Stream completed for session {session_id}, response length: {len(full_response)}")

                # Save full response to session
                await session_manager.add_message(session_id, "assistant", full_response)
                logger.info(f"Saved assistant message to session {session_id}")

            except Exception as e:
                logger.error(f"Stream error for session {session_id}: {e}", exc_info=True)
                yield f"data: {json.dumps({'error': str(e)})}\n\n"

        return StreamingResponse(
            generate(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
            }
        )
    else:
        # Non-streaming response (legacy)
        try:
            response_content = await qwen_client.chat(messages)
        except Exception as e:
            logger.error(f"Non-streaming chat error: {e}", exc_info=True)
            raise HTTPException(status_code=500, detail=f"Qwen error: {str(e)}")

        await session_manager.add_message(session_id, "assistant", response_content)

        return {
            "session_id": session_id,
            "response": response_content,
            "created_at": session["updated_at"]
        }


@router.post("/sessions/{session_id}/messages")
async def save_message(
    session_id: str,
    request: dict,
    session_manager: RedisSessionManager = Depends(get_session_manager)
):
    """Save a message to session (for external bots like DingTalk)"""
    role = request.get("role")
    content = request.get("content")
    
    if not role or not content:
        raise HTTPException(status_code=400, detail="role and content required")
    
    if role not in ["user", "assistant", "system"]:
        raise HTTPException(status_code=400, detail="Invalid role")
    
    session = await session_manager.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    
    await session_manager.add_message(session_id, role, content)
    
    return {"status": "saved", "session_id": session_id}


@router.get("/health")
async def health_check(request: Request):
    """Health check endpoint"""
    return {
        "status": "healthy",
        "mode": request.app.state.mode
    }


@router.get("/mode")
async def get_mode(request: Request):
    """Get current Qwen mode"""
    return {"mode": request.app.state.mode}
