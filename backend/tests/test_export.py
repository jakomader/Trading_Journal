"""Полная выгрузка в Excel: структура исходной книги, все данные приложения и обратный импорт без потерь."""

from __future__ import annotations

import io
from datetime import datetime

import openpyxl
import pytest
from app.config import SAMPLE_XLSX
from app.services import export as export_svc

from tests import excel_ref as ref
from tests.test_api import make_account, png_bytes, trade

ORIGINAL_SHEETS = [
    "Дашборд",
    "Лимиты",
    "Цели",
    "Журнал сделок",
    "Скрины",
    "День",
    "Неделя",
    "Месяц",
    "Квартал",
    "Год",
]
EXTRA_SHEETS = [
    "Разбивки",
    "Графики",
    "Счета",
    "Движения средств",
    "Заметки",
    "Справочники",
    "Курсы ЦБ",
]


def import_sample(client, name="Excel"):
    with open(SAMPLE_XLSX, "rb") as fh:
        prev = client.post("/api/import/excel/preview", files={"file": ("j.xlsx", fh)}).json()
    return client.post(
        "/api/import/excel/commit",
        json={"token": prev["token"], "apply_settings": True, "account_name": name},
    ).json()


def export(client, **params) -> openpyxl.Workbook:
    r = client.get("/api/export/xlsx", params=params)
    assert r.status_code == 200, r.text
    return openpyxl.load_workbook(io.BytesIO(r.content))


def reimport(client, content: bytes, name: str) -> dict:
    prev = client.post("/api/import/excel/preview", files={"file": ("x.xlsx", content)}).json()
    assert prev["errors"] == 0, prev["rows"][:3]
    return client.post(
        "/api/import/excel/commit",
        json={"token": prev["token"], "apply_settings": True, "account_name": name},
    ).json()


def test_export_has_all_sheets_and_original_journal_columns(client):
    rep = import_sample(client)
    wb = export(client, account_id=rep["account_id"])
    assert wb.sheetnames[: len(ORIGINAL_SHEETS)] == ORIGINAL_SHEETS
    assert set(EXTRA_SHEETS) <= set(wb.sheetnames)
    src = openpyxl.load_workbook(SAMPLE_XLSX)
    for name in ["Журнал сделок", "День", "Неделя", "Месяц", "Квартал", "Год"]:
        orig = [c.value for c in src[name][1] if c.value is not None]
        got = [c.value for c in wb[name][1]][: len(orig)]
        assert got == orig, name
    # 1 в 1 с исходной книгой: подписи, объединения ячеек, графики, ширины столбцов
    for name in ["Дашборд", "Лимиты", "Цели"]:
        o, n = src[name], wb[name]
        rows = 48 if name == "Дашборд" else 29 if name == "Цели" else 24
        labels_o = [
            o.cell(row=r, column=1).value for r in range(1, rows + 1) if r not in (2, 9, 18)
        ]
        labels_n = [
            n.cell(row=r, column=1).value for r in range(1, rows + 1) if r not in (2, 9, 18)
        ]
        assert labels_n == labels_o, name
        assert {str(x) for x in o.merged_cells.ranges} <= {str(x) for x in n.merged_cells.ranges}, (
            name
        )
        assert len(n._charts) == len(o._charts), name
        assert n.column_dimensions["A"].width == o.column_dimensions["A"].width
        assert (
            n["A1"].font.color.rgb == o["A1"].font.color.rgb
            and n["A4"].fill.fgColor.rgb == o["A4"].fill.fgColor.rgb
        )
    assert "Инструкция" not in wb.sheetnames
    a2 = wb["Дашборд"]["A2"].value
    assert a2.startswith("Отчёт о торговле с 05.11.2025 по 20.08.2026")
    line = wb["Дашборд"]._charts[0].series[0].val.numRef.f
    assert line == "'Журнал сделок'!$X$2:$X$114"


def test_exported_values_match_original_workbook(client):
    rep = import_sample(client)
    wb = export(client, account_id=rep["account_id"])
    ws = wb["Журнал сделок"]
    headers = [c.value for c in ws[1]]
    col = {h: i for i, h in enumerate(headers)}
    for x, row in zip(ref.journal(), ws.iter_rows(min_row=2, values_only=True)):
        assert row[col["Депозит после\nсделки, ₽"]] == pytest.approx(x["депозитпослесделки,₽"])
        assert row[col["R-мульти-\nпликатор"]] == pytest.approx(x["rмультипликатор"])
        assert row[col["Просадка\nот пика, %"]] == pytest.approx(x["просадкаотпика,%"], abs=1e-9)
        assert row[col["Сделка при\nпревышенном\nлимите?"]] == x["сделкаприпревышенномлимите?"]
    dash = {
        r[0]: r[1] for r in wb["Дашборд"].iter_rows(min_col=1, max_col=2, values_only=True) if r[0]
    }
    assert dash["Текущий баланс, ₽"] == pytest.approx(809140.92)
    assert dash["Профит-фактор"] == pytest.approx(1.75930065987235)
    assert dash["Дней с превышением дневного лимита"] == 4
    weeks = list(wb["Неделя"].iter_rows(min_row=2, values_only=True))
    assert len(weeks) == 42 and weeks[0][1] == "03.11 – 09.11.2025"


def test_export_reimport_roundtrip_of_sample(client):
    rep = import_sample(client)
    content = client.get("/api/export/xlsx", params={"account_id": rep["account_id"]}).content
    back = reimport(client, content, "Копия")
    assert back["imported"] == 113 and back["created_account"]
    s1 = client.get("/api/stats/summary", params={"account_id": rep["account_id"]}).json()
    s2 = client.get("/api/stats/summary", params={"account_id": back["account_id"]}).json()
    for k in (
        "current_balance",
        "win_rate",
        "profit_factor",
        "max_drawdown",
        "avg_r",
        "days_limit_exceeded",
    ):
        assert s2[k] == pytest.approx(s1[k]), k


