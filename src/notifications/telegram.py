"""Telegram Bot API client and price-report formatter."""

from __future__ import annotations

import html
from datetime import datetime
from typing import Optional

import httpx

from src.models.entities import ItemCheckSummary, ItemType

TELEGRAM_MAX_MESSAGE_LENGTH = 4096


class TelegramError(RuntimeError):
    """Raised when sending a Telegram message fails."""


class TelegramNotifier:
    """Sends formatted price summaries to a Telegram chat via Bot API."""

    API_BASE = "https://api.telegram.org"

    def __init__(self, bot_token: str, chat_id: str, timeout: float = 15.0) -> None:
        self.bot_token = bot_token.strip()
        self.chat_id = chat_id.strip()
        self.timeout = timeout

    @property
    def is_configured(self) -> bool:
        return bool(self.bot_token and self.chat_id)

    def send_message(self, text: str, parse_mode: str = "HTML") -> None:
        """Send one (or multiple chunked) Telegram messages."""
        if not self.is_configured:
            raise TelegramError(
                "Telegram Bot Token or Chat ID is not configured."
            )

        url = f"{self.API_BASE}/bot{self.bot_token}/sendMessage"
        chunks = self._split_message(text)

        try:
            with httpx.Client(timeout=httpx.Timeout(self.timeout)) as client:
                for chunk in chunks:
                    response = client.post(
                        url,
                        json={
                            "chat_id": self.chat_id,
                            "text": chunk,
                            "parse_mode": parse_mode,
                            "disable_web_page_preview": True,
                        },
                    )
                    if response.status_code != 200:
                        detail = self._extract_error_description(response)
                        raise TelegramError(
                            f"Telegram API error (HTTP {response.status_code}): {detail}"
                        )
        except TelegramError:
            raise
        except httpx.HTTPError as exc:
            safe_msg = str(exc).replace(self.bot_token, "<REDACTED>")
            raise TelegramError(f"Failed to connect to Telegram: {safe_msg}") from None

    def send_test_message(self) -> None:
        """Send a quick verification message to confirm credentials work."""
        now = datetime.now().strftime("%Y-%m-%d %H:%M")
        self.send_message(
            f"<b>Prices Monitor</b>\n"
            f"Telegram notifications are connected! ({now})"
        )

    def send_report(
        self,
        summaries: list[ItemCheckSummary],
        alerts_only: bool = False,
    ) -> bool:
        """Format and send a price report. Returns True if a message was sent."""
        message = self.format_report(summaries, alerts_only=alerts_only)
        if not message:
            return False
        self.send_message(message)
        return True

    @staticmethod
    def format_report(
        summaries: list[ItemCheckSummary],
        alerts_only: bool = False,
    ) -> Optional[str]:
        """Build an HTML-formatted Telegram message from check summaries."""
        if not summaries:
            return None

        selected = summaries
        if alerts_only:
            selected = [
                s
                for s in summaries
                if s.is_target_hit or s.is_price_drop or s.is_new_all_time_low
            ]
            if not selected:
                return None

        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M")
        header = (
            f"<b>Prices Monitor — Price Alerts ({timestamp})</b>"
            if alerts_only
            else f"<b>Prices Monitor — Best Prices ({timestamp})</b>"
        )

        blocks: list[str] = [header]
        for summary in selected:
            item = summary.item
            name_safe = html.escape(item.name)
            kind_label = "Category" if item.item_type == ItemType.CATEGORY else "Item"
            lines = [f"\n<b>{name_safe}</b> <i>({kind_label})</i>"]

            offer = summary.best_offer
            if offer is not None:
                title_safe = html.escape(offer.title)
                source_safe = html.escape(offer.display_source)
                url_safe = html.escape(offer.url, quote=True)
                lines.append(
                    f"Best: <b>{offer.price:,.2f} {html.escape(offer.currency)}</b> "
                    f"— {source_safe}"
                )
                lines.append(f'<a href="{url_safe}">{title_safe}</a>')

                badges: list[str] = []
                delta = summary.price_delta
                if delta is not None and abs(delta) >= 0.01:
                    sign = "+" if delta > 0 else ""
                    arrow = "DOWN" if delta < 0 else "UP"
                    badges.append(f"{arrow} {sign}{delta:,.2f} {offer.currency}")
                if summary.is_target_hit and item.target_price is not None:
                    badges.append(
                        f"TARGET HIT (&lt;= {item.target_price:,.2f} {offer.currency})"
                    )
                if summary.is_new_all_time_low:
                    badges.append("NEW ALL-TIME LOW")

                if badges:
                    lines.append(" | ".join(badges))
            else:
                lines.append("No matching offers found.")
                if summary.errors:
                    first_err = html.escape(summary.errors[0])
                    lines.append(f"<i>Note: {first_err}</i>")

            blocks.append("\n".join(lines))

        return "\n".join(blocks)

    @staticmethod
    def _split_message(text: str, limit: int = TELEGRAM_MAX_MESSAGE_LENGTH) -> list[str]:
        if len(text) <= limit:
            return [text]

        chunks: list[str] = []
        current = ""
        for paragraph in text.split("\n\n"):
            candidate = f"{current}\n\n{paragraph}" if current else paragraph
            if len(candidate) <= limit:
                current = candidate
            else:
                if current:
                    chunks.append(current)
                # If a single paragraph exceeds the limit, hard-split it
                while len(paragraph) > limit:
                    chunks.append(paragraph[:limit])
                    paragraph = paragraph[limit:]
                current = paragraph
        if current:
            chunks.append(current)
        return chunks

    @staticmethod
    def _extract_error_description(response: httpx.Response) -> str:
        try:
            payload = response.json()
            if isinstance(payload, dict) and payload.get("description"):
                return str(payload["description"])
        except ValueError:
            pass
        return response.text[:200]
