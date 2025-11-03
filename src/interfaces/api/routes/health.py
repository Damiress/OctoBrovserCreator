from fastapi import APIRouter
from pydantic import BaseModel
from datetime import datetime

from src.config.settings import settings

router = APIRouter()


class HealthResponse(BaseModel):
    status: str
    timestamp: datetime
    environment: str
    version: str


@router.get("", response_model=HealthResponse)
async def health_check():
    """Health check endpoint."""
    return HealthResponse(
        status="healthy",
        timestamp=datetime.utcnow(),
        environment=settings.environment,
        version="1.0.0"
    )


@router.get("/ready")
async def readiness_check():
    """Readiness check for K8s."""
    from src.infrastructure.database.connection import db
    from src.infrastructure.cache.redis_cache import cache
    
    # Check database
    try:
        async with db.acquire() as conn:
            await conn.fetchval("SELECT 1")
    except Exception:
        return {"status": "not_ready", "reason": "database"}, 503
    
    # Check Redis
    try:
        await cache.set("health_check", "ok", ttl=10)
    except Exception:
        return {"status": "not_ready", "reason": "cache"}, 503
    
    return {"status": "ready"}