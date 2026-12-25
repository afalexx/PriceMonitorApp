"""Rozetka price provider (Search API v7 + Product API v4, with HTML fallback)."""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from typing import Optional
from urllib.parse import quote_plus

import httpx
from bs4 import BeautifulSoup

from src.models.entities import PriceOffer
from src.providers.base import (
    PriceProvider,
    ProviderError,
    build_http_client,
    parse_price_number,
)


class RozetkaProvider(PriceProvider):
    """Fetches product prices from Rozetka.com.ua (hardware, electronics, clothes, etc.)."""

    key = "rozetka"
    display_name = "Rozetka"
    category_hint = "Electronics, Hardware, Clothes"

    SEARCH_API_URL = "https://search.rozetka.com.ua/ua/search/api/v7/"
    PRODUCT_API_URL = "https://product-api.rozetka.com.ua/v4/goods/get-main"
    SEARCH_HTML_URL = "https://rozetka.com.ua/ua/search/"

    def __init__(self, timeout: float = 15.0, max_products: int = 12) -> None:
        self.timeout = timeout
        self.max_products = max_products

    def search(self, query: str, currency: str = "UAH") -> list[PriceOffer]:
        api_error: Exception | None = None
        try:
            with build_http_client(
                timeout=self.timeout,
                extra_headers={
                    "Accept": "application/json, text/plain, */*",
                    "Referer": f"{self.SEARCH_HTML_URL}?text={quote_plus(query)}",
                },
            ) as client:
                response = client.get(
                    self.SEARCH_API_URL,
                    params={
                        "front-type": "xl",
                        "country": "UA",
                        "lang": "ua",
                        "text": query,
                        "page": 1,
                        "sort": "rank",
                    },
                )
                if response.status_code == 200:
                    payload = response.json()
                    # Some responses include full goods objects directly; newer v7 returns IDs
                    offers = self.parse_api_response(payload)
                    if offers:
                        return offers

                    product_ids = self.extract_product_ids(payload)[: self.max_products]
                    if product_ids:
                        offers = self._fetch_product_details(client, product_ids)
                        if offers:
                            return offers
        except (httpx.HTTPError, ValueError) as exc:
            api_error = exc

        # Fallback to parsing Rozetka's HTML search page
        try:
            with build_http_client(timeout=self.timeout) as client:
                response = client.get(
                    self.SEARCH_HTML_URL,
                    params={"text": query, "sort": "cheap"},
                )
                if response.status_code == 403:
                    raise ProviderError(
                        "Rozetka blocked the automated request (HTTP 403 anti-bot check)."
                    )
                response.raise_for_status()
                return self.parse_html(response.text)
        except ProviderError:
            raise
        except httpx.HTTPError as exc:
            detail = f"{exc}" + (f" (API error: {api_error})" if api_error else "")
            raise ProviderError(f"Rozetka request failed: {detail}") from exc

    @staticmethod
    def extract_product_ids(payload: dict) -> list[int]:
        """Extract product IDs from Rozetka Search API v7 response."""
        data = payload.get("data")
        if not isinstance(data, dict):
            return []
        ids: list[int] = []
        for entry in data.get("goods") or []:
            if isinstance(entry, dict) and isinstance(entry.get("id"), int):
                ids.append(entry["id"])
        return ids

    def _fetch_product_details(
        self, client: httpx.Client, product_ids: list[int]
    ) -> list[PriceOffer]:
        """Fetch product details concurrently via Rozetka Product API v4."""

        def _fetch_one(goods_id: int) -> Optional[PriceOffer]:
            try:
                resp = client.get(
                    self.PRODUCT_API_URL,
                    params={"country": "UA", "lang": "ua", "goodsId": str(goods_id)},
                )
                if resp.status_code != 200:
                    return None
                return self.parse_product_detail(resp.json())
            except (httpx.HTTPError, ValueError):
                return None

        offers: list[PriceOffer] = []
        with ThreadPoolExecutor(max_workers=min(6, len(product_ids))) as pool:
            for offer in pool.map(_fetch_one, product_ids):
                if offer is not None:
                    offers.append(offer)
        return offers

    def parse_product_detail(self, payload: dict) -> Optional[PriceOffer]:
        """Parse a single product payload from Rozetka Product API v4."""
        item = payload.get("data")
        if not isinstance(item, dict):
            return None

        sell_status = str(item.get("sell_status", "")).lower()
        if sell_status in {"unavailable", "out_of_stock", "archive"}:
            return None

        title = str(item.get("title", "")).strip()
        raw_price = item.get("price")
        price = (
            float(raw_price)
            if isinstance(raw_price, (int, float))
            else parse_price_number(str(raw_price or ""))
        )
        href = str(item.get("href", "")).strip()
        if not title or not price or price <= 0 or not href:
            return None

        if href.startswith("/"):
            href = f"https://rozetka.com.ua{href}"

        seller_obj = item.get("seller")
        if isinstance(seller_obj, dict) and seller_obj.get("title"):
            seller = str(seller_obj["title"]).strip()
        else:
            seller = str(item.get("seller_name") or "Rozetka").strip()

        return PriceOffer(
            provider=self.display_name,
            store_name=seller,
            title=title,
            price=round(price, 2),
            currency="UAH",
            url=href,
            in_stock=True,
        )

    def parse_api_response(self, payload: dict) -> list[PriceOffer]:
        """Parse Rozetka search API payload when full goods objects are embedded."""
        data = payload.get("data")
        if not isinstance(data, dict):
            return []

        goods = data.get("goods") or []
        offers: list[PriceOffer] = []
        for item in goods:
            if not isinstance(item, dict) or "title" not in item:
                continue

            sell_status = str(item.get("sell_status", "")).lower()
            if sell_status in {"unavailable", "out_of_stock", "archive"}:
                continue

            title = str(item.get("title", "")).strip()
            raw_price = item.get("price")
            price = (
                float(raw_price)
                if isinstance(raw_price, (int, float))
                else parse_price_number(str(raw_price or ""))
            )
            href = str(item.get("href", "")).strip()
            if not title or not price or price <= 0 or not href:
                continue

            if href.startswith("/"):
                href = f"https://rozetka.com.ua{href}"

            seller = str(item.get("seller_name") or "Rozetka").strip()
            offers.append(
                PriceOffer(
                    provider=self.display_name,
                    store_name=seller,
                    title=title,
                    price=round(price, 2),
                    currency="UAH",
                    url=href,
                    in_stock=True,
                )
            )
        return offers

    def parse_html(self, html: str) -> list[PriceOffer]:
        """Parse product cards or JSON-LD from Rozetka HTML search results."""
        soup = BeautifulSoup(html, "html.parser")
        offers: list[PriceOffer] = []

        # Strategy A: Standard Rozetka product tiles
        for tile in soup.select(".goods-tile, rz-catalog-tile"):
            title_el = tile.select_one(".goods-tile__title, a.goods-tile__heading")
            link_el = tile.select_one("a.goods-tile__heading, a.goods-tile__picture, a[href]")
            price_el = tile.select_one(".goods-tile__price-value")
            if not title_el or not link_el or not price_el:
                continue

            availability = tile.select_one(".goods-tile__availability")
            if availability and "немає" in availability.get_text(strip=True).lower():
                continue

            title = title_el.get_text(" ", strip=True)
            price = parse_price_number(price_el.get_text(" ", strip=True))
            href = str(link_el.get("href", "")).strip()
            if not title or not price or not href:
                continue
            if href.startswith("/"):
                href = f"https://rozetka.com.ua{href}"

            offers.append(
                PriceOffer(
                    provider=self.display_name,
                    store_name="Rozetka",
                    title=title,
                    price=round(price, 2),
                    currency="UAH",
                    url=href,
                    in_stock=True,
                )
            )

        if offers:
            return offers

        # Strategy B: JSON-LD ItemList fallback
        for script in soup.select('script[type="application/ld+json"]'):
            try:
                data = json.loads(script.string or "")
            except ValueError:
                continue
            items = data.get("itemListElement", []) if isinstance(data, dict) else []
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
                price = parse_price_number(
                    str(offer_data.get("price") or offer_data.get("lowPrice") or "")
                )
                url = str(product.get("url") or offer_data.get("url") or "").strip()
                if title and price and url:
                    offers.append(
                        PriceOffer(
                            provider=self.display_name,
                            store_name="Rozetka",
                            title=title,
                            price=round(price, 2),
                            currency=str(offer_data.get("priceCurrency") or "UAH").upper(),
                            url=url,
                            in_stock=True,
                        )
                    )
        return offers
