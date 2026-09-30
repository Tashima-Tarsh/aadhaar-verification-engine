import secrets

from fastapi import Depends, HTTPException, Security, status
from fastapi.security import APIKeyHeader, OAuth2PasswordBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.config.settings import settings
from src.core.database import get_db
from src.core.security import hash_api_key
from src.db.models import Tenant
from src.utils.crypto import AuthHandler

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/token", auto_error=False)
api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)
admin_key_header = APIKeyHeader(name="X-Admin-Key", auto_error=False)


async def get_platform_admin(admin_key: str = Security(admin_key_header)) -> bool:
    if not admin_key or not secrets.compare_digest(admin_key, settings.PLATFORM_ADMIN_KEY):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing platform administrator credential",
        )
    return True


async def get_current_tenant(
    token: str = Depends(oauth2_scheme),
    api_key: str = Security(api_key_header),
    db: AsyncSession = Depends(get_db),
) -> Tenant:
    if api_key:
        key_hash = hash_api_key(api_key)
        result = await db.execute(
            select(Tenant).where(
                Tenant.api_key_hash == key_hash,
                Tenant.is_active.is_(True),
            )
        )
        tenant = result.scalar_one_or_none()
        if tenant:
            return tenant

    if token:
        payload = AuthHandler.decode_token(token)
        if payload and payload.get("type") == "access":
            import uuid

            try:
                tenant_uuid = uuid.UUID(payload.get("sub"))
            except (TypeError, ValueError):
                tenant_uuid = None
            if tenant_uuid:
                result = await db.execute(
                    select(Tenant).where(
                        Tenant.id == tenant_uuid,
                        Tenant.is_active.is_(True),
                    )
                )
                tenant = result.scalar_one_or_none()
                if tenant:
                    return tenant

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or missing credentials",
    )
