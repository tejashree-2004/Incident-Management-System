"""
Database connection factories and lifecycle management.
"""
from __future__ import annotations

import logging
from typing import AsyncGenerator

from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase
from redis.asyncio import Redis, from_url
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import get_settings
from app.models.orm import Base

logger = logging.getLogger(__name__)
settings = get_settings()

# ---------------------------------------------------------------------------
# PostgreSQL
# ---------------------------------------------------------------------------

_pg_engine: AsyncEngine | None = None
_pg_session_factory: async_sessionmaker | None = None


async def init_postgres() -> None:
    global _pg_engine, _pg_session_factory
    _pg_engine = create_async_engine(
        settings.database_url,
        pool_size=20,
        max_overflow=10,
        pool_pre_ping=True,
        echo=False,
    )
    _pg_session_factory = async_sessionmaker(
        _pg_engine, expire_on_commit=False, class_=AsyncSession
    )
    async with _pg_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    logger.info("PostgreSQL connected and schema ready.")


async def get_pg_session() -> AsyncGenerator[AsyncSession, None]:
    if _pg_session_factory is None:
        raise RuntimeError("PostgreSQL not initialised")
    async with _pg_session_factory() as session:
        yield session


def get_pg_session_factory() -> async_sessionmaker:
    if _pg_session_factory is None:
        raise RuntimeError("PostgreSQL not initialised")
    return _pg_session_factory


async def close_postgres() -> None:
    if _pg_engine:
        await _pg_engine.dispose()


# ---------------------------------------------------------------------------
# MongoDB
# ---------------------------------------------------------------------------

_mongo_client: AsyncIOMotorClient | None = None
_mongo_db: AsyncIOMotorDatabase | None = None


async def init_mongo() -> None:
    global _mongo_client, _mongo_db
    _mongo_client = AsyncIOMotorClient(settings.mongo_url)
    _mongo_db = _mongo_client[settings.mongo_db]
    # Create indexes for fast queries
    await _mongo_db.signals.create_index("component_id")
    await _mongo_db.signals.create_index("work_item_id")
    await _mongo_db.signals.create_index("timestamp")
    logger.info("MongoDB connected and indexes created.")


def get_mongo_db() -> AsyncIOMotorDatabase:
    if _mongo_db is None:
        raise RuntimeError("MongoDB not initialised")
    return _mongo_db


async def close_mongo() -> None:
    if _mongo_client:
        _mongo_client.close()


# ---------------------------------------------------------------------------
# Redis
# ---------------------------------------------------------------------------

_redis: Redis | None = None


async def init_redis() -> None:
    global _redis
    _redis = await from_url(settings.redis_url, decode_responses=True)
    await _redis.ping()
    logger.info("Redis connected.")


def get_redis() -> Redis:
    if _redis is None:
        raise RuntimeError("Redis not initialised")
    return _redis


async def close_redis() -> None:
    if _redis:
        await _redis.aclose()
