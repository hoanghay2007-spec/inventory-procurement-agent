"""Quản lý kết nối MySQL và SQLAlchemy Session cho module Inventory/Reservation (TV4)."""

import os
import threading
from collections.abc import Iterator
from contextlib import contextmanager

from dotenv import load_dotenv
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

load_dotenv()

_init_lock = threading.Lock()
_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None


def _get_database_url() -> str:
    """Đọc chuỗi kết nối DATABASE_URL từ biến môi trường."""
    database_url = os.getenv("DATABASE_URL", "").strip()
    if not database_url:
        raise ValueError("Thiếu biến môi trường DATABASE_URL trong file .env")
    return database_url


def get_engine() -> Engine:
    """Khởi tạo SQLAlchemy Engine theo cơ chế lazy (thread-safe)."""
    global _engine, _session_factory
    if _engine is None:
        with _init_lock:
            if _engine is None:
                _engine = create_engine(
                    _get_database_url(),
                    pool_pre_ping=True,
                    future=True,
                )
                _session_factory = sessionmaker(
                    bind=_engine,
                    autoflush=False,
                    autocommit=False,
                    expire_on_commit=False,
                )
    return _engine


@contextmanager
def get_db_session() -> Iterator[Session]:
    """Context manager cung cấp một SQLAlchemy Session và tự đóng sau khi dùng."""
    get_engine()
    assert _session_factory is not None
    session = _session_factory()
    try:
        yield session
    finally:
        session.close()