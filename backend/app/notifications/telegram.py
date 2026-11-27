"""Telegram notification service using environment-variable secrets."""

from __future__ import annotations

import logging
from typing import Optional

import httpx

from ..config import Settings
from ..models.schemas import SafetyEvent

logger = logging.getLogger("elderguard.telegram")


class TelegramNotifier:
    """Async Telegram Bot API notifier. Never hardcodes credentials."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.enabled: bool = settings.telegram_enabled
        self.bot_token: str = settings.telegram_bot_token
        self.chat_id: str = settings.telegram_chat_id

    @property
    def is_configured(self) -> bool:
        return bool(self.enabled and self.bot_token and self.chat_id)

    def configure(self, enabled: bool, bot_token: Optional[str], chat_id: str) -> None:
        self.enabled = enabled
        if bot_token is not None and bot_token.strip():
            self.bot_token = bot_token.strip()
        if chat_id.strip():
            self.chat_id = chat_id.strip()

    def status_summary(self) -> dict:
        masked_chat = (
            f"***{self.chat_id[-4:]}" if len(self.chat_id) > 4 else ("set" if self.chat_id else "")
        )
        return {
            "enabled": self.enabled,
            "configured": self.is_configured,
            "has_token": bool(self.bot_token),
            "chat_id_masked": masked_chat,
        }

    async def send_alert(self, event: SafetyEvent) -> bool:
        """Send a formatted safety alert to the configured Telegram chat."""
        if not self.is_configured:
            return False

        severity_badge = {
            "critical": "CRITICAL",
            "warning": "WARNING",
            "info": "INFO",
        }.get(event.severity.value, "ALERT")

        text = (
            f"*ELDERGUARD AI [{severity_badge}]*\n"
            f"*{event.title}*\n"
            f"Time (UTC): `{event.timestamp.strftime('%Y-%m-%d %H:%M:%S')}`\n"
            f"Confidence: `{int(event.confidence * 100)}%`\n\n"
            f"{event.description}\n\n"
            f"_{event.disclaimer}_"
        )

        url = f"https://api.telegram.org/bot{self.bot_token}/sendMessage"
        payload = {
            "chat_id": self.chat_id,
            "text": text,
            "parse_mode": "Markdown",
        }
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.post(url, json=payload)
                if resp.status_code == 200:
                    logger.info("Sent Telegram alert for event %s", event.id)
                    return True
                logger.warning("Telegram API returned %s: %s", resp.status_code, resp.text[:200])
                return False
        except Exception as exc:
            logger.error("Failed to send Telegram alert: %s", exc)
            return False

    async def send_test_message(self) -> tuple[bool, Optional[str]]:
        if not self.is_configured:
            return False, "Telegram is not enabled or bot token / chat ID is missing in .env."
        url = f"https://api.telegram.org/bot{self.bot_token}/sendMessage"
        payload = {
            "chat_id": self.chat_id,
            "text": "ELDERGUARD AI: Telegram collapse & emergency alerts verified.",
        }
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.post(url, json=payload)
                if resp.status_code == 200:
                    return True, "Test notification sent."
                return False, f"Telegram error {resp.status_code}: {resp.text[:150]}"
        except Exception as exc:
            return False, str(exc)
