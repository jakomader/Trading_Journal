"""Интеграционные тесты API (сеть отключена, своя БД на каждый тест)."""

from __future__ import annotations

import io
import zipfile
from datetime import date, datetime, timedelta

import pytest
from app.config import SAMPLE_XLSX
from app.services import media as media_svc
from PIL import Image


def make_account(client, **kw):
    data = {
        "name": kw.pop("name", "Основной"),
        "base_currency": "RUB",
        "initial_deposit": 100_000,
        **kw,
    }
    r = client.post("/api/accounts", json=data)
    assert r.status_code == 201, r.text
    return r.json()


def trade(client, account_id, when: datetime, pnl: float, **kw):
    data = {
        "account_id": account_id,
        "entry_at": when.isoformat(),
        "instrument": kw.pop("instrument", "SBER"),
        "direction": "long",
        "grade": "A",
        "risk_pct": 0.015,
        "pnl": pnl,
        "currency": "RUB",
        **kw,
    }
    return client.post("/api/trades", json=data)


def test_create_and_list_trade(client):
    acc = make_account(client)
    r = trade(
        client,
        acc["id"],
        datetime(2026, 1, 5, 10),
        1500,
        commission=100,
        setup="Пробой",
        tags=["тренд"],
    )
    assert r.status_code == 201, r.text
    t = r.json()
    assert t["calc"]["net_base"] == 1400
    assert t["calc"]["r"] == pytest.approx(1400 / 1500)
    assert t["setup"] == "Пробой" and t["tags"] == ["тренд"]
    lst = client.get("/api/trades", params={"account_id": acc["id"]}).json()
    assert lst["total"] == 1 and lst["currency"] == "RUB"
    s = client.get("/api/stats/summary", params={"account_id": acc["id"]}).json()
    assert s["current_balance"] == 101_400 and s["win_rate"] == 1


def test_grade_c_rejected(client):
    acc = make_account(client)
    r = trade(client, acc["id"], datetime(2026, 1, 5), 100, grade="C")
    assert r.status_code == 422
    assert "Оценка C запрещена" in r.text


def test_risk_mismatch_warning(client):
    acc = make_account(client)
    t = trade(client, acc["id"], datetime(2026, 1, 5), 100, grade="A+", risk_pct=0.01).json()
    assert t["risk_mismatch"] and any("не соответствует оценке" in w for w in t["warnings"])


def test_usd_trade_without_cbr_uses_default_rate(client):
    acc = make_account(client)
    t = trade(client, acc["id"], datetime(2026, 1, 5), 10, currency="USD").json()
    assert t["fx_source"] == "default" and t["fx_rate"] == 84
    assert any("недоступен" in w for w in t["warnings"])
    t2 = trade(
        client, acc["id"], datetime(2026, 1, 6), 10, currency="USDT", fx_rate_manual=90
    ).json()
    assert t2["fx_rate"] == 90 and t2["fx_source"] == "manual"


def test_usdt_account_converts_rub_trade(client):
    acc = make_account(client, name="Крипта", base_currency="USDT", initial_deposit=5000)
    t = trade(
        client,
        acc["id"],
        datetime(2026, 1, 5),
        900,
        currency="RUB",
        fx_rate_manual=90,
        risk_pct=0.01,
    ).json()
    assert t["calc"]["net_base"] == pytest.approx(10)
    t2 = trade(client, acc["id"], datetime(2026, 1, 6), 50, currency="USD", risk_pct=0.01).json()
    assert t2["fx_rate"] == 1 and t2["fx_source"] == "fixed"


def test_limit_blocks_new_trade_today(client):
    acc = make_account(client)
    now = datetime.now().replace(second=0, microsecond=0)
    earlier = max(
        now - timedelta(minutes=5), now.replace(hour=0, minute=0)
    )  # сразу после полуночи - не во вчера
    assert trade(client, acc["id"], earlier, -3500).status_code == 201
    st = client.get("/api/limits/status", params={"account_id": acc["id"]}).json()
    assert st["status"] == "stop" and "день" in st["message"]
    r = trade(client, acc["id"], now, 100)
    assert r.status_code == 423
    assert "запрещены" in r.json()["detail"]["message"]
    chk = client.get(
        "/api/trades/check", params={"account_id": acc["id"], "entry_at": now.isoformat()}
    ).json()
    assert chk["blocked"]


def test_backdated_trade_marked_as_violation(client):
    acc = make_account(client)
    day = datetime(2025, 3, 3, 10)
    trade(client, acc["id"], day, -3500)
    r = trade(client, acc["id"], day + timedelta(hours=2), 500)
    assert r.status_code == 201
    t = r.json()
    assert t["calc"]["violation"] and any("нарушение" in w for w in t["warnings"])
    hist = client.get("/api/limits/history", params={"account_id": acc["id"]}).json()["accounts"][0]
    assert len(hist["days"]) == 1 and len(hist["violating_trades"]) == 1


