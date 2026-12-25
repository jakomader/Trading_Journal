"""Возможности из журнала Notion: статусы, R-ввод, движения средств, копии, справочники, импорт CSV Notion."""

from __future__ import annotations

from datetime import datetime

import pytest
from app import calc

from tests.test_api import make_account, trade

S = calc.CalcSettings(initial_deposit=10_000)


def t(i, when, **kw):
    base = dict(id=i, entry_at=when, currency="USD", fx_rate=1.0, risk_pct=0.01, pnl=0.0)
    base.update(kw)
    return calc.TradeIn(**base)


def test_result_in_r_uses_risk_of_balance():
    rows = calc.compute_ledger(
        [t(1, datetime(2026, 1, 5), result_r=2.0), t(2, datetime(2026, 1, 6), result_r=-1.0)], S
    )
    assert rows[0].net_base == 200 and rows[0].r == 2.0
    assert rows[1].risk_base == pytest.approx(102) and rows[1].net_base == pytest.approx(-102)


def test_open_and_missed_are_not_in_ledger():
    items = [
        t(1, datetime(2026, 1, 5), pnl=100),
        t(2, datetime(2026, 1, 6), pnl=50, status="open"),
        t(3, datetime(2026, 1, 7), result_r=3.0, status="missed"),
    ]
    rows = calc.compute_ledger(items, S)
    assert [r.id for r in rows] == [1]
    o = calc.others_summary([x for x in items if x.status != "closed"], rows, S)
    assert o["open_trades"] == 1 and o["missed_trades"] == 1 and o["missed_r"] == 3.0


def test_cash_flows_change_deposit_but_not_drawdown():
    s = calc.CalcSettings(initial_deposit=10_000, cash_flows=((datetime(2026, 1, 6), -5_000),))
    rows = calc.compute_ledger(
        [t(1, datetime(2026, 1, 5), pnl=1000), t(2, datetime(2026, 1, 7), pnl=100)], s
    )
    assert rows[1].deposit_before == 6_000
    assert rows[1].risk_base == 60
    assert rows[1].drawdown == 0  # вывод денег - не просадка
    m = calc.summary(rows, s)
    assert m["total_pnl"] == 1100 and m["current_balance"] == 6_100 and m["withdrawals"] == 5_000
    assert m["max_drawdown"] == 0
    week = calc.period_table("week", rows, s)[0]
    assert (
        week["start_balance"] == 10_000 and week["end_balance"] == 6_100 and week["flows"] == -5_000
    )


def test_combined_view_keeps_r_trade_pnl_of_own_account():
    rub = calc.compute_ledger(
        [t(1, datetime(2026, 1, 5), currency="RUB", result_r=2.0, risk_pct=0.02)],
        calc.CalcSettings(initial_deposit=100_000),
    )
    usd = calc.compute_ledger(
        [t(2, datetime(2026, 1, 6), result_r=1.0, risk_pct=0.01)],
        calc.CalcSettings(initial_deposit=10_000),
    )
    combined = calc.combine_ledgers([(rub[0], 1.0), (usd[0], 90.0)], 100_000 + 900_000, S)
    assert combined[0].net_base == pytest.approx(4_000) and combined[0].r == 2.0
    assert combined[1].net_base == pytest.approx(100 * 90) and combined[1].r == 1.0


def test_duration_and_breakdowns():
    rows = calc.compute_ledger(
        [
            t(
                1,
                datetime(2026, 1, 5, 10),
                exit_at=datetime(2026, 1, 5, 12),
                pnl=10,
                timeframe="H1",
                executions=("FVG", "SNR"),
            ),
            t(
                2,
                datetime(2026, 1, 6, 10),
                exit_at=datetime(2026, 1, 6, 11),
                pnl=-5,
                timeframe="H4",
                executions=("FVG",),
            ),
        ],
        S,
    )
    m = calc.summary(rows, S)
    assert m["avg_duration_min"] == 90
    ex = {g["key"]: g for g in calc.breakdown_by(rows, "execution")}
    assert ex["FVG"]["trades"] == 2 and ex["SNR"]["trades"] == 1
    assert {g["key"] for g in calc.breakdown_by(rows, "timeframe")} == {"H1", "H4"}


