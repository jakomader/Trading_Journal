"""Синхронизация через папку облака (MEGA, Google Drive, Яндекс Диск…): один zip со снимком data/.

Облачный клиент сам переносит файл между компьютерами; приложение лишь сравнивает свой снимок
с тем, что лежит в папке: изменилось только здесь — отправить, только там — забрать, и там и тут — спросить.
"""
from __future__ import annotations

import hashlib
import json
import os
import socket
import sqlite3
import tempfile
import threading
import zipfile
from datetime import datetime
from pathlib import Path

from .. import config, db

SYNC_NAME = "trading-journal.sync.zip"
CACHE_TABLES = ("fx_rates",)  # кэш курсов ЦБ дописывается сам при просмотре — это не правка данных
_lock = threading.Lock()


class SyncError(Exception):
    pass


class SyncConflict(SyncError):
    def __init__(self, cloud: dict):
        super().__init__("Данные изменились и здесь, и в облаке")
        self.cloud = cloud


def _state_path() -> Path:
    return config.DATA_DIR / "sync.json"  # своё на каждом компьютере, в снимок не попадает


def _state() -> dict:
    try:
        return json.loads(_state_path().read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def _save_state(**kw) -> None:
    _state_path().write_text(json.dumps({**_state(), **kw}, ensure_ascii=False), "utf-8")


def _db_path() -> Path:
    return Path(db.engine.url.database)


def _data_files() -> list[Path]:
    """Файлы data/, которые едут в снимок: всё, кроме самой БД, бэкапов, временных и состояния синхронизации."""
    out = []
    for p in sorted(config.DATA_DIR.rglob("*")):
        rel = p.relative_to(config.DATA_DIR)
        if p.is_file() and rel.parts[0] not in ("backups", "tmp") and not rel.name.startswith("journal.db") and rel.as_posix() != "sync.json":
            out.append(p)
    return out


def content_hash() -> str:
    """Отпечаток данных: содержимое БД (без кэшей) и список файлов с размерами."""
    h = hashlib.sha256()
    if _db_path().exists():
        con = sqlite3.connect(_db_path())
        try:
            skip = tuple(f'INSERT INTO "{t}"' for t in CACHE_TABLES)
            for line in con.iterdump():
                if not line.startswith(skip):
                    h.update(line.encode())
        finally:
            con.close()
    for p in _data_files():
        h.update(f"{p.relative_to(config.DATA_DIR).as_posix()}:{p.stat().st_size}\n".encode())
    return h.hexdigest()


def _cloud_file() -> Path | None:
    d = _state().get("dir")
    return Path(d) / SYNC_NAME if d else None


def _cloud_meta(f: Path) -> dict | None:
    if not f.exists():
        return None
    try:
        with zipfile.ZipFile(f) as zf:
            return json.loads(zf.read("meta.json"))
    except (OSError, KeyError, ValueError, zipfile.BadZipFile) as e:
        raise SyncError(f"Файл в облаке повреждён или ещё не докачался: {e}") from e


def suggestions() -> list[str]:
    """Папки облачных клиентов, найденные на этом Mac."""
    home = Path.home()
    cands = [home / "MEGA", home / "MEGAsync", home / "Yandex.Disk.localized", home / "Yandex.Disk",
             home / "Library/Mobile Documents/com~apple~CloudDocs", home / "Dropbox"]
    cs = home / "Library/CloudStorage"
    if cs.is_dir():  # Google Drive, OneDrive, Dropbox в новых macOS
        for p in sorted(cs.iterdir()):
            cands.append(next((x for x in (p / "My Drive", p / "Мой диск") if x.is_dir()), p))
    return [str(p) for p in cands if p.is_dir()]


def status() -> dict:
    st = _state()
    f = _cloud_file()
    out = {"dir": st.get("dir"), "last_sync": st.get("last_sync"), "suggestions": suggestions(), "cloud": None,
           "local_changed": None, "cloud_changed": None, "error": None}
    if not f:
        return out
    if not f.parent.is_dir():
        out["error"] = "Папка не найдена — облачный клиент запущен?"
        return out
    try:
        meta = _cloud_meta(f)
    except SyncError as e:
        out["error"] = str(e)
        return out
    out["cloud"] = meta and {k: meta.get(k) for k in ("at", "host")}
    out["local_changed"] = content_hash() != st.get("hash")
    out["cloud_changed"] = bool(meta) and meta.get("hash") != st.get("hash")
    return out


def set_dir(path: str | None) -> dict:
    if path:
        p = Path(path).expanduser()
        if not p.is_dir():
            raise SyncError("Такой папки нет")
        path = str(p.resolve())
    if path != _state().get("dir"):
        _save_state(dir=path, hash=None, last_sync=None)  # новая папка — сравниваем заново
    return status()


def _push(f: Path) -> dict:
    h = content_hash()
    meta = {"hash": h, "at": datetime.now().isoformat(timespec="seconds"), "host": socket.gethostname()}
    tmp = f.with_name(f".{SYNC_NAME}.{os.getpid()}.part")
    try:
        with tempfile.TemporaryDirectory(dir=config.TMP_DIR) as t:
            snap = Path(t) / "journal.db"
            src, dst = sqlite3.connect(_db_path()), sqlite3.connect(snap)
            with dst:
                src.backup(dst)
            src.close()
            dst.close()
            with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zf:
                zf.writestr("meta.json", json.dumps(meta))
                zf.write(snap, "data/journal.db")
                for p in _data_files():
                    zf.write(p, f"data/{p.relative_to(config.DATA_DIR).as_posix()}")
        os.replace(tmp, f)  # облако видит уже целый файл
    finally:
        tmp.unlink(missing_ok=True)
    _save_state(hash=h, last_sync=meta["at"])
    return {"action": "pushed", "at": meta["at"]}


def _migrate_copy(path: Path) -> None:
    """Довести копию из облака до схемы этого приложения (или отказать, если она новее)."""
    from alembic import command
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    con = sqlite3.connect(path)
    try:
        row = con.execute("SELECT version_num FROM alembic_version").fetchone()
    except sqlite3.OperationalError:
        row = None
    finally:
        con.close()
    if not row:
        return
    cfg = Config(str(config.ROOT_DIR / "backend" / "alembic.ini"))
    cfg.set_main_option("script_location", str(config.ROOT_DIR / "backend" / "alembic"))
    if ScriptDirectory.from_config(cfg).get_revision(row[0]) is None:
        raise SyncError("Копия в облаке сделана более новой версией приложения — сначала обновите приложение здесь")
    cfg.attributes["url"] = f"sqlite:///{path}"
    command.upgrade(cfg, "head")


def _pull(f: Path) -> dict:
    meta = _cloud_meta(f) or {}
    with tempfile.TemporaryDirectory(dir=config.TMP_DIR) as t:
        root = Path(t).resolve()
        with zipfile.ZipFile(f) as zf:
            for n in zf.namelist():
                if not (root / n).resolve().is_relative_to(root):
                    raise SyncError("Подозрительный путь в архиве из облака")
            zf.extractall(root)
        data = root / "data"
        snap = data / "journal.db"
        if not snap.exists():
            raise SyncError("В облачной копии нет базы")
        _migrate_copy(snap)
        db.engine.dispose()
        src, dst = sqlite3.connect(snap), sqlite3.connect(_db_path())
        with dst:
            src.backup(dst)
        dst.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        src.close()
        dst.close()
        snap.unlink()
        # файлы: удалённое на другом компьютере удаляется и здесь
        incoming = {p.relative_to(data).as_posix(): p for p in data.rglob("*") if p.is_file()}
        for p in _data_files():
            if p.relative_to(config.DATA_DIR).as_posix() not in incoming:
                p.unlink()
        for rel, p in incoming.items():
            target = config.DATA_DIR / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            os.replace(p, target)
    if content_hash() != meta.get("hash"):
        _push(f)  # копию довели до новой схемы — пусть в облаке лежит уже она
    else:
        _save_state(hash=meta["hash"], last_sync=datetime.now().isoformat(timespec="seconds"))
    return {"action": "pulled", "at": meta.get("at"), "host": meta.get("host")}


def sync(mode: str | None = None) -> dict:
    """mode: None — само решить; 'push' — отправить своё; 'pull' — взять из облака (при конфликте)."""
    with _lock:
        f = _cloud_file()
        if not f:
            raise SyncError("Не выбрана папка облака")
        if not f.parent.is_dir():
            raise SyncError("Папка облака не найдена — облачный клиент запущен?")
        config.TMP_DIR.mkdir(parents=True, exist_ok=True)
        meta = _cloud_meta(f)
        if mode == "push" or meta is None:
            return _push(f)
        if mode == "pull":
            return _pull(f)
        known = _state().get("hash")
        here = content_hash()
        if here == meta.get("hash"):
            _save_state(hash=here, last_sync=datetime.now().isoformat(timespec="seconds"))
            return {"action": "none"}
        local_changed, cloud_changed = here != known, meta.get("hash") != known
        if local_changed and cloud_changed:
            raise SyncConflict({k: meta.get(k) for k in ("at", "host")})
        return _push(f) if local_changed else _pull(f)
