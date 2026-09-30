import base64
import io
import logging
import re
import zipfile
from pathlib import Path
from typing import Any, Dict

import lxml.etree as etree
from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding
from signxml import XMLVerifier

from src.config.settings import settings

logger = logging.getLogger(__name__)


class DocumentVerificationError(ValueError):
    pass


class InvalidAadhaarSignature(DocumentVerificationError):
    pass


class DocumentProcessor:
    """UIDAI Paperless Offline e-KYC processor.

    Supports the current standard XMLDSig representation and the documented
    legacy s="..." SHA256withRSA attribute representation.
    """

    def __init__(self, certificate_path: str | None = None):
        self.certificate_path = certificate_path or settings.UIDAI_OFFLINE_CERT_PATH

    def _safe_parser(self) -> etree.XMLParser:
        return etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False, huge_tree=False)

    def _certificate_bytes(self) -> bytes:
        path = Path(self.certificate_path)
        if not path.is_file():
            raise DocumentVerificationError("UIDAI offline verification certificate is not installed")
        return path.read_bytes()

    def _public_key(self):
        raw = self._certificate_bytes()
        try:
            cert = x509.load_pem_x509_certificate(raw)
        except ValueError:
            cert = x509.load_der_x509_certificate(raw)
        return cert.public_key()

    @staticmethod
    def _extract_legacy_signature(xml_bytes: bytes) -> tuple[bytes, bytes] | None:
        pattern = re.compile(rb"\s+s\s*=\s*([\"'])([^\"']+)\1")
        match = pattern.search(xml_bytes)
        if not match:
            return None
        try:
            signature = base64.b64decode(match.group(2), validate=True)
        except Exception as exc:
            raise InvalidAadhaarSignature("Offline e-KYC signature is not valid base64") from exc
        signed_bytes = xml_bytes[: match.start()] + xml_bytes[match.end() :]
        return signature, signed_bytes

    def _verify_legacy_signature(self, xml_bytes: bytes) -> etree._Element:
        extracted = self._extract_legacy_signature(xml_bytes)
        if extracted is None:
            raise InvalidAadhaarSignature("UIDAI XML digital signature is missing")
        signature, signed_bytes = extracted
        try:
            self._public_key().verify(signature, signed_bytes, padding.PKCS1v15(), hashes.SHA256())
        except Exception as exc:
            raise InvalidAadhaarSignature("UIDAI Offline e-KYC signature validation failed") from exc
        try:
            return etree.fromstring(xml_bytes, parser=self._safe_parser())
        except etree.XMLSyntaxError as exc:
            raise DocumentVerificationError("Invalid offline e-KYC XML") from exc

    def verify_xml_signature(self, xml_bytes: bytes) -> etree._Element:
        if len(xml_bytes) > settings.MAX_UNCOMPRESSED_XML_MB * 1024 * 1024:
            raise DocumentVerificationError("Offline e-KYC XML exceeds configured size limit")
        try:
            root = etree.fromstring(xml_bytes, parser=self._safe_parser())
        except etree.XMLSyntaxError as exc:
            raise DocumentVerificationError("Invalid offline e-KYC XML") from exc

        signature = root.find(".//{http://www.w3.org/2000/09/xmldsig#}Signature")
        if signature is not None:
            try:
                return XMLVerifier().verify(root, x509_cert=self._certificate_bytes()).signed_xml
            except Exception as exc:
                logger.warning("uidai_offline_xmldsig_invalid")
                raise InvalidAadhaarSignature("UIDAI Offline e-KYC signature validation failed") from exc

        return self._verify_legacy_signature(xml_bytes)

    @staticmethod
    def _child(parent: etree._Element, local_name: str):
        matches = parent.xpath(f".//*[local-name()='{local_name}']")
        return matches[0] if matches else None

    @staticmethod
    def _masked_uid_from_reference(reference_id: str | None) -> str | None:
        if not reference_id:
            return None
        match = re.match(r"\D*(\d{4})", reference_id)
        return f"XXXX XXXX {match.group(1)}" if match else None

    def extract_signed_identity(self, signed_root: etree._Element) -> Dict[str, Any]:
        uid_data = self._child(signed_root, "UidData")
        if uid_data is None:
            raise DocumentVerificationError("UidData is missing from signed Offline e-KYC XML")
        poi = self._child(uid_data, "Poi")
        poa = self._child(uid_data, "Poa")
        pht = self._child(uid_data, "Pht")
        reference_id = (
            signed_root.get("referenceId")
            or signed_root.get("referenceID")
            or signed_root.get("referenceid")
            or ""
        )
        data: Dict[str, Any] = {
            "credential_type": "UIDAI_OFFLINE_EKYC",
            "signature_valid": True,
            "reference_id_uidai": reference_id or None,
            "masked_uid": self._masked_uid_from_reference(reference_id),
            "name": None,
            "dob": None,
            "gender": None,
            "address": {},
            "photo": None,
        }
        if poi is not None:
            data["name"] = poi.get("name") or poi.get("n")
            data["dob"] = poi.get("dob") or poi.get("yob")
            data["gender"] = poi.get("gender") or poi.get("g")
            data["mobile_hash"] = poi.get("m")
            data["email_hash"] = poi.get("e")
        if poa is not None:
            data["address"] = {
                "care_of": poa.get("co"),
                "house": poa.get("house"),
                "street": poa.get("street"),
                "landmark": poa.get("lm"),
                "locality": poa.get("loc"),
                "vtc": poa.get("vtc"),
                "subdistrict": poa.get("subdist"),
                "district": poa.get("dist"),
                "state": poa.get("state"),
                "pincode": poa.get("pc"),
                "post_office": poa.get("po"),
            }
        if pht is not None and pht.text:
            try:
                photo = base64.b64decode(pht.text, validate=True)
                if len(photo) <= 2 * 1024 * 1024:
                    data["photo"] = photo
            except Exception:
                logger.warning("uidai_offline_photo_decode_failed")
        return data

    def process_xml(self, xml_bytes: bytes) -> Dict[str, Any]:
        return self.extract_signed_identity(self.verify_xml_signature(xml_bytes))

    def process_zip(self, zip_bytes: bytes, share_code: str) -> Dict[str, Any]:
        if not share_code:
            raise DocumentVerificationError("UIDAI Offline e-KYC share code is required")
        max_xml_bytes = settings.MAX_UNCOMPRESSED_XML_MB * 1024 * 1024

        def validate_entries(entries: list[tuple[str, int]]) -> str:
            if len(entries) > settings.MAX_ZIP_ENTRIES:
                raise DocumentVerificationError("Offline e-KYC ZIP contains too many entries")
            xmls = [(name, size) for name, size in entries if name.lower().endswith(".xml")]
            if len(xmls) != 1:
                raise DocumentVerificationError("Offline e-KYC ZIP must contain exactly one XML file")
            name, size = xmls[0]
            if size > max_xml_bytes or Path(name).name != name:
                raise DocumentVerificationError("Unsafe or oversized Offline e-KYC XML")
            return name

        try:
            import pyzipper

            with pyzipper.AESZipFile(io.BytesIO(zip_bytes)) as zf:
                xml_name = validate_entries([(i.filename, i.file_size) for i in zf.infolist()])
                zf.setpassword(share_code.encode("utf-8"))
                return self.process_xml(zf.read(xml_name))
        except (InvalidAadhaarSignature, DocumentVerificationError):
            raise
        except Exception:
            pass

        try:
            with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
                xml_name = validate_entries([(i.filename, i.file_size) for i in zf.infolist()])
                zf.setpassword(share_code.encode("utf-8"))
                return self.process_xml(zf.read(xml_name))
        except RuntimeError as exc:
            raise DocumentVerificationError("Incorrect Offline e-KYC share code") from exc
        except (InvalidAadhaarSignature, DocumentVerificationError):
            raise
        except Exception as exc:
            raise DocumentVerificationError("Unable to open Offline e-KYC ZIP") from exc