def test_api_status_r_attrs_copy_and_cash_flows(client):
    a = make_account(client, name="FTMO", base_currency="USD", initial_deposit=10_000)
    b = make_account(client, name="Личный", base_currency="USD", initial_deposit=5_000)
    attrs = client.get("/api/attrs").json()
    assert "H4" in [x["name"] for x in attrs["timeframe"]] and "FVG" in [
        x["name"] for x in attrs["execution"]
    ]
    r = trade(
        client,
        a["id"],
        datetime(2026, 1, 5, 10),
        0,
        currency="USD",
        risk_pct=0.01,
        result_r=2.5,
        timeframe="H4",
        style="Свинг",
        executions=["FVG", "Новая модель"],
        exit_at="2026-01-05T14:30:00",
        review_html="<h2>Идея</h2><p>Снятие ликвидности</p>",
    ).json()
    assert r["calc"]["net_base"] == 250 and r["calc"]["r"] == 2.5
    assert (
        r["executions"] == ["FVG", "Новая модель"] and r["duration_min"] == 270 and r["review_html"]
    )
    missed = trade(
        client, a["id"], datetime(2026, 1, 6), 0, currency="USD", status="missed", result_r=3
    ).json()
    assert missed["calc"] is None
    lst = client.get("/api/trades", params={"account_id": a["id"]}).json()
    assert lst["total"] == 2 and any(x.get("potential_r") == 3 for x in lst["items"])
    s = client.get("/api/stats/summary", params={"account_id": a["id"]}).json()
    assert s["trades"] == 1 and s["missed_trades"] == 1 and s["missed_r"] == 3
    only_missed = client.get(
        "/api/trades", params={"account_id": a["id"], "outcome": "missed"}
    ).json()
    assert only_missed["total"] == 1

    cp = client.post(f"/api/trades/{r['id']}/copy", json={"account_ids": [b["id"]]}).json()
    copy = client.get(f"/api/trades/{cp['created'][0]}").json()
    assert (
        copy["parent_id"] == r["id"]
        and copy["calc"]["r"] == 2.5
        and copy["calc"]["net_base"] == pytest.approx(125)
    )
    combined = client.get("/api/stats/summary", params={"currency": "USD"}).json()
    no_copies = client.get(
        "/api/stats/summary", params={"currency": "USD", "copies": "exclude"}
    ).json()
    assert combined["trades"] == 2 and no_copies["trades"] == 1

    f = client.post(
        f"/api/accounts/{a['id']}/cashflows",
        json={
            "at": "2026-01-10T12:00:00",
            "amount": 1000,
            "kind": "payout",
            "comment": "1-я выплата",
        },
    )
    assert f.status_code == 201 and f.json()["amount"] == -1000
    acc = next(x for x in client.get("/api/accounts").json() if x["id"] == a["id"])
    assert acc["balance"] == 10_000 + 250 - 1000 and acc["payouts"] == 1000 and acc["pnl"] == 250
    assert (
        client.put(
            f"/api/accounts/{a['id']}",
            json={"name": "FTMO", "initial_deposit": 10_000, "status": "waiting_payment"},
        ).json()["status"]
        == "waiting_payment"
    )


def test_notes_bias_popularity_and_favorites(client):
    a = make_account(client)
    tr = trade(client, a["id"], datetime(2026, 2, 3, 9), 100).json()
    inst = tr["instrument"]
    n = client.post(
        "/api/notes",
        json={
            "type": "plan_day",
            "title": "План",
            "period_start": "2026-02-03",
            "bias": "bullish",
            "instrument_id": inst["id"],
            "trade_ids": [tr["id"]],
        },
    ).json()
    assert n["bias"] == "bullish" and n["instrument"]["symbol"] == "SBER" and n["popularity"] == 1
    assert n["last_used"].startswith("2026-02-03")
    client.put(
        f"/api/notes/{n['id']}", json={"type": "plan_day", "title": "План", "archived": True}
    )
    assert client.get("/api/notes").json() == []
    assert len(client.get("/api/notes", params={"archived": True}).json()) == 1
    fav = client.post(f"/api/instruments/{inst['id']}/favorite").json()
    assert fav["favorite"] is True
    tpl = client.get("/api/templates").json()
    assert "TDA" in tpl["plan_day"] and "Идея" in tpl["trade"]


