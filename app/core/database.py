from collections.abc import AsyncGenerator
import ssl
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from app.core.config import settings


class Base(DeclarativeBase):
    """Tüm SQLAlchemy modelleri için temel sınıf."""


def _build_async_db_config(raw_url: str) -> tuple[str, dict[str, Any]]:
    """DATABASE_URL değerini asyncpg ve Neon Cloud SSL ile uyumlu hale getirir."""
    url = raw_url.strip()
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql+asyncpg://", 1)
    elif url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+asyncpg://", 1)

    parts = urlsplit(url)
    query_items = dict(parse_qsl(parts.query, keep_blank_values=True))

    sslmode = query_items.pop("sslmode", None)
    query_items.pop("channel_binding", None)
    ssl_param = query_items.pop("ssl", None)

    clean_query = urlencode(query_items)
    normalized_url = urlunsplit(
        (parts.scheme, parts.netloc, parts.path, clean_query, parts.fragment)
    )

    connect_args: dict[str, Any] = {}
    hostname = (parts.hostname or "").lower()
    is_local = hostname in {"localhost", "127.0.0.1", "::1"}

    ssl_disabled = (sslmode == "disable") or (ssl_param in {"false", "0", "disable"})
    if not ssl_disabled and (not is_local or sslmode or ssl_param):
        ssl_context = ssl.create_default_context()
        connect_args["ssl"] = ssl_context

    # Neon PgBouncer (-pooler) bağlantılarında prepared statement çakışmalarını önler
    if "-pooler" in hostname:
        connect_args["statement_cache_size"] = 0

    return normalized_url, connect_args


DATABASE_URL_ASYNC, CONNECT_ARGS = _build_async_db_config(settings.DATABASE_URL)

engine: AsyncEngine = create_async_engine(
    DATABASE_URL_ASYNC,
    echo=False,
    pool_pre_ping=True,
    connect_args=CONNECT_ARGS,
)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI endpoint'leri için asenkron veritabanı oturumu sağlayıcısı."""
    async with AsyncSessionLocal() as session:
        yield session


async def init_db() -> None:
    """Uygulama başlangıcında tüm SQLAlchemy modellerine ait tabloları oluşturur ve şemayı senkronize eder."""
    import app.models  # noqa: F401 - Modellerin Base.metadata'ya kaydolmasını sağlar

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        # Sprint 2: Mevcut reservations tablosuna esneklik sütunlarını idempotent olarak ekle
        await conn.execute(
            text(
                "ALTER TABLE reservations "
                "ADD COLUMN IF NOT EXISTS is_delay_used BOOLEAN NOT NULL DEFAULT FALSE"
            )
        )
        await conn.execute(
            text(
                "ALTER TABLE reservations "
                "ADD COLUMN IF NOT EXISTS is_break_extended BOOLEAN NOT NULL DEFAULT FALSE"
            )
        )
