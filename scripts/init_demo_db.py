#!/usr/bin/env python3
import asyncio

from src.core.database import engine
from src.db.models import Base


async def main():
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)


if __name__ == "__main__":
    asyncio.run(main())
