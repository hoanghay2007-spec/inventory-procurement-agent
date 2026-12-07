"""Quản lý kết nối MySQL bằng SQLAlchemy cho module Inventory & Reservation."""

import os
from collections.abc import Generator
from contextlib import contextmanager

from dotenv import load_dotenv
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

load_dotenv()


def _get_database_url() -> str:
    """Đọc DATABASE_URL từ biến môi trường, không hardcode credential."""
    database_url = os.getenv("DATABASE_URL", "").strip()
    if not database_url:
        raise ValueError("Thiếu biến môi trường DATABASE_URL trong file .env")
    return database_url


engine: Engine = create_engine(
    _get_database_url(),
    pool_pre_ping=True,
    pool_recycle=1800,
    future=True,
)

SessionLocal = sessionmaker(
    bind=engine,
    autocommit=False,
    autoflush=False,
    future=True,
)


@contextmanager
def get_db_session() -> Generator[Session, None, None]:
    """Cung cấp SQLAlchemy Session an toàn, tự động đóng sau khi sử dụng."""
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()