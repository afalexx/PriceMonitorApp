"""PriceMonitorService — orchestrates concurrent price checks, storage, and Telegram."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from typing import Callable, Optional

from src.models.entities import (
    ItemCheckSummary,
    PriceOffer,
    PriceSnapshot,
    TrackedItem,
)
from src.notifications.telegram import TelegramError, TelegramNotifier
from src.providers.base import ProviderError
from src.providers.registry import ProviderRegistry
from src.services.filtering import filter_offers
from src.storage.repositories import (
    PriceHistoryRepository,
    SettingsRepository,
    TrackedItemRepository,
)

ProgressCallback = Callable[[int, int, str], None]


class PriceMonitorService:
    """Coordinates checking tracked items across providers, saving history, and notifying."""

    def __init__(
        self,
        item_repo: TrackedItemRepository,
        history_repo: PriceHistoryRepository,
        settings_repo: SettingsRepository,
        registry: ProviderRegistry,
        max_workers: int = 4,
    ) -> None:
        self.item_repo = item_repo
        self.history_repo = history_repo
        self.settings_repo = settings_repo
        self.registry = registry
        self.max_workers = max_workers

    def check_item(self, item: TrackedItem) -> ItemCheckSummary:
        """Query all configured providers for a single TrackedItem and persist best price."""
        checked_at = datetime.now()
        previous_snapshot = (
            self.history_repo.get_latest_snapshot(item.id)
            if item.id is not None
            else None
        )
        all_time_low = (
            self.history_repo.get_all_time_low(item.id)
            if item.id is not None
            else None
        )

        raw_offers: list[PriceOffer] = []
        errors: list[str] = []

        provider_keys = item.providers or self.registry.keys()
        active_providers = []
        for key in provider_keys:
            provider = self.registry.get(key)
            if provider is None:
                errors.append(f"Unknown provider: {key}")
            else:
                active_providers.append(provider)

        # Fetch all selected providers for this item in parallel using a thread pool
        if active_providers:
            workers = min(self.max_workers, len(active_providers))
            with ThreadPoolExecutor(max_workers=workers) as pool:
                future_map = {
                    pool.submit(provider.search, item.query, item.currency): provider
                    for provider in active_providers
                }
                for future in as_completed(future_map):
                    provider = future_map[future]
                    try:
                        offers = future.result()
                        raw_offers.extend(offers)
                    except ProviderError as exc:
                        errors.append(f"{provider.display_name}: {exc}")
                    except Exception as exc:  # pragma: no cover - defensive guard
                        errors.append(f"{provider.display_name}: unexpected error ({exc})")

        filtered_offers = filter_offers(item, raw_offers)
        best_offer = filtered_offers[0] if filtered_offers else None

        if best_offer is not None and item.id is not None:
            self.history_repo.add_snapshot(
                PriceSnapshot(
                    item_id=item.id,
                    provider=best_offer.provider,
                    store_name=best_offer.store_name,
                    title=best_offer.title,
                    price=best_offer.price,
                    currency=best_offer.currency,
                    url=best_offer.url,
                    checked_at=checked_at,
                )
            )

        return ItemCheckSummary(
            item=item,
            best_offer=best_offer,
            all_offers=filtered_offers,
            previous_best_price=previous_snapshot.price if previous_snapshot else None,
            all_time_low=all_time_low,
            errors=errors,
            checked_at=checked_at,
        )

    def check_all(
        self,
        item_ids: Optional[list[int]] = None,
        send_telegram: bool = True,
        progress_callback: Optional[ProgressCallback] = None,
    ) -> tuple[list[ItemCheckSummary], str]:
        """Check all enabled items (or a subset by ID) and optionally send Telegram report.

        Returns:
            (summaries, telegram_status_message)
        """
        if item_ids is not None:
            items = [
                item
                for item_id in item_ids
                if (item := self.item_repo.get_by_id(item_id)) is not None
            ]
        else:
            items = self.item_repo.list_enabled()

        total = len(items)
        summaries: list[ItemCheckSummary] = []

        for idx, item in enumerate(items, start=1):
            if progress_callback:
                progress_callback(idx - 1, total, f"Checking: {item.name}...")
            summary = self.check_item(item)
            summaries.append(summary)
            if progress_callback:
                progress_callback(idx, total, f"Checked: {item.name}")

        telegram_status = "Telegram skipped"
        if send_telegram and summaries:
            settings = self.settings_repo.load()
            notifier = TelegramNotifier(
                bot_token=settings.telegram_bot_token,
                chat_id=settings.telegram_chat_id,
            )
            if not notifier.is_configured:
                telegram_status = "Telegram not configured (set token & chat ID in Settings or .env)"
            else:
                try:
                    sent = notifier.send_report(
                        summaries, alerts_only=settings.alerts_only
                    )
                    if sent:
                        telegram_status = "Telegram report sent"
                    else:
                        telegram_status = "No price drops/target hits (Alerts-Only mode)"
                except TelegramError as exc:
                    telegram_status = f"Telegram failed: {exc}"

        return summaries, telegram_status
