import secrets
import uuid

from fastapi import Depends, HTTPException, Request, Security, status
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

ACCESS_COOKIE = "__Host-id_access"
CSRF_COOKIE = "__Host-id_csrf"
CSRF_HEADER = "X-CSRF-Token"
UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


async def get_platform_admin(admin_key: str = Security(admin_key_header)) -> bool:
    if not admin_key or not secrets.compare_digest(admin_key, settings.PLATFORM_ADMIN_KEY):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing platform administrator credential",
        )
    return True


async def _tenant_from_access_token(token: str, db: AsyncSession) -> Tenant | None:
    payload = AuthHandler.decode_token(token)
    if not payload or payload.get("type") != "access":
        return None

    try:
        tenant_uuid = uuid.UUID(payload.get("sub"))
    except (TypeError, ValueError):
        return None

    result = await db.execute(
        select(Tenant).where(
            Tenant.id == tenant_uuid,
            Tenant.is_active.is_(True),
        )
    )
    return result.scalar_one_or_none()


def _validate_cookie_csrf(request: Request) -> None:
    if request.method.upper() not in UNSAFE_METHODS:
        return
    csrf_cookie = request.cookies.get(CSRF_COOKIE)
    csrf_header = request.headers.get(CSRF_HEADER)
    if (
        not csrf_cookie
        or not csrf_header
        or not secrets.compare_digest(csrf_cookie, csrf_header)
    ):
        raise HTTPException(status_code=403, detail="CSRF validation failed")


async def get_current_tenant(
    request: Request,
    token: str = Depends(oauth2_scheme),
    api_key: str = Security(api_key_header),
    db: AsyncSession = Depends(get_db),
) -> Tenant:
    # Machine-to-machine API key authentication.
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

    # Explicit Bearer tokens remain supported for API clients.
    if token:
        tenant = await _tenant_from_access_token(token, db)
        if tenant:
            return tenant

    # Browser UI uses an HttpOnly access cookie plus CSRF protection for writes.
    cookie_token = request.cookies.get(ACCESS_COOKIE)
    if cookie_token:
        _validate_cookie_csrf(request)
        tenant = await _tenant_from_access_token(cookie_token, db)
        if tenant:
            return tenant

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or missing credentials",
    )
