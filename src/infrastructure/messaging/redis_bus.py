from typing import Callable, Awaitable
import json
import redis.asyncio as aioredis

from src.domain.events import DomainEvent
from src.config.settings import settings
from src.config.logging import get_logger

logger = get_logger(__name__)


class EventBus:
    """Simple event bus using Redis Pub/Sub."""
    
    def __init__(self):
        self._redis = None
        self._pubsub = None
        self._handlers: dict[str, list[Callable]] = {}
    
    async def connect(self):
        """Connect to Redis."""
        self._redis = await aioredis.from_url(
            settings.redis_url,
            decode_responses=True
        )
        self._pubsub = self._redis.pubsub()
        logger.info("event_bus_connected")
    
    async def disconnect(self):
        """Disconnect from Redis."""
        if self._pubsub:
            await self._pubsub.close()
        if self._redis:
            await self._redis.close()
        logger.info("event_bus_disconnected")
    
    async def publish(self, event: DomainEvent):
        """Publish domain event."""
        if not self._redis:
            return
        
        event_type = type(event).__name__
        event_data = event.to_dict()
        
        await self._redis.publish(
            f"events:{event_type}",
            json.dumps(event_data)
        )
        
        logger.debug("event_published", event_type=event_type)
    
    def subscribe(
        self,
        event_type: str,
        handler: Callable[[dict], Awaitable[None]]
    ):
        """Subscribe to event type."""
        if event_type not in self._handlers:
            self._handlers[event_type] = []
        
        self._handlers[event_type].append(handler)
        logger.debug("event_handler_registered", event_type=event_type)


# Global event bus
event_bus = EventBus()