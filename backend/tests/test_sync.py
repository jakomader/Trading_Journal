"""Синхронизация через папку облака: отправить, забрать, конфликт; удалённое уходит и на другом компьютере."""
from __future__ import annotations

import io
import shutil

from PIL import Image

from app import config
from app.services import sync as sync_svc


def _wallet(client, name):
    return client.post("/api/fin/wallets", json={"name": name, "initial_balance": 100, "opened_at": "2026-01-01"}).json()


def _names(client):
    return sorted(w["name"] for w in client.get("/api/fin/wallets").json())


def test_sync_roundtrip(client, tmp_path):
    cloud = tmp_path / "MEGA"
    cloud.mkdir()
    assert client.post("/api/sync", json={}).status_code == 422  # папка не выбрана
    assert client.put("/api/sync", json={"dir": str(cloud)}).json()["dir"] == str(cloud.resolve())
    zip_ = cloud / sync_svc.SYNC_NAME

    # «другой компьютер»: кошелёк и цель с фото
    _wallet(client, "Карта")
    wish = client.post("/api/fin/wishes", json={"name": "Porsche", "price": 1000}).json()
    buf = io.BytesIO()
    Image.new("RGB", (40, 30), "red").save(buf, "PNG")
    wish = client.post(f"/api/fin/wishes/{wish['id']}/photo", files={"file": ("p.png", buf.getvalue(), "image/png")}).json()
    photo = config.MEDIA_DIR / wish["photo_url"].removeprefix("/media/")
    assert client.post("/api/sync", json={}).json()["action"] == "pushed"
    assert client.post("/api/sync", json={}).json()["action"] == "none"
    full = tmp_path / "full.zip"
    shutil.copy(zip_, full)

    # здесь всё удалили и отправили
    client.delete(f"/api/fin/wishes/{wish['id']}")
    for w in client.get("/api/fin/wallets").json():
        client.delete(f"/api/fin/wallets/{w['id']}")
    assert not photo.exists() and _names(client) == []
    assert client.post("/api/sync", json={}).json()["action"] == "pushed"
    empty = tmp_path / "empty.zip"
    shutil.copy(zip_, empty)

    # в облаке появилась копия с другого компьютера — забираем
    shutil.copy(full, zip_)
    st = client.get("/api/sync").json()
    assert st["cloud_changed"] and not st["local_changed"]
    assert client.post("/api/sync", json={}).json()["action"] == "pulled"
    assert _names(client) == ["Карта"] and photo.exists()
    assert client.get("/api/fin/wishes").json()[0]["photo_url"] == wish["photo_url"]

    # правка и здесь, и там — конфликт, выбираем облако: местное и фото исчезают
    _wallet(client, "Наличные")
    shutil.copy(empty, zip_)
    r = client.post("/api/sync", json={})
    assert r.status_code == 409 and r.json()["detail"]["cloud"]["host"]
    assert client.post("/api/sync", json={"mode": "pull"}).json()["action"] == "pulled"
    assert _names(client) == [] and not photo.exists()
