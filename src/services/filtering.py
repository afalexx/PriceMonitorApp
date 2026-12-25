"""Noise-filtering and ranking logic for search results.

Why is filtering its own module?
- When tracking a general category like '8GB DDR5 RAM', stores often return cheap
  accessories (e.g., a 100 UAH heatsink) first.
- Keeping filtering as a pure function makes it super easy to test without internet!
"""

from __future__ import annotations

import re

from src.models.entities import ItemType, PriceOffer, TrackedItem


def _tokenize(text: str) -> list[str]:
    """Split text into lowercase alphanumeric tokens (ignoring tiny 1-char noise)."""
    return [tok for tok in re.findall(r"[a-zA-Z0-9а-яА-ЯіїєґІЇЄҐ]+", text.lower()) if len(tok) >= 2]


def filter_offers(item: TrackedItem, offers: list[PriceOffer]) -> list[PriceOffer]:
    """Filter out invalid/noisy offers and return matches sorted by lowest price first."""
    excluded = [kw.strip().lower() for kw in item.excluded_keywords if kw.strip()]
    candidates: list[PriceOffer] = []

    for offer in offers:
        if not offer.in_stock or offer.price <= 0:
            continue
        if item.min_price is not None and offer.price < item.min_price:
            continue
        if item.max_price is not None and offer.price > item.max_price:
            continue

        title_lower = offer.title.lower()
        if any(kw in title_lower for kw in excluded):
            continue

        candidates.append(offer)

    if not candidates:
        return []

    # For specific product queries, prefer offers whose title matches at least half
    # of the query's meaningful tokens so unrelated cheap accessories don't win.
    if item.item_type == ItemType.SPECIFIC:
        query_tokens = _tokenize(item.query)
        if query_tokens:
            min_hits = max(1, (len(query_tokens) + 1) // 2)
            strong_matches = [
                offer
                for offer in candidates
                if sum(1 for tok in query_tokens if tok in offer.title.lower()) >= min_hits
            ]
            if strong_matches:
                candidates = strong_matches

    candidates.sort(key=lambda o: o.price)
    return candidates
