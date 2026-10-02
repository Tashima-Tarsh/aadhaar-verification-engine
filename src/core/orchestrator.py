"""Verification orchestration with strict trust-boundary semantics."""
import logging
import time
from typing import Any, Dict, Optional

from src.config.settings import settings
from src.core.risk_scorer import RiskScoringEngine, RiskSignals
from src.engines.address_normalizer import AddressNormalizer

logger = logging.getLogger(__name__)


class VerificationOrchestrator:
    def __init__(self):
        self.address_normalizer = AddressNormalizer()
        self.risk_scorer = RiskScoringEngine()

    async def verify_image(
        self,
        image_bytes: bytes,
        selfie_bytes: Optional[bytes] = None,
    ) -> Dict[str, Any]:
        start = time.time()
        from src.engines.aadhaar_verifier import verify_aadhaar_qr
        from src.engines.preprocessing import assess_quality, load_image, run_preprocessing_pipeline
        from src.engines.qr_decoder import decode_qr

        raw_img = load_image(image_bytes)
        quality = assess_quality(raw_img)
        processed = run_preprocessing_pipeline(image_bytes)

        qr_data = decode_qr(processed)
        if not qr_data:
            return self._error(
                "ERR_QR_NOT_DETECTED",
                "No supported Aadhaar QR detected",
                start,
                quality,
            )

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
        signature_valid = bool(
            data.get(
                "credential_signature_valid",
                data.get("signature_valid", False),
            )
        )
        photo_bytes = data.get("photo")
        addr = self.address_normalizer.normalize_full(data.get("address") or {})

        local_face_match = None
        local_face_confidence = None
        if settings.LIVENESS_ENABLED and selfie_bytes and photo_bytes:
            from src.core.liveness import LivenessModule

            local_face_match, local_face_confidence = LivenessModule().verify_liveness(
                selfie_bytes,
                photo_bytes,
                use_deepface=True,
            )

        fields = [
            data.get("name"),
            data.get("dob"),
            data.get("gender"),
            data.get("masked_uid"),
        ]
        completeness = sum(1 for field in fields if field) / len(fields)

        numeric_risk, risk_class = self.risk_scorer.compute_score(
            RiskSignals(
                qr_signature_valid=signature_valid,
                image_quality_score=quality,
                address_completeness=addr.status,
                photo_available="AVAILABLE" if photo_bytes else "NOT_AVAILABLE",
                data_completeness=completeness,
                liveness_passed=local_face_match,
            )
        )

        return {
            "status": "COMPLETED",
            "credential_signature_valid": signature_valid,
            "qr_valid": signature_valid,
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
            "risk_numeric": numeric_risk,
            "liveness_result": (
                "LOCAL_FACE_MATCH"
                if local_face_match is True
                else "LOCAL_FACE_MISMATCH"
                if local_face_match is False
                else "NOT_PERFORMED"
            ),
            "liveness_confidence": local_face_confidence,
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
            if not settings.ALLOW_LEGACY_CUSTOM_QR:
                return self._error(
                    "ERR_QR_REQUIRES_APPROVED_SCANNER",
                    "Production QR verification must use the UIDAI-approved scanner/integration path",
                    start,
                )
            return await self.verify_image(file_bytes, selfie_bytes)

        from src.engines.document_processor import CredentialSignatureError, DocumentProcessor

        processor = DocumentProcessor()
        try:
            if source_type == "PDF":
                if not settings.ALLOW_LEGACY_CUSTOM_QR:
                    return self._error(
                        "ERR_QR_REQUIRES_APPROVED_SCANNER",
                        "Production PDF QR verification must use the UIDAI-approved scanner/integration path",
                        start,
                    )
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
        except CredentialSignatureError as exc:
            return self._error("ERR_INVALID_SIGNATURE", str(exc), start)
        except ValueError as exc:
            return self._error("ERR_DOCUMENT_INVALID", str(exc), start)
        except Exception:
            logger.exception("Document verification failed")
            return self._error(
                "ERR_DOCUMENT_INVALID",
                "Document verification failed",
                start,
            )

        return await self._finalize_data(
            data,
            start,
            quality,
            selfie_bytes,
        )

    def _error(
        self,
        code: str,
        message: str,
        start: float,
        quality: float = 0.0,
    ) -> Dict[str, Any]:
        return {
            "status": "FAILED",
            "credential_signature_valid": False,
            "qr_valid": False,
            "error_code": code,
            "error_message": message,
            "image_quality_score": quality,
            "processing_time_ms": int((time.time() - start) * 1000),
        }
