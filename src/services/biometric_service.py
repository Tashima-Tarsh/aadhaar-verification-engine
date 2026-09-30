from dataclasses import dataclass

import httpx
from fastapi import HTTPException, status

from src.config.settings import settings


@dataclass(frozen=True)
class BiometricGatewayResult:
    success: bool
    transaction_id: str
    response_code: str | None
    message: str | None = None


class BiometricAuthenticationService:
    async def authenticate(self, *, mode: str, rd_encrypted_pid: str, aua_transaction_id: str, device_code: str | None, reference_id: str) -> BiometricGatewayResult:
        if not settings.BIOMETRIC_AUTH_ENABLED:
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Authorised Aadhaar biometric authentication provider is not configured")
        if not settings.AUA_GATEWAY_URL or not settings.AUA_GATEWAY_API_KEY:
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="AUA/Sub-AUA gateway configuration is incomplete")
        payload = {
            "mode": mode, "encrypted_pid": rd_encrypted_pid, "transaction_id": aua_transaction_id,
            "device_code": device_code, "reference_id": reference_id,
        }
        headers = {"Authorization": f"Bearer {settings.AUA_GATEWAY_API_KEY}", "Content-Type": "application/json"}
        try:
            async with httpx.AsyncClient(timeout=settings.AUA_REQUEST_TIMEOUT_SECONDS, follow_redirects=False) as client:
                response = await client.post(settings.AUA_GATEWAY_URL, json=payload, headers=headers)
                response.raise_for_status()
                data = response.json()
        except httpx.HTTPError as exc:
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Authorised biometric provider is unavailable") from exc
        success = data.get("success") is True or str(data.get("status", "")).upper() in {"SUCCESS", "YES", "Y"}
        return BiometricGatewayResult(
            success=success,
            transaction_id=str(data.get("transaction_id") or aua_transaction_id),
            response_code=str(data["response_code"]) if data.get("response_code") is not None else None,
            message=data.get("message"),
        )
