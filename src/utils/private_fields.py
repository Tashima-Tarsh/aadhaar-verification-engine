"""Encrypt personal result fields in the local SQLite file."""
import json
from sqlalchemy.types import Text, TypeDecorator
from src.utils.crypto import decrypt_value, encrypt_value


class PrivateText(TypeDecorator):
    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return encrypt_value(str(value)) if value is not None else None

    def process_result_value(self, value, dialect):
        return decrypt_value(value) if value is not None else None


class PrivateJSON(PrivateText):
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return encrypt_value(json.dumps(value)) if value is not None else None

    def process_result_value(self, value, dialect):
        return json.loads(decrypt_value(value)) if value is not None else None
