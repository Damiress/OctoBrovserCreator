from typing import Optional
from uuid import uuid4

from src.domain.models import (
    Geolocation,
    ProxyCredentials,
    FingerprintMode
)
from src.domain.exceptions import ProfileCreationException
from src.infrastructure.http.client import HTTPClient
from src.config.settings import settings
from src.config.logging import get_logger

logger = get_logger(__name__)


class OctoService:
    """Service for Octobrowser API operations."""
    
    def __init__(self, http_client: HTTPClient):
        self.http_client = http_client
    
    async def create_profile(
        self,
        title: str,
        geolocation: Optional[Geolocation] = None,
        fingerprint_mode: FingerprintMode = FingerprintMode.NOISE
    ) -> str:
        """
        Create Octobrowser profile.
        
        Returns profile_id.
        """
        url = f"{settings.octo_base_url}/automation/profiles"
        
        headers = {
            "Content-Type": "application/json",
            "X-Octo-Api-Token": settings.octo_api_key.get_secret_value(),
            "Accept": "application/json"
        }
        
        fingerprint = self._build_fingerprint(geolocation, fingerprint_mode)
        
        payload = {
            "title": title,
            "fingerprint": fingerprint
        }
        
        status, data = await self.http_client.request(
            "POST",
            url,
            headers=headers,
            json=payload
        )
        
        if status not in (200, 201):
            logger.error(
                "profile_creation_failed",
                status=status,
                response=data
            )
            raise ProfileCreationException(
                f"Octo API returned {status}: {data}"
            )
        
        # Extract profile ID from response
        profile_id = self._extract_profile_id(data)
        
        if not profile_id:
            raise ProfileCreationException(
                f"Cannot extract profile_id from response: {data}"
            )
        
        logger.info(
            "profile_created",
            profile_id=profile_id,
            title=title
        )
        
        # Optionally patch fingerprint after creation
        if settings.patch_after_create:
            await self._patch_fingerprint(
                profile_id,
                geolocation,
                fingerprint_mode
            )
        
        return profile_id
    
    async def attach_proxy(
        self,
        profile_id: str,
        proxy: ProxyCredentials
    ) -> None:
        """Attach proxy to profile."""
        url = f"{settings.octo_base_url}/automation/profiles/{profile_id}"
        
        headers = {
            "Content-Type": "application/json",
            "X-Octo-Api-Token": settings.octo_api_key.get_secret_value(),
            "Accept": "application/json"
        }
        
        payload = {
            "proxy": {
                "type": proxy.proxy_type.value,
                "host": proxy.host,
                "port": proxy.port,
                "login": proxy.username or "",
                "password": proxy.password or ""
            }
        }
        
        status, data = await self.http_client.request(
            "PATCH",
            url,
            headers=headers,
            json=payload
        )
        
        if status not in (200, 201, 204):
            logger.error(
                "proxy_attach_failed",
                profile_id=profile_id,
                status=status,
                response=data
            )
            raise ProfileCreationException(
                f"Failed to attach proxy: {status}"
            )
        
        logger.info(
            "proxy_attached",
            profile_id=profile_id,
            proxy_host=proxy.host
        )
    
    def _build_fingerprint(
        self,
        geolocation: Optional[Geolocation],
        mode: FingerprintMode
    ) -> dict:
        """Build fingerprint configuration."""
        fp = {
            "os": "win",
            "os_version": "11",
            "os_arch": "x86",
            "user_agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/117.0.0.0 Safari/537.36"
            ),
            "screen": "1920x1080",
            "languages": {"type": "ip"},
            "timezone": {"type": "ip"},
            "geolocation": {"type": "ip"},
            "cpu": 4,
            "ram": 8,
            "webrtc": {"type": "ip"},
            "dns": "1.1.1.1",
            "media_devices": {
                "video_in": 1,
                "audio_in": 1,
                "audio_out": 1
            }
        }
        
        # Override geolocation if provided
        if geolocation:
            fp["geolocation"] = {
                "type": "manual",
                "data": {
                    "latitude": geolocation.latitude,
                    "longitude": geolocation.longitude,
                    "accuracy": geolocation.accuracy
                }
            }
        
        # Apply noise settings
        if mode == FingerprintMode.NOISE:
            fp["noise"] = {
                "webgl": True,
                "canvas": True,
                "audio": True,
                "client_rects": True
            }
        else:
            fp["noise"] = {
                "webgl": False,
                "canvas": False,
                "audio": False,
                "client_rects": False
            }
        
        return fp
    
    async def _patch_fingerprint(
        self,
        profile_id: str,
        geolocation: Optional[Geolocation],
        mode: FingerprintMode
    ) -> None:
        """Patch fingerprint after profile creation."""
        url = f"{settings.octo_base_url}/automation/profiles/{profile_id}"
        
        headers = {
            "Content-Type": "application/json",
            "X-Octo-Api-Token": settings.octo_api_key.get_secret_value(),
            "Accept": "application/json"
        }
        
        # Only patch safe fields
        patch_data = {
            "fingerprint": {
                "noise": {
                    "webgl": mode == FingerprintMode.NOISE,
                    "canvas": mode == FingerprintMode.NOISE,
                    "audio": mode == FingerprintMode.NOISE,
                    "client_rects": mode == FingerprintMode.NOISE
                }
            }
        }
        
        if geolocation:
            patch_data["fingerprint"]["geolocation"] = {
                "type": "manual",
                "data": {
                    "latitude": geolocation.latitude,
                    "longitude": geolocation.longitude,
                    "accuracy": geolocation.accuracy
                }
            }
        
        status, _ = await self.http_client.request(
            "PATCH",
            url,
            headers=headers,
            json=patch_data
        )
        
        if status in (200, 201, 204):
            logger.debug("fingerprint_patched", profile_id=profile_id)
    
    @staticmethod
    def _extract_profile_id(data: dict) -> Optional[str]:
        """Extract profile ID from various response formats."""
        # Try common keys
        for key in ["id", "uuid", "profileId", "profile_id", "profileUuid"]:
            if key in data:
                return str(data[key])
        
        # Try nested data object
        if isinstance(data.get("data"), dict):
            for key in ["id", "uuid", "profileUuid", "profile_id"]:
                if key in data["data"]:
                    return str(data["data"][key])
        
        # Try result object
        if isinstance(data.get("result"), dict):
            for key in ["id", "uuid", "profileId", "profile_id"]:
                if key in data["result"]:
                    return str(data["result"][key])
        
        return None
