from contextlib import asynccontextmanager
from typing import AsyncGenerator
import asyncpg
from asyncpg import Pool

from src.config.settings import settings
from src.config.logging import get_logger

logger = get_logger(__name__)


class Database:
    """Async PostgreSQL database connection manager."""
    
    def __init__(self):
        self._pool: Optional[Pool] = None
    
    async def connect(self) -> None:
        """Establish database connection pool."""
        try:
            self._pool = await asyncpg.create_pool(
                settings.async_database_url,
                min_size=settings.db_pool_min,
                max_size=settings.db_pool_max,
                timeout=settings.db_timeout,
                command_timeout=60,
            )
            logger.info("database_connected", pool_size=settings.db_pool_max)
        except Exception as e:
            logger.error("database_connection_failed", error=str(e))
            raise
    
    async def disconnect(self) -> None:
        """Close database connection pool."""
        if self._pool:
            await self._pool.close()
            logger.info("database_disconnected")
    
    @asynccontextmanager
    async def acquire(self) -> AsyncGenerator[asyncpg.Connection, None]:
        """Acquire database connection from pool."""
        if not self._pool:
            raise RuntimeError("Database not connected")
        
        async with self._pool.acquire() as conn:
            yield conn
    
    @asynccontextmanager
    async def transaction(self) -> AsyncGenerator[asyncpg.Connection, None]:
        """Acquire connection and start transaction."""
        async with self.acquire() as conn:
            async with conn.transaction():
                yield conn


# Global database instance
db = Database()