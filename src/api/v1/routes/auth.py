import secrets
import uuid
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel
from sqlalchemy import select, delete
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.v1.dependencies.auth import get_platform_admin
from src.api.v1.schemas.verify import TokenSchema, TenantCreateSchema, TenantResponseSchema
from src.config.settings import settings
from src.core.database import get_db
from src.core.security import (
    create_access_token,
    create_refresh_token,
    generate_api_key,
    hash_api_key,
)
from src.db.models import Tenant, UsedRefreshToken
from src.utils.crypto import AuthHandler

router = APIRouter()

ACCESS_COOKIE = "id_access"
REFRESH_COOKIE = "id_refresh"
CSRF_COOKIE = "id_csrf"
CSRF_HEADER = "X-CSRF-Token"


class RefreshBody(BaseModel):
    refresh_token: str


async def _authenticate_tenant(username: str, password: str, db: AsyncSession) -> Tenant:
    result = await db.execute(
        select(Tenant).where(Tenant.name == username, Tenant.is_active.is_(True))
    )
    tenant = result.scalar_one_or_none()
    if not tenant or not secrets.compare_digest(
        hash_api_key(password), tenant.api_key_hash
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return tenant


async def _rotate_refresh(raw_refresh_token: str, db: AsyncSession) -> tuple[Tenant, str, str]:
    payload = AuthHandler.decode_token(raw_refresh_token)
    if not payload or payload.get("type") != "refresh" or not payload.get("jti"):
        raise HTTPException(status_code=401, detail="Invalid refresh token")

    if settings.RUNTIME_MODE == "single":
        await db.execute(delete(UsedRefreshToken).where(UsedRefreshToken.expires_at < datetime.utcnow()))
        db.add(UsedRefreshToken(jti=payload['jti'], expires_at=datetime.utcnow() +
                               timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)))
        try:
            await db.commit()
            accepted = True
        except IntegrityError:
            await db.rollback()
            accepted = False
    else:
        import redis.asyncio as redis_async
        try:
            redis = redis_async.from_url(settings.REDIS_URL, decode_responses=True,
                                         socket_connect_timeout=2, socket_timeout=2)
            try:
                ttl = max(settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400, 60)
                accepted = await redis.set(f"refresh-used:{payload['jti']}", "1", ex=ttl, nx=True)
            finally:
                await redis.aclose()
        except Exception as exc:
            raise HTTPException(status_code=503, detail="Authentication session store unavailable") from exc

    if not accepted:
        raise HTTPException(status_code=401, detail="Refresh token already used")

    try:
        tenant_uuid = uuid.UUID(payload.get("sub"))
    except (TypeError, ValueError):
        raise HTTPException(status_code=401, detail="Invalid token subject")

    result = await db.execute(
        select(Tenant).where(Tenant.id == tenant_uuid, Tenant.is_active.is_(True))
    )
    tenant = result.scalar_one_or_none()
    if not tenant:
        raise HTTPException(status_code=401, detail="Tenant not found")

    return (
        tenant,
        create_access_token(str(tenant.id)),
        create_refresh_token(str(tenant.id)),
    )


def _cookie_secure() -> bool:
    return settings.ENVIRONMENT.lower() == "production"


def _set_browser_session(response: Response, access_token: str, refresh_token: str) -> None:
    secure = _cookie_secure()
    csrf_token = secrets.token_urlsafe(32)

    response.set_cookie(
        ACCESS_COOKIE,
        access_token,
        max_age=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        httponly=True,
        secure=secure,
        samesite="strict",
        path="/",
    )
    response.set_cookie(
        REFRESH_COOKIE,
        refresh_token,
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400,
        httponly=True,
        secure=secure,
        samesite="strict",
        path="/",
    )
    response.set_cookie(
        CSRF_COOKIE,
        csrf_token,
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400,
        httponly=False,
        secure=secure,
        samesite="strict",
        path="/",
    )
    response.headers["Cache-Control"] = "no-store"


def _require_csrf(request: Request) -> None:
    cookie_value = request.cookies.get(CSRF_COOKIE)
    header_value = request.headers.get(CSRF_HEADER)
    if (
        not cookie_value
        or not header_value
        or not secrets.compare_digest(cookie_value, header_value)
    ):
        raise HTTPException(status_code=403, detail="CSRF validation failed")


