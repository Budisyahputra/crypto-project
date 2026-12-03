from __future__ import annotations

import logging

import httpx

from app.config import get_settings

logger = logging.getLogger(__name__)


async def send_telegram_message(
    message: str, chat_id: str | None = None
) -> bool:
    """Send a Markdown-formatted alert via Telegram Bot API if configured."""
    settings = get_settings()
    token = settings.telegram_bot_token.strip()
    target_chat = (chat_id or settings.telegram_default_chat_id).strip()
    if not token or not target_chat:
        logger.debug("Telegram notification skipped (token or chat_id not configured)")
        return False

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.post(
                url,
                json={
                    "chat_id": target_chat,
                    "text": message,
                    "parse_mode": "HTML",
                    "disable_web_page_preview": True,
                },
            )
            resp.raise_for_status()
            return True
    except Exception as exc:
        logger.warning("Failed to send Telegram alert: %s", exc)
        return False
