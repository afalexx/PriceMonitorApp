"""Core domain entities represented as Python dataclasses.

Why dataclasses?
- They hold structured data cleanly with type hints (so your editor catches typos).
- They stay completely independent of SQLite, HTTP, or PySide6 (Separation of Concerns).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Optional


class ItemType(str, Enum):
    """Distinguishes an exact product from a general category search."""

    SPECIFIC = "specific"
    CATEGORY = "category"


@dataclass
class TrackedItem:
    """An item or category that the user wants to monitor."""

    name: str
    query: str
    item_type: ItemType = ItemType.SPECIFIC
    providers: list[str] = field(default_factory=lambda: ["hotline", "rozetka"])
    min_price: Optional[float] = None
    max_price: Optional[float] = None
    target_price: Optional[float] = None
    excluded_keywords: list[str] = field(default_factory=list)
    currency: str = "UAH"
    enabled: bool = True
    id: Optional[int] = None
    created_at: Optional[datetime] = None

    @property
    def excluded_keywords_csv(self) -> str:
        """Comma-separated representation for UI inputs and SQLite storage."""
        return ", ".join(self.excluded_keywords)

    @property
    def providers_csv(self) -> str:
        """Comma-separated provider keys for SQLite storage."""
        return ",".join(self.providers)


@dataclass
class PriceOffer:
    """A single price listing returned by a store/aggregator provider."""

    provider: str
    title: str
    price: float
    currency: str
    url: str
    store_name: str = ""
    in_stock: bool = True

    @property
    def display_source(self) -> str:
        """Human-friendly store label (e.g., 'Hotline (Telemart)' or 'Steam')."""
        if self.store_name and self.store_name.lower() != self.provider.lower():
            return f"{self.provider} ({self.store_name})"
        return self.provider


@dataclass
class PriceSnapshot:
    """A historical price record saved in SQLite after a price check."""

    item_id: int
    provider: str
    title: str
    price: float
    currency: str
    url: str
    store_name: str = ""
    checked_at: datetime = field(default_factory=datetime.now)
    id: Optional[int] = None


@dataclass
class ItemCheckSummary:
    """Result of checking one TrackedItem across all its enabled providers."""

    item: TrackedItem
    best_offer: Optional[PriceOffer] = None
    all_offers: list[PriceOffer] = field(default_factory=list)
    previous_best_price: Optional[float] = None
    all_time_low: Optional[float] = None
    errors: list[str] = field(default_factory=list)
    checked_at: datetime = field(default_factory=datetime.now)

    @property
    def price_delta(self) -> Optional[float]:
        """Change vs. the previous check (negative means price dropped)."""
        if self.best_offer is None or self.previous_best_price is None:
            return None
        return round(self.best_offer.price - self.previous_best_price, 2)

    @property
    def is_price_drop(self) -> bool:
        delta = self.price_delta
        return delta is not None and delta < -0.01

    @property
    def is_target_hit(self) -> bool:
        if self.best_offer is None or self.item.target_price is None:
            return False
        return self.best_offer.price <= self.item.target_price

    @property
    def is_new_all_time_low(self) -> bool:
        if self.best_offer is None:
            return False
        if self.all_time_low is None:
            return False
        return self.best_offer.price < self.all_time_low - 0.01


@dataclass
class AppSettings:
    """User-configurable settings persisted in SQLite (secrets can also come from .env)."""

    telegram_bot_token: str = ""
    telegram_chat_id: str = ""
    daily_check_time: str = "09:00"  # 24-hour HH:MM format
    schedule_enabled: bool = True
    alerts_only: bool = False  # False = Daily Digest; True = Price drops / target hits only
    minimize_to_tray: bool = True
    default_currency: str = "UAH"
