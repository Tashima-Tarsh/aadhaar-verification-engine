"""Authorised Aadhaar biometric gateway adapter.

This module never stores PID/biometric payloads. It forwards an opaque provider payload
only when an authorised AUA/Sub-AUA gateway has been configured by the operator.
"""
from typing import Any, Dict

import httpx

from src.config.settings import settings


class BiometricProviderUnavailable(RuntimeError):
    pass


class BiometricProvider:
    async def authenticate(self, mode: str, provider_payload: Dict[str, Any]) -> Dict[str, Any]:
        if settings.BIOMETRIC_PROVIDER.lower() == "disabled":
            raise BiometricProviderUnavailable(
                "Aadhaar biometric provider is not configured"
            )
        if not settings.BIOMETRIC_PROVIDER_URL:
            raise BiometricProviderUnavailable("Biometric provider URL is missing")
        if not settings.BIOMETRIC_PROVIDER_URL.lower().startswith("https://"):
            raise BiometricProviderUnavailable("Biometric provider must use HTTPS")

        headers = {"Content-Type": "application/json"}
        if settings.BIOMETRIC_PROVIDER_TOKEN:
            headers["Authorization"] = f"Bearer {settings.BIOMETRIC_PROVIDER_TOKEN}"

        body = {"mode": mode, "payload": provider_payload}
        async with httpx.AsyncClient(timeout=20.0, follow_redirects=False) as client:
            response = await client.post(
                settings.BIOMETRIC_PROVIDER_URL,
                json=body,
                headers=headers,
            )
            response.raise_for_status()
            data = response.json()

        result = str(data.get("result", "")).upper()
        if result not in {"SUCCESS", "FAILURE"}:
            raise RuntimeError("Biometric provider returned an invalid result")

        return {
            "result": result,
            "transaction_ref": data.get("transaction_ref"),
            "response_code": data.get("response_code"),
        }
