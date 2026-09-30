import asyncio
import hashlib
import hmac
import ipaddress
import json
import logging
import socket
from typing import Any, Dict, Optional
from urllib.parse import urlparse

import httpx

from src.config.settings import settings

logger = logging.getLogger(__name__)


def _validate_webhook_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname:
        raise ValueError("Webhook URL must use HTTPS")

    try:
        infos = socket.getaddrinfo(parsed.hostname, parsed.port or 443, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise ValueError("Webhook hostname cannot be resolved") from exc

    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_multicast
            or ip.is_reserved
            or ip.is_unspecified
        ):
            raise ValueError("Webhook target resolves to a prohibited network")


class WebhookService:
    @staticmethod
    async def dispatch(
        url: str,
        payload: Dict[str, Any],
        secret: Optional[str] = None,
        max_retries: int = None,
    ) -> bool:
        try:
            _validate_webhook_url(url)
        except ValueError as exc:
            logger.error("Webhook rejected: %s", exc)
            return False

        retries = max_retries if max_retries is not None else settings.WEBHOOK_RETRY_COUNT
        body = json.dumps(payload, default=str, separators=(",", ":"))
        headers = {"Content-Type": "application/json"}

        if secret:
            signature = hmac.new(
                secret.encode(),
                body.encode(),
                hashlib.sha256,
            ).hexdigest()
            headers["X-Hub-Signature-256"] = f"sha256={signature}"

        for attempt in range(retries + 1):
            try:
                async with httpx.AsyncClient(timeout=10.0, follow_redirects=False) as client:
                    response = await client.post(url, content=body, headers=headers)
                    response.raise_for_status()
                    return True
            except Exception as exc:
                logger.warning(
                    "Webhook delivery failed attempt=%s type=%s",
                    attempt + 1,
                    type(exc).__name__,
                )
            if attempt < retries:
                await asyncio.sleep(2**attempt)

        return False
