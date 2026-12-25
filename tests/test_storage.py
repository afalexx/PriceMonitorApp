"""Unit tests for the SQLite storage layer."""

from datetime import datetime, timedelta

from src.models.entities import AppSettings, ItemType, PriceSnapshot, TrackedItem
from src.storage.database import Database
from src.storage.repositories import (
    PriceHistoryRepository,
    SettingsRepository,
    TrackedItemRepository,
)


def test_tracked_item_crud(tmp_path):
    db = Database(tmp_path / "test.db")
    db.initialize()
    repo = TrackedItemRepository(db)

    created = repo.create(
        TrackedItem(
            name="8GB DDR5 RAM",
            query="8GB DDR5 RAM",
            item_type=ItemType.CATEGORY,
            providers=["hotline", "rozetka"],
            min_price=600.0,
            max_price=2500.0,
            target_price=1100.0,
            excluded_keywords=["heatsink", "used"],
        )
    )
    assert created.id is not None

    loaded = repo.get_by_id(created.id)
    assert loaded is not None
    assert loaded.name == "8GB DDR5 RAM"
    assert loaded.item_type == ItemType.CATEGORY
    assert loaded.providers == ["hotline", "rozetka"]
    assert loaded.excluded_keywords == ["heatsink", "used"]

    loaded.target_price = 999.0
    loaded.enabled = False
    repo.update(loaded)

    assert repo.list_enabled() == []
    updated = repo.get_by_id(created.id)
    assert updated is not None and updated.target_price == 999.0

    repo.delete(created.id)
    assert repo.list_all() == []


def test_price_history_latest_and_all_time_low(tmp_path):
    db = Database(tmp_path / "test.db")
    db.initialize()
    item_repo = TrackedItemRepository(db)
    hist_repo = PriceHistoryRepository(db)

    item = item_repo.create(TrackedItem(name="Cyberpunk 2077", query="Cyberpunk 2077", providers=["steam"]))
    assert item.id is not None

    t1 = datetime(2026, 1, 1, 9, 0)
    t2 = t1 + timedelta(days=1)
    t3 = t1 + timedelta(days=2)

    hist_repo.add_snapshot(
        PriceSnapshot(item_id=item.id, provider="Steam", title="Cyberpunk 2077", price=1099.0, currency="UAH", url="https://store.steampowered.com/app/1091500/", checked_at=t1)
    )
    hist_repo.add_snapshot(
        PriceSnapshot(item_id=item.id, provider="Steam", title="Cyberpunk 2077", price=549.0, currency="UAH", url="https://store.steampowered.com/app/1091500/", checked_at=t2)
    )
    hist_repo.add_snapshot(
        PriceSnapshot(item_id=item.id, provider="Steam", title="Cyberpunk 2077", price=799.0, currency="UAH", url="https://store.steampowered.com/app/1091500/", checked_at=t3)
    )

    latest = hist_repo.get_latest_snapshot(item.id)
    assert latest is not None
    assert latest.price == 799.0
    assert hist_repo.get_all_time_low(item.id) == 549.0
    assert len(hist_repo.get_history(item.id)) == 3


def test_settings_save_and_load(tmp_path):
    db = Database(tmp_path / "test.db")
    db.initialize()
    settings_repo = SettingsRepository(db)

    settings_repo.save(
        AppSettings(
            telegram_bot_token="123:ABC",
            telegram_chat_id="987654",
            daily_check_time="10:30",
            schedule_enabled=True,
            alerts_only=True,
            minimize_to_tray=False,
        )
    )
    loaded = settings_repo.load()
    assert loaded.telegram_bot_token == "123:ABC"
    assert loaded.telegram_chat_id == "987654"
    assert loaded.daily_check_time == "10:30"
    assert loaded.alerts_only is True
    assert loaded.minimize_to_tray is False