@pytest.fixture
def imported(client):
    with open(SAMPLE_XLSX, "rb") as fh:
        prev = client.post("/api/import/excel/preview", files={"file": ("j.xlsx", fh)}).json()
    assert prev["valid"] == 113 and prev["errors"] == 0
    assert prev["params"]["initial_deposit"] == 420000
    assert "instrument" in prev["columns"] and "Чистый P&L, ₽" in prev["ignored_columns"]
    rep = client.post(
        "/api/import/excel/commit",
        json={"token": prev["token"], "apply_settings": True, "account_name": "Excel"},
    ).json()
    return rep


def test_excel_import_matches_workbook(client, imported):
    assert imported["imported"] == 113 and imported["created_account"]
    s = client.get("/api/stats/summary", params={"account_id": imported["account_id"]}).json()
    assert s["current_balance"] == pytest.approx(809140.92)
    assert s["win_rate"] == pytest.approx(59 / 113)
    assert s["profit_factor"] == pytest.approx(1.75930065987235)
    assert s["max_drawdown"] == pytest.approx(-0.100727042972956)
    assert s["days_limit_exceeded"] == 4
    weeks = client.get(
        "/api/stats/periods/week", params={"account_id": imported["account_id"]}
    ).json()["items"]
    assert len(weeks) == 42


def test_excel_reimport_skips_duplicates(client, imported):
    with open(SAMPLE_XLSX, "rb") as fh:
        prev = client.post(
            "/api/import/excel/preview",
            params={"account_id": imported["account_id"]},
            files={"file": ("j.xlsx", fh)},
        ).json()
    assert prev["duplicates"] == 113
    rep = client.post(
        "/api/import/excel/commit",
        json={"token": prev["token"], "account_id": imported["account_id"]},
    ).json()
    assert rep["imported"] == 0 and rep["duplicates_skipped"] == 113


def test_exports(client, imported):
    p = {"account_id": imported["account_id"]}
    x = client.get("/api/export/xlsx", params=p)
    assert x.status_code == 200
    import openpyxl

    wb = openpyxl.load_workbook(io.BytesIO(x.content))
    assert {
        "Дашборд",
        "Журнал сделок",
        "День",
        "Неделя",
        "Месяц",
        "Квартал",
        "Год",
        "Лимиты",
    } <= set(wb.sheetnames)
    assert wb["Журнал сделок"].max_row == 114
    c = client.get("/api/export/csv", params=p)
    assert c.content.startswith(b"\xef\xbb\xbf")
    first = c.content.decode("utf-8-sig").splitlines()[0]
    assert first.startswith("№;Дата;День недели;Инструмент")


def test_combined_view_and_portfolio(client):
    rub = make_account(client, name="RUB", initial_deposit=100_000)
    usdt = make_account(client, name="USDT", base_currency="USDT", initial_deposit=1000)
    trade(client, rub["id"], datetime(2026, 1, 5), 1000)
    trade(client, usdt["id"], datetime(2026, 1, 6), 10, currency="USDT", risk_pct=0.01)
    s = client.get("/api/stats/summary", params={"currency": "RUB"}).json()
    assert s["trades"] == 2 and s["currency"] == "RUB"
    assert s["current_balance"] == pytest.approx(100_000 + 1000 * 84 + 1000 + 10 * 84)
    pf = client.get("/api/portfolio").json()
    assert pf["usd_rub"] == 84
    assert pf["totals"]["RUB"] == pytest.approx(101_000 + 1010 * 84)
    assert pf["totals"]["USDT"] == pytest.approx(101_000 / 84 + 1010)


def png_bytes(size=(1200, 700)):
    buf = io.BytesIO()
    Image.new("RGB", size, (20, 30, 40)).save(buf, "PNG")
    return buf.getvalue()


def test_media_upload_and_link(client):
    acc = make_account(client)
    t = trade(client, acc["id"], datetime(2026, 1, 5), 100).json()
    r = client.post(
        "/api/media/upload",
        data={"trade_id": t["id"], "kind": "entry", "caption": "вход"},
        files=[("files", ("a.png", png_bytes(), "image/png"))],
    )
    assert r.status_code == 201, r.text
    m = r.json()[0]
    assert m["thumb_url"].startswith("/media/thumbs/")
    assert client.get(m["url"]).status_code == 200
    link = client.post(
        "/api/media/link",
        json={"url": "https://www.tradingview.com/x/AbCd1234/", "trade_id": t["id"]},
    ).json()
    assert link["link_only"] and link["warning"]
    full = client.get(f"/api/trades/{t['id']}").json()
    assert [x["kind"] for x in full["media"]] == ["entry", "other"]
    bad = client.post(
        "/api/media/upload",
        data={"trade_id": t["id"]},
        files=[("files", ("a.txt", b"hello", "text/plain"))],
    )
    assert bad.status_code == 422


