from typing import Optional
import random
import aiohttp

from src.domain.models import Geolocation
from src.domain.exceptions import InvalidGeolocationException
from src.config.logging import get_logger

logger = get_logger(__name__)


# Offline city database
CITY_DATABASE = {
    "москва": (55.7558, 37.6173, "Moscow"),
    "moscow": (55.7558, 37.6173, "Moscow"),
    "санкт-петербург": (59.9343, 30.3351, "Saint Petersburg"),
    "спб": (59.9343, 30.3351, "Saint Petersburg"),
    "минск": (53.9006, 27.5590, "Minsk"),
    "алматы": (43.2389, 76.8897, "Almaty"),
    "астана": (51.1605, 71.4704, "Astana"),
    "istanbul": (41.0082, 28.9784, "Istanbul"),
    "dubai": (25.2048, 55.2708, "Dubai"),
    "london": (51.5074, -0.1278, "London"),
    "berlin": (52.5200, 13.4050, "Berlin"),
}

DEFAULT_CITY = "moscow"


class GeoService:
    """Service for geolocation operations."""
    
    async def resolve_location(
        self,
        location_input: Optional[str]
    ) -> Geolocation:
        """
        Resolve location string to Geolocation.
        
        Supports:
        - City name (offline db or geocoding API)
        - Lat,lon coordinates
        - None (default to Moscow)
        """
        if not location_input:
            return self._get_default()
        
        location_input = location_input.strip()
        
        # Try parsing as coordinates
        if "," in location_input:
            try:
                lat_str, lon_str = location_input.split(",", 1)
                lat = float(lat_str.strip())
                lon = float(lon_str.strip())
                return Geolocation(
                    latitude=lat,
                    longitude=lon,
                    accuracy=self._random_accuracy(),
                    label="Custom"
                )
            except ValueError:
                pass
        
        # Try offline database
        key = location_input.lower()
        if key in CITY_DATABASE:
            lat, lon, label = CITY_DATABASE[key]
            return Geolocation(
                latitude=lat,
                longitude=lon,
                accuracy=self._random_accuracy(),
                label=label
            )
        
        # Try online geocoding
        try:
            return await self._geocode_online(location_input)
        except Exception as e:
            logger.warning(
                "geocoding_failed",
                input=location_input,
                error=str(e)
            )
            return self._get_default()
    
    async def _geocode_online(self, city: str) -> Geolocation:
        """Geocode city using Nominatim API."""
        url = "https://nominatim.openstreetmap.org/search"
        params = {
            "q": city,
            "format": "json",
            "limit": 1,
            "addressdetails": 1
        }
        headers = {"User-Agent": "OctoProfileManager/1.0"}
        
        async with aiohttp.ClientSession() as session:
            async with session.get(
                url,
                params=params,
                headers=headers,
                timeout=5
            ) as response:
                if response.status != 200:
                    raise InvalidGeolocationException(
                        f"Geocoding API returned {response.status}"
                    )
                
                data = await response.json()
                
                if not data:
                    raise InvalidGeolocationException(
                        f"No results for: {city}"
                    )
                
                item = data[0]
                lat = float(item["lat"])
                lon = float(item["lon"])
                
                # Extract human-readable label
                addr = item.get("address", {})
                label = (
                    addr.get("city") or
                    addr.get("town") or
                    addr.get("village") or
                    addr.get("state") or
                    city.title()
                )
                
                return Geolocation(
                    latitude=lat,
                    longitude=lon,
                    accuracy=self._random_accuracy(),
                    label=label
                )
    
    def _get_default(self) -> Geolocation:
        """Get default location (Moscow)."""
        lat, lon, label = CITY_DATABASE[DEFAULT_CITY]
        return Geolocation(
            latitude=lat,
            longitude=lon,
            accuracy=self._random_accuracy(),
            label=label
        )
    
    @staticmethod
    def _random_accuracy() -> int:
        """Generate random accuracy value."""
        return random.choice([10, 50, 100, 150])
