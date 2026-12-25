# AGENTS.md — Prices Monitor

Instructions and conventions for AI coding agents and contributors working on **Prices Monitor**.

## 1. Tech Stack
- **Language**: Python (managed via `uv` virtual environment in `.venv/`)
- **Desktop GUI**: `PySide6` (Qt 6)
- **Database**: Built-in `sqlite3` using **raw SQL** (no ORM) — stores tracked items, settings, and full price history
- **HTTP & Scraping**: `httpx` + `beautifulsoup4` (100% free modular providers: public JSON APIs + HTML scrapers)
- **Configuration / Secrets**: `python-dotenv` (`.env` file)
- **Testing**: `pytest`

## 2. Architecture & Folder Structure
Follow a **Clean Layered Architecture** with strict **Separation of Concerns**:

```text
PriceMonitorApp/
├── main.py                  # Entry point: launches PySide6 GUI or --check-now CLI
├── requirements.txt         # Python dependencies
├── .env.example             # Template for Telegram credentials (empty values only)
├── AGENTS.md                # Agent & contributor rules
├── spec.md                  # Architecture specification & step-by-step milestones
├── src/
│   ├── models/              # Plain dataclasses (TrackedItem, PriceOffer, PriceSnapshot, etc.)
│   ├── storage/             # SQLite connection/schema + Repository classes (raw SQL)
│   ├── providers/           # PriceProvider ABC + Steam, Hotline, Rozetka adapters + Registry
│   ├── notifications/       # Telegram Bot API client & message formatter
│   ├── services/            # PriceMonitorService (filtering, orchestration, thread pool)
│   └── ui/                  # PySide6 windows, dialogs, system tray, worker threads
└── tests/                   # pytest unit tests (offline-safe, mocked HTTP where appropriate)
```

## 3. Core Engineering Rules
1. **Separation of Concerns**:
   - Business logic (`services/`), persistence (`storage/`), and store adapters (`providers/`) must NEVER import `PySide6`.
   - Both the GUI and the `--check-now` CLI runner must call the exact same `PriceMonitorService`.
2. **Modular Provider Pattern (Adapter / Strategy)**:
   - Every website/API provider must subclass `PriceProvider` in `src/providers/base.py` and implement `search(query, currency) -> list[PriceOffer]`.
   - Register new providers in `src/providers/registry.py`.
   - Handle network errors, HTTP 403/anti-bot blocks, and malformed HTML gracefully by raising `ProviderError` instead of crashing the app.
3. **Concurrency / Responsive UI**:
   - Never perform HTTP requests or scraping on the Qt main (UI) thread.
   - Use `QThread` / `ThreadPoolExecutor` for background price checks and emit Qt signals to update the UI safely.
4. **Database & SQL Hygiene**:
   - Keep all SQL queries inside `src/storage/repositories.py`.
   - Always use parameterized queries (`?` placeholders) — never interpolate user input into SQL strings.
   - Always enable `PRAGMA foreign_keys = ON;`.
5. **Beginner-Friendly Code**:
   - Use clear Python type hints, dataclasses, and brief docstrings explaining *why* patterns are used.

## 4. Security Rule — Secrets & `.env`
- **NEVER** hardcode `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, passwords, or API keys in source code, tests, logs, or documentation.
- Store secrets locally in `.env` (loaded via `python-dotenv`) or local SQLite settings under `data/`.
- Both `.env` and `data/` (`*.db`, `*.sqlite3`) **MUST remain listed in `.gitignore`** so private tokens and local databases are never committed to Git.
- Only commit `.env.example` with blank placeholder values.
- Never print or log the full Telegram bot token in terminal output or error messages.

## 5. Common Commands (Windows PowerShell)
```powershell
# Create virtual environment and install dependencies
uv venv .venv
uv pip install --python .venv\Scripts\python.exe -r requirements.txt

# Run unit tests
.venv\Scripts\python.exe -m pytest -v

# Run headless price check (for Windows Task Scheduler)
.venv\Scripts\python.exe main.py --check-now

# Launch desktop GUI
.venv\Scripts\python.exe main.py
```
