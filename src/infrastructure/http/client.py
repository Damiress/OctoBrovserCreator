from typing import Any, Optional
import aiohttp
from aiohttp import ClientSession, ClientTimeout
from tenacity import (
    retry,
    stop_after_attempt,
    wait_exponential,
    retry_if_exception_type
)

from src.config.settings import settings
from src.config.logging import get_logger

logger = get_logger(__name__)


class HTTPClient:
    """Resilient HTTP client with retry logic."""
    
    def __init__(self):
        self._session: Optional[ClientSession] = None
    
    async def start(self) -> None:
        """Initialize HTTP session."""
        timeout = ClientTimeout(total=settings.octo_timeout)
        self._session = aiohttp.ClientSession(
            timeout=timeout,
            raise_for_status=False
        )
        logger.info("http_client_started")
    
    async def stop(self) -> None:
        """Close HTTP session."""
        if self._session:
            await self._session.close()
            logger.info("http_client_stopped")
    
    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10),
        retry=retry_if_exception_type((aiohttp.ClientError, asyncio.TimeoutError)),
        reraise=True
    )
    async def request(
        self,
        method: str,
        url: str,
        headers: Optional[dict[str, str]] = None,
        json: Optional[dict[str, Any]] = None,
        params: Optional[dict[str, str]] = None
    ) -> tuple[int, dict[str, Any]]:
        """Make HTTP request with retry."""
        if not self._session:
            raise RuntimeError("HTTP client not started")
        
        logger.debug(
            "http_request",
            method=method,
            url=url,
            has_json=json is not None
        )
        
        async with self._session.request(
            method,
            url,
            headers=headers,
            json=json,
            params=params
        ) as response:
            status = response.status
            
            try:
                data = await response.json()
            except Exception:
                text = await response.text()
                data = {"raw": text}
            
            logger.debug(
                "http_response",
                method=method,
                url=url,
                status=status,
                success=200 <= status < 300
            )
            
            return status, data


# Global HTTP client
http_client = HTTPClient()
