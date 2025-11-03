from uuid import UUID
import json
import asyncio
from fastapi import WebSocket, WebSocketDisconnect
from typing import Dict, Any

from src.config.logging import get_logger

logger = get_logger(__name__)


class WebSocketManager:
    """Manage WebSocket connections from agents."""
    
    def __init__(self):
        self.active_connections: Dict[str, WebSocket] = {}
        self.pending_requests: Dict[str, asyncio.Queue] = {}
    
    async def connect(self, websocket: WebSocket, hostname: str):
        """Accept WebSocket connection."""
        await websocket.accept()
        self.active_connections[hostname] = websocket
        logger.info("websocket_connected", hostname=hostname)
    
    def disconnect(self, hostname: str):
        """Remove WebSocket connection."""
        self.active_connections.pop(hostname, None)
        logger.info("websocket_disconnected", hostname=hostname)
    
    async def send_command(
        self,
        hostname: str,
        action: str,
        payload: dict,
        timeout: float = 6.0
    ) -> dict:
        """
        Send command to agent and wait for response.
        
        Raises:
            TimeoutError: If agent doesn't respond in time
            KeyError: If agent not connected
        """
        ws = self.active_connections.get(hostname)
        if not ws:
            raise KeyError(f"Agent {hostname} not connected")
        
        # Generate correlation ID
        import uuid
        corr_id = uuid.uuid4().hex
        
        # Create response queue
        queue: asyncio.Queue = asyncio.Queue()
        self.pending_requests[corr_id] = queue
        
        try:
            # Send command
            await ws.send_json({
                "corr_id": corr_id,
                "action": action,
                "payload": payload
            })
            
            # Wait for response
            response = await asyncio.wait_for(queue.get(), timeout=timeout)
            return response
            
        finally:
            self.pending_requests.pop(corr_id, None)
    
    async def handle_message(self, hostname: str, message: str):
        """Handle incoming message from agent."""
        try:
            data = json.loads(message)
            corr_id = data.get("corr_id")
            
            if corr_id and corr_id in self.pending_requests:
                queue = self.pending_requests[corr_id]
                await queue.put(data)
        except json.JSONDecodeError:
            logger.warning("invalid_json_from_agent", hostname=hostname)
        except Exception as e:
            logger.error(
                "websocket_message_error",
                hostname=hostname,
                error=str(e)
            )
    
    def get_online_agents(self) -> list[str]:
        """Get list of online agent hostnames."""
        return list(self.active_connections.keys())


# Global WebSocket manager
ws_manager = WebSocketManager()


async def agent_websocket_endpoint(websocket: WebSocket, hostname: str):
    """WebSocket endpoint for agents."""
    await ws_manager.connect(websocket, hostname)
    
    try:
        while True:
            message = await websocket.receive_text()
            await ws_manager.handle_message(hostname, message)
    except WebSocketDisconnect:
        ws_manager.disconnect(hostname)
    except Exception as e:
        logger.error(
            "websocket_error",
            hostname=hostname,
            error=str(e),
            exc_info=True
        )
        ws_manager.disconnect(hostname)