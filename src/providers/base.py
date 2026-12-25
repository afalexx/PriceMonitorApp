"""Abstract base class (interface) for all store/API price providers.

Why an Abstract Base Class (ABC)?
- It defines a strict contract: every provider MUST implement `search(query, currency)`.
- The rest of the application can loop through any list of providers without knowing
  whether a provider talks to a JSON API (Steam) or scrapes HTML (Hotline).
"""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from typing import Optional

import httpx

from src.models.entities import PriceOffer

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "uk-UA,uk;q=0.9,en-US;q=0.8,en;q=0.7",
}


class ProviderError(RuntimeError):
    """Raised when a provider fails to fetch or parse prices (e.g., network or anti-bot)."""


def build_http_client(timeout: float = 15.0, extra_headers: Optional[dict[str, str]] = None) -> httpx.Client:
    """Create a configured httpx.Client with browser-like headers."""
    headers = dict(DEFAULT_HEADERS)
    if extra_headers:
        headers.update(extra_headers)
    return httpx.Client(
        headers=headers,
        timeout=httpx.Timeout(timeout),
        follow_redirects=True,
    )


def parse_price_number(raw_text: str) -> Optional[float]:
    """Extract a numeric price from strings like '1 499 ₴', '2,399.50 UAH', or '4599 грн'.

    Returns None if no valid positive number is found.
    """
    if not raw_text:
        return None
    # Remove non-breaking spaces and regular spaces between digits
    cleaned = raw_text.replace("\xa0", " ").replace("\u202f", " ").strip()
    # Find the first number-like sequence (digits with optional spaces/commas/dots)
    match = re.search(r"\d[\d\s.,]*", cleaned)
    if not match:
        return None

    num_str = match.group(0).replace(" ", "")
    # Handle European decimal comma (e.g. '1499,50') vs thousands separator ('1,499')
    if "," in num_str and "." in num_str:
        # Assume whichever appears last is the decimal separator
        if num_str.rfind(",") > num_str.rfind("."):
            num_str = num_str.replace(".", "").replace(",", ".")
        else:
            num_str = num_str.replace(",", "")
    elif "," in num_str:
        parts = num_str.split(",")
        if len(parts[-1]) in (1, 2):
            num_str = "".join(parts[:-1]) + "." + parts[-1]
        else:
            num_str = "".join(parts)

    try:
        value = float(num_str)
    except ValueError:
        return None
    return value if value > 0 else None


class PriceProvider(ABC):
    """Contract that every website scraper or API client must implement."""

    key: str = ""
    display_name: str = ""
    category_hint: str = ""

    @abstractmethod
    def search(self, query: str, currency: str = "UAH") -> list[PriceOffer]:
        """Search this provider for `query` and return matching PriceOffer items."""
