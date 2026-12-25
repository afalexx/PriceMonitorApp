"""Main PySide6 desktop window with System Tray icon and daily scheduler."""

from __future__ import annotations

from datetime import date, datetime
from typing import Optional

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QColor, QDesktopServices, QIcon
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QStyle,
    QSystemTrayIcon,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from src.models.entities import ItemCheckSummary, ItemType, TrackedItem
from src.providers.registry import ProviderRegistry
from src.services.monitor import PriceMonitorService
from src.storage.repositories import (
    PriceHistoryRepository,
    SettingsRepository,
    TrackedItemRepository,
)
from src.ui.dialogs import HistoryDialog, ItemDialog, SettingsDialog
from src.ui.workers import PriceCheckWorker


class MainWindow(QMainWindow):
    """Primary desktop window for Prices Monitor."""

    def __init__(
        self,
        item_repo: TrackedItemRepository,
        history_repo: PriceHistoryRepository,
        settings_repo: SettingsRepository,
        registry: ProviderRegistry,
        monitor_service: PriceMonitorService,
    ) -> None:
        super().__init__()
        self.item_repo = item_repo
        self.history_repo = history_repo
        self.settings_repo = settings_repo
        self.registry = registry
        self.monitor_service = monitor_service

        self._items: list[TrackedItem] = []
        self._latest_urls: dict[int, str] = {}
        self._worker: Optional[PriceCheckWorker] = None
        self._last_auto_check_date: Optional[date] = None
        self._force_quit = False

        self.setWindowTitle("Prices Monitor")
        self.resize(1100, 620)
        self._setup_ui()
        self._setup_tray()
        self._setup_scheduler()
        self.refresh_table()

    def _setup_ui(self) -> None:
        central = QWidget(self)
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(14, 14, 14, 10)
        root.setSpacing(10)

        # Header & action bar
        top_bar = QHBoxLayout()
        title_label = QLabel("Prices Monitor")
        title_label.setStyleSheet("font-size: 20px; font-weight: 700;")
        top_bar.addWidget(title_label)
        top_bar.addStretch()

        self.add_btn = QPushButton("+ Add Item")
        self.edit_btn = QPushButton("Edit")
        self.delete_btn = QPushButton("Delete")
        self.history_btn = QPushButton("Price History")
        self.check_selected_btn = QPushButton("Check Selected")
        self.update_all_btn = QPushButton("Update Prices Now")
        self.update_all_btn.setStyleSheet(
            "QPushButton { background-color: #2563eb; color: white; "
            "font-weight: 600; padding: 6px 14px; border-radius: 4px; } "
            "QPushButton:hover { background-color: #1d4ed8; } "
            "QPushButton:disabled { background-color: #93c5fd; }"
        )
        self.settings_btn = QPushButton("Settings")

        self.add_btn.clicked.connect(self._on_add_item)
        self.edit_btn.clicked.connect(self._on_edit_item)
        self.delete_btn.clicked.connect(self._on_delete_item)
        self.history_btn.clicked.connect(self._on_show_history)
        self.check_selected_btn.clicked.connect(self._on_check_selected)
        self.update_all_btn.clicked.connect(lambda: self.start_price_check())
        self.settings_btn.clicked.connect(self._on_open_settings)

        for btn in (
            self.add_btn,
            self.edit_btn,
            self.delete_btn,
            self.history_btn,
            self.check_selected_btn,
            self.update_all_btn,
            self.settings_btn,
        ):
            top_bar.addWidget(btn)

        root.addLayout(top_bar)

        # Tracked items table
        self.table = QTableWidget(0, 10)
        self.table.setHorizontalHeaderLabels(
            [
                "Item",
                "Type",
                "Stores",
                "Best Price",
                "Delta",
                "Best Source",
                "All-Time Low",
                "Target",
                "Matched Listing (double-click to open)",
                "Last Checked",
            ]
        )
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setAlternatingRowColors(True)
        self.table.horizontalHeader().setSectionResizeMode(
            8, QHeaderView.ResizeMode.Stretch
        )
        self.table.doubleClicked.connect(self._on_row_double_clicked)
        root.addWidget(self.table)

        # Progress bar in status bar
        self.progress_bar = QProgressBar()
        self.progress_bar.setMaximumWidth(220)
        self.progress_bar.setVisible(False)
        self.statusBar().addPermanentWidget(self.progress_bar)
        self.statusBar().showMessage(
            "Ready. Add items (Steam, Hotline, Rozetka) and click 'Update Prices Now'."
        )

    def _setup_tray(self) -> None:
        icon = self.style().standardIcon(QStyle.StandardPixmap.SP_ComputerIcon)
        self.setWindowIcon(icon)

        self.tray_icon = QSystemTrayIcon(icon, self)
        self.tray_icon.setToolTip("Prices Monitor")

        tray_menu = QMenu()
        open_action = QAction("Open Prices Monitor", self)
        open_action.triggered.connect(self._restore_from_tray)
        check_action = QAction("Update Prices Now", self)
        check_action.triggered.connect(lambda: self.start_price_check())
        quit_action = QAction("Quit", self)
        quit_action.triggered.connect(self._quit_app)

        tray_menu.addAction(open_action)
        tray_menu.addAction(check_action)
        tray_menu.addSeparator()
        tray_menu.addAction(quit_action)

        self.tray_icon.setContextMenu(tray_menu)
        self.tray_icon.activated.connect(self._on_tray_activated)
        self.tray_icon.show()

    def _setup_scheduler(self) -> None:
        """Poll every 30 seconds to trigger the daily automatic check at the configured HH:MM."""
        self.scheduler_timer = QTimer(self)
        self.scheduler_timer.setInterval(30_000)
        self.scheduler_timer.timeout.connect(self._check_daily_schedule)
        self.scheduler_timer.start()

    def _check_daily_schedule(self) -> None:
        settings = self.settings_repo.load()
        if not settings.schedule_enabled:
            return
        now = datetime.now()
        today = now.date()
        if self._last_auto_check_date == today:
            return
        if now.strftime("%H:%M") == settings.daily_check_time:
            self._last_auto_check_date = today
            self.start_price_check()

    def refresh_table(self) -> None:
        """Reload all tracked items and their latest saved prices from SQLite."""
        self._items = self.item_repo.list_all()
        self._latest_urls.clear()
        self.table.setRowCount(len(self._items))

        for row_idx, item in enumerate(self._items):
            recent = (
                self.history_repo.get_history(item.id, limit=2)
                if item.id is not None
                else []
            )
            latest = recent[0] if recent else None
            previous = recent[1] if len(recent) > 1 else None
            all_time_low = (
                self.history_repo.get_all_time_low(item.id)
                if item.id is not None
                else None
            )

            name_display = item.name if item.enabled else f"{item.name} (Paused)"
            type_display = (
                "Category" if item.item_type == ItemType.CATEGORY else "Specific"
            )
            stores_display = ", ".join(p.capitalize() for p in item.providers)

            delta_val: Optional[float] = None
            if latest:
                price_display = f"{latest.price:,.2f} {latest.currency}"
                if previous is not None:
                    delta_val = round(latest.price - previous.price, 2)
                    if abs(delta_val) < 0.01:
                        delta_display = "0.00"
                    else:
                        sign = "+" if delta_val > 0 else ""
                        delta_display = f"{sign}{delta_val:,.2f}"
                else:
                    delta_display = "—"
                source_display = (
                    f"{latest.provider} ({latest.store_name})"
                    if latest.store_name
                    and latest.store_name.lower() != latest.provider.lower()
                    else latest.provider
                )
                title_display = latest.title
                checked_display = latest.checked_at.strftime("%Y-%m-%d %H:%M")
                if item.id is not None:
                    self._latest_urls[item.id] = latest.url
            else:
                price_display = "—"
                delta_display = "—"
                source_display = "—"
                title_display = "Not checked yet"
                checked_display = "—"

            low_display = (
                f"{all_time_low:,.2f} {item.currency}"
                if all_time_low is not None
                else "—"
            )
            target_display = (
                f"<= {item.target_price:,.2f}"
                if item.target_price is not None
                else "—"
            )

            cells = [
                QTableWidgetItem(name_display),
                QTableWidgetItem(type_display),
                QTableWidgetItem(stores_display),
                QTableWidgetItem(price_display),
                QTableWidgetItem(delta_display),
                QTableWidgetItem(source_display),
                QTableWidgetItem(low_display),
                QTableWidgetItem(target_display),
                QTableWidgetItem(title_display),
                QTableWidgetItem(checked_display),
            ]

            # Highlight Best Price cell in green if target price is hit
            if (
                latest is not None
                and item.target_price is not None
                and latest.price <= item.target_price
            ):
                cells[3].setBackground(QColor("#dcfce7"))
                cells[3].setForeground(QColor("#166534"))

            # Color-code Delta cell (green for drop, red for increase)
            if delta_val is not None:
                if delta_val < -0.01:
                    cells[4].setForeground(QColor("#15803d"))
                elif delta_val > 0.01:
                    cells[4].setForeground(QColor("#b91c1c"))

            if not item.enabled:
                for cell in cells:
                    cell.setForeground(QColor("#9ca3af"))

            for col_idx, cell in enumerate(cells):
                self.table.setItem(row_idx, col_idx, cell)

        self.table.resizeColumnsToContents()
        self.table.horizontalHeader().setSectionResizeMode(
            8, QHeaderView.ResizeMode.Stretch
        )

    def _selected_item(self) -> Optional[TrackedItem]:
        row = self.table.currentRow()
        if 0 <= row < len(self._items):
            return self._items[row]
        return None

    def _on_add_item(self) -> None:
        settings = self.settings_repo.load()
        dialog = ItemDialog(
            self.registry, default_currency=settings.default_currency, parent=self
        )
        if dialog.exec():
            item = dialog.get_item()
            if item is not None:
                self.item_repo.create(item)
                self.refresh_table()
                self.statusBar().showMessage(f"Added '{item.name}'.")

    def _on_edit_item(self) -> None:
        item = self._selected_item()
        if not item:
            QMessageBox.information(self, "Edit Item", "Select an item to edit first.")
            return
        dialog = ItemDialog(self.registry, item=item, parent=self)
        if dialog.exec():
            updated = dialog.get_item()
            if updated is not None:
                self.item_repo.update(updated)
                self.refresh_table()
                self.statusBar().showMessage(f"Updated '{updated.name}'.")

    def _on_delete_item(self) -> None:
        item = self._selected_item()
        if not item or item.id is None:
            QMessageBox.information(
                self, "Delete Item", "Select an item to delete first."
            )
            return
        reply = QMessageBox.question(
            self,
            "Confirm Delete",
            f"Delete '{item.name}' and all of its price history?",
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.item_repo.delete(item.id)
            self.refresh_table()
            self.statusBar().showMessage(f"Deleted '{item.name}'.")

    def _on_show_history(self) -> None:
        item = self._selected_item()
        if not item or item.id is None:
            QMessageBox.information(
                self, "Price History", "Select an item to view its history."
            )
            return
        snapshots = self.history_repo.get_history(item.id, limit=100)
        low = self.history_repo.get_all_time_low(item.id)
        dialog = HistoryDialog(item, snapshots, low, parent=self)
        dialog.exec()

    def _on_check_selected(self) -> None:
        item = self._selected_item()
        if not item or item.id is None:
            QMessageBox.information(
                self, "Check Selected", "Select an item to check first."
            )
            return
        self.start_price_check(item_ids=[item.id])

    def _on_open_settings(self) -> None:
        settings = self.settings_repo.load()
        dialog = SettingsDialog(settings, parent=self)
        if dialog.exec():
            self.settings_repo.save(dialog.get_settings())
            self.statusBar().showMessage("Settings saved.")

    def _on_row_double_clicked(self) -> None:
        item = self._selected_item()
        if item and item.id is not None:
            url = self._latest_urls.get(item.id)
            if url:
                QDesktopServices.openUrl(QUrl(url))

    def start_price_check(self, item_ids: Optional[list[int]] = None) -> None:
        if self._worker is not None and self._worker.isRunning():
            self.statusBar().showMessage("A price check is already running...")
            return

        if not self._items:
            QMessageBox.information(
                self,
                "No Items",
                "Add at least one product or category before running a price check.",
            )
            return

        self._set_busy(True)
        self.progress_bar.setRange(0, 0)
        self.statusBar().showMessage("Checking prices...")

        self._worker = PriceCheckWorker(
            service=self.monitor_service,
            item_ids=item_ids,
            send_telegram=True,
        )
        self._worker.progress.connect(self._on_check_progress)
        self._worker.finished_check.connect(self._on_check_finished)
        self._worker.failed.connect(self._on_check_failed)
        self._worker.start()

    def _on_check_progress(self, done: int, total: int, message: str) -> None:
        self.progress_bar.setRange(0, max(1, total))
        self.progress_bar.setValue(done)
        self.statusBar().showMessage(message)

    def _on_check_finished(
        self, summaries: list[ItemCheckSummary], tg_status: str
    ) -> None:
        self._set_busy(False)
        self.refresh_table()

        found = sum(1 for s in summaries if s.best_offer is not None)
        errors = [err for s in summaries for err in s.errors]
        msg = f"Checked {len(summaries)} item(s) ({found} with prices). {tg_status}."
        if errors:
            msg += f" Warnings: {len(errors)}."
        self.statusBar().showMessage(msg)

        if not self.isVisible():
            self.tray_icon.showMessage(
                "Prices Monitor",
                msg,
                QSystemTrayIcon.MessageIcon.Information,
                4000,
            )

    def _on_check_failed(self, error_msg: str) -> None:
        self._set_busy(False)
        self.statusBar().showMessage(f"Price check failed: {error_msg}")
        QMessageBox.critical(self, "Price Check Error", error_msg)

    def _set_busy(self, busy: bool) -> None:
        self.progress_bar.setVisible(busy)
        self.update_all_btn.setEnabled(not busy)
        self.check_selected_btn.setEnabled(not busy)

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self._restore_from_tray()

    def _restore_from_tray(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _quit_app(self) -> None:
        self._force_quit = True
        self.tray_icon.hide()
        QApplication.quit()

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt override
        settings = self.settings_repo.load()
        if not self._force_quit and settings.minimize_to_tray and self.tray_icon.isVisible():
            event.ignore()
            self.hide()
            self.tray_icon.showMessage(
                "Prices Monitor",
                "Still running in the System Tray for daily automatic checks.",
                QSystemTrayIcon.MessageIcon.Information,
                3000,
            )
            return
        super().closeEvent(event)
