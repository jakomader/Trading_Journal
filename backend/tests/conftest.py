"""Общие фикстуры: отдельная папка data/ и БД на каждый тест, сеть отключена."""

from __future__ import annotations

import importlib

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("JOURNAL_DATA_DIR", str(tmp_path / "data"))
    from app import config

    importlib.reload(config)
    from app import db

    config.ensure_dirs()
    db.configure(config.db_url())
    from app import models  # noqa: F401
    from app.db import Base

    Base.metadata.create_all(db.engine)

    from app.services import fx, instruments, media

    def no_network(*_a, **_k):
        raise ConnectionError("сеть отключена в тестах")

    monkeypatch.setattr(fx, "fetch_range", no_network)
    monkeypatch.setattr(instruments, "tv_search", no_network)
    monkeypatch.setattr(media.httpx, "get", no_network)
    fx._current.clear()

    from app import main

    importlib.reload(main)
    with TestClient(main.app) as c:
        yield c
