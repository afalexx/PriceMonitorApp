"""Hotline.ua price aggregator provider (HTML + JSON-LD scraper)."""

from __future__ import annotations

import json

import httpx
from bs4 import BeautifulSoup

from src.models.entities import PriceOffer
from src.providers.base import (
    PriceProvider,
    ProviderError,
    build_http_client,
    parse_price_number,
)


class HotlineProvider(PriceProvider):
    """Scrapes product search results and lowest prices from Hotline.ua."""

    key = "hotline"
    display_name = "Hotline"
    category_hint = "Price Aggregator (Hardware, Tech, General)"
    BASE_URL = "https://hotline.ua"
    SEARCH_URL = "https://hotline.ua/ua/sr/"

    def __init__(self, timeout: float = 15.0) -> None:
        self.timeout = timeout

    def search(self, query: str, currency: str = "UAH") -> list[PriceOffer]:
        try:
            with build_http_client(timeout=self.timeout) as client:
                response = client.get(
                    self.SEARCH_URL,
                    params={"q": query, "sort": "priceAsc"},
                )
                if response.status_code == 403:
                    raise ProviderError(
                        "Hotline blocked the automated request (HTTP 403 anti-bot protection)."
                    )
                response.raise_for_status()
                html = response.text
        except ProviderError:
            raise
        except httpx.HTTPError as exc:
            raise ProviderError(f"Hotline request failed: {exc}") from exc

        return self.parse_html(html)

    def parse_html(self, html: str) -> list[PriceOffer]:
        """Parse Hotline.ua search page cards and JSON-LD structured data."""
        soup = BeautifulSoup(html, "html.parser")
        offers: list[PriceOffer] = []

        # Strategy A: Hotline product list cards
        card_selectors = (
            ".list-item",
            ".tile-item",
            "[data-tracking-id='catalog-list-item']",
        )
        cards = soup.select(", ".join(card_selectors))
        for card in cards:
            title_el = card.select_one(
                "a.item-title, a.list-item__title, .list-item__title a, .item-title a"
            )
            price_el = card.select_one(
                ".list-item__value--overlay .text-md, "
                ".list-item__value--overlay .text-orange, "
                ".list-item__value--overlay, "
                ".list-item__value-price, "
                ".price__value, "
                ".stick-pull .value"
            )
            if not title_el or not price_el:
                continue

            title = title_el.get_text(" ", strip=True)
            price = parse_price_number(price_el.get_text(" ", strip=True))
            href = str(title_el.get("href", "")).strip()
            if not title or not price or not href:
                continue
            if href.startswith("/"):
                href = f"{self.BASE_URL}{href}"

            offers.append(
                PriceOffer(
                    provider=self.display_name,
                    store_name="Hotline",
                    title=title,
                    price=round(price, 2),
                    currency="UAH",
                    url=href,
                    in_stock=True,
                )
            )

        if offers:
            return offers

        # Strategy B: JSON-LD structured data fallback
        for script in soup.select('script[type="application/ld+json"]'):
            try:
                data = json.loads(script.string or "")
            except ValueError:
                continue
            entries = data if isinstance(data, list) else [data]
            for block in entries:
                if not isinstance(block, dict):
                    continue
                items = block.get("itemListElement", [])
                for entry in items:
                    product = entry.get("item", entry) if isinstance(entry, dict) else {}
                    if not isinstance(product, dict):
                        continue
                    offer_data = product.get("offers", {})
                    if isinstance(offer_data, list) and offer_data:
                        offer_data = offer_data[0]
                    if not isinstance(offer_data, dict):
                        continue

                    title = str(product.get("name", "")).strip()
                    raw_price = offer_data.get("lowPrice") or offer_data.get("price") or ""
                    price = parse_price_number(str(raw_price))
                    url = str(product.get("url") or offer_data.get("url") or "").strip()
                    if url.startswith("/"):
                        url = f"{self.BASE_URL}{url}"
                    if title and price and url:
                        offers.append(
                            PriceOffer(
                                provider=self.display_name,
                                store_name="Hotline",
                                title=title,
                                price=round(price, 2),
                                currency=str(offer_data.get("priceCurrency") or "UAH").upper(),
                                url=url,
                                in_stock=True,
                            )
                        )
        return offers
