"""Repository classes encapsulating all raw SQL queries.

Why the Repository Pattern?
- Every SQL statement lives in one place instead of being scattered across UI code.
- The rest of the app works with clean dataclasses (`TrackedItem`, `PriceSnapshot`).
"""

from __future__ import annotations

import os
import sqlite3
from datetime import datetime
from typing import Optional

from src.models.entities import (
    AppSettings,
    ItemType,
    PriceSnapshot,
    TrackedItem,
)
from src.storage.database import Database


def _parse_csv(raw: str) -> list[str]:
    return [part.strip() for part in raw.split(",") if part.strip()]


def _parse_datetime(raw: Optional[str]) -> Optional[datetime]:
    if not raw:
        return None
    try:
        return datetime.fromisoformat(raw)
    except ValueError:
        return None


class TrackedItemRepository:
    """CRUD operations for the `tracked_items` table."""

    def __init__(self, db: Database) -> None:
        self.db = db

    @staticmethod
    def _row_to_item(row: sqlite3.Row) -> TrackedItem:
        return TrackedItem(
            id=row["id"],
            name=row["name"],
            query=row["query"],
            item_type=ItemType(row["item_type"]),
            providers=_parse_csv(row["providers"]),
            min_price=row["min_price"],
            max_price=row["max_price"],
            target_price=row["target_price"],
            excluded_keywords=_parse_csv(row["excluded_keywords"]),
            currency=row["currency"],
            enabled=bool(row["enabled"]),
            created_at=_parse_datetime(row["created_at"]),
        )

    def list_all(self) -> list[TrackedItem]:
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM tracked_items ORDER BY id ASC;"
            ).fetchall()
        return [self._row_to_item(r) for r in rows]

    def list_enabled(self) -> list[TrackedItem]:
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM tracked_items WHERE enabled = 1 ORDER BY id ASC;"
            ).fetchall()
        return [self._row_to_item(r) for r in rows]

    def get_by_id(self, item_id: int) -> Optional[TrackedItem]:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM tracked_items WHERE id = ?;", (item_id,)
            ).fetchone()
        return self._row_to_item(row) if row else None

    def create(self, item: TrackedItem) -> TrackedItem:
        now_iso = datetime.now().isoformat(timespec="seconds")
        with self.db.connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO tracked_items (
                    name, query, item_type, providers,
                    min_price, max_price, target_price,
                    excluded_keywords, currency, enabled, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    item.name.strip(),
                    item.query.strip(),
                    item.item_type.value if isinstance(item.item_type, ItemType) else str(item.item_type),
                    item.providers_csv,
                    item.min_price,
                    item.max_price,
                    item.target_price,
                    item.excluded_keywords_csv,
                    item.currency.upper(),
                    1 if item.enabled else 0,
                    now_iso,
                ),
            )
            item.id = cursor.lastrowid
            item.created_at = _parse_datetime(now_iso)
        return item

    def update(self, item: TrackedItem) -> None:
        if item.id is None:
            raise ValueError("Cannot update TrackedItem without an id.")
        with self.db.connect() as conn:
            conn.execute(
                """
                UPDATE tracked_items
                SET name = ?,
                    query = ?,
                    item_type = ?,
                    providers = ?,
                    min_price = ?,
                    max_price = ?,
                    target_price = ?,
                    excluded_keywords = ?,
                    currency = ?,
                    enabled = ?
                WHERE id = ?;
                """,
                (
                    item.name.strip(),
                    item.query.strip(),
                    item.item_type.value if isinstance(item.item_type, ItemType) else str(item.item_type),
                    item.providers_csv,
                    item.min_price,
                    item.max_price,
                    item.target_price,
                    item.excluded_keywords_csv,
                    item.currency.upper(),
                    1 if item.enabled else 0,
                    item.id,
                ),
            )

    def delete(self, item_id: int) -> None:
        with self.db.connect() as conn:
            conn.execute("DELETE FROM tracked_items WHERE id = ?;", (item_id,))


