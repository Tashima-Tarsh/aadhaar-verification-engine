import logging
from typing import Any, Dict, Optional
from uuid import UUID

from src.core.orchestrator import VerificationOrchestrator
from src.db.repositories.verification_repo import VerificationRepository
from src.services.webhook_service import WebhookService

logger = logging.getLogger(__name__)

COMPLETED = "COMPLETED"
FAILED = "FAILED"


class VerificationService:
    def __init__(self, repo: VerificationRepository):
        self.repo = repo
        self.orchestrator = VerificationOrchestrator()

    async def process_single_verification(
        self,
        request_id: UUID,
        tenant_id: UUID,
        reference_id: str,
        file_bytes: bytes,
        source_type: str,
        password: Optional[str] = None,
        selfie_bytes: Optional[bytes] = None,
        webhook_url: Optional[str] = None,
        webhook_secret: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        request = await self.repo.get_request_for_tenant(request_id, tenant_id)
        if request is None:
            raise ValueError("Verification request not found for tenant")

        if request.status == COMPLETED and request.result:
            return {
                "status": COMPLETED,
                "request_id": str(request.id),
                "reference_id": request.reference_id,
                "idempotent": True,
            }

        await self.repo.mark_processing(request.id)
        await self.repo.create_audit_log(
            {
                "request_id": request.id,
                "event_type": "PROCESSING_STARTED",
                "event_metadata": {
                    "source_type": source_type,
                    "has_selfie": selfie_bytes is not None,
                },
            }
        )

        try:
            result = await self.orchestrator.verify_document(
                file_bytes,
                source_type,
                password=password,
                selfie_bytes=selfie_bytes,
            )
        except Exception as exc:
            logger.exception("Orchestrator error for %s", reference_id)
            await self.repo.save_result(
                {
                    "request_id": request.id,
                    "error_code": "ERR_INTERNAL",
                    "error_message": str(exc)[:2000],
                }
            )
            await self.repo.mark_finished(request.id, FAILED, "ERROR")
            await self.repo.create_audit_log(
                {
                    "request_id": request.id,
                    "event_type": "FAILED",
                    "event_metadata": {"error_code": "ERR_INTERNAL"},
                }
            )
            await self.repo.session.commit()
            return {
                "status": FAILED,
                "error_code": "ERR_INTERNAL",
                "request_id": str(request.id),
                "reference_id": reference_id,
            }

        processing_status = COMPLETED if result.get("status") == COMPLETED else FAILED
        signature_valid = result.get("credential_signature_valid")
        if signature_valid is None:
            signature_valid = result.get("qr_valid")

        if result.get("error_code") == "ERR_INVALID_SIGNATURE":
            outcome = "INVALID_SIGNATURE"
        elif processing_status == FAILED:
            outcome = "ERROR"
        elif signature_valid is True:
            outcome = "CREDENTIAL_VERIFIED"
        elif signature_valid is False:
            outcome = "INVALID_SIGNATURE"
        else:
            outcome = "INCONCLUSIVE"

        await self.repo.save_result(
            {
                "request_id": request.id,
                "full_name": result.get("name"),
                "masked_uid": result.get("masked_aadhaar"),
                "dob": result.get("dob"),
                "gender": result.get("gender"),
                "address_json": result.get("address") or {},
                "photo_storage_key": None,
                "credential_signature_valid": signature_valid,
                "qr_valid": result.get("qr_valid"),
                "qr_version": str(result.get("qr_version")) if result.get("qr_version") else None,
                "risk_score": result.get("risk_score"),
                "risk_numeric": result.get("risk_numeric"),
                "liveness_result": result.get("liveness_result"),
                "image_quality_score": result.get("image_quality_score"),
                "processing_time_ms": result.get("processing_time_ms"),
                "error_code": result.get("error_code"),
                "error_message": result.get("error_message"),
            }
        )
        await self.repo.mark_finished(request.id, processing_status, outcome)
        await self.repo.create_audit_log(
            {
                "request_id": request.id,
                "event_type": processing_status,
                "event_metadata": {
                    "verification_outcome": outcome,
                    "signature_valid": signature_valid,
                    "risk_score": result.get("risk_score"),
                    "processing_ms": result.get("processing_time_ms"),
                },
            }
        )
        await self.repo.session.commit()

        if webhook_url:
            # Durable webhook delivery should be scheduled by the worker after DB commit.
            await WebhookService.dispatch(
                webhook_url,
                {
                    **result,
                    "request_id": str(request.id),
                    "reference_id": reference_id,
                    "verification_outcome": outcome,
                    "photo_data": None,
                },
                secret=webhook_secret,
            )

        result.pop("photo_data", None)
        return {
            **result,
            "request_id": str(request.id),
            "reference_id": reference_id,
            "verification_outcome": outcome,
        }
