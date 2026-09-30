import logging

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.v1.dependencies.auth import get_platform_admin
from src.api.v1.schemas.verify import TokenSchema, TenantCreateSchema, TenantResponseSchema
from src.core.database import get_db
from src.core.security import (
    create_access_token,
    create_refresh_token,
    generate_api_key,
    hash_api_key,
)
from src.db.models import Tenant
from src.utils.crypto import AuthHandler

logger = logging.getLogger(__name__)
router = APIRouter()


@router.post("/auth/token", response_model=TokenSchema)
async def login(
    form: OAuth2PasswordRequestForm = Depends(),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Tenant).where(Tenant.name == form.username, Tenant.is_active.is_(True))
    )
    tenant = result.scalar_one_or_none()
    if not tenant or not __import__("secrets").compare_digest(
        hash_api_key(form.password), tenant.api_key_hash
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return {
        "access_token": create_access_token(str(tenant.id)),
        "refresh_token": create_refresh_token(str(tenant.id)),
        "token_type": "bearer",
    }


@router.post("/auth/refresh", response_model=TokenSchema)
async def refresh_token(
    refresh_token_str: str,
    db: AsyncSession = Depends(get_db),
):
    payload = AuthHandler.decode_token(refresh_token_str)
    if not payload or payload.get("type") != "refresh":
        raise HTTPException(status_code=401, detail="Invalid refresh token")

    import uuid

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

    return {
        "access_token": create_access_token(str(tenant.id)),
        "refresh_token": create_refresh_token(str(tenant.id)),
        "token_type": "bearer",
    }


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
    import uuid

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
