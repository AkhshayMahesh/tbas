from __future__ import annotations

from functools import lru_cache
from typing import Generator

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import sessionmaker

from .config import get_settings
from .models import Base


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    settings = get_settings()
    connect_args = {}
    if str(settings.DATABASE_URL).startswith("sqlite"):
        connect_args = {"check_same_thread": False}

    return create_engine(settings.DATABASE_URL, connect_args=connect_args)


@lru_cache(maxsize=1)
def get_session_maker():
    return sessionmaker(bind=get_engine(), autocommit=False, autoflush=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    """
    FastAPI dependency for DB sessions.
    """
    db = get_session_maker()()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    """
    Create tables if they do not exist.
    """
    engine = get_engine()
    Base.metadata.create_all(bind=engine)

