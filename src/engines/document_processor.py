"""Secure Aadhaar document processing.

Offline e-KYC trust is established by validating the XMLDSig with the configured
UIDAI offline certificate before demographic data is returned.
"""
import base64
import copy
import hashlib
import io
import logging
import re
import zipfile
from pathlib import Path
from typing import Any, Dict, Optional

import lxml.etree as etree
from cryptography import x509
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding

from src.config.settings import settings

logger = logging.getLogger(__name__)
DSIG_NS = "http://www.w3.org/2000/09/xmldsig#"


class CredentialSignatureError(ValueError):
    """The credential is not authenticated by the configured trust key."""


class DocumentProcessor:
    def _secure_parser(self) -> etree.XMLParser:
        return etree.XMLParser(
            resolve_entities=False,
            no_network=True,
            load_dtd=False,
            dtd_validation=False,
            huge_tree=False,
            remove_comments=False,
            remove_blank_text=False,
        )

    @staticmethod
    def _first_by_local_name(root, name: str):
        nodes = root.xpath(f".//*[local-name()='{name}']")
        return nodes[0] if nodes else None

    def _load_offline_certificate(self):
        data = Path(settings.UIDAI_OFFLINE_XML_CERT_PATH).read_bytes()
        try:
            return x509.load_pem_x509_certificate(data)
        except ValueError:
            try:
                return x509.load_der_x509_certificate(data)
            except ValueError:
                key = serialization.load_pem_public_key(data)
                return key

    def _verify_offline_xml_signature(self, root) -> bool:
        signatures = root.findall(f".//{{{DSIG_NS}}}Signature")
        if len(signatures) != 1 or signatures[0].getparent() is not root:
            raise CredentialSignatureError("Offline e-KYC XML requires one root-level signature")
        sig = signatures[0]

        signed_info = sig.find(f"{{{DSIG_NS}}}SignedInfo")
        sig_value = sig.findtext(f"{{{DSIG_NS}}}SignatureValue")
        reference = signed_info.find(f"{{{DSIG_NS}}}Reference") if signed_info is not None else None
        if (signed_info is None or not sig_value or reference is None
                or len(signed_info.findall(f"{{{DSIG_NS}}}Reference")) != 1):
            raise ValueError("Malformed XML digital signature")

        # UIDAI offline XML signs the containing document (empty URI).
        if reference.get("URI", "") not in ("", None):
            raise ValueError("External XML signature references are not permitted")

        digest_method = reference.find(f"{{{DSIG_NS}}}DigestMethod")
        digest_value = reference.findtext(f"{{{DSIG_NS}}}DigestValue")
        digest_alg = digest_method.get("Algorithm", "") if digest_method is not None else ""
        if digest_alg != "http://www.w3.org/2001/04/xmlenc#sha256":
            raise ValueError("Unsupported XML digest algorithm")

        unsigned_root = copy.deepcopy(root)
        copied_sig = unsigned_root.find(f".//{{{DSIG_NS}}}Signature")
        if copied_sig is None:
            raise ValueError("Signature transform failed")
        copied_sig.getparent().remove(copied_sig)

        canonical_document = etree.tostring(
            unsigned_root, method="c14n", exclusive=False, with_comments=False
        )
        digest = hashlib.sha256(canonical_document).digest()
        expected_digest = base64.b64decode("".join((digest_value or "").split()))
        if not __import__("hmac").compare_digest(digest, expected_digest):
            raise CredentialSignatureError("Offline e-KYC XML digest mismatch")

        canon_method = signed_info.find(f"{{{DSIG_NS}}}CanonicalizationMethod")
        canon_alg = canon_method.get("Algorithm", "") if canon_method is not None else ""
        if canon_alg not in (
            "http://www.w3.org/TR/2001/REC-xml-c14n-20010315",
            "http://www.w3.org/2001/10/xml-exc-c14n#",
        ):
            raise ValueError("Unsupported XML canonicalization algorithm")

        canonical_signed_info = etree.tostring(
            signed_info,
            method="c14n",
            exclusive=canon_alg.endswith("xml-exc-c14n#"),
            with_comments=False,
        )
        signature_method = signed_info.find(f"{{{DSIG_NS}}}SignatureMethod")
        signature_alg = signature_method.get("Algorithm", "") if signature_method is not None else ""
        if signature_alg == "http://www.w3.org/2000/09/xmldsig#rsa-sha1":
            # UIDAI's published Offline e-KYC XMLDSig example uses RSA-SHA1 for
            # signature verification while the referenced document digest is SHA-256.
            # This path verifies existing signed credentials; it never creates SHA-1 signatures.
            hash_alg = hashes.SHA1()  # nosec B303
        elif signature_alg in (
            "http://www.w3.org/2001/04/xmldsig-more#rsa-sha256",
            "http://www.w3.org/2000/09/xmldsig#rsa-sha256",
        ):
            hash_alg = hashes.SHA256()
        else:
            raise ValueError("Unsupported XML signature algorithm")

        cert_or_key = self._load_offline_certificate()
        public_key = cert_or_key.public_key() if hasattr(cert_or_key, "public_key") else cert_or_key
        signature = base64.b64decode("".join(sig_value.split()))
        try:
            public_key.verify(signature, canonical_signed_info, padding.PKCS1v15(), hash_alg)
        except InvalidSignature as exc:
            raise CredentialSignatureError("Offline e-KYC signature does not match the trusted key") from exc
        return True

    def process_xml(self, xml_bytes: bytes, verify_signature: bool = True) -> Dict[str, Any]:
        if len(xml_bytes) > settings.MAX_OFFLINE_XML_BYTES:
            raise ValueError("Offline XML exceeds configured size limit")

        try:
            root = etree.fromstring(xml_bytes, self._secure_parser())
        except (etree.XMLSyntaxError, ValueError) as exc:
            raise ValueError(f"Invalid offline XML: {exc}") from exc

        if root.getroottree().docinfo.doctype:
            raise ValueError("DOCTYPE declarations are not permitted")

        root_name = etree.QName(root.tag).localname
        if root_name != "OfflinePaperlessKyc":
            raise ValueError("XML is not a UIDAI OfflinePaperlessKyc document")

        signature_valid = self._verify_offline_xml_signature(root) if verify_signature else False

        uid_data = self._first_by_local_name(root, "UidData")
        if uid_data is None:
            raise ValueError("Offline e-KYC XML is missing UidData")

        poi = self._first_by_local_name(uid_data, "Poi")
        poa = self._first_by_local_name(uid_data, "Poa")
        photo_elem = self._first_by_local_name(uid_data, "Pht")

        reference_id = root.get("referenceId", "")
        # UIDAI format: first four characters are the last 4 Aadhaar digits,
        # followed by YYYYMMDDHHMMSSmmm timestamp.
        match = re.match(r"^(\d{4})\d{17}$", reference_id)
        aadhaar_last4 = match.group(1) if match else (
            reference_id[:4] if re.match(r"^\d{4}", reference_id) else None
        )

        data: Dict[str, Any] = {
            "reference_id": reference_id,
            "masked_uid": f"XXXX XXXX {aadhaar_last4}" if aadhaar_last4 else None,
            "signature_valid": signature_valid,
            "credential_signature_valid": signature_valid,
            "is_valid": signature_valid,
            "qr_version": "OFFLINE_XML",
        }

        if poi is not None:
            data.update(
                {
                    "name": poi.get("name"),
                    "dob": poi.get("dob"),
                    "gender": poi.get("gender"),
                    "email_hash": poi.get("e"),
                    "mobile_hash": poi.get("m"),
                }
            )

        if poa is not None:
            data["address"] = {
                "careof": poa.get("careof") or poa.get("co"),
                "country": poa.get("country"),
                "house": poa.get("house"),
                "street": poa.get("street"),
                "landmark": poa.get("lm"),
                "city": poa.get("loc") or poa.get("vtc"),
                "district": poa.get("dist"),
                "subdistrict": poa.get("subdist"),
                "state": poa.get("state"),
                "pincode": poa.get("pc"),
                "postoffice": poa.get("po"),
            }

        if photo_elem is not None and photo_elem.text:
            try:
                data["photo"] = base64.b64decode("".join(photo_elem.text.split()), validate=True)
            except Exception:
                data["photo"] = None

        return data

    def _validate_zip_member(self, info: zipfile.ZipInfo, archive_size: int) -> None:
        if info.is_dir():
            return
        if info.file_size > settings.MAX_OFFLINE_XML_BYTES:
            raise ValueError("Offline e-KYC ZIP member is too large")
        compressed = max(info.compress_size, 1)
        if info.file_size / compressed > settings.MAX_ZIP_EXPANSION_RATIO:
            raise ValueError("Suspicious ZIP expansion ratio")
        if archive_size <= 0:
            raise ValueError("Invalid ZIP archive")

    def process_zip(self, zip_bytes: bytes, password: str) -> Dict[str, Any]:
        if not password:
            raise ValueError("Share code is required for Offline e-KYC ZIP")

        readers = []
        try:
            import pyzipper
            readers.append(lambda: pyzipper.AESZipFile(io.BytesIO(zip_bytes)))
        except Exception:
            pass
        readers.append(lambda: zipfile.ZipFile(io.BytesIO(zip_bytes)))

        last_error: Optional[Exception] = None
        for opener in readers:
            try:
                with opener() as zf:
                    zf.setpassword(password.encode("utf-8"))
                    members = [i for i in zf.infolist() if i.filename.lower().endswith(".xml")]
                    if len(members) != 1:
                        raise ValueError("Offline e-KYC ZIP must contain exactly one XML file")
                    info = members[0]
                    self._validate_zip_member(info, len(zip_bytes))
                    xml_bytes = zf.read(info)
                    return self.process_xml(xml_bytes, verify_signature=True)
            except CredentialSignatureError:
                raise
            except (RuntimeError, zipfile.BadZipFile, ValueError) as exc:
                last_error = exc
                continue

        raise ValueError(f"Unable to open Offline e-KYC ZIP: {last_error}")

    def process_pdf(self, pdf_bytes: bytes, password: str) -> Dict[str, Any]:
        decrypted = self._decrypt_pdf(pdf_bytes, password)
        result = self._extract_qr_from_pdf(decrypted)
        if result:
            return result
        raise ValueError("No supported Aadhaar QR found in PDF")

    def _decrypt_pdf(self, pdf_bytes: bytes, password: str) -> bytes:
        try:
            import pikepdf

            with pikepdf.open(io.BytesIO(pdf_bytes), password=password) as pdf:
                out = io.BytesIO()
                pdf.save(out)
                return out.getvalue()
        except pikepdf.PasswordError as exc:
            raise ValueError("Incorrect PDF password") from exc
        except Exception:
            return pdf_bytes

    def _extract_qr_from_pdf(self, pdf_bytes: bytes) -> Optional[Dict[str, Any]]:
        try:
            import fitz
            import numpy as np

            from src.engines.aadhaar_verifier import verify_aadhaar_qr
            from src.engines.qr_decoder import decode_qr

            doc = fitz.open(stream=pdf_bytes, filetype="pdf")
            if doc.page_count > 10:
                doc.close()
                raise ValueError("PDF page limit exceeded")
            try:
                for page_num in range(min(doc.page_count, 3)):
                    pix = doc[page_num].get_pixmap(
                        matrix=fitz.Matrix(2.0, 2.0), colorspace=fitz.csGRAY
                    )
                    if pix.width * pix.height > 20_000_000:
                        raise ValueError("Rendered PDF page exceeds pixel limit")
                    img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(
                        pix.height, pix.width
                    )
                    qr_data = decode_qr(img)
                    if qr_data:
                        return verify_aadhaar_qr(qr_data)
            finally:
                doc.close()
        except ValueError:
            raise
        except Exception as exc:
            logger.warning("PDF QR scan failed: %s", exc)
        return None
