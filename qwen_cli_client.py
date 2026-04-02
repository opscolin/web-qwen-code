import asyncio
import json
from typing import List, Dict, AsyncGenerator
import os


class QwenCLIClient:
    """Client for local qwen CLI command execution with MCP support"""
    
    def __init__(self, model: str = None, allowed_mcp_servers: List[str] = None):
        """
        Initialize Qwen CLI client
        
        Args:
            model: Optional model name to use with qwen CLI
            allowed_mcp_servers: List of MCP server names to allow
        """
        self.model = model
        self.allowed_mcp_servers = allowed_mcp_servers or []
    
    async def chat(self, messages: List[Dict]) -> str:
        """
        Send chat request to local qwen CLI
        
        Args:
            messages: List of message dicts with role and content
            
        Returns:
            Assistant response string
        """
        # Build the conversation history as context
        context = self._build_context(messages)
        
        # Run qwen command
        response = await self._run_qwen_cli(context)
        
        return response
    
    async def chat_stream(self, messages: List[Dict]) -> AsyncGenerator[str, None]:
        """
        Stream chat response from local qwen CLI
        
        Args:
            messages: List of message dicts with role and content
            
        Yields:
            Response content chunks
        """
        context = self._build_context(messages)
        
        # Build command with MCP support
        cmd = ["qwen"]
        
        # Add model if specified
        if self.model:
            cmd.extend(["-m", self.model])
        
        # Add MCP server allowlist
        if self.allowed_mcp_servers:
            for server in self.allowed_mcp_servers:
                cmd.extend(["--allowed-mcp-server-names", server])
        
        # Use -y (YOLO mode) to auto-approve tool calls
        # This is required for MCP tools to work in non-interactive mode
        cmd.append("-y")
        
        # Use interactive mode for MCP support
        cmd.append("-i")
        
        # Create subprocess with interactive mode
        process = await asyncio.create_subprocess_exec(
            *cmd,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            limit=1024 * 1024
        )
        
        # Send context and get response
        stdout, stderr = await process.communicate(input=context.encode('utf-8'))
        
        if process.returncode != 0:
            error_msg = stderr.decode('utf-8', errors='replace')
            raise Exception(f"qwen CLI error (code {process.returncode}): {error_msg}")
        
        response = stdout.decode('utf-8', errors='replace').strip()
        
        # Simulate streaming by yielding character by character
        chunk_size = 10
        for i in range(0, len(response), chunk_size):
            yield response[i:i+chunk_size]
            await asyncio.sleep(0.02)
    
    def _build_context(self, messages: List[Dict]) -> str:
        """Build conversation context from messages"""
        context_parts = []
        
        for msg in messages:
            role = msg.get("role", "user")
            content = msg.get("content", "")
            
            if role == "system":
                context_parts.append(f"System: {content}")
            elif role == "user":
                context_parts.append(f"User: {content}")
            elif role == "assistant":
                context_parts.append(f"Assistant: {content}")
        
        return "\n\n".join(context_parts)
    
    async def _run_qwen_cli(self, context: str) -> str:
        """
        Execute qwen CLI command with MCP support
        
        Args:
            context: Conversation context to send
            
        Returns:
            CLI output string
        """
        # Build command with MCP support
        cmd = ["qwen"]
        
        # Add model if specified
        if self.model:
            cmd.extend(["-m", self.model])
        
        # Add MCP server allowlist
        if self.allowed_mcp_servers:
            for server in self.allowed_mcp_servers:
                cmd.extend(["--allowed-mcp-server-names", server])
        
        # Use -y (YOLO mode) to auto-approve tool calls
        # This is required for MCP tools to work in non-interactive mode
        cmd.append("-y")
        
        # Use interactive mode for MCP support
        # This is key: -i flag enables MCP tools
        cmd.append("-i")
        
        # Create subprocess
        process = await asyncio.create_subprocess_exec(
            *cmd,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            limit=1024 * 1024
        )
        
        # Send context and get response
        stdout, stderr = await process.communicate(input=context.encode('utf-8'))
        
        # Check for errors
        if process.returncode != 0:
            error_msg = stderr.decode('utf-8', errors='replace')
            raise Exception(f"qwen CLI error (code {process.returncode}): {error_msg}")
        
        # Parse response
        response = stdout.decode('utf-8', errors='replace').strip()
        
        return response
    
    async def test_connection(self) -> bool:
        """Test if qwen CLI is available"""
        try:
            process = await asyncio.create_subprocess_exec(
                "qwen",
                "--help",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )
            stdout, stderr = await process.communicate()
            return process.returncode == 0
        except FileNotFoundError:
            return False
        except Exception:
            return False
    
    async def test_mcp_servers(self) -> Dict[str, bool]:
        """Test MCP server connectivity"""
        results = {}
        
        for server in self.allowed_mcp_servers:
            try:
                process = await asyncio.create_subprocess_exec(
                    "qwen",
                    "mcp",
                    "list",
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE
                )
                stdout, stderr = await process.communicate()
                output = stdout.decode('utf-8', errors='replace')
                results[server] = server in output and "Connected" in output
            except Exception:
                results[server] = False
        
        return results
