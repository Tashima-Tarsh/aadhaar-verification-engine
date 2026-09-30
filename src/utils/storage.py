import logging
import uuid
from pathlib import Path
from typing import Optional

import boto3
from botocore.config import Config

from src.config.settings import settings
from src.utils.crypto import decrypt_bytes, encrypt_bytes

logger = logging.getLogger(__name__)


class StorageError(RuntimeError):
    pass


class StorageManager:
    def __init__(self):
        self.bucket = settings.STORAGE_BUCKET
        self._client = None

    def _get_client(self):
        if self._client is None:
            self._client = boto3.client(
                "s3",
                endpoint_url=settings.STORAGE_ENDPOINT,
                aws_access_key_id=settings.STORAGE_ACCESS_KEY,
                aws_secret_access_key=settings.STORAGE_SECRET_KEY,
                config=Config(signature_version="s3v4", retries={"max_attempts": 3}),
                region_name="us-east-1",
            )
        return self._client

    def upload(self, data: bytes, object_name: str) -> None:
        encrypted = encrypt_bytes(data)
        try:
            self._get_client().put_object(
                Bucket=self.bucket,
                Key=object_name,
                Body=encrypted,
                ContentType="application/octet-stream",
                Metadata={"cipher": "fernet-v1"},
            )
        except Exception as exc:
            logger.error("storage_upload_failed")
            raise StorageError("Document storage failed") from exc

    def download(self, object_name: str) -> bytes:
        try:
            response = self._get_client().get_object(Bucket=self.bucket, Key=object_name)
            encrypted = response["Body"].read()
            return decrypt_bytes(encrypted)
        except Exception as exc:
            raise StorageError("Document could not be read from storage") from exc

    def delete(self, object_name: str) -> None:
        try:
            self._get_client().delete_object(Bucket=self.bucket, Key=object_name)
        except Exception as exc:
            logger.error("storage_delete_failed key=%s", object_name)
            raise StorageError("Document deletion failed") from exc

    def save_upload(self, data: bytes, filename: str, tenant_id: str, folder: str = "uploads") -> str:
        ext = Path(filename).suffix.lower()
        key = f"{folder}/{tenant_id}/{uuid.uuid4().hex}{ext}"
        self.upload(data, key)
        return key

    def generate_presigned_download_url(self, object_name: str, expiration: int = 300) -> Optional[str]:
        # Not exposed through the production API. Retained for controlled
        # administrative recovery only.
        try:
            return self._get_client().generate_presigned_url(
                "get_object",
                Params={"Bucket": self.bucket, "Key": object_name},
                ExpiresIn=min(expiration, 300),
            )
        except Exception:
            return None


storage = StorageManager()
