# Prices Monitor

A desktop application built with **Python + PySide6 (Qt)** that tracks the best prices for specific products (e.g., *Kingston HyperX Savage DDR4 4GB 2800MHz*) or general categories (e.g., *8GB DDR5 RAM*) across **Steam**, **Hotline**, and **Rozetka**, saves full price history in **SQLite**, and sends reports to your **Telegram Bot**.

## Architecture Overview

```text
PriceMonitorApp/
├── main.py                      # Entry point (PySide6 GUI or --check-now CLI)
├── requirements.txt             # Python dependencies
├── .env.example                 # Template for Telegram credentials
├── src/
│   ├── models/entities.py       # Dataclasses: TrackedItem, PriceOffer, PriceSnapshot
│   ├── storage/                 # Raw SQLite database schema & Repository classes
│   ├── providers/               # Modular Adapter/Strategy store providers (Steam, Hotline, Rozetka)
│   ├── notifications/           # Telegram Bot API client & HTML digest formatter
│   ├── services/                # Offer noise-filtering & concurrent PriceMonitorService
│   └── ui/                      # PySide6 main window, dialogs, QThread workers, System Tray
└── tests/                       # Unit tests (pytest)
```

## Quick Start

1. **Install dependencies** (using `uv` or `pip`):
   ```powershell
   uv venv .venv
   uv pip install --python .venv\Scripts\python.exe -r requirements.txt
   ```

2. **Configure Telegram (optional — can also be done inside the app's Settings)**:
   - Open Telegram, message `@BotFather`, run `/newbot`, and copy the **Bot Token**.
   - Message `@userinfobot` (or message your bot and open `https://api.telegram.org/bot<TOKEN>/getUpdates`) to get your numeric **Chat ID**.
   - Copy `.env.example` to `.env` and fill in `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID`, or enter them in **Settings** inside the app.

3. **Run the Desktop App**:
   ```powershell
   .venv\Scripts\python.exe main.py
   ```

4. **Run Headless Daily Check (CLI / Windows Task Scheduler)**:
   ```powershell
   .venv\Scripts\python.exe main.py --check-now
   ```
   You can add that command to **Windows Task Scheduler** (with "Start in" set to `c:\Projects\PriceMonitorApp`) so prices are checked and sent to Telegram even when the desktop window is closed.

## Running Tests

```powershell
.venv\Scripts\python.exe -m pytest -v
```

## Adding a New Store Provider

1. Create a new file in `src/providers/<store>.py` with a class inheriting from `PriceProvider` and implementing `search(self, query: str, currency: str) -> list[PriceOffer]`.
2. Register an instance of it in `create_default_registry()` inside `src/providers/registry.py`. It will automatically appear as a checkbox in the **Add/Edit Item** dialog!
