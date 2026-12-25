# Prices Monitor — Architecture Specification & Milestones

## 1. Product Overview
**Prices Monitor** is a Windows desktop application that tracks the best prices for user-selected products across online stores and price aggregators.

- **Specific items**: e.g., `Kingston HyperX Savage DDR4 4GB 2800MHz` or `Cyberpunk 2077`.
- **General categories**: e.g., `8GB DDR5 RAM` or `winter jacket`.
- **Execution modes**:
  - Manual refresh via an **Update** button inside the desktop app.
  - Automatic daily checks via the **System Tray** in-app scheduler **and/or** a `--check-now` **CLI mode** triggered by Windows Task Scheduler.
- **Outputs**: Displays best prices and history inside the desktop UI, and sends a formatted summary (or drop/target alerts) to a **Telegram bot**.

## 2. Functional Requirements
1. **Tracked Item Management**:
   - Add, edit, enable/disable, and delete tracked items.
   - Choose item type (`specific` vs. `category`), search query, currency (default `UAH`), and which providers to query (`steam`, `hotline`, `rozetka`).
2. **Noise Filtering (False-Positive Protection)**:
   - Optional per-item `min_price`, `max_price`, `target_price`, and `excluded_keywords` (e.g., `heatsink, broken, used`) to prevent cheap accessories from skewing category searches.
3. **Price History & Analytics**:
   - Save every check's best price snapshot in SQLite.
   - Track previous best price (delta), price drops, target-price hits, and all-time low per item.
4. **Telegram Notifications**:
   - Default: **Daily Summary Digest** listing best price, source, delta, and direct link for each tracked item.
   - Optional setting: **Alerts Only** mode (notify only on price drops or target-price hits).
   - Credentials loaded from `.env` (`TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`) or local app settings.

## 3. System Architecture

```text
+---------------------------------------------------------------+
|  Entry Points: PySide6 Desktop GUI (+ Tray)  |  CLI --check   |
+----------------------------------------------+----------------+
                                               |
                                               v
+---------------------------------------------------------------+
|  Service Layer: PriceMonitorService                           |
|  - ThreadPoolExecutor for concurrent provider queries         |
|  - Noise filtering (min/max price, excluded keywords)         |
|  - Price drop, target-hit, & all-time-low calculations        |
+---------------+-------------------------------+---------------+
                |                               |
                v                               v
+-------------------------------+   +---------------------------+
|  Providers (Adapter Pattern)  |   |  Storage (SQLite raw SQL) |
|  - PriceProvider (ABC)        |   |  - tracked_items          |
|  - SteamProvider (JSON API)   |   |  - price_snapshots        |
|  - HotlineProvider (HTML)     |   |  - app_settings           |
|  - RozetkaProvider (API/HTML) |   +---------------------------+
+-------------------------------+               |
                                                v
                                    +---------------------------+
                                    |  Notifications            |
                                    |  - TelegramNotifier       |
                                    +---------------------------+
```

### Database Schema (SQLite)
- `tracked_items`: `id`, `name`, `query`, `item_type`, `providers`, `min_price`, `max_price`, `target_price`, `excluded_keywords`, `currency`, `enabled`, `created_at`
- `price_snapshots`: `id`, `item_id` (FK -> `tracked_items.id` ON DELETE CASCADE), `provider`, `store_name`, `title`, `price`, `currency`, `url`, `checked_at`
- `app_settings`: `key` (PK), `value`

## 4. Step-by-Step Milestones

### Milestone 1 — Scaffolding, Database & Steam Provider (Verify First)
- Set up project structure, `.venv`, `requirements.txt`, `.gitignore`, `.env.example`, `AGENTS.md`, and `spec.md`.
- Implement domain models (`src/models/entities.py`).
- Implement SQLite schema and repositories (`src/storage/database.py`, `src/storage/repositories.py`).
- Implement `PriceProvider` interface (`src/providers/base.py`) and `SteamProvider` (`src/providers/steam.py`).
- Write `pytest` unit tests for SQLite CRUD/history and Steam JSON parsing, plus a quick test script/live check for Steam.

### Milestone 2 — Hotline & Rozetka Providers, Monitor Service & Telegram Notifier
- Implement `HotlineProvider` and `RozetkaProvider` (with unit tests using sample HTML/JSON fixtures).
- Implement `PriceMonitorService` (concurrent checks with `ThreadPoolExecutor`, noise filtering, saving snapshots, computing deltas & all-time lows).
- Implement `TelegramNotifier` (HTTP `POST` to Telegram Bot API, daily digest & alerts-only formatting).
- Add unit tests for filtering, monitoring orchestration, and Telegram message formatting.

### Milestone 3 — PySide6 Desktop UI
- Build Main Window with tracked items table (name, type, best price, delta, all-time low, store link, last checked).
- Build Add/Edit Item dialog (with noise filters & provider checkboxes), Price History dialog, and Settings dialog (Telegram credentials, test notification button, daily schedule time, alerts-only toggle).
- Wire background `QThread` workers so clicking **Update Now** never freezes the UI.

### Milestone 4 — System Tray, Daily Scheduler & CLI Runner
- Add System Tray icon with minimize-to-tray behavior, quick actions ("Check Now", "Open Window", "Quit"), and in-app daily `QTimer` scheduler.
- Implement `main.py --check-now` headless CLI mode.
- Document Windows Task Scheduler setup in `README.md` and run full verification.
