"""Prices Monitor entry point (GUI desktop app + headless CLI mode).

Usage:
    python main.py                # Launch PySide6 desktop GUI
    python main.py --check-now    # Run one headless price check + Telegram report (for Windows Task Scheduler)
    python main.py --check-now --no-telegram
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from dotenv import load_dotenv

from src.providers.registry import create_default_registry
from src.services.monitor import PriceMonitorService
from src.storage.database import DEFAULT_DB_PATH, Database
from src.storage.repositories import (
    PriceHistoryRepository,
    SettingsRepository,
    TrackedItemRepository,
)


def build_app_components(db_path: Path | str = DEFAULT_DB_PATH):
    """Wire together storage, providers, and monitoring service (Dependency Injection)."""
    db = Database(db_path)
    db.initialize()

    item_repo = TrackedItemRepository(db)
    history_repo = PriceHistoryRepository(db)
    settings_repo = SettingsRepository(db)
    registry = create_default_registry()
    service = PriceMonitorService(
        item_repo=item_repo,
        history_repo=history_repo,
        settings_repo=settings_repo,
        registry=registry,
    )
    return item_repo, history_repo, settings_repo, registry, service


def run_cli_check(db_path: Path | str, send_telegram: bool = True) -> int:
    """Headless CLI mode for Windows Task Scheduler or terminal runs."""
    _, _, _, _, service = build_app_components(db_path)
    summaries, tg_status = service.check_all(
        send_telegram=send_telegram,
        progress_callback=lambda done, total, msg: print(f"[{done}/{total}] {msg}"),
    )

    if not summaries:
        print("No enabled items to check. Launch the GUI (`python main.py`) to add items.")
        return 0

    print("\n=== Prices Monitor Summary ===")
    for summary in summaries:
        if summary.best_offer:
            offer = summary.best_offer
            print(
                f"- {summary.item.name}: {offer.price:,.2f} {offer.currency} "
                f"({offer.display_source}) -> {offer.url}"
            )
        else:
            err = f" | {summary.errors[0]}" if summary.errors else ""
            print(f"- {summary.item.name}: No matching offers found{err}")

    print(f"\nTelegram: {tg_status}")
    return 0


def run_gui(db_path: Path | str) -> int:
    """Launch the PySide6 desktop application."""
    from PySide6.QtWidgets import QApplication

    from src.ui.main_window import MainWindow

    app = QApplication(sys.argv)
    app.setApplicationName("Prices Monitor")
    app.setQuitOnLastWindowClosed(False)

    item_repo, history_repo, settings_repo, registry, service = build_app_components(
        db_path
    )
    window = MainWindow(
        item_repo=item_repo,
        history_repo=history_repo,
        settings_repo=settings_repo,
        registry=registry,
        monitor_service=service,
    )
    window.show()
    return app.exec()


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Prices Monitor — track best prices across Steam, Hotline, and Rozetka."
    )
    parser.add_argument(
        "--check-now",
        action="store_true",
        help="Run a headless price check and exit (ideal for Windows Task Scheduler).",
    )
    parser.add_argument(
        "--no-telegram",
        action="store_true",
        help="Skip sending Telegram notifications during --check-now.",
    )
    parser.add_argument(
        "--db",
        default=str(DEFAULT_DB_PATH),
        help="Path to the SQLite database file (default: data/prices_monitor.db).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    load_dotenv()
    args = parse_args(argv)
    if args.check_now:
        return run_cli_check(args.db, send_telegram=not args.no_telegram)
    return run_gui(args.db)


if __name__ == "__main__":
    raise SystemExit(main())
