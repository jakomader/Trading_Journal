"""Пути и константы приложения."""

from __future__ import annotations

import os
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = Path(os.environ.get("JOURNAL_DATA_DIR", ROOT_DIR / "data")).resolve()
MEDIA_DIR = DATA_DIR / "media"
THUMBS_DIR = MEDIA_DIR / "thumbs"
BACKUP_DIR = DATA_DIR / "backups"
TMP_DIR = DATA_DIR / "tmp"
DB_PATH = DATA_DIR / "journal.db"
FRONTEND_DIST = ROOT_DIR / "frontend" / "dist"
SAMPLE_XLSX = ROOT_DIR / "samples" / "Торговый_журнал_RUB_USD.xlsx"

HOST = "127.0.0.1"
PORT = int(os.environ.get("JOURNAL_PORT", "8000"))

CBR_URL = "https://www.cbr.ru/scripts/XML_daily.asp"
CBR_TIMEOUT = 5.0

GRADES = ("A+", "A", "B+", "B")


def ensure_dirs() -> None:
    for d in (DATA_DIR, MEDIA_DIR, THUMBS_DIR, BACKUP_DIR, TMP_DIR):
        d.mkdir(parents=True, exist_ok=True)


def db_url() -> str:
    return f"sqlite:///{DB_PATH}"
