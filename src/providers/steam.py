"""Steam Store price provider using Steam's public JSON Store Search API."""

from __future__ import annotations

import httpx

from src.models.entities import PriceOffer
from src.providers.base import PriceProvider, ProviderError, build_http_client

CURRENCY_TO_COUNTRY = {
    "UAH": "ua",
    "USD": "us",
    "EUR": "de",
    "PLN": "pl",
    "GBP": "gb",
}


class SteamProvider(PriceProvider):
    """Fetches PC game prices from the official Steam Store Search API."""

    key = "steam"
    display_name = "Steam"
    category_hint = "PC Games"
    API_URL = "https://store.steampowered.com/api/storesearch/"

    def __init__(self, timeout: float = 15.0) -> None:
        self.timeout = timeout

    def search(self, query: str, currency: str = "UAH") -> list[PriceOffer]:
        cc = CURRENCY_TO_COUNTRY.get(currency.upper(), "ua")
        params = {"term": query, "l": "english", "cc": cc}

        try:
            with build_http_client(
                timeout=self.timeout,
                extra_headers={"Accept": "application/json"},
            ) as client:
                response = client.get(self.API_URL, params=params)
                response.raise_for_status()
                payload = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise ProviderError(f"Steam request failed: {exc}") from exc

        return self.parse_response(payload, fallback_currency=currency.upper())

    def parse_response(self, payload: dict, fallback_currency: str = "UAH") -> list[PriceOffer]:
        """Convert Steam's JSON response into a list of PriceOffer objects."""
        offers: list[PriceOffer] = []
        for entry in payload.get("items", []):
            price_info = entry.get("price")
            if not isinstance(price_info, dict):
                # Free-to-play or unreleased titles have no price object
                continue

            final_cents = price_info.get("final")
            if not isinstance(final_cents, (int, float)) or final_cents <= 0:
                continue

            app_id = entry.get("id")
            title = str(entry.get("name", "")).strip()
            if not app_id or not title:
                continue

            offers.append(
                PriceOffer(
                    provider=self.display_name,
                    store_name="Steam",
                    title=title,
                    price=round(final_cents / 100.0, 2),
                    currency=str(price_info.get("currency") or fallback_currency).upper(),
                    url=f"https://store.steampowered.com/app/{app_id}/",
                    in_stock=True,
                )
            )
        return offers
