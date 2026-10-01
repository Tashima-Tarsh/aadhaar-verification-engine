import logging
import uuid
from pathlib import Path
from typing import Optional

import boto3
from botocore.config import Config

from src.config.settings import settings

logger = logging.getLogger(__name__)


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
                config=Config(signature_version="s3v4"),
                region_name="us-east-1",
            )
        return self._client

    def generate_presigned_upload_url(self, object_name: str, expiration: int = 900) -> Optional[str]:
        try:
            return self._get_client().generate_presigned_url(
                "put_object",
                Params={"Bucket": self.bucket, "Key": object_name},
                ExpiresIn=expiration,
            )
        except Exception:
            logger.exception("presigned upload URL failed")
            return None

    def generate_presigned_download_url(self, object_name: str, expiration: int = 300) -> Optional[str]:
        try:
            return self._get_client().generate_presigned_url(
                "get_object",
                Params={"Bucket": self.bucket, "Key": object_name},
                ExpiresIn=expiration,
            )
        except Exception:
            logger.exception("presigned download URL failed")
            return None

    def upload(self, data: bytes, object_name: str) -> bool:
        try:
            self._get_client().put_object(
                Bucket=self.bucket,
                Key=object_name,
                Body=data,
                ServerSideEncryption="AES256",
            )
            return True
        except Exception:
            logger.exception("upload failed")
            return False

    def download(self, object_name: str) -> Optional[bytes]:
        try:
            response = self._get_client().get_object(Bucket=self.bucket, Key=object_name)
            return response["Body"].read()
        except Exception:
            logger.exception("download failed")
            return None

    def delete(self, object_name: str) -> bool:
        try:
            self._get_client().delete_object(Bucket=self.bucket, Key=object_name)
            return True
        except Exception:
            logger.exception("delete failed")
            return False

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
