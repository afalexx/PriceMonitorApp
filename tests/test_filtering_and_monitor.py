"""Unit tests for noise filtering, PriceMonitorService, and Telegram formatting."""

from src.models.entities import ItemType, PriceOffer, TrackedItem
from src.notifications.telegram import TelegramNotifier
from src.providers.base import PriceProvider, ProviderError
from src.providers.registry import ProviderRegistry
from src.services.filtering import filter_offers
from src.services.monitor import PriceMonitorService
from src.storage.database import Database
from src.storage.repositories import (
    PriceHistoryRepository,
    SettingsRepository,
    TrackedItemRepository,
)


class _FakeProvider(PriceProvider):
    def __init__(self, key: str, display_name: str, offers: list[PriceOffer] | None = None, fail: bool = False):
        self.key = key
        self.display_name = display_name
        self._offers = offers or []
        self._fail = fail

    def search(self, query: str, currency: str = "UAH") -> list[PriceOffer]:
        if self._fail:
            raise ProviderError("Simulated network failure")
        return list(self._offers)


def test_filter_offers_excludes_noise_and_sorts():
    item = TrackedItem(
        name="8GB DDR5 RAM",
        query="8GB DDR5 RAM",
        item_type=ItemType.CATEGORY,
        min_price=500.0,
        max_price=2000.0,
        excluded_keywords=["heatsink", "used"],
    )
    raw = [
        PriceOffer(provider="Rozetka", title="DDR5 RAM Heatsink", price=600.0, currency="UAH", url="https://ex/1"),
        PriceOffer(provider="Rozetka", title="8GB DDR5 RAM (Used)", price=700.0, currency="UAH", url="https://ex/2"),
        PriceOffer(provider="Hotline", title="RAM Sticker", price=50.0, currency="UAH", url="https://ex/3"),
        PriceOffer(provider="Hotline", title="Crucial 8GB DDR5 4800MHz", price=1150.0, currency="UAH", url="https://ex/4"),
        PriceOffer(provider="Rozetka", title="Kingston 8GB DDR5 5200MHz", price=1299.0, currency="UAH", url="https://ex/5"),
    ]
    filtered = filter_offers(item, raw)
    assert [o.price for o in filtered] == [1150.0, 1299.0]


def test_monitor_service_handles_partial_provider_failure_and_formats_telegram(tmp_path):
    db = Database(tmp_path / "monitor.db")
    db.initialize()
    item_repo = TrackedItemRepository(db)
    history_repo = PriceHistoryRepository(db)
    settings_repo = SettingsRepository(db)

    item = item_repo.create(
        TrackedItem(
            name="Kingston HyperX Savage DDR4 4GB",
            query="Kingston HyperX Savage DDR4 4GB",
            item_type=ItemType.SPECIFIC,
            providers=["hotline", "rozetka"],
            target_price=900.0,
        )
    )

    registry = ProviderRegistry(
        [
            _FakeProvider(
                "hotline",
                "Hotline",
                offers=[
                    PriceOffer(
                        provider="Hotline",
                        title="Kingston HyperX Savage DDR4 4GB 2800MHz",
                        price=850.0,
                        currency="UAH",
                        url="https://hotline.ua/ram/1",
                    )
                ],
            ),
            _FakeProvider("rozetka", "Rozetka", fail=True),
        ]
    )

    service = PriceMonitorService(item_repo, history_repo, settings_repo, registry)
    summaries, tg_status = service.check_all(send_telegram=False)

    assert tg_status == "Telegram skipped"
    assert len(summaries) == 1
    summary = summaries[0]
    assert summary.best_offer is not None
    assert summary.best_offer.price == 850.0
    assert summary.is_target_hit is True
    assert len(summary.errors) == 1  # Rozetka failure recorded without crashing

    # Snapshot was saved in SQLite
    saved = history_repo.get_latest_snapshot(item.id)
    assert saved is not None and saved.price == 850.0

    # Telegram digest and alerts-only formatting
    digest = TelegramNotifier.format_report(summaries, alerts_only=False)
    assert digest is not None
    assert "850.00 UAH" in digest
    assert "TARGET HIT" in digest

    alerts_only = TelegramNotifier.format_report(summaries, alerts_only=True)
    assert alerts_only is not None
    assert "Price Alerts" in alerts_only


def test_telegram_error_redacts_bot_token(monkeypatch):
    import httpx
    import pytest
    from src.notifications.telegram import TelegramError

    fake_token = "999999:SUPER_SECRET_BOT_TOKEN_VALUE"

    class _FailingClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, **kwargs):
            raise httpx.ConnectError(f"Connection failed to {url}")

    monkeypatch.setattr(httpx, "Client", _FailingClient)
    notifier = TelegramNotifier(bot_token=fake_token, chat_id="12345")

    with pytest.raises(TelegramError) as exc_info:
        notifier.send_message("Hello")

    assert fake_token not in str(exc_info.value)
    assert "<REDACTED>" in str(exc_info.value)