def test_tradingview_url_format():
    assert (
        media_svc.tradingview_image_url("https://www.tradingview.com/x/NQe0OrXz/")
        == "https://s3.tradingview.com/snapshots/n/NQe0OrXz.png"
    )
    assert (
        media_svc.tradingview_image_url("https://ru.tradingview.com/x/zYidauHF")
        == "https://s3.tradingview.com/snapshots/z/zYidauHF.png"
    )
    assert media_svc.tradingview_image_url("https://example.com/x.png") is None


def test_notes_and_search(client):
    acc = make_account(client)
    t = trade(client, acc["id"], datetime(2026, 1, 5), 100, comment="Вход по ложному пробою").json()
    n = client.post(
        "/api/notes",
        json={
            "type": "review_month",
            "title": "Январь",
            "period_start": "2026-01-15",
            "content_html": "<h2>Итоги</h2><p>Дисциплина хромает</p>",
            "tags": ["разбор"],
            "trade_ids": [t["id"]],
        },
    ).json()
    assert n["period_start"] == "2026-01-01" and n["period_end"] == "2026-01-31"
    res = client.get("/api/search", params={"q": "дисциплина"}).json()
    assert [x["id"] for x in res["notes"]] == [n["id"]]
    res = client.get("/api/search", params={"q": "ложному"}).json()
    assert [x["id"] for x in res["trades"]] == [t["id"]]
    assert client.get("/api/notes", params={"tag": "разбор"}).json()[0]["title"] == "Январь"
    tpl = client.get("/api/templates").json()
    assert "Чек-лист" in tpl["plan_day"]


def test_csv_import_notion_style(client):
    acc = make_account(client)
    csv_text = (
        "Pair,Date,Direction,Setup,Grade,PnL,Fees,Risk %,Followed Plan,Notes,Tags\n"
        'BTCUSDT,"November 5, 2025 10:30 AM",Long,Breakout,A+,"1,250.50",2,2%,Yes,Хорошо,"news, trend"\n'
        'ETHUSDT,"November 6, 2025",Short,Range,C,-50,1,1%,No,Плохо,\n'
    )
    prev = client.post(
        "/api/import/csv/preview",
        files={"file": ("n.csv", csv_text.encode("utf-8-sig"), "text/csv")},
    ).json()
    m = prev["suggested"]
    assert m["instrument"] == "Pair" and m["pnl"] == "PnL" and m["grade"] == "Grade"
    body = {
        "token": prev["token"],
        "account_id": acc["id"],
        "mapping": m,
        "options": {"default_currency": "RUB"},
        "save_as": "Notion",
    }
    dry = client.post("/api/import/csv/dry-run", json=body).json()
    assert dry["valid"] == 1 and "Оценка C запрещена" in dry["errors"][0]["errors"][0]
    rep = client.post("/api/import/csv/commit", json=body).json()
    assert rep["imported"] == 1
    t = client.get("/api/trades", params={"account_id": acc["id"]}).json()["items"][0]
    assert t["pnl"] == 1250.5 and t["risk_pct"] == 0.02 and t["tags"] == ["news", "trend"]
    assert t["entry_at"].startswith("2025-11-05T10:30")
    assert client.get("/api/import/csv/mappings").json()[0]["name"] == "Notion"


def test_backup(client, imported):
    b = client.post("/api/backup").json()
    lst = client.get("/api/backup").json()
    assert lst[0]["name"] == b["name"]
    z = client.get(f"/api/backup/{b['name']}")
    names = zipfile.ZipFile(io.BytesIO(z.content)).namelist()
    assert "data/journal.db" in names


def test_charts_and_goals(client, imported):
    p = {"account_id": imported["account_id"]}
    ch = client.get("/api/charts", params=p).json()
    assert len(ch["equity"]) == 113 and ch["r_hist"] and ch["by_grade"]
    g = client.get("/api/goals", params=p).json()
    assert g["year"]["year"] == date.today().year
    f = client.get("/api/stats/summary", params={**p, "instruments": "BTCUSDT"}).json()
    assert 0 < f["trades"] < 113 and f["filtered"]


def test_search_trades_by_text(client):
    acc = make_account(client)
    trade(client, acc["id"], datetime(2026, 1, 5, 10), 500, comment="вход на ретесте")
    trade(client, acc["id"], datetime(2026, 1, 6, 10), 300, comment="по тренду")
    found = client.get("/api/trades", params={"account_id": acc["id"], "q": "ретест"}).json()
    assert found["total"] == 1