class PriceHistoryRepository:
    """Stores and queries historical price snapshots."""

    def __init__(self, db: Database) -> None:
        self.db = db

    @staticmethod
    def _row_to_snapshot(row: sqlite3.Row) -> PriceSnapshot:
        return PriceSnapshot(
            id=row["id"],
            item_id=row["item_id"],
            provider=row["provider"],
            store_name=row["store_name"],
            title=row["title"],
            price=float(row["price"]),
            currency=row["currency"],
            url=row["url"],
            checked_at=_parse_datetime(row["checked_at"]) or datetime.now(),
        )

    def add_snapshot(self, snapshot: PriceSnapshot) -> PriceSnapshot:
        checked_iso = snapshot.checked_at.isoformat(timespec="seconds")
        with self.db.connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO price_snapshots (
                    item_id, provider, store_name, title,
                    price, currency, url, checked_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    snapshot.item_id,
                    snapshot.provider,
                    snapshot.store_name,
                    snapshot.title,
                    snapshot.price,
                    snapshot.currency.upper(),
                    snapshot.url,
                    checked_iso,
                ),
            )
            snapshot.id = cursor.lastrowid
        return snapshot

    def get_latest_snapshot(self, item_id: int) -> Optional[PriceSnapshot]:
        with self.db.connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM price_snapshots
                WHERE item_id = ?
                ORDER BY checked_at DESC, id DESC
                LIMIT 1;
                """,
                (item_id,),
            ).fetchone()
        return self._row_to_snapshot(row) if row else None

    def get_all_time_low(self, item_id: int) -> Optional[float]:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT MIN(price) AS min_price FROM price_snapshots WHERE item_id = ?;",
                (item_id,),
            ).fetchone()
        if row and row["min_price"] is not None:
            return float(row["min_price"])
        return None

    def get_history(self, item_id: int, limit: int = 50) -> list[PriceSnapshot]:
        with self.db.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM price_snapshots
                WHERE item_id = ?
                ORDER BY checked_at DESC, id DESC
                LIMIT ?;
                """,
                (item_id, limit),
            ).fetchall()
        return [self._row_to_snapshot(r) for r in rows]


class SettingsRepository:
    """Key-value settings store in SQLite, with .env fallback for Telegram secrets."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def load(self) -> AppSettings:
        with self.db.connect() as conn:
            rows = conn.execute("SELECT key, value FROM app_settings;").fetchall()
        data = {row["key"]: row["value"] for row in rows}

        # Secrets can live in .env (recommended) or in app_settings if configured in UI
        bot_token = data.get("telegram_bot_token") or os.getenv("TELEGRAM_BOT_TOKEN", "")
        chat_id = data.get("telegram_chat_id") or os.getenv("TELEGRAM_CHAT_ID", "")

        return AppSettings(
            telegram_bot_token=bot_token.strip(),
            telegram_chat_id=chat_id.strip(),
            daily_check_time=data.get("daily_check_time", "09:00"),
            schedule_enabled=data.get("schedule_enabled", "1") == "1",
            alerts_only=data.get("alerts_only", "0") == "1",
            minimize_to_tray=data.get("minimize_to_tray", "1") == "1",
            default_currency=data.get("default_currency", "UAH"),
        )

    def save(self, settings: AppSettings) -> None:
        pairs = {
            "telegram_bot_token": settings.telegram_bot_token.strip(),
            "telegram_chat_id": settings.telegram_chat_id.strip(),
            "daily_check_time": settings.daily_check_time.strip(),
            "schedule_enabled": "1" if settings.schedule_enabled else "0",
            "alerts_only": "1" if settings.alerts_only else "0",
            "minimize_to_tray": "1" if settings.minimize_to_tray else "0",
            "default_currency": settings.default_currency.strip().upper(),
        }
        with self.db.connect() as conn:
            conn.executemany(
                """
                INSERT INTO app_settings (key, value) VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value;
                """,
                list(pairs.items()),
            )
