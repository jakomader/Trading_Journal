"""Отчёты периодов, полка, карточки, R-статистика, поиск, безубыток и обновления, версии правил сетапа."""

from __future__ import annotations

from datetime import datetime

import pytest

from tests.test_api import make_account, trade


def _seed(client):
    acc = make_account(client, initial_deposit=100_000)
    # риск 1% ≈ 1000 ₽: +2R, −1R, +1R, −1,5R (ушли за стоп), 0
    for d, pnl in [
        (datetime(2026, 7, 6, 10), 2000),
        (datetime(2026, 7, 7, 10), -1000),
        (datetime(2026, 8, 3, 10), 1000),
        (datetime(2026, 8, 4, 10), -1500),
        (datetime(2026, 9, 1, 10), 0),
    ]:
        r = trade(client, acc["id"], d, pnl, risk_pct=0.01, tags=["тренд"])
        assert r.status_code == 201, r.text
    return acc


def test_r_stats_and_reports(client):
    acc = _seed(client)
    s = client.get("/api/stats/r", params={"account_id": acc["id"]}).json()
    h = s["headline"]
    assert h["trades"] == 5 and h["sum_r"] == pytest.approx(0.5, abs=0.05)
    assert h["win_rate"] == 0.5 and h["overrun"] == 1
    assert h["breakeven_win_rate"] == pytest.approx(1.25 / (1.5 + 1.25), abs=0.03)
    assert s["distribution"]["losses"][-1]["count"] == 1

    shelf = client.get("/api/reports/shelf", params={"account_id": acc["id"]}).json()
    q3 = next(q for y in shelf["years"] for q in y["quarters"] if q["start"] == "2026-07-01")
    assert (
        q3["trades"] == 5
        and len(q3["months"]) == 3
        and q3["path"][-1] == pytest.approx(0.5, abs=0.05)
    )

    rep = client.get("/api/reports/month/2026-08-15", params={"account_id": acc["id"]}).json()
    assert (
        rep["start"] == "2026-08-01"
        and rep["current"]["trades"] == 2
        and rep["previous"]["trades"] == 2
    )
    assert (
        client.put(
            "/api/reports/month/2026-08-01", json={"html": "<p>Не двигать стоп</p>"}
        ).status_code
        == 200
    )
    assert (
        client.get("/api/reports/month/2026-08-01").json()["conclusions_html"]
        == "<p>Не двигать стоп</p>"
    )
    assert len(client.get("/api/reports/days", params={"year": 2026}).json()["days"]) == 5

    card = client.get("/api/cards/day/2026-08-04").json()
    assert len(card["trades"]) == 1 and card["pnl_auto"] == -1500
    tid = str(card["trades"][0]["id"])
    assert (
        client.put(
            "/api/cards/day/2026-08-04",
            json={
                "data": {"process_grade": "C", "errors": "передвинул стоп"},
                "trade_grades": {tid: "D"},
            },
        ).status_code
        == 200
    )
    assert (
        client.get("/api/reports/month/2026-08-01").json()["card_errors"][0]["text"]
        == "передвинул стоп"
    )
    found = client.get("/api/search/all", params={"q": "передвинул"}).json()["items"]
    assert found and found[0]["type"] == "card"
    assert (
        client.get("/api/search/all", params={"q": "двигать стоп"}).json()["items"][0]["type"]
        == "report"
    )


