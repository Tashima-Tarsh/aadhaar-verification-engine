import time
from typing import Any, Dict

from src.core.risk_scorer import RiskScoringEngine, RiskSignals
from src.engines.address_normalizer import AddressNormalizer
from src.engines.document_processor import DocumentProcessor, InvalidAadhaarSignature


class VerificationOrchestrator:
    def __init__(self):
        self.documents = DocumentProcessor()
        self.address_normalizer = AddressNormalizer()
        self.risk_scorer = RiskScoringEngine()

    async def verify_document(self, file_bytes: bytes, source_type: str, share_code: str | None = None) -> Dict[str, Any]:
        start = time.monotonic()
        try:
            if source_type == "OFFLINE_EKYC_ZIP":
                data = self.documents.process_zip(file_bytes, share_code or "")
            elif source_type == "OFFLINE_EKYC_XML":
                data = self.documents.process_xml(file_bytes)
            else:
                return self._error("ERR_OFFICIAL_SCANNER_REQUIRED", "Secure Aadhaar QR images must be verified with UIDAI's official Aadhaar App/QR Scanner", start, "EXTERNAL_UIDAI_SCANNER_REQUIRED")
        except InvalidAadhaarSignature as exc:
            return self._error("ERR_INVALID_UIDAI_SIGNATURE", str(exc), start, "INVALID_SIGNATURE")
        except Exception as exc:
            return self._error("ERR_DOCUMENT_VERIFICATION", str(exc), start)

        addr = self.address_normalizer.normalize_full(data.get("address") or {})
        fields = [data.get("name"), data.get("dob"), data.get("gender"), data.get("masked_uid")]
        completeness = sum(1 for field in fields if field) / len(fields)
        numeric, risk = self.risk_scorer.compute_score(RiskSignals(
            qr_signature_valid=True, image_quality_score=1.0, address_completeness=addr.status,
            photo_available="AVAILABLE" if data.get("photo") else "NOT_AVAILABLE",
            data_completeness=completeness, liveness_passed=None,
        ))
        return {
            "status": "COMPLETED", "credential_status": "VERIFIED", "trust_level": "CREDENTIAL",
            "credential_type": data.get("credential_type"), "signature_valid": True, "qr_valid": None,
            "reference_id_uidai": data.get("reference_id_uidai"), "name": data.get("name"),
            "dob": data.get("dob"), "gender": data.get("gender"), "masked_aadhaar": data.get("masked_uid"),
            "photo_data": data.get("photo"),
            "address": {"full": addr.full, "state": addr.state, "district": addr.district, "pincode": addr.pincode, "status": addr.status},
            "risk_score": risk.value, "risk_numeric": numeric,
            "processing_time_ms": int((time.monotonic() - start) * 1000),
            "error_code": None, "error_message": None,
        }

    @staticmethod
    def _error(code: str, message: str, start: float, credential_status: str = "ERROR") -> Dict[str, Any]:
        return {
            "status": "FAILED", "credential_status": credential_status, "trust_level": "NONE",
            "signature_valid": False if credential_status == "INVALID_SIGNATURE" else None,
            "processing_time_ms": int((time.monotonic() - start) * 1000),
            "error_code": code, "error_message": message,
        }
