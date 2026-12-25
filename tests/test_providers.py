"""Unit tests for price parsing and Steam / Rozetka / Hotline provider parsers."""

from src.providers.base import parse_price_number
from src.providers.hotline import HotlineProvider
from src.providers.rozetka import RozetkaProvider
from src.providers.steam import SteamProvider


def test_parse_price_number_variants():
    assert parse_price_number("1 499 ₴") == 1499.0
    assert parse_price_number("2\xa0399,50 грн") == 2399.5
    assert parse_price_number("$19.99") == 19.99
    assert parse_price_number("1,299.00 UAH") == 1299.0
    assert parse_price_number("Out of stock") is None


def test_steam_parse_response():
    provider = SteamProvider()
    payload = {
        "items": [
            {
                "id": 292030,
                "name": "The Witcher 3: Wild Hunt",
                "price": {"currency": "UAH", "initial": 72900, "final": 14500},
            },
            {
                "id": 730,
                "name": "Counter-Strike 2",
                # Free-to-play has no price object
            },
        ]
    }
    offers = provider.parse_response(payload)
    assert len(offers) == 1
    assert offers[0].title == "The Witcher 3: Wild Hunt"
    assert offers[0].price == 145.0
    assert offers[0].currency == "UAH"
    assert offers[0].url == "https://store.steampowered.com/app/292030/"


def test_rozetka_parse_api_and_html():
    provider = RozetkaProvider()
    api_payload = {
        "data": {
            "goods": [
                {
                    "title": "Kingston Fury DDR5 8GB 5200MHz",
                    "price": 1299,
                    "href": "/kingston-ddr5-8gb/p123/",
                    "sell_status": "available",
                    "seller_name": "Rozetka",
                },
                {
                    "title": "Unavailable RAM",
                    "price": 500,
                    "href": "/unavailable/p456/",
                    "sell_status": "out_of_stock",
                },
            ]
        }
    }
    offers = provider.parse_api_response(api_payload)
    assert len(offers) == 1
    assert offers[0].price == 1299.0
    assert offers[0].url == "https://rozetka.com.ua/kingston-ddr5-8gb/p123/"

    html = """
    <div class="goods-tile">
        <a class="goods-tile__heading" href="https://rozetka.com.ua/item/p1/">
            <span class="goods-tile__title">Crucial DDR5 8GB 4800MHz</span>
        </a>
        <span class="goods-tile__price-value">1 150</span>
    </div>
    """
    html_offers = provider.parse_html(html)
    assert len(html_offers) == 1
    assert html_offers[0].title == "Crucial DDR5 8GB 4800MHz"
    assert html_offers[0].price == 1150.0


def test_hotline_parse_html():
    provider = HotlineProvider()
    html = """
    <div class="list-item">
        <a class="list-item__title" href="/ua/computer-moduli-pamyati/kingston-ddr5-8gb/">
            Kingston 8 GB DDR5 4800 MHz
        </a>
        <div class="list-item__value-price">1 089 грн</div>
    </div>
    """
    offers = provider.parse_html(html)
    assert len(offers) == 1
    assert offers[0].provider == "Hotline"
    assert offers[0].price == 1089.0
    assert offers[0].url == "https://hotline.ua/ua/computer-moduli-pamyati/kingston-ddr5-8gb/"
