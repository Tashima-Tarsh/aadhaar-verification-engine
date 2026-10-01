"""Authorised Aadhaar authentication gateway adapter.

The adapter is provider-neutral. It forwards the provider payload transiently and
persists only the provider result/transaction reference through the calling service.
Raw PID or biometric material is never written by this module.
"""
import ssl
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import httpx

from src.config.settings import settings


class BiometricProviderUnavailable(RuntimeError):
    pass


class BiometricProvider:
    def _client_certificate(self) -> Optional[Tuple[str, str]]:
        cert = settings.BIOMETRIC_PROVIDER_CLIENT_CERT
        key = settings.BIOMETRIC_PROVIDER_CLIENT_KEY
        if not cert and not key:
            return None
        if not cert or not key:
            raise BiometricProviderUnavailable(
                "Biometric mTLS certificate and key must be configured together"
            )
        if not Path(cert).is_file() or not Path(key).is_file():
            raise BiometricProviderUnavailable("Biometric mTLS certificate/key file is missing")
        return cert, key

    def _verify_setting(self):
        ca = settings.BIOMETRIC_PROVIDER_CA_CERT
        if not ca:
            return True
        if not Path(ca).is_file():
            raise BiometricProviderUnavailable("Biometric provider CA certificate is missing")
        return ssl.create_default_context(cafile=ca)

    async def authenticate(self, mode: str, provider_payload: Dict[str, Any]) -> Dict[str, Any]:
        if settings.BIOMETRIC_PROVIDER.lower() == "disabled":
            raise BiometricProviderUnavailable("Aadhaar authentication provider is not configured")
        if not settings.BIOMETRIC_PROVIDER_URL:
            raise BiometricProviderUnavailable("Biometric provider URL is missing")
        if not settings.BIOMETRIC_PROVIDER_URL.lower().startswith("https://"):
            raise BiometricProviderUnavailable("Biometric provider must use HTTPS")

        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "aadhaar-identity-gateway/3.0",
        }
        if settings.BIOMETRIC_PROVIDER_TOKEN:
            headers["Authorization"] = f"Bearer {settings.BIOMETRIC_PROVIDER_TOKEN}"

        body = {"mode": mode, "payload": provider_payload}
        timeout = httpx.Timeout(settings.BIOMETRIC_PROVIDER_TIMEOUT_SECONDS)

        async with httpx.AsyncClient(
            timeout=timeout,
            follow_redirects=False,
            verify=self._verify_setting(),
            cert=self._client_certificate(),
        ) as client:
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

        transaction_ref = data.get("transaction_ref")
        if result == "SUCCESS" and not transaction_ref:
            raise RuntimeError("Successful biometric response is missing transaction reference")

        return {
            "result": result,
            "transaction_ref": transaction_ref,
            "response_code": data.get("response_code"),
        }
