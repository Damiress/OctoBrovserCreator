from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from pydantic import BaseModel, Field
import asyncio

from src.application.services.profile_service import ProfileService
from src.application.services.geo_service import GeoService
from src.application.services.proxy_service import ProxyService
from src.application.services.octo_service import OctoService
from src.infrastructure.database.repositories import (
    ProfileRepository,
    AgentRepository
)
from src.infrastructure.database.connection import db
from src.infrastructure.http.client import http_client
from src.infrastructure.messaging.redis_bus import event_bus
from src.domain.models import FingerprintMode
from src.config.settings import settings
from src.config.logging import get_logger

router = APIRouter()
logger = get_logger(__name__)

# Global semaphore for rate limiting
profile_creation_semaphore = asyncio.Semaphore(settings.octo_concurrency)


class CreateProfileRequest(BaseModel):
    chat_id: str = Field(..., min_length=1)
    agent_id: UUID
    location: str | None = None
    use_proxy: bool = True
    fingerprint_mode: FingerprintMode = FingerprintMode.NOISE


class ProfileResponse(BaseModel):
    ok: bool
    profile_id: str
    title: str
    status: str
    proxy: str | None = None
    geolocation: dict | None = None


def get_profile_service() -> ProfileService:
    """Dependency injection for ProfileService."""
    profile_repo = ProfileRepository(db)
    agent_repo = AgentRepository(db)
    geo_service = GeoService()
    proxy_service = ProxyService(http_client)
    octo_service = OctoService(http_client)
    
    return ProfileService(
        profile_repo=profile_repo,
        agent_repo=agent_repo,
        geo_service=geo_service,
        proxy_service=proxy_service,
        octo_service=octo_service,
        event_bus=event_bus,
        semaphore=profile_creation_semaphore
    )


@router.post("/create", response_model=ProfileResponse, status_code=202)
async def create_profile(
    request: CreateProfileRequest,
    background_tasks: BackgroundTasks,
    service: ProfileService = Depends(get_profile_service)
):
    """
    Create Octobrowser profile.
    
    Returns 202 Accepted and processes in background.
    """
    async def create_in_background():
        try:
            profile = await service.create_profile(
                chat_id=request.chat_id,
                agent_id=request.agent_id,
                location_input=request.location,
                use_proxy=request.use_proxy,
                fingerprint_mode=request.fingerprint_mode
            )
            logger.info("profile_created_async", profile_id=profile.profile_id)
        except Exception as e:
            logger.error(
                "profile_creation_failed_async",
                error=str(e),
                exc_info=True
            )
    
    # Start background task
    background_tasks.add_task(create_in_background)
    
    return ProfileResponse(
        ok=True,
        profile_id="pending",
        title="Processing...",
        status="creating",
        proxy=None,
        geolocation=None
    )


@router.get("/{profile_id}", response_model=ProfileResponse)
async def get_profile(
    profile_id: str,
    service: ProfileService = Depends(get_profile_service)
):
    """Get profile by ID."""
    profile = await service.profile_repo.find_by_id(profile_id)
    
    if not profile:
        raise HTTPException(
            status_code=404,
            detail="Profile not found"
        )
    
    return ProfileResponse(
        ok=True,
        profile_id=profile.profile_id,
        title=profile.title,
        status=profile.status.value,
        proxy=profile.proxy.url if profile.proxy else None,
        geolocation=profile.geolocation.__dict__ if profile.geolocation else None
    )