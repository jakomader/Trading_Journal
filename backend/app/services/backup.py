"""Бэкап папки data/: согласованная копия БД (SQLite backup API) + медиа, в zip с датой."""

from __future__ import annotations

import sqlite3
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

from .. import config

SKIP_DIRS = {"backups", "tmp"}


def create_backup() -> Path:
    config.BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    name = f"backup_{datetime.now():%Y-%m-%d_%H-%M-%S}.zip"
    target = config.BACKUP_DIR / name
    with tempfile.TemporaryDirectory() as tmp:
        db_copy = Path(tmp) / "journal.db"
        if config.DB_PATH.exists():
            src = sqlite3.connect(config.DB_PATH)
            dst = sqlite3.connect(db_copy)
            with dst:
                src.backup(dst)
            src.close()
            dst.close()
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as zf:
            if db_copy.exists():
                zf.write(db_copy, "data/journal.db")
            for path in sorted(config.DATA_DIR.rglob("*")):
                rel = path.relative_to(config.DATA_DIR)
                if (
                    not path.is_file()
                    or rel.parts[0] in SKIP_DIRS
                    or rel.name.startswith("journal.db")
                ):
                    continue
                zf.write(path, f"data/{rel.as_posix()}")
    return target


def list_backups() -> list[dict]:
    if not config.BACKUP_DIR.exists():
        return []
    return [
        {
            "name": p.name,
            "size": p.stat().st_size,
            "created": datetime.fromtimestamp(p.stat().st_mtime),
        }
        for p in sorted(config.BACKUP_DIR.glob("backup_*.zip"), reverse=True)
    ]


def backup_path(name: str) -> Path | None:
    path = (config.BACKUP_DIR / name).resolve()
    if (
        path.parent != config.BACKUP_DIR.resolve()
        or not path.name.startswith("backup_")
        or not path.exists()
    ):
        return None
    return path
