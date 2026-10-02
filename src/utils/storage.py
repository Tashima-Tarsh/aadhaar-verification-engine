import logging
import time
import uuid
from pathlib import Path
from typing import Optional

import boto3
from botocore.config import Config

from src.config.settings import settings
from src.utils.crypto import decrypt_bytes, encrypt_bytes

logger = logging.getLogger(__name__)


class StorageManager:
    def __init__(self):
        self.bucket = settings.STORAGE_BUCKET
        self.backend = settings.STORAGE_BACKEND.lower()
        self.local_root = Path(settings.STORAGE_LOCAL_PATH)
        self._client = None
        self._last_probe_at = 0.0
        self._last_probe_ok = False

    def _get_client(self):
        if self.backend != "s3":
            raise RuntimeError("S3 client requested while local storage backend is active")
        if self._client is None:
            self._client = boto3.client(
                "s3",
                endpoint_url=settings.STORAGE_ENDPOINT,
                aws_access_key_id=settings.STORAGE_ACCESS_KEY,
                aws_secret_access_key=settings.STORAGE_SECRET_KEY,
                config=Config(signature_version="s3v4"),
                region_name="us-east-1",
            )
        return self._client

    def _local_path(self, object_name: str) -> Path:
        root = self.local_root.resolve()
        target = (root / object_name).resolve()
        if root != target and root not in target.parents:
            raise ValueError("Unsafe storage path")
        return target

    def upload(self, data: bytes, object_name: str) -> bool:
        try:
            encrypted = encrypt_bytes(data)
            if self.backend == "local":
                target = self._local_path(object_name)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(encrypted)
                return True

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
            if self.backend == "local":
                encrypted = self._local_path(object_name).read_bytes()
            else:
                response = self._get_client().get_object(Bucket=self.bucket, Key=object_name)
                encrypted = response["Body"].read()
            return decrypt_bytes(encrypted)
        except Exception:
            logger.exception("encrypted download failed")
            return None

    def delete(self, object_name: str) -> bool:
        try:
            if self.backend == "local":
                target = self._local_path(object_name)
                target.unlink(missing_ok=True)
                parent = target.parent
                root = self.local_root.resolve()
                while parent != root and parent.exists() and not any(parent.iterdir()):
                    parent.rmdir()
                    parent = parent.parent
                return True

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


storage = StorageManager()