def _clear_browser_session(response: Response) -> None:
    secure = _cookie_secure()
    for name in (ACCESS_COOKIE, REFRESH_COOKIE, CSRF_COOKIE):
        response.delete_cookie(name, path="/", secure=secure, samesite="strict")
    response.headers["Cache-Control"] = "no-store"


@router.post("/auth/token", response_model=TokenSchema)
async def login(
    form: OAuth2PasswordRequestForm = Depends(),
    db: AsyncSession = Depends(get_db),
):
    """Machine/client token exchange. Browser UI should use /auth/browser-login."""
    tenant = await _authenticate_tenant(form.username, form.password, db)
    return {
        "access_token": create_access_token(str(tenant.id)),
        "refresh_token": create_refresh_token(str(tenant.id)),
        "token_type": "bearer",
    }


@router.post("/auth/refresh", response_model=TokenSchema)
async def refresh_token(
    body: RefreshBody,
    db: AsyncSession = Depends(get_db),
):
    """Rotate a machine/client refresh token."""
    tenant, access_token, new_refresh_token = await _rotate_refresh(body.refresh_token, db)
    return {
        "access_token": access_token,
        "refresh_token": new_refresh_token,
        "token_type": "bearer",
    }


@router.post("/auth/browser-login")
async def browser_login(
    response: Response,
    form: OAuth2PasswordRequestForm = Depends(),
    db: AsyncSession = Depends(get_db),
):
    """Exchange tenant credentials into a browser-only HttpOnly session."""
    tenant = await _authenticate_tenant(form.username, form.password, db)
    _set_browser_session(
        response,
        create_access_token(str(tenant.id)),
        create_refresh_token(str(tenant.id)),
    )
    return {"authenticated": True, "tenant_id": str(tenant.id)}


@router.post("/auth/browser-refresh")
async def browser_refresh(
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    """Rotate an HttpOnly browser session without exposing JWTs to JavaScript."""
    _require_csrf(request)
    raw_refresh = request.cookies.get(REFRESH_COOKIE)
    if not raw_refresh:
        raise HTTPException(status_code=401, detail="Browser refresh session is missing")
    tenant, access_token, new_refresh_token = await _rotate_refresh(raw_refresh, db)
    _set_browser_session(response, access_token, new_refresh_token)
    return {"authenticated": True, "tenant_id": str(tenant.id)}


@router.post("/auth/logout")
async def browser_logout(request: Request, response: Response):
    _require_csrf(request)
    _clear_browser_session(response)
    return {"authenticated": False}


@router.post("/tenants", response_model=TenantResponseSchema, status_code=201)
async def create_tenant(
    body: TenantCreateSchema,
    _: bool = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
):
    plain_key = generate_api_key()
    tenant = Tenant(
        name=body.name,
        api_key_hash=hash_api_key(plain_key),
        webhook_url=body.webhook_url,
        webhook_secret=body.webhook_secret,
    )
    db.add(tenant)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail="Tenant name already exists")
    await db.refresh(tenant)

    return {
        "id": tenant.id,
        "name": tenant.name,
        "api_key": plain_key,
        "webhook_url": tenant.webhook_url,
        "is_active": tenant.is_active,
        "created_at": tenant.created_at.isoformat(),
    }


@router.post("/tenants/{tenant_id}/regenerate-key", response_model=TenantResponseSchema)
async def regenerate_api_key(
    tenant_id: str,
    _: bool = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
):
    try:
        tid = uuid.UUID(tenant_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid tenant id")

    result = await db.execute(select(Tenant).where(Tenant.id == tid))
    tenant = result.scalar_one_or_none()
    if not tenant:
        raise HTTPException(status_code=404, detail="Tenant not found")

    plain_key = generate_api_key()
    tenant.api_key_hash = hash_api_key(plain_key)
    await db.commit()
    await db.refresh(tenant)

    return {
        "id": tenant.id,
        "name": tenant.name,
        "api_key": plain_key,
        "webhook_url": tenant.webhook_url,
        "is_active": tenant.is_active,
        "created_at": tenant.created_at.isoformat(),
    }
