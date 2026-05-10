from collections.abc import AsyncGenerator
from urllib.parse import urlparse, urlunparse, urlencode, parse_qs

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import settings


def _clean_db_url(url: str) -> str:
    """Strip query params unsupported by asyncpg (sslmode, channel_binding)."""
    parsed = urlparse(url)
    params = parse_qs(parsed.query)
    params.pop("sslmode", None)
    params.pop("channel_binding", None)
    clean_query = urlencode({k: v[0] for k, v in params.items()})
    return urlunparse(parsed._replace(query=clean_query))


# Async engine connecting to Neon PostgreSQL
engine = create_async_engine(
    _clean_db_url(settings.DATABASE_URL),
    echo=settings.APP_ENV == "development",  # Log SQL queries in development mode
    pool_size=5,
    max_overflow=10,
    connect_args={"ssl": "require"},
)

# Session factory
AsyncSessionLocal = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,  # Keep attributes accessible after commit
)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """
    FastAPI dependency that provides a DB session per request.
    The session is automatically closed when the request ends.

    Usage:
        @app.get("/stocks")
        async def list_stocks(db: AsyncSession = Depends(get_db)):
            ...
    """
    async with AsyncSessionLocal() as session:
        yield session
