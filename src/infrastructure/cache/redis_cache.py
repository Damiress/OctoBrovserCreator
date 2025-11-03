from typing import Any, Optional
import json
import redis.asyncio as aioredis
from redis.asyncio import Redis

from src.config.settings import settings
from src.config.logging import get_logger

logger = get_logger(__name__)


class RedisCache:
    """Distributed cache using Redis."""
    
    def __init__(self):
        self._redis: Optional[Redis] = None
    
    async def connect(self) -> None:
        """Connect to Redis."""
        self._redis = await aioredis.from_url(
            settings.redis_url,
            max_connections=settings.redis_pool_size,
            decode_responses=True
        )
        logger.info("redis_connected")
    
    async def disconnect(self) -> None:
        """Disconnect from Redis."""
        if self._redis:
            await self._redis.close()
            logger.info("redis_disconnected")
    
    async def get(self, key: str) -> Optional[Any]:
        """Get value from cache."""
        if not self._redis:
            return None
        
        value = await self._redis.get(key)
        if value:
            try:
                return json.loads(value)
            except json.JSONDecodeError:
                return value
        return None
    
    async def set(
        self,
        key: str,
        value: Any,
        ttl: Optional[int] = None
    ) -> None:
        """Set value in cache with optional TTL."""
        if not self._redis:
            return
        
        if isinstance(value, (dict, list)):
            value = json.dumps(value)
        
        await self._redis.set(key, value, ex=ttl)
    
    async def delete(self, key: str) -> None:
        """Delete key from cache."""
        if self._redis:
            await self._redis.delete(key)
    
    async def increment(self, key: str, amount: int = 1) -> int:
        """Increment counter."""
        if not self._redis:
            return 0
        return await self._redis.incrby(key, amount)
    
    async def rate_limit_check(
        self,
        key: str,
        limit: int,
        window: int
    ) -> bool:
        """Check rate limit. Returns True if allowed."""
        if not self._redis:
            return True
        
        current = await self._redis.incr(key)
        
        if current == 1:
            await self._redis.expire(key, window)
        
        return current <= limit


# Global cache instance
cache = RedisCache()