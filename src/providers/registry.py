"""Registry of available price providers.

To add a new website later:
1. Create a subclass of `PriceProvider` in `src/providers/<site>.py`.
2. Register an instance of it in `create_default_registry()` below.
"""

from __future__ import annotations

from typing import Iterable, Optional

from src.providers.base import PriceProvider
from src.providers.hotline import HotlineProvider
from src.providers.rozetka import RozetkaProvider
from src.providers.steam import SteamProvider


class ProviderRegistry:
    """Lookup table mapping provider keys (e.g. 'steam') to PriceProvider instances."""

    def __init__(self, providers: Optional[Iterable[PriceProvider]] = None) -> None:
        self._providers: dict[str, PriceProvider] = {}
        if providers:
            for provider in providers:
                self.register(provider)

    def register(self, provider: PriceProvider) -> None:
        self._providers[provider.key.lower()] = provider

    def get(self, key: str) -> Optional[PriceProvider]:
        return self._providers.get(key.lower())

    def list_all(self) -> list[PriceProvider]:
        return list(self._providers.values())

    def keys(self) -> list[str]:
        return list(self._providers.keys())


def create_default_registry() -> ProviderRegistry:
    """Return a registry preloaded with Steam, Hotline, and Rozetka."""
    return ProviderRegistry(
        [
            SteamProvider(),
            HotlineProvider(),
            RozetkaProvider(),
        ]
    )
