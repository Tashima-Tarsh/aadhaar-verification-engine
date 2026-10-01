from typing import Any, Dict
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.v1.dependencies.auth import get_current_tenant
from src.core.database import get_db
from src.db.models import Tenant
from src.db.repositories.verification_repo import VerificationRepository
from src.services.biometric_provider import BiometricProvider, BiometricProviderUnavailable

router = APIRouter()


class BiometricAuthBody(BaseModel):
    request_id: UUID
    mode: str = Field(..., pattern="^(FACE|FINGERPRINT|IRIS|OTP)$")
    provider_payload: Dict[str, Any]


@router.post("/biometric/authenticate")
async def authenticate_biometric(
    body: BiometricAuthBody,
    tenant: Tenant = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db),
):
    """Forward an opaque RD/AUA payload to an authorised configured gateway.

    The payload is used in-memory for the outbound request and is never persisted.
    """
    repo = VerificationRepository(db)
    request = await repo.get_request_for_tenant(body.request_id, tenant.id)
    if not request:
        raise HTTPException(status_code=404, detail="Verification request not found")
    if request.verification_outcome != "CREDENTIAL_VERIFIED":
        raise HTTPException(
            status_code=409,
            detail="Aadhaar credential must be cryptographically verified first",
        )
    if not request.consent_obtained:
        raise HTTPException(status_code=409, detail="Guest consent is not recorded")

    try:
        result = await BiometricProvider().authenticate(
            body.mode,
            body.provider_payload,
        )
    except BiometricProviderUnavailable as exc:
        raise HTTPException(status_code=501, detail=str(exc)) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail="Biometric gateway unavailable") from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    request.biometric_mode = body.mode
    request.biometric_result = result["result"]
    request.biometric_transaction_ref = result.get("transaction_ref")
    if result["result"] == "SUCCESS":
        request.verification_outcome = "IDENTITY_AUTHENTICATED"

    await repo.create_audit_log(
        {
            "request_id": request.id,
            "event_type": "BIOMETRIC_AUTH_RESULT",
            "event_metadata": {
                "mode": body.mode,
                "result": result["result"],
                "transaction_ref": result.get("transaction_ref"),
                "response_code": result.get("response_code"),
            },
        }
    )
    await db.commit()

    return {
        "request_id": str(request.id),
        "biometric_mode": body.mode,
        "biometric_result": result["result"],
        "verification_outcome": request.verification_outcome,
        "transaction_ref": result.get("transaction_ref"),
        "response_code": result.get("response_code"),
    }
