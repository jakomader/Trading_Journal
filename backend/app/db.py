"""Подключение к SQLite и фабрика сессий."""

from __future__ import annotations

from collections.abc import Iterator

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from . import config


class Base(DeclarativeBase):
    pass


def make_engine(url: str | None = None) -> Engine:
    eng = create_engine(url or config.db_url(), connect_args={"check_same_thread": False})

    @event.listens_for(eng, "connect")
    def _pragmas(dbapi_conn, _):  # noqa: ANN001
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute(
            "PRAGMA secure_delete=ON"
        )  # удалённые сделки затираются в файле, а не остаются «следами»
        cur.execute("PRAGMA journal_mode=WAL")
        cur.close()

    return eng


engine: Engine = make_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def configure(url: str) -> None:
    """Переключить приложение на другую БД (используется в тестах)."""
    global engine
    engine = make_engine(url)
    SessionLocal.configure(bind=engine)


def get_session() -> Iterator[Session]:
    with SessionLocal() as session:
        yield session
