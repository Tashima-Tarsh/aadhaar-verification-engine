import asyncio
import hashlib
import hmac
import ipaddress
import json
import logging
from typing import Any, Dict, Optional
from urllib.parse import urlparse

import httpx

from src.config.settings import settings

logger = logging.getLogger(__name__)


class UnsafeWebhookURL(ValueError):
    pass


def validate_webhook_url(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme not in {"https", "http"} or not parsed.hostname:
        raise UnsafeWebhookURL("Webhook URL must be an absolute HTTP(S) URL")
    if settings.REQUIRE_HTTPS_WEBHOOKS and parsed.scheme != "https":
        raise UnsafeWebhookURL("Webhook URL must use HTTPS")
    host = parsed.hostname.lower()
    allowed = settings.webhook_allowed_hosts
    if settings.ENVIRONMENT.lower() == "production":
        if not allowed or host not in allowed:
            raise UnsafeWebhookURL("Webhook hostname is not allowlisted")
    elif allowed and host not in allowed:
        raise UnsafeWebhookURL("Webhook hostname is not allowlisted")
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved:
            raise UnsafeWebhookURL("Private or special-use webhook addresses are not permitted")
    except ValueError:
        pass
    return url


class WebhookService:
    @staticmethod
    async def dispatch(url: str, payload: Dict[str, Any], secret: Optional[str] = None, max_retries: int | None = None) -> bool:
        validate_webhook_url(url)
        max_retries = settings.WEBHOOK_RETRY_COUNT if max_retries is None else max_retries
        body = json.dumps(payload, default=str, separators=(",", ":"))
        headers = {"Content-Type": "application/json"}
        if secret:
            signature = hmac.new(secret.encode(), body.encode(), hashlib.sha256).hexdigest()
            headers["X-Hub-Signature-256"] = f"sha256={signature}"
        for attempt in range(max_retries + 1):
            try:
                async with httpx.AsyncClient(timeout=10.0, follow_redirects=False) as client:
                    response = await client.post(url, content=body, headers=headers)
                    response.raise_for_status()
                    return True
            except Exception as exc:
                logger.warning("webhook_delivery_failed attempt=%s error=%s", attempt + 1, type(exc).__name__)
                if attempt < max_retries:
                    await asyncio.sleep(2**attempt)
        return False