def test_full_roundtrip_with_new_features_and_screenshots(client):
    acc = make_account(
        client,
        name="FTMO 10K",
        base_currency="USD",
        initial_deposit=10_000,
        broker="FTMO",
        status="live",
        grade_risk={"A+": 0.01, "A": 0.0075, "B+": 0.005, "B": 0.0025},
    )
    t1 = trade(
        client,
        acc["id"],
        datetime(2026, 3, 2, 9, 30),
        0,
        currency="USD",
        grade="A+",
        risk_pct=0.01,
        result_r=2.5,
        timeframe="H4",
        style="Свинг",
        executions=["FVG", "SNR"],
        tags=["тренд"],
        exit_at="2026-03-02T15:00:00",
        comment="По плану",
        review_html="<p>Идея: снятие ликвидности</p>",
    ).json()
    trade(
        client,
        acc["id"],
        datetime(2026, 3, 3, 11),
        -50,
        currency="USDT",
        grade="B",
        risk_pct=0.0025,
        commission=1.5,
    )
    trade(
        client,
        acc["id"],
        datetime(2026, 3, 4, 10),
        0,
        currency="USD",
        status="missed",
        result_r=3,
        grade="A",
    )
    trade(
        client,
        acc["id"],
        datetime(2026, 3, 5, 10),
        0,
        currency="USD",
        status="open",
        grade="B+",
        risk_pct=0.005,
    )
    client.post(
        "/api/media/upload",
        data={"trade_id": t1["id"], "kind": "entry"},
        files=[("files", ("a.png", png_bytes(), "image/png"))],
    )
    client.post(
        "/api/media/upload",
        data={"trade_id": t1["id"], "kind": "exit"},
        files=[("files", ("b.png", png_bytes((900, 500)), "image/png"))],
    )
    client.post(
        f"/api/accounts/{acc['id']}/cashflows",
        json={"at": "2026-03-10T12:00:00", "amount": 300, "kind": "payout"},
    )
    client.post(
        "/api/notes",
        json={
            "type": "free",
            "title": "Правило FVG",
            "content_html": "<p>Только по тренду</p>",
            "trade_ids": [t1["id"]],
        },
    )

    content = client.get("/api/export/xlsx", params={"account_id": acc["id"]}).content
    wb = openpyxl.load_workbook(io.BytesIO(content))
    assert len(wb["Скрины"]._images) == 2
    notes = list(wb["Заметки"].iter_rows(min_row=2, values_only=True))
    assert notes[0][1] == "Правило FVG" and "Только по тренду" in notes[0][13]
    journal = list(wb["Журнал сделок"].iter_rows(min_row=2, values_only=True))
    assert len(journal) == 4 and journal[0][4] == "Лонг"
    head = [c.value for c in wb["Журнал сделок"][1]]
    assert head[9] == "Депозит до\nсделки, $"

    back = reimport(client, content, "FTMO копия")
    assert back["imported"] == 4 and back["media"] == 2 and back["cash_flows"] == 1
    new = next(a for a in client.get("/api/accounts").json() if a["id"] == back["account_id"])
    old = next(a for a in client.get("/api/accounts").json() if a["id"] == acc["id"])
    for k in (
        "base_currency",
        "initial_deposit",
        "broker",
        "status",
        "grade_risk",
        "balance",
        "pnl",
        "payouts",
        "limit_day",
        "goal_week",
    ):
        assert new[k] == old[k], k
    a_items = client.get("/api/trades", params={"account_id": acc["id"], "order": "asc"}).json()[
        "items"
    ]
    b_items = client.get(
        "/api/trades", params={"account_id": back["account_id"], "order": "asc"}
    ).json()["items"]
    for a, b in zip(a_items, b_items, strict=True):
        for k in (
            "status",
            "result_r",
            "timeframe",
            "style",
            "grade",
            "currency",
            "tags",
            "direction",
            "risk_pct",
            "entry_at",
            "exit_at",
            "comment",
        ):
            assert a[k] == b[k], (k, a[k], b[k])
        assert set(a["executions"]) == set(b["executions"])
        assert (a["calc"] or {}).get("net_base") == pytest.approx((b["calc"] or {}).get("net_base"))
    first = client.get(f"/api/trades/{b_items[0]['id']}").json()
    assert [m["kind"] for m in first["media"]] == ["entry", "exit"]
    assert "снятие ликвидности" in first["review_html"]


def test_export_without_images_and_combined_and_csv(client):
    rep = import_sample(client)
    usd = make_account(client, name="USD", base_currency="USD", initial_deposit=1000)
    trade(client, usd["id"], datetime(2026, 1, 5), 10, currency="USD", risk_pct=0.01)
    wb = export(client, currency="RUB", images="false")
    assert "Счёт" not in [
        r[0] for r in wb["Дашборд"].iter_rows(min_col=1, max_col=1, values_only=True)
    ]
    assert wb["Журнал сделок"].max_row == 115
    accounts = [r[0] for r in wb["Счета"].iter_rows(min_row=2, max_col=1, values_only=True) if r[0]]
    assert {"Excel", "USD"} <= set(accounts)
    csv = client.get("/api/export/csv", params={"account_id": rep["account_id"]}).content.decode(
        "utf-8-sig"
    )
    head = csv.splitlines()[0].split(";")
    assert head[:3] == ["№", "Дата", "День недели"] and "Модели входа" in head and len(head) == 66
    assert (
        len(export_svc.JOURNAL_WIDTHS)
        == len(export_svc.JOURNAL_BASE) + len(export_svc.JOURNAL_EXTRA)
        == 66
    )
