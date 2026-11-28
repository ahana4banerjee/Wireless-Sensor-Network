import os
import time
import logging
from contextlib import contextmanager
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from dotenv import load_dotenv
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.orm import sessionmaker
from sqlmodel import create_engine, Session

logger = logging.getLogger("WSN_Database")

# Load environment variables from .env based on APP_ENV
env_file = ".env.production" if os.getenv("APP_ENV") == "production" else ".env"
load_dotenv(dotenv_path=env_file)

DATABASE_URL = os.getenv("DATABASE_URL")
RAW_ASYNC_DATABASE_URL = (
    os.getenv("ASYNC_DATABASE_URL")
    or os.getenv("DATABASE_URL_POOLED")
    or DATABASE_URL
)

if not DATABASE_URL:
    raise ValueError("DATABASE_URL environment variable is not set")

if not RAW_ASYNC_DATABASE_URL:
    raise ValueError("ASYNC_DATABASE_URL or DATABASE_URL_POOLED environment variable is not set")


def _normalize_sync_url(url: str) -> str:
    """Ensure SQLAlchemy 2.0 compatible postgresql:// scheme for psycopg2."""
    if url.startswith("postgres://"):
        return "postgresql://" + url[len("postgres://"):]
    return url


def _build_async_url_and_args(url: str) -> tuple[str, dict]:
    """
    Convert a standard PostgreSQL URL (including Neon pooled URLs) into an
    asyncpg-compatible URL and connect_args.

    asyncpg does not accept `sslmode` or `channel_binding` as URL query params
    and requires `postgresql+asyncpg://`. Neon PgBouncer pooled endpoints also
    require disabling the prepared statement cache.
    """
    parsed = urlsplit(url)
    scheme = parsed.scheme
    if scheme in ("postgres", "postgresql"):
        scheme = "postgresql+asyncpg"

    query_params = dict(parse_qsl(parsed.query, keep_blank_values=True))
    sslmode = query_params.pop("sslmode", None)
    query_params.pop("channel_binding", None)

    clean_query = urlencode(query_params)
    async_url = urlunsplit((scheme, parsed.netloc, parsed.path, clean_query, parsed.fragment))

    connect_args: dict = {"timeout": 15}
    is_neon = "neon.tech" in (parsed.hostname or "")
    if sslmode in ("require", "verify-ca", "verify-full") or (is_neon and sslmode != "disable"):
        connect_args["ssl"] = "require"

    if "-pooler" in (parsed.hostname or ""):
        connect_args["statement_cache_size"] = 0

    return async_url, connect_args


SYNC_DATABASE_URL = _normalize_sync_url(DATABASE_URL)
ASYNC_DATABASE_URL, _async_connect_args = _build_async_url_and_args(RAW_ASYNC_DATABASE_URL)

_sync_connect_args: dict = {"connect_timeout": 15}
if "neon.tech" in SYNC_DATABASE_URL and "sslmode=" not in SYNC_DATABASE_URL:
    _sync_connect_args["sslmode"] = "require"

# Asynchronous Database Configuration (FastAPI Async Routes)
async_engine = create_async_engine(
    ASYNC_DATABASE_URL,
    pool_size=3,
    max_overflow=2,
    pool_pre_ping=True,
    pool_recycle=300,
    pool_timeout=30,
    connect_args=_async_connect_args,
)

AsyncSessionLocal = sessionmaker(
    bind=async_engine,
    class_=AsyncSession,
    expire_on_commit=False,
)

# Synchronous Database Configuration (FastAPI Sync Routes, backend.py & training_manager.py)
sync_engine = create_engine(
    SYNC_DATABASE_URL,
    pool_size=2,
    max_overflow=2,
    pool_pre_ping=True,
    pool_recycle=300,
    pool_timeout=30,
    connect_args=_sync_connect_args,
)

SyncSessionLocal = sessionmaker(
    bind=sync_engine,
    autocommit=False,
    autoflush=False,
)


async def get_db():
    """
    FastAPI dependency that yields an asynchronous database session.
    Automatically handles commits/rollbacks and session closure.
    """
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


@contextmanager
def get_sync_db(max_retries: int = 2):
    """
    Synchronous context manager yielding a standard session.
    Includes a brief connection-acquisition retry to handle Neon scale-to-zero
    wake-up latency and transient connection drops.
    """
    session = None
    last_err = None
    for attempt in range(max_retries + 1):
        try:
            session = SyncSessionLocal()
            # Force connection checkout/pre-ping before yielding so Neon wake-up
            # or transient network errors are retried cleanly before any query runs.
            session.connection()
            break
        except (OperationalError, InterfaceError) as exc:
            last_err = exc
            if session is not None:
                session.close()
                session = None
            if attempt < max_retries:
                wait_s = 1.0 * (attempt + 1)
                logger.warning(f"Database connection attempt {attempt + 1} failed ({exc}); retrying in {wait_s}s...")
                time.sleep(wait_s)
            else:
                raise last_err

    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
