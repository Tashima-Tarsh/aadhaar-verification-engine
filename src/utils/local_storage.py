"""Encrypted, path-confined file storage for the single-user runtime."""
import os
from pathlib import Path
import uuid

from src.config.settings import settings
from src.utils.crypto import decrypt_bytes, encrypt_bytes


class LocalStorageManager:
    def __init__(self):
        self.root = Path(settings.LOCAL_DATA_DIR).resolve() / 'objects'
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)

    def _path(self, key):
        path = (self.root / key).resolve()
        if not path.is_relative_to(self.root) or path == self.root:
            raise ValueError('Invalid storage path')
        return path

    def save_upload(self, data, filename, folder='uploads', tenant_id=None):
        key = f'{uuid.uuid4().hex}.enc'
        path = self._path(key)
        try:
            descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(descriptor, 'wb') as handle:
                handle.write(encrypt_bytes(data))
                handle.flush()
                os.fsync(handle.fileno())
        except Exception:
            path.unlink(missing_ok=True)
            raise RuntimeError('Encrypted local storage unavailable') from None
        return key

    def download(self, key):
        try:
            return decrypt_bytes(self._path(key).read_bytes())
        except FileNotFoundError:
            return None

    def delete(self, key):
        try:
            self._path(key).unlink(missing_ok=True)
            return True
        except OSError:
            return False

    def readiness_probe(self):
        data = uuid.uuid4().bytes
        key = self.save_upload(data, 'health')
        try:
            return self.download(key) == data
        finally:
            self.delete(key)
