"""Бэктесты: R из цен или вручную, комиссия в R, симуляция счёта, статистика, удаление без следов."""
from __future__ import annotations

import io

import pytest
from PIL import Image

from app import config


def test_backtest_flow(client):
    bt = client.post("/api/backtests", json={"name": "Пробой ADR", "instrument": "BTCUSDT", "timeframe": "15m",
                                             "start_balance": 10000, "risk_pct": 0.01, "fee_r": 0.05}).json()
    u = f"/api/backtests/{bt['id']}"
    # лонг по ценам: вход 100, стоп 90, выход 120 → +2R; шорт: вход 100, стоп 105, выход 110 → −2R
    a = client.post(f"{u}/trades", json={"at": "2026-01-05T10:00", "entry": 100, "stop": 90, "take": 130, "exit": 120}).json()
    assert a["r"] == 2 and a["net_r"] == pytest.approx(1.95) and a["planned_rr"] == 3
    s = client.post(f"{u}/trades", json={"at": "2026-01-06T11:00", "direction": "short", "entry": 100, "stop": 105, "exit": 110}).json()
    assert s["r"] == -2
    assert client.post(f"{u}/trades", json={"at": "2026-01-07T10:00", "entry": 100, "stop": 110, "exit": 120}).status_code == 422
    assert client.post(f"{u}/trades", json={"at": "2026-01-07T10:00"}).status_code == 422
    for i, r in enumerate([1, -1, 3, 0, -1, 2, -1, 1.5, -1, 2]):
        client.post(f"{u}/trades", json={"at": f"2026-02-{i + 1:02d}T09:30", "r": r, "tags": ["по плану"] if r > 0 else []})

    d = client.get(u).json()
    st = d["stats"]
    h = st["headline"]
    assert h["trades"] == 12 and h["be"] == 1  # 0 − 0,05 комиссии = безубыток
    assert h["sum_r"] == pytest.approx(2 - 2 + 1 - 1 + 3 + 0 - 1 + 2 - 1 + 1.5 - 1 + 2 - 12 * 0.05)
    assert h["win_rate"] == pytest.approx(6 / 11)
    assert st["account"]["final"] == pytest.approx(10000 + h["sum_r"] * 100)  # без реинвестирования риск — 1% от старта
    assert st["monte_carlo"]["dd_95"] <= st["monte_carlo"]["dd_median"] <= 0
    assert {x["name"] for x in st["direction"]} == {"Лонг", "Шорт"}
    assert st["tags"][0]["name"] == "по плану" and len(st["curve"]) == 12 and st["hours"]
    assert client.get("/api/backtests").json()[0]["stats"]["trades"] == 12

    buf = io.BytesIO()
    Image.new("RGB", (40, 30), "blue").save(buf, "PNG")
    img = client.post(f"{u}/trades/{a['id']}/image", files={"file": ("s.png", buf.getvalue(), "image/png")}).json()
    path = config.MEDIA_DIR / img["image_url"].removeprefix("/media/")
    assert path.exists()
    assert client.delete(u).status_code == 204
    assert not path.exists() and client.get("/api/backtests").json() == []