def test_breakeven_updates_and_setup_versions(client):
    acc = make_account(client)
    client.post("/api/setups", json={"name": "Пробой"})
    sid = client.get("/api/setups").json()[0]["id"]
    client.put(
        f"/api/setups/{sid}",
        json={"name": "Пробой", "rules": ["Объём"], "manage_rules": ["Не двигать стоп"]},
    )
    t = trade(
        client,
        acc["id"],
        datetime(2026, 10, 1, 10),
        0,
        setup="Пробой",
        status="open",
        entry_price=100,
        stop_loss=95,
        take_profit=115,
        checklist={"Объём": False},
        checklist_reasons={"Объём": "вошёл раньше"},
    ).json()
    assert (
        t["setup_version"] == 1
        and t["planned_rr"] == 3
        and t["checklist_reasons"] == {"Объём": "вошёл раньше"}
    )
    assert (
        client.get("/api/stats/summary", params={"account_id": acc["id"]}).json()["open_risk"] > 0
    )
    t = client.post(f"/api/trades/{t['id']}/breakeven").json()
    assert t["breakeven_at"] is not None and t["stop_loss"] == 95  # исходный стоп остаётся для R
    assert (
        client.get("/api/stats/summary", params={"account_id": acc["id"]}).json()["open_risk"] == 0
    )
    t = client.post(f"/api/trades/{t['id']}/updates", json={"text": "Перенёс стоп, жду 110"}).json()
    assert t["updates"][0]["text"] == "Перенёс стоп, жду 110"
    assert client.delete(f"/api/trades/updates/{t['updates'][0]['id']}").status_code == 204

    client.put(
        f"/api/setups/{sid}",
        json={"name": "Пробой", "rules": ["Объём", "Ретест"], "manage_rules": ["Не двигать стоп"]},
    )
    st = client.get("/api/setups").json()[0]
    assert st["version"] == 2 and st["history"][0]["rules"] == ["Объём"]
    assert client.get(f"/api/trades/{t['id']}").json()["setup_version"] == 1

    body = {
        k: t[k]
        for k in (
            "account_id",
            "entry_at",
            "direction",
            "currency",
            "risk_pct",
            "pnl",
            "commission",
            "status",
        )
    }
    body.update(
        instrument_id=t["instrument"]["id"],
        entry_price=100,
        stop_loss=95,
        best_price=112,
        worst_price=97,
        setup="Пробой",
    )
    t2 = client.put(f"/api/trades/{t['id']}", json=body).json()
    assert (
        t2["mfe"] == 12 and t2["mae"] == 3 and t2["best_price"] == 112 and t2["worst_price"] == 97
    )
    assert t2["setup_version"] == 1


def test_prop_rules_and_reconcile(client):
    acc = make_account(client, initial_deposit=10_000)
    r = client.put(
        f"/api/accounts/{acc['id']}",
        json={
            "name": acc["name"],
            "initial_deposit": 10_000,
            "prop_max_loss": 0.1,
            "prop_max_loss_kind": "trailing",
            "prop_target": 0.08,
            "prop_min_days": 4,
            "prop_daily_loss": 0.05,
            "prop_tz": "Europe/Prague",
            "prop_day_start": 0,
        },
    )
    assert r.status_code == 200, r.text
    trade(client, acc["id"], datetime(2026, 9, 1, 10), 600, risk_pct=0.01)
    trade(client, acc["id"], datetime(2026, 9, 2, 10), -200, risk_pct=0.01)
    p = client.get("/api/accounts").json()[0]["prop"]
    assert (
        p["max_loss"]["high"] == 10_600
        and p["max_loss"]["floor"] == 9_600
        and p["max_loss"]["room"] == 800
    )
    assert p["target"]["made"] == 400 and p["days"]["done"] == 2
    assert "daily" in p

    assert (
        client.post(
            f"/api/accounts/{acc['id']}/reconcile", json={"balance": 10_350, "comment": "комиссии"}
        ).json()["diff"]
        == -50
    )
    a = client.get("/api/accounts").json()[0]
    assert a["balance"] == 10_350 and a["corrections"] == -50


def test_plan_stats(client):
    acc = make_account(client)
    t1 = trade(client, acc["id"], datetime(2026, 9, 1, 10), 1500, direction="long").json()
    t2 = trade(client, acc["id"], datetime(2026, 9, 1, 12), -1500, direction="short").json()
    n = client.post(
        "/api/notes",
        json={
            "type": "plan_day",
            "title": "План",
            "bias": "bullish",
            "trade_ids": [t1["id"], t2["id"]],
            "period_start": "2026-09-01",
        },
    ).json()
    plan = client.get(f"/api/notes/{n['id']}").json()["plan"]
    assert (
        plan["with"]["trades"] == 1 and plan["against"]["trades"] == 1 and plan["with"]["sum_r"] > 0
    )


def test_share_without_money(client):
    acc = make_account(client, initial_deposit=123_456)
    t = trade(
        client,
        acc["id"],
        datetime(2026, 9, 1, 10),
        2469.12,
        risk_pct=0.01,
        comment="вход от уровня",
    ).json()
    r = client.get("/api/share/trades", params={"account_id": acc["id"]})
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    doc = r.text
    assert "+2.00 R" in doc and "вход от уровня" in doc
    assert (
        "2469" not in doc and "123" not in doc.split("<tbody>")[1] and acc["name"] not in doc
    )  # без денег и названия счёта
    one = client.get("/api/share/trades", params={"ids": str(t["id"])}).text
    assert "<h1>Сделка</h1>" in one
