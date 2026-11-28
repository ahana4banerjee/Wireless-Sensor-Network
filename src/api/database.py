import os
from dotenv import load_dotenv
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.orm import sessionmaker
from sqlmodel import create_engine, Session

# Load environment variables from .env based on APP_ENV
env_file = ".env.production" if os.getenv("APP_ENV") == "production" else ".env"
load_dotenv(dotenv_path=env_file)

DATABASE_URL = os.getenv("DATABASE_URL")
ASYNC_DATABASE_URL = os.getenv("DATABASE_URL_POOLED")

if not DATABASE_URL:
    raise ValueError("DATABASE_URL environment variable is not set in .env")

if not ASYNC_DATABASE_URL:
    raise ValueError("ASYNC_DATABASE_URL environment variable is not set in .env")

# Asynchronous Database Configuration (FastAPI REST Routes)
async_engine = create_async_engine(
    ASYNC_DATABASE_URL,
    pool_size=3,
    max_overflow=2,
    pool_pre_ping=True
)

AsyncSessionLocal = sessionmaker(
    bind=async_engine,
    class_=AsyncSession,
    expire_on_commit=False
)

# Synchronous Database Configuration (backend.py Ingestor & training_manager.py)
sync_engine = create_engine(
    DATABASE_URL,
    pool_size=2,
    max_overflow=1,
    pool_pre_ping=True
)

SyncSessionLocal = sessionmaker(
    bind=sync_engine,
    autocommit=False,
    autoflush=False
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

from contextlib import contextmanager

@contextmanager
def get_sync_db():
    """
    Synchronous context manager yielding a standard session.
    For use in backend.py daemon and training_manager.py.
    """
    session = SyncSessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
