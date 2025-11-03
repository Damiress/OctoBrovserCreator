from typing import Optional
from circuitbreaker import circuit

from src.domain.models import ProxyCredentials, ProxyType
from src.domain.exceptions import ProxyNotFoundException
from src.infrastructure.http.client import HTTPClient
from src.config.settings import settings
from src.config.logging import get_logger

logger = get_logger(__name__)


class ProxyService:
    """Service for proxy management."""
    
    def __init__(self, http_client: HTTPClient):
        self.http_client = http_client
    
    @circuit(failure_threshold=5, recovery_timeout=60, name="proxy_api")
    async def fetch_proxy(self) -> ProxyCredentials:
        """
        Fetch available proxy from Proxy.Market.
        
        Circuit breaker protects against repeated failures.
        """
        url = f"{settings.pm_base_url}/list/{settings.proxymarket_api_key.get_secret_value()}"
        
        headers = {
            "Accept": "application/json",
            "X-Api-Key": settings.proxymarket_api_key.get_secret_value()
        }
        
        payload = {
            "type": settings.pm_list_type,
            "proxy_type": settings.pm_proxy_type,
            "page": 1,
            "page_size": settings.pm_page_size,
            "sort": 0
        }
        
        status, data = await self.http_client.request(
            "POST",
            url,
            headers=headers,
            json=payload
        )
        
        if status != 200:
            logger.error(
                "proxy_fetch_failed",
                status=status,
                response=data
            )
            raise ProxyNotFoundException("Proxy API returned error")
        
        if not data.get("success"):
            raise ProxyNotFoundException("Proxy API success=false")
        
        proxy_list = data.get("list", {}).get("data", [])
        
        if not proxy_list:
            raise ProxyNotFoundException("No proxies available")
        
        # Take first available proxy
        item = proxy_list[0]
        
        host = str(item.get("ip", "")).strip()
        port_str = str(item.get("http_port", "")).strip()
        username = str(item.get("login", "")).strip()
        password = str(item.get("password", "")).strip()
        
        if not host or not port_str:
            raise ProxyNotFoundException("Invalid proxy data")
        
        try:
            port = int(port_str)
        except ValueError:
            raise ProxyNotFoundException(f"Invalid port: {port_str}")
        
        proxy = ProxyCredentials(
            host=host,
            port=port,
            username=username if username else None,
            password=password if password else None,
            proxy_type=ProxyType(settings.octo_proxy_type)
        )
        
        logger.info(
            "proxy_fetched",
            host=host,
            port=port,
            type=settings.octo_proxy_type
        )
        
        return proxy
