from typing import Any, Dict
from uuid import UUID

from src.core.orchestrator import VerificationOrchestrator
from src.db.repositories.verification_repo import VerificationRepository


class VerificationService:
    def __init__(self, repo: VerificationRepository):
        self.repo = repo
        self.orchestrator = VerificationOrchestrator()

    async def process_existing_verification(self, request_id: UUID, *, file_bytes: bytes, source_type: str, share_code: str | None = None) -> Dict[str, Any]:
        request = await self.repo.claim_request(request_id)
        if request is None:
            raise ValueError("Verification request does not exist")
        if request.status in {"COMPLETED", "FAILED"} and request.result:
            return self._payload_from_request(request)

        await self.repo.create_audit_log({"request_id": request.id, "event_type": "PROCESSING_STARTED", "event_metadata": {"source_type": source_type}})
        result = await self.orchestrator.verify_document(file_bytes=file_bytes, source_type=source_type, share_code=share_code)
        await self.repo.save_or_update_result(request.id, {
            "full_name": result.get("name"),
            "masked_uid": result.get("masked_aadhaar"),
            "reference_id_uidai": result.get("reference_id_uidai"),
            "dob": result.get("dob"),
            "gender": result.get("gender"),
            "address_json": result.get("address"),
            "photo_storage_key": None,
            "credential_type": result.get("credential_type"),
            "signature_valid": result.get("signature_valid"),
            "qr_valid": result.get("qr_valid"),
            "risk_score": result.get("risk_score"),
            "risk_numeric": result.get("risk_numeric"),
            "liveness_result": None,
            "image_quality_score": None,
            "processing_time_ms": result.get("processing_time_ms"),
            "error_code": result.get("error_code"),
            "error_message": result.get("error_message"),
        })
        await self.repo.finalize_request(
            request.id, status=result["status"], credential_status=result.get("credential_status", "ERROR"),
            trust_level=result.get("trust_level", "NONE"),
        )
        await self.repo.create_audit_log({
            "request_id": request.id, "event_type": "CREDENTIAL_VERIFICATION_COMPLETED",
            "event_metadata": {
                "status": result["status"], "credential_status": result.get("credential_status"),
                "signature_valid": result.get("signature_valid"), "processing_ms": result.get("processing_time_ms"),
            },
        })
        result.pop("photo_data", None)
        return {**result, "request_id": str(request.id), "reference_id": request.reference_id}

    @staticmethod
    def _payload_from_request(request) -> Dict[str, Any]:
        result = request.result
        return {
            "request_id": str(request.id), "reference_id": request.reference_id, "status": request.status,
            "credential_status": request.credential_status, "trust_level": request.trust_level,
            "signature_valid": result.signature_valid if result else None,
            "name": result.full_name if result else None, "dob": result.dob if result else None,
            "gender": result.gender if result else None, "masked_aadhaar": result.masked_uid if result else None,
            "address": result.address_json if result else None,
            "risk_score": result.risk_score if result else "NOT_APPLICABLE",
            "processing_time_ms": result.processing_time_ms if result else 0,
            "error_code": result.error_code if result else None, "error_message": result.error_message if result else None,
        }
