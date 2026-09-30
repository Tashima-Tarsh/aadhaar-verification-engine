import uuid

from fastapi import Cookie, Depends, Header, HTTPException, Security, status
from fastapi.security import APIKeyHeader, OAuth2PasswordBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.config.settings import settings
from src.core.database import get_db
from src.core.security import decode_token, hash_api_key, verify_platform_admin_key
from src.db.models import Tenant

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/token", auto_error=False)
api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


async def get_current_tenant(
    token: str = Depends(oauth2_scheme),
    access_cookie: str | None = Cookie(default=None, alias="hotel_access_token"),
    api_key: str = Security(api_key_header),
    db: AsyncSession = Depends(get_db),
) -> Tenant:
    if api_key:
        key_hash = hash_api_key(api_key)
        tenant = await db.scalar(
            select(Tenant).where(Tenant.api_key_hash == key_hash, Tenant.is_active.is_(True))
        )
        if tenant:
            return tenant

    raw_token = token or access_cookie
    if raw_token:
        try:
            payload = decode_token(raw_token)
        except HTTPException:
            payload = None
        if payload and payload.get("type") == "access":
            try:
                tenant_uuid = uuid.UUID(str(payload.get("tenant_id")))
            except (TypeError, ValueError):
                tenant_uuid = None
            if tenant_uuid:
                tenant = await db.scalar(
                    select(Tenant).where(Tenant.id == tenant_uuid, Tenant.is_active.is_(True))
                )
                if tenant:
                    return tenant

    raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or missing credentials")


async def require_platform_admin(
    x_platform_admin_key: str | None = Header(default=None, alias="X-Platform-Admin-Key"),
) -> None:
    if not settings.PLATFORM_ADMIN_KEY:
        raise HTTPException(status_code=503, detail="Platform administration is not configured")
    if not verify_platform_admin_key(x_platform_admin_key):
        raise HTTPException(status_code=403, detail="Platform administrator credentials required")
