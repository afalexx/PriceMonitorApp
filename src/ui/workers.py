"""Background worker threads (QThread) so network calls never freeze the Qt UI."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QThread, Signal

from src.notifications.telegram import TelegramNotifier
from src.services.monitor import PriceMonitorService


class PriceCheckWorker(QThread):
    """Runs PriceMonitorService.check_all() on a background thread."""

    progress = Signal(int, int, str)
    finished_check = Signal(list, str)
    failed = Signal(str)

    def __init__(
        self,
        service: PriceMonitorService,
        item_ids: Optional[list[int]] = None,
        send_telegram: bool = True,
    ) -> None:
        super().__init__()
        self.service = service
        self.item_ids = item_ids
        self.send_telegram = send_telegram

    def run(self) -> None:
        try:
            summaries, tg_status = self.service.check_all(
                item_ids=self.item_ids,
                send_telegram=self.send_telegram,
                progress_callback=lambda done, total, msg: self.progress.emit(
                    done, total, msg
                ),
            )
            self.finished_check.emit(summaries, tg_status)
        except Exception as exc:
            self.failed.emit(str(exc))


class TelegramTestWorker(QThread):
    """Sends a Telegram test message off the UI thread."""

    succeeded = Signal()
    failed = Signal(str)

    def __init__(self, bot_token: str, chat_id: str) -> None:
        super().__init__()
        self.bot_token = bot_token
        self.chat_id = chat_id

    def run(self) -> None:
        try:
            notifier = TelegramNotifier(self.bot_token, self.chat_id)
            notifier.send_test_message()
            self.succeeded.emit()
        except Exception as exc:
            self.failed.emit(str(exc))
