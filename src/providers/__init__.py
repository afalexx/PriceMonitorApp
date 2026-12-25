"""Price providers (Adapter / Strategy pattern for external websites & APIs)."""

from src.providers.base import PriceProvider, ProviderError, parse_price_number
from src.providers.hotline import HotlineProvider
from src.providers.registry import ProviderRegistry, create_default_registry
from src.providers.rozetka import RozetkaProvider
from src.providers.steam import SteamProvider

__all__ = [
    "HotlineProvider",
    "PriceProvider",
    "ProviderError",
    "ProviderRegistry",
    "RozetkaProvider",
    "SteamProvider",
    "create_default_registry",
    "parse_price_number",
]
