import logging
import time
import uuid
from pathlib import Path
from typing import Optional


from src.config.settings import settings
from src.utils.crypto import decrypt_bytes, encrypt_bytes

logger = logging.getLogger(__name__)


class StorageManager:
    def __init__(self):
        self.bucket = settings.STORAGE_BUCKET
        self._client = None
        self._last_probe_at = 0.0
        self._last_probe_ok = False

    def _get_client(self):
        if self._client is None:
            import boto3
            from botocore.config import Config

            self._client = boto3.client(
                "s3",
                endpoint_url=settings.STORAGE_ENDPOINT,
                aws_access_key_id=settings.STORAGE_ACCESS_KEY,
                aws_secret_access_key=settings.STORAGE_SECRET_KEY,
                config=Config(signature_version="s3v4", connect_timeout=3, read_timeout=5,
                              retries={"max_attempts": 2, "mode": "standard"}),
                region_name="us-east-1",
            )
        return self._client

    def upload(self, data: bytes, object_name: str) -> bool:
        try:
            encrypted = encrypt_bytes(data)
            self._get_client().put_object(
                Bucket=self.bucket,
                Key=object_name,
                Body=encrypted,
                ContentType="application/octet-stream",
                Metadata={"encryption": "application-fernet-v1"},
            )
            return True
        except Exception:
            logger.exception("encrypted upload failed")
            return False

    def download(self, object_name: str) -> Optional[bytes]:
        try:
            response = self._get_client().get_object(Bucket=self.bucket, Key=object_name)
            encrypted = response["Body"].read()
            return decrypt_bytes(encrypted)
        except Exception:
            logger.exception("encrypted download failed")
            return None

    def delete(self, object_name: str) -> bool:
        try:
            self._get_client().delete_object(Bucket=self.bucket, Key=object_name)
            return True
        except Exception:
            logger.exception("delete failed")
            return False

    def readiness_probe(self, cache_seconds: int = 60) -> bool:
        now = time.monotonic()
        if now - self._last_probe_at < cache_seconds:
            return self._last_probe_ok

        key = f"_health/{uuid.uuid4().hex}.probe"
        payload = uuid.uuid4().bytes
        ok = False
        try:
            if not self.upload(payload, key):
                return False
            round_trip = self.download(key)
            ok = round_trip == payload
            return ok
        finally:
            try:
                self.delete(key)
            finally:
                self._last_probe_at = time.monotonic()
                self._last_probe_ok = ok

    def save_upload(
        self,
        data: bytes,
        filename: str,
        folder: str = "uploads",
        tenant_id: Optional[str] = None,
    ) -> str:
        ext = Path(filename).suffix.lower()
        safe_folder = f"{folder}/{tenant_id}" if tenant_id else folder
        key = f"{safe_folder}/{uuid.uuid4().hex}{ext}"
        if not self.upload(data, key):
            raise RuntimeError("Document storage failed")
        return key


if settings.RUNTIME_MODE == "single":
    from src.utils.local_storage import LocalStorageManager
    storage = LocalStorageManager()
else:
    storage = StorageManager()