def test_csv_import_notion_journal_export(client):
    make_account(client, name="FTMO 10K", base_currency="USD", initial_deposit=10_000)
    acc = make_account(client, name="Основной", base_currency="USD", initial_deposit=1_000)
    csv_text = (
        "Trades,Start - End Date,Account,Pair,Direction,Result,RR/PnL,Risk,Entry TF,Trading Style,Execution\n"
        '"Trade 1","January 6, 2026 → January 8, 2026","FTMO 10K (https://www.notion.so/FTMO-25f5)",'
        '"EURUSD (https://www.notion.so/EURUSD-d47)","Long (https://www.notion.so/Long-649)",Lose,-1,1%,'
        '"H4 (https://www.notion.so/H4-183)","Swing (https://www.notion.so/Swing-309)",'
        '"FVG (https://www.notion.so/FVG-265), SNR (https://www.notion.so/SNR-17d)"\n'
        '"Trade 2","January 9, 2026 10:00 AM",FTMO 10K,EURUSD,Short,Win,$300,1%,H1,Intraday,IDM\n'
        '"Trade 3","January 12, 2026",FTMO 10K,GBPUSD,Long,Missed,2.5,1%,,,\n'
        '"Trade 4","January 13, 2026",Чужой счёт,GBPUSD,Long,Win,1,1%,,,\n'
    )
    prev = client.post(
        "/api/import/csv/preview", files={"file": ("n.csv", csv_text.encode(), "text/csv")}
    ).json()
    m = prev["suggested"]
    assert (
        m["entry_at"] == "Start - End Date" and m["rr_pnl"] == "RR/PnL" and m["result"] == "Result"
    )
    assert (
        m["account"] == "Account"
        and m["timeframe"] == "Entry TF"
        and m["executions"] == "Execution"
    )
    body = {
        "token": prev["token"],
        "account_id": acc["id"],
        "mapping": m,
        "options": {"default_currency": "USD"},
    }
    dry = client.post("/api/import/csv/dry-run", json=body).json()
    assert dry["valid"] == 3 and "Чужой счёт" in dry["errors"][0]["errors"][0]
    rep = client.post("/api/import/csv/commit", json=body).json()
    assert rep["imported"] == 3
    ftmo = next(x for x in client.get("/api/accounts").json() if x["name"] == "FTMO 10K")
    items = client.get("/api/trades", params={"account_id": ftmo["id"], "order": "asc"}).json()[
        "items"
    ]
    first, second, third = items
    assert (
        first["result_r"] == -1
        and first["exit_at"].startswith("2026-01-08")
        and first["timeframe"] == "H4"
    )
    assert (
        set(first["executions"]) == {"FVG", "SNR"}
        and first["style"] == "Swing"
        and first["calc"]["net_base"] == -100
    )
    assert second["pnl"] == 300 and second["direction"] == "short"
    assert third["status"] == "missed"


def test_copy_keeps_take_profit_and_respects_limits(client):
    a, b, c = (
        make_account(client, name=n, initial_deposit=100_000)
        for n in ("Исходный", "Свободный", "Заблокирован")
    )
    today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    base = dict(
        instrument="SBER",
        direction="long",
        currency="RUB",
        risk_pct=0.01,
        entry_price=100,
        stop_loss=90,
        take_profit=130,
    )

    def add(acc, minute, **kw):
        r = client.post(
            "/api/trades",
            json={
                **base,
                "account_id": acc["id"],
                "entry_at": today.replace(minute=minute).isoformat(),
                **kw,
            },
        )
        assert r.status_code == 201, r.text
        return r.json()

    add(c, 1, pnl=-20_000)
    src, missed = add(a, 2, pnl=1_000), add(a, 3, status="missed", result_r=2)
    r = client.post(f"/api/trades/{src['id']}/copy", json={"account_ids": [b["id"], c["id"]]})
    assert r.status_code == 423 and "Заблокирован" in r.json()["detail"]["message"]
    assert (
        client.get("/api/trades", params={"account_id": b["id"]}).json()["total"] == 0
    )  # не скопировано никуда
    ok = client.post(f"/api/trades/{src['id']}/copy", json={"account_ids": [b["id"]]})
    assert client.get(f"/api/trades/{ok.json()['created'][0]}").json()["take_profit"] == 130
    assert (
        client.post(f"/api/trades/{missed['id']}/copy", json={"account_ids": [c["id"]]}).status_code
        == 201
    )
