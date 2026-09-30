import logging
import uuid

from fastapi import APIRouter, Cookie, Depends, HTTPException, Response, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.v1.dependencies.auth import require_platform_admin
from src.api.v1.schemas.verify import (
    RefreshTokenSchema,
    TenantCreateSchema,
    TenantResponseSchema,
    TokenSchema,
    UserCreateSchema,
    UserResponseSchema,
)
from src.config.settings import settings
from src.core.database import get_db
from src.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    generate_api_key,
    hash_api_key,
    hash_password,
    verify_password,
)
from src.db.models import HotelUser, Tenant
from src.services.webhook_service import UnsafeWebhookURL, validate_webhook_url\nfrom src.utils.crypto import encrypt_value

logger = logging.getLogger(__name__)
router = APIRouter()


def _set_session_cookies(response: Response, access_token: str, refresh_token: str) -> None:
    secure = settings.ENVIRONMENT.lower() == "production"
    response.set_cookie(
        "hotel_access_token",
        access_token,
        httponly=True,
        secure=secure,
        samesite="strict",
        max_age=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        path="/",
    )
    response.set_cookie(
        "hotel_refresh_token",
        refresh_token,
        httponly=True,
        secure=secure,
        samesite="strict",
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400,
        path="/api/v1/auth",
    )


@router.post("/auth/token", response_model=TokenSchema)
async def staff_login(
    response: Response,
    form: OAuth2PasswordRequestForm = Depends(),
    db: AsyncSession = Depends(get_db),
):
    user = await db.scalar(
        select(HotelUser).where(HotelUser.email == form.username.lower(), HotelUser.is_active.is_(True))
    )
    if user is None or not verify_password(form.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid credentials", headers={"WWW-Authenticate": "Bearer"})
    tenant = await db.get(Tenant, user.tenant_id)
    if tenant is None or not tenant.is_active:
        raise HTTPException(status_code=401, detail="Tenant is inactive")
    claims = {"tenant_id": str(tenant.id), "role": user.role}
    access = create_access_token(str(user.id), claims)
    refresh = create_refresh_token(str(user.id), claims)
    _set_session_cookies(response, access, refresh)
    return {"access_token": access, "refresh_token": refresh, "token_type": "bearer"}


@router.post("/auth/service-token", response_model=TokenSchema)
async def service_login(
    form: OAuth2PasswordRequestForm = Depends(),
    db: AsyncSession = Depends(get_db),
):
    tenant = await db.scalar(select(Tenant).where(Tenant.name == form.username, Tenant.is_active.is_(True)))
    if not tenant or hash_api_key(form.password) != tenant.api_key_hash:
        raise HTTPException(status_code=401, detail="Invalid credentials")
    claims = {"tenant_id": str(tenant.id), "role": "SERVICE"}
    return {
        "access_token": create_access_token(str(tenant.id), claims),
        "refresh_token": create_refresh_token(str(tenant.id), claims),
        "token_type": "bearer",
    }


@router.post("/auth/refresh", response_model=TokenSchema)
async def refresh_token(
    response: Response,
    body: RefreshTokenSchema | None = None,
    refresh_cookie: str | None = Cookie(default=None, alias="hotel_refresh_token"),
    db: AsyncSession = Depends(get_db),
):
    raw_refresh = body.refresh_token if body else refresh_cookie
    if not raw_refresh:
        raise HTTPException(status_code=401, detail="Refresh token is missing")
    payload = decode_token(raw_refresh)
    if payload.get("type") != "refresh":
        raise HTTPException(status_code=401, detail="Invalid refresh token")
    try:
        tenant_id = uuid.UUID(str(payload.get("tenant_id")))
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=401, detail="Invalid refresh token") from exc
    tenant = await db.scalar(select(Tenant).where(Tenant.id == tenant_id, Tenant.is_active.is_(True)))
    if tenant is None:
        raise HTTPException(status_code=401, detail="Tenant is inactive")
    subject = str(payload.get("sub"))
    claims = {"tenant_id": str(tenant.id), "role": payload.get("role", "OPERATOR")}
    access = create_access_token(subject, claims)
    refresh = create_refresh_token(subject, claims)
    _set_session_cookies(response, access, refresh)
    return {"access_token": access, "refresh_token": refresh, "token_type": "bearer"}


@router.post("/auth/logout", status_code=204)
async def logout(response: Response):
    response.delete_cookie("hotel_access_token", path="/")
    response.delete_cookie("hotel_refresh_token", path="/api/v1/auth")


@router.post(
    "/tenants",
    response_model=TenantResponseSchema,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_platform_admin)],
)
async def create_tenant(body: TenantCreateSchema, db: AsyncSession = Depends(get_db)):
    if body.webhook_url:
        try:
            validate_webhook_url(body.webhook_url)
        except UnsafeWebhookURL as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    plain_key = generate_api_key()
    tenant = Tenant(
        name=body.name.strip(),
        api_key_hash=hash_api_key(plain_key),
        webhook_url=body.webhook_url,
        webhook_secret=encrypt_value(body.webhook_secret) if body.webhook_secret else None,
    )
    db.add(tenant)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status_code=409, detail="Tenant name already exists") from exc
    await db.refresh(tenant)
    return {
        "id": tenant.id,
        "name": tenant.name,
        "api_key": plain_key,
        "webhook_url": tenant.webhook_url,
        "is_active": tenant.is_active,
        "created_at": tenant.created_at.isoformat(),
    }


@router.post(
    "/tenants/{tenant_id}/users",
    response_model=UserResponseSchema,
    status_code=201,
    dependencies=[Depends(require_platform_admin)],
)
async def create_user(tenant_id: uuid.UUID, body: UserCreateSchema, db: AsyncSession = Depends(get_db)):
    tenant = await db.get(Tenant, tenant_id)
    if tenant is None:
        raise HTTPException(status_code=404, detail="Tenant not found")
    user = HotelUser(
        tenant_id=tenant.id,
        email=body.email.strip().lower(),
        password_hash=hash_password(body.password),
        role=body.role,
    )
    db.add(user)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status_code=409, detail="Email already exists") from exc
    await db.refresh(user)
    return {
        "id": user.id,
        "tenant_id": user.tenant_id,
        "email": user.email,
        "role": user.role,
        "is_active": user.is_active,
    }


@router.post(
    "/tenants/{tenant_id}/regenerate-key",
    response_model=TenantResponseSchema,
    dependencies=[Depends(require_platform_admin)],
)
async def regenerate_api_key(tenant_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    tenant = await db.get(Tenant, tenant_id)
    if tenant is None:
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
