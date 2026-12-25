"""Modal dialogs for adding/editing tracked items, settings, and viewing price history."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QTime, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from src.models.entities import AppSettings, ItemType, PriceSnapshot, TrackedItem
from src.providers.registry import ProviderRegistry
from src.ui.workers import TelegramTestWorker


def _parse_optional_float(text: str) -> Optional[float]:
    cleaned = text.strip().replace(",", ".")
    if not cleaned:
        return None
    return float(cleaned)


class ItemDialog(QDialog):
    """Dialog to create or edit a TrackedItem (specific product or general category)."""

    def __init__(
        self,
        registry: ProviderRegistry,
        item: Optional[TrackedItem] = None,
        default_currency: str = "UAH",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.registry = registry
        self.existing_item = item
        self.setWindowTitle("Edit Tracked Item" if item else "Add Tracked Item")
        self.setMinimumWidth(480)

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.name_edit = QLineEdit(item.name if item else "")
        self.name_edit.setPlaceholderText(
            "e.g., Kingston HyperX Savage DDR4 4GB or 8GB DDR5 RAM"
        )
        form.addRow("Display Name*:", self.name_edit)

        self.query_edit = QLineEdit(item.query if item else "")
        self.query_edit.setPlaceholderText(
            "Search text sent to stores (leave blank to reuse Display Name)"
        )
        form.addRow("Search Query:", self.query_edit)

        self.type_combo = QComboBox()
        self.type_combo.addItem("Specific Product (exact match)", ItemType.SPECIFIC)
        self.type_combo.addItem("General Category (broad search)", ItemType.CATEGORY)
        if item and item.item_type == ItemType.CATEGORY:
            self.type_combo.setCurrentIndex(1)
        form.addRow("Tracking Type:", self.type_combo)

        self.currency_combo = QComboBox()
        self.currency_combo.addItems(["UAH", "USD", "EUR", "PLN"])
        current_curr = item.currency if item else default_currency
        idx = self.currency_combo.findText(current_curr.upper())
        if idx >= 0:
            self.currency_combo.setCurrentIndex(idx)
        form.addRow("Currency:", self.currency_combo)

        # Provider checkboxes dynamically loaded from ProviderRegistry
        providers_box = QGroupBox("Stores / Sites to Search")
        providers_layout = QVBoxLayout(providers_box)
        self.provider_checks: dict[str, QCheckBox] = {}
        selected_keys = set(item.providers) if item else {"hotline", "rozetka"}
        for provider in registry.list_all():
            label = f"{provider.display_name} — {provider.category_hint}"
            cb = QCheckBox(label)
            cb.setChecked(provider.key in selected_keys)
            self.provider_checks[provider.key] = cb
            providers_layout.addWidget(cb)

        # Optional noise-filtering fields
        filters_box = QGroupBox("Optional Filters & Target Price")
        filters_form = QFormLayout(filters_box)

        self.min_price_edit = QLineEdit(
            str(item.min_price) if item and item.min_price is not None else ""
        )
        self.min_price_edit.setPlaceholderText("e.g., 500 (ignores cheap accessories)")
        filters_form.addRow("Min Price:", self.min_price_edit)

        self.max_price_edit = QLineEdit(
            str(item.max_price) if item and item.max_price is not None else ""
        )
        self.max_price_edit.setPlaceholderText("e.g., 3000")
        filters_form.addRow("Max Price:", self.max_price_edit)

        self.target_price_edit = QLineEdit(
            str(item.target_price) if item and item.target_price is not None else ""
        )
        self.target_price_edit.setPlaceholderText("Highlight & alert when price <= this")
        filters_form.addRow("Target Alert Price:", self.target_price_edit)

        self.excluded_edit = QLineEdit(item.excluded_keywords_csv if item else "")
        self.excluded_edit.setPlaceholderText("Comma-separated: heatsink, broken, used")
        filters_form.addRow("Excluded Keywords:", self.excluded_edit)

        self.enabled_check = QCheckBox("Enabled (include in automatic & manual updates)")
        self.enabled_check.setChecked(item.enabled if item else True)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)

        layout.addLayout(form)
        layout.addWidget(providers_box)
        layout.addWidget(filters_box)
        layout.addWidget(self.enabled_check)
        layout.addWidget(buttons)

        self._result_item: Optional[TrackedItem] = None

    def _on_accept(self) -> None:
        name = self.name_edit.text().strip()
        if not name:
            QMessageBox.warning(self, "Validation", "Please enter a Display Name.")
            return

        query = self.query_edit.text().strip() or name
        chosen_providers = [
            key for key, cb in self.provider_checks.items() if cb.isChecked()
        ]
        if not chosen_providers:
            QMessageBox.warning(
                self, "Validation", "Please select at least one store/provider."
            )
            return

        try:
            min_price = _parse_optional_float(self.min_price_edit.text())
            max_price = _parse_optional_float(self.max_price_edit.text())
            target_price = _parse_optional_float(self.target_price_edit.text())
        except ValueError:
            QMessageBox.warning(
                self,
                "Validation",
                "Min Price, Max Price, and Target Price must be valid numbers.",
            )
            return

        if min_price is not None and max_price is not None and min_price > max_price:
            QMessageBox.warning(
                self, "Validation", "Min Price cannot be greater than Max Price."
            )
            return

        excluded = [
            kw.strip()
            for kw in self.excluded_edit.text().split(",")
            if kw.strip()
        ]

        self._result_item = TrackedItem(
            id=self.existing_item.id if self.existing_item else None,
            name=name,
            query=query,
            item_type=ItemType(self.type_combo.currentData()),
            providers=chosen_providers,
            min_price=min_price,
            max_price=max_price,
            target_price=target_price,
            excluded_keywords=excluded,
            currency=self.currency_combo.currentText(),
            enabled=self.enabled_check.isChecked(),
            created_at=self.existing_item.created_at if self.existing_item else None,
        )
        self.accept()

    def get_item(self) -> Optional[TrackedItem]:
        return self._result_item


class SettingsDialog(QDialog):
    """Dialog for configuring Telegram credentials, daily schedule, and tray behavior."""

    def __init__(
        self,
        settings: AppSettings,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.setMinimumWidth(500)
        self._test_worker: Optional[TelegramTestWorker] = None

        layout = QVBoxLayout(self)

        # Telegram group
        tg_box = QGroupBox("Telegram Bot Notifications")
        tg_form = QFormLayout(tg_box)

        token_row = QHBoxLayout()
        self.token_edit = QLineEdit(settings.telegram_bot_token)
        self.token_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.token_edit.setPlaceholderText("123456789:ABCdef... (from @BotFather)")
        self.show_token_btn = QPushButton("Show")
        self.show_token_btn.setCheckable(True)
        self.show_token_btn.toggled.connect(self._toggle_token_visibility)
        token_row.addWidget(self.token_edit)
        token_row.addWidget(self.show_token_btn)
        tg_form.addRow("Bot Token:", token_row)

        self.chat_id_edit = QLineEdit(settings.telegram_chat_id)
        self.chat_id_edit.setPlaceholderText("Your numeric Chat ID (e.g., 123456789)")
        tg_form.addRow("Chat ID:", self.chat_id_edit)

        self.alerts_only_check = QCheckBox(
            "Alerts-Only Mode (only message on price drops, target hits, or new lows)"
        )
        self.alerts_only_check.setChecked(settings.alerts_only)
        tg_form.addRow("", self.alerts_only_check)

        self.test_tg_btn = QPushButton("Send Test Telegram Message")
        self.test_tg_btn.clicked.connect(self._on_test_telegram)
        tg_form.addRow("", self.test_tg_btn)

        # Schedule & Tray group
        sched_box = QGroupBox("Automatic Daily Schedule & System Tray")
        sched_form = QFormLayout(sched_box)

        self.schedule_enabled_check = QCheckBox("Run automatic daily check while app is running")
        self.schedule_enabled_check.setChecked(settings.schedule_enabled)
        sched_form.addRow("", self.schedule_enabled_check)

        self.time_edit = QTimeEdit()
        self.time_edit.setDisplayFormat("HH:mm")
        parsed_time = QTime.fromString(settings.daily_check_time, "HH:mm")
        self.time_edit.setTime(parsed_time if parsed_time.isValid() else QTime(9, 0))
        sched_form.addRow("Daily Check Time:", self.time_edit)

        self.tray_check = QCheckBox("Minimize to Windows System Tray when closing window")
        self.tray_check.setChecked(settings.minimize_to_tray)
        sched_form.addRow("", self.tray_check)

        cli_hint = QLabel(
            "Tip: To run daily even when the app is completely closed, schedule:\n"
            "  .venv\\Scripts\\python.exe main.py --check-now\n"
            "in Windows Task Scheduler."
        )
        cli_hint.setWordWrap(True)
        cli_hint.setStyleSheet("color: #666; font-size: 11px;")
        sched_form.addRow(cli_hint)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout.addWidget(tg_box)
        layout.addWidget(sched_box)
        layout.addWidget(buttons)

    def _toggle_token_visibility(self, checked: bool) -> None:
        self.token_edit.setEchoMode(
            QLineEdit.EchoMode.Normal if checked else QLineEdit.EchoMode.Password
        )
        self.show_token_btn.setText("Hide" if checked else "Show")

    def _on_test_telegram(self) -> None:
        token = self.token_edit.text().strip()
        chat_id = self.chat_id_edit.text().strip()
        if not token or not chat_id:
            QMessageBox.warning(
                self, "Missing Credentials", "Enter both Bot Token and Chat ID first."
            )
            return

        self.test_tg_btn.setEnabled(False)
        self.test_tg_btn.setText("Sending...")
        self._test_worker = TelegramTestWorker(token, chat_id)
        self._test_worker.succeeded.connect(self._on_test_success)
        self._test_worker.failed.connect(self._on_test_failed)
        self._test_worker.start()

    def _on_test_success(self) -> None:
        self.test_tg_btn.setEnabled(True)
        self.test_tg_btn.setText("Send Test Telegram Message")
        QMessageBox.information(
            self, "Success", "Test message sent! Check your Telegram chat."
        )

    def _on_test_failed(self, error_msg: str) -> None:
        self.test_tg_btn.setEnabled(True)
        self.test_tg_btn.setText("Send Test Telegram Message")
        QMessageBox.critical(self, "Telegram Error", error_msg)

    def get_settings(self) -> AppSettings:
        return AppSettings(
            telegram_bot_token=self.token_edit.text().strip(),
            telegram_chat_id=self.chat_id_edit.text().strip(),
            daily_check_time=self.time_edit.time().toString("HH:mm"),
            schedule_enabled=self.schedule_enabled_check.isChecked(),
            alerts_only=self.alerts_only_check.isChecked(),
            minimize_to_tray=self.tray_check.isChecked(),
        )


class HistoryDialog(QDialog):
    """Displays historical price snapshots saved in SQLite for a single item."""

    def __init__(
        self,
        item: TrackedItem,
        snapshots: list[PriceSnapshot],
        all_time_low: Optional[float],
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Price History — {item.name}")
        self.setMinimumSize(720, 420)
        self.snapshots = snapshots

        layout = QVBoxLayout(self)

        low_text = (
            f"{all_time_low:,.2f} {item.currency}" if all_time_low is not None else "N/A"
        )
        header = QLabel(
            f"<b>{item.name}</b>  |  Recorded Checks: {len(snapshots)}  |  "
            f"All-Time Low: <b>{low_text}</b>  (Double-click a row to open listing)"
        )
        layout.addWidget(header)

        table = QTableWidget(len(snapshots), 4)
        table.setHorizontalHeaderLabels(["Checked At", "Price", "Source", "Matched Title"])
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        table.doubleClicked.connect(self._open_selected_url)
        self.table = table

        for row_idx, snap in enumerate(snapshots):
            source = (
                f"{snap.provider} ({snap.store_name})"
                if snap.store_name and snap.store_name.lower() != snap.provider.lower()
                else snap.provider
            )
            table.setItem(
                row_idx, 0, QTableWidgetItem(snap.checked_at.strftime("%Y-%m-%d %H:%M"))
            )
            table.setItem(
                row_idx, 1, QTableWidgetItem(f"{snap.price:,.2f} {snap.currency}")
            )
            table.setItem(row_idx, 2, QTableWidgetItem(source))
            table.setItem(row_idx, 3, QTableWidgetItem(snap.title))

        table.resizeColumnsToContents()
        table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        layout.addWidget(table)

        close_btn = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close_btn.rejected.connect(self.reject)
        layout.addWidget(close_btn)

    def _open_selected_url(self) -> None:
        row = self.table.currentRow()
        if 0 <= row < len(self.snapshots):
            url = self.snapshots[row].url
            if url:
                QDesktopServices.openUrl(QUrl(url))
