#!/usr/bin/env python3
import asyncio
import os

from sqlalchemy import select

from src.core.database import async_session_factory
from src.core.security import hash_api_key
from src.db.models import Tenant


async def main():
    name = os.environ.get("DEMO_TENANT_NAME", "Compatibility-Test")
    api_key = os.environ.get("DEMO_TENANT_API_KEY", "compatibility-demo-key-2026")

    async with async_session_factory() as session:
        result = await session.execute(select(Tenant).where(Tenant.name == name))
        tenant = result.scalar_one_or_none()
        if tenant is None:
            tenant = Tenant(
                name=name,
                api_key_hash=hash_api_key(api_key),
                is_active=True,
            )
            session.add(tenant)
        else:
            tenant.api_key_hash = hash_api_key(api_key)
            tenant.is_active = True
        await session.commit()


if __name__ == "__main__":
    asyncio.run(main())
