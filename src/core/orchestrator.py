"""Verification orchestration with a strict separation between processing success
and cryptographic credential authenticity."""
import logging
import time
from typing import Any, Dict, Optional

from src.config.settings import settings
from src.core.risk_scorer import RiskScoringEngine, RiskSignals
from src.engines.address_normalizer import AddressNormalizer
from src.engines.aadhaar_verifier import verify_aadhaar_qr
from src.engines.preprocessing import assess_quality, load_image, run_preprocessing_pipeline
from src.engines.qr_decoder import decode_qr

logger = logging.getLogger(__name__)


class VerificationOrchestrator:
    def __init__(self):
        self.address_normalizer = AddressNormalizer()
        self.risk_scorer = RiskScoringEngine()

    async def verify_image(
        self, image_bytes: bytes, selfie_bytes: Optional[bytes] = None
    ) -> Dict[str, Any]:
        start = time.time()
        raw_img = load_image(image_bytes)
        quality = assess_quality(raw_img)
        processed = run_preprocessing_pipeline(image_bytes)

        qr_data = decode_qr(processed)
        if not qr_data:
            return self._error("ERR_QR_NOT_DETECTED", "No supported Aadhaar QR detected", start, quality)

        data = verify_aadhaar_qr(qr_data)
        if not data or data.get("error"):
            return self._error(
                "ERR_QR_PARSE_FAILED",
                data.get("error", "QR parsing failed") if data else "QR parsing failed",
                start,
                quality,
            )
        return await self._finalize_data(data, start, quality, selfie_bytes)

    async def _finalize_data(
        self,
        data: Dict[str, Any],
        start: float,
        quality: float,
        selfie_bytes: Optional[bytes] = None,
    ) -> Dict[str, Any]:
        sig_valid = bool(
            data.get("credential_signature_valid", data.get("signature_valid", False))
        )
        photo_bytes = data.get("photo")
        raw_addr = data.get("address") or {}
        addr = self.address_normalizer.normalize_full(raw_addr)

        # Local face matching is not UIDAI biometric authentication. Keep disabled by default.
        local_face_match = None
        local_face_conf = None
        if settings.LIVENESS_ENABLED and selfie_bytes and photo_bytes:
            from src.core.liveness import LivenessModule

            local_face_match, local_face_conf = LivenessModule().verify_liveness(
                selfie_bytes, photo_bytes, use_deepface=True
            )

        fields = [
            data.get("name"),
            data.get("dob"),
            data.get("gender"),
            data.get("masked_uid"),
        ]
        completeness = sum(1 for f in fields if f) / len(fields)

        signals = RiskSignals(
            qr_signature_valid=sig_valid,
            image_quality_score=quality,
            address_completeness=addr.status,
            photo_available="AVAILABLE" if photo_bytes else "NOT_AVAILABLE",
            data_completeness=completeness,
            liveness_passed=local_face_match,
        )
        risk_score, risk_class = self.risk_scorer.compute_score(signals)

        return {
            "status": "COMPLETED",
            "credential_signature_valid": sig_valid,
            "qr_valid": sig_valid,
            "qr_version": data.get("qr_version"),
            "name": data.get("name"),
            "dob": data.get("dob"),
            "gender": data.get("gender"),
            "masked_aadhaar": data.get("masked_uid"),
            "photo_status": "AVAILABLE" if photo_bytes else "NOT_AVAILABLE",
            "photo_data": photo_bytes,
            "address": {
                "full": addr.full,
                "house": addr.house,
                "street": addr.street,
                "landmark": addr.landmark,
                "city": addr.city,
                "district": addr.district,
                "state": addr.state,
                "pincode": addr.pincode,
                "status": addr.status,
            },
            "risk_score": risk_class.value,
            "risk_numeric": risk_score,
            "liveness_result": (
                "LOCAL_FACE_MATCH"
                if local_face_match is True
                else "LOCAL_FACE_MISMATCH"
                if local_face_match is False
                else "NOT_PERFORMED"
            ),
            "liveness_confidence": local_face_conf,
            "image_quality_score": quality,
            "processing_time_ms": int((time.time() - start) * 1000),
        }

    async def verify_document(
        self,
        file_bytes: bytes,
        source_type: str,
        password: Optional[str] = None,
        selfie_bytes: Optional[bytes] = None,
    ) -> Dict[str, Any]:
        start = time.time()

        if source_type == "IMAGE":
            return await self.verify_image(file_bytes, selfie_bytes)

        from src.engines.document_processor import DocumentProcessor

        processor = DocumentProcessor()
        try:
            if source_type == "PDF":
                data = processor.process_pdf(file_bytes, password or "")
                quality = 1.0
            elif source_type == "OFFLINE_EKYC_ZIP":
                data = processor.process_zip(file_bytes, password or "")
                quality = 1.0
            elif source_type == "OFFLINE_EKYC_XML":
                data = processor.process_xml(file_bytes, verify_signature=True)
                quality = 1.0
            else:
                return self._error(
                    "ERR_UNKNOWN_TYPE",
                    f"Unsupported source_type: {source_type}",
                    start,
                )
        except ValueError as exc:
            return self._error("ERR_DOCUMENT_INVALID", str(exc), start)
        except Exception:
            logger.exception("Document verification failed")
            return self._error("ERR_DOCUMENT_INVALID", "Document verification failed", start)

        return await self._finalize_data(data, start, quality, selfie_bytes)

    def _error(
        self, code: str, msg: str, start: float, quality: float = 0.0
    ) -> Dict[str, Any]:
        return {
            "status": "FAILED",
            "credential_signature_valid": False,
            "qr_valid": False,
            "error_code": code,
            "error_message": msg,
            "image_quality_score": quality,
            "processing_time_ms": int((time.time() - start) * 1000),
        }
