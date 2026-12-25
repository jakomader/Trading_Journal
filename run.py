#!/usr/bin/env python3
"""Запуск торгового журнала одной командой: миграции БД → (сид) → сервер на http://127.0.0.1:8000."""

from __future__ import annotations

import argparse
import sys
import threading
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "backend"))


def migrate() -> None:
    from alembic import command
    from alembic.config import Config
    from app import config

    config.ensure_dirs()
    cfg = Config(str(ROOT / "backend" / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "backend" / "alembic"))
    command.upgrade(cfg, "head")
    # удалённое миграциями не должно оставаться в журнале записи SQLite
    if config.DB_PATH.exists():
        import sqlite3

        con = sqlite3.connect(config.DB_PATH)
        con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        con.close()


def seed(path: Path | None = None) -> None:
    """Демо-данные: импорт эталонной книги Excel в новый рублёвый счёт."""
    from app import config
    from app.db import SessionLocal
    from app.services import import_excel

    path = path or config.SAMPLE_XLSX
    with SessionLocal() as session:
        report = import_excel.import_file(
            session, path, account_name="Демо (Excel)", apply_settings=True
        )
    print(
        f"Импортировано сделок: {report['imported']}, пропущено дублей: {report['duplicates_skipped']}, "
        f"ошибок: {len(report['errors'])} → счёт «{report['account_name']}»"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Торговый журнал")
    parser.add_argument(
        "--seed", action="store_true", help="импортировать демо-данные из samples/*.xlsx"
    )
    parser.add_argument(
        "--seed-only", action="store_true", help="только импорт демо-данных, без запуска сервера"
    )
    parser.add_argument(
        "--browser", action="store_true", help="открыть журнал в браузере после запуска"
    )
    parser.add_argument(
        "--no-browser",
        action="store_true",
        help="не открывать браузер (по умолчанию и так не открывается)",
    )
    parser.add_argument("--reload", action="store_true", help="режим разработки (автоперезагрузка)")
    args = parser.parse_args()

    from app import config

    migrate()
    if args.seed or args.seed_only:
        seed()
        if args.seed_only:
            return
    if not (config.FRONTEND_DIST / "index.html").exists():
        print("⚠ Фронтенд не собран — выполните `make build`. API доступно на /docs.")

    url = f"http://{config.HOST}:{config.PORT}"
    print(f"Торговый журнал: {url}  (данные: {config.DATA_DIR})")
    if args.browser and not args.no_browser:
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()

    import uvicorn

    uvicorn.run(
        "app.main:app",
        host=config.HOST,
        port=config.PORT,
        reload=args.reload,
        reload_dirs=[str(ROOT / "backend")] if args.reload else None,
        log_level="info",
    )


if __name__ == "__main__":
    main()
