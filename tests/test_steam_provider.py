"""Unit tests for Milestone 1: Steam provider JSON parsing and price helper."""

from __future__ import annotations

from src.providers.base import parse_price_number
from src.providers.steam import SteamProvider


def test_parse_price_number_formats() -> None:
    assert parse_price_number("1 499 ₴") == 1499.0
    assert parse_price_number("2\xa0399,50 грн") == 2399.5
    assert parse_price_number("$19.99") == 19.99
    assert parse_price_number("1,299.00 UAH") == 1299.0
    assert parse_price_number("Free to Play") is None


def test_steam_parse_response() -> None:
    provider = SteamProvider()
    sample_payload = {
        "total": 3,
        "items": [
            {
                "id": 1091500,
                "name": "Cyberpunk 2077",
                "price": {"currency": "UAH", "initial": 109900, "final": 49400},
            },
            {
                "id": 730,
                "name": "Counter-Strike 2",
                # Free-to-play game without price object should be skipped
            },
            {
                "id": 2138330,
                "name": "Cyberpunk 2077: Phantom Liberty",
                "price": {"currency": "UAH", "initial": 79900, "final": 63900},
            },
        ],
    }

    offers = provider.parse_response(sample_payload, fallback_currency="UAH")
    assert len(offers) == 2

    first = offers[0]
    assert first.provider == "Steam"
    assert first.title == "Cyberpunk 2077"
    assert first.price == 494.0
    assert first.currency == "UAH"
    assert first.url == "https://store.steampowered.com/app/1091500/"
