"""Рынок и дисциплина: MAE/MFE, живые цены (ISS Мосбиржи подменён), статистика дисциплины, удаление сделки без следов."""

from __future__ import annotations

import io
from datetime import UTC, datetime

import pytest
from app.services import market

from tests.test_api import make_account, trade

UTC = UTC


def test_excursion():
    cs = [
        market.Candle(0, 100, 104, 99, 103),
        market.Candle(60, 103, 110, 95, 108),
        market.Candle(120, 108, 120, 80, 90),
    ]
    entry, exit_ = datetime.fromtimestamp(10, UTC), datetime.fromtimestamp(100, UTC)
    assert market.excursion(cs, entry, exit_, 100, "long", 60) == (5, 10)
    assert market.excursion(cs, entry, exit_, 100, "short", 60) == (10, 5)


def test_live_prices(client, monkeypatch):
    calls = []

    def fake_last(secid):
        calls.append(secid)
        return 338.0, datetime(2026, 10, 4, 10, tzinfo=UTC)

    monkeypatch.setattr(market, "_moex_last", fake_last)
    market._price_cache.clear()
    acc = make_account(client)
    inst = client.post("/api/instruments", json={"symbol": "SBER", "exchange": "MOEX"}).json()
    r = trade(
        client,
        acc["id"],
        datetime(2026, 10, 3, 10),
        0,
        instrument_id=inst["id"],
        direction="short",
        status="open",
        entry_price=340,
        volume=10,
        stop_loss=342,
    )
    assert r.status_code == 201, r.text
    live = client.get("/api/market/live").json()["items"][0]
    assert (
        live["price"] == 338
        and live["unrealized"] == pytest.approx(20)
        and live["r"] == pytest.approx(1)
    )
    client.get("/api/market/live")
    assert calls == ["SBER"]  # цена кэшируется на 40 секунд


def test_discipline_stats(client):
    acc = make_account(client)
    assert client.post("/api/tags", json={"name": "FOMO", "kind": "mistake"}).status_code == 201
    day = datetime(2026, 3, 2, 10)
    for i, (pnl, tags, cl) in enumerate(
        [
            (1000, [], {"Стоп до входа": True}),
            (1000, [], None),
            (-500, ["FOMO"], {"Стоп до входа": False}),
            (100, ["FOMO"], None),
        ]
    ):
        r = trade(
            client,
            acc["id"],
            day.replace(hour=10 + i),
            pnl,
            tags=tags,
            checklist=cl,
            stop_loss=90,
            entry_price=100,
            exit_price=110,
            exit_at=day.replace(hour=10 + i, minute=30).isoformat(),
        )
        assert r.status_code == 201, r.text
    from app import db
    from app.models import Trade

    with db.SessionLocal() as s:
        for t in s.query(Trade):
            t.mae, t.mfe = 5.0, 15.0
        s.commit()
    d = client.get("/api/stats/discipline", params={"account_id": acc["id"]}).json()
    fomo = d["mistakes"]["items"][0]
    assert (
        fomo["tag"] == "FOMO"
        and fomo["trades"] == 2
        and fomo["cost"] == pytest.approx((1000 - (-200)) * 2)
    )
    assert d["checklist"]["trades"] == 2 and d["checklist"]["discipline"] == 0.5
    assert d["checklist"]["rules"][0]["rule"] == "Стоп до входа"
    ex = d["excursions"]
    assert ex["with_stop"] == 4 and ex["win_mae_r"] == 0.5 and ex["win_mfe_r"] == 1.5
    assert ex["capture"] == pytest.approx(10 / 15)


def test_deleted_trade_is_gone(client):
    from app import config
    from PIL import Image

    acc = make_account(client)
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), "red").save(buf, "PNG")
    up = client.post(
        "/api/media/upload", files={"files": ("shot.png", buf.getvalue(), "image/png")}
    ).json()[0]
    t = trade(
        client,
        acc["id"],
        datetime(2026, 10, 2, 10),
        500,
        review_html=f'<p><img src="{up["url"]}"></p>',
    ).json()
    path = config.MEDIA_DIR / up["url"].removeprefix("/media/")
    assert path.exists()
    assert client.post("/api/backup").status_code == 201

    r = client.delete(f"/api/trades/{t['id']}")
    assert (
        r.status_code == 200 and r.json()["backups"] == 1
    )  # предупреждение: сделка осталась в бэкапе
    assert not path.exists()  # картинка разбора удалена с диска
    assert client.get(f"/api/trades/{t['id']}").status_code == 404


def test_delete_backup(client):
    name = client.post("/api/backup").json()["name"]
    assert client.delete(f"/api/backup/{name}").status_code == 204
    assert client.get("/api/backup").json() == []
    assert (
        client.delete("/api/backup/journal.db").status_code == 404
    )  # только файлы backup_* в папке бэкапов
