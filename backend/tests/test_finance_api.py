"""API личных финансов: кошельки, операции, связь с торговыми счетами, бюджеты, регулярные платежи, долги, инвестиции."""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest

from tests.test_api import make_account, trade


def wallet(client, name="Карта", currency="RUB", initial=0, opened="2026-01-01", **kw):
    r = client.post(
        "/api/fin/wallets",
        json={
            "name": name,
            "currency": currency,
            "initial_balance": initial,
            "opened_at": opened,
            **kw,
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


def cat_id(client, kind, name):
    return next(
        c["id"]
        for c in client.get("/api/fin/categories").json()
        if c["kind"] == kind and c["name"] == name
    )


def op(client, **data):
    r = client.post("/api/fin/operations", json=data)
    assert r.status_code == 201, r.text
    return r.json()


def test_categories_seeded(client):
    cats = client.get("/api/fin/categories").json()
    names = {(c["kind"], c["name"]) for c in cats}
    assert (
        ("income", "Зарплата") in names
        and ("expense", "Жильё") in names
        and ("income", "Выплата пропа") in names
    )


def test_wallet_balance_and_operations(client):
    w = wallet(client, initial=10_000)
    op(
        client,
        at="2026-02-01T10:00",
        kind="income",
        amount=50_000,
        wallet_id=w["id"],
        category_id=cat_id(client, "income", "Зарплата"),
    )
    op(
        client,
        at="2026-02-03T10:00",
        kind="expense",
        amount=12_000,
        wallet_id=w["id"],
        category_id=cat_id(client, "expense", "Еда"),
        description="Продукты",
    )
    ws = client.get("/api/fin/wallets").json()
    assert ws[0]["balance"] == 48_000 and ws[0]["operations"] == 2
    ops = client.get("/api/fin/operations", params={"kind": "expense"}).json()
    assert ops["total"] == 1 and ops["items"][0]["category"]["name"] == "Еда"
    assert client.get("/api/fin/operations", params={"q": "продук"}).json()["total"] == 1
    # категория расхода не подходит доходу
    r = client.post(
        "/api/fin/operations",
        json={
            "at": "2026-02-04T10:00",
            "kind": "income",
            "amount": 1,
            "wallet_id": w["id"],
            "category_id": cat_id(client, "expense", "Еда"),
        },
    )
    assert r.status_code == 422
    # кошелёк с операциями не удаляется
    assert client.delete(f"/api/fin/wallets/{w['id']}").status_code == 409


def test_transfer_between_currencies(client, monkeypatch):
    rub = wallet(client, "Карта", initial=100_000)
    usd = wallet(client, "Доллары", currency="USD")
    o = op(
        client,
        at="2026-02-01T10:00",
        kind="transfer",
        amount=84_000,
        wallet_id=rub["id"],
        to_wallet_id=usd["id"],
    )
    assert o["to_amount"] == 1000  # курс по умолчанию 84
    bal = {w["name"]: w["balance"] for w in client.get("/api/fin/wallets").json()}
    assert bal == {"Карта": 16_000, "Доллары": 1000}


def test_transfer_to_trading_account_creates_cash_flow(client):
    acc = make_account(client, initial_deposit=0)
    w = wallet(client, initial=200_000)
    o = op(
        client,
        at="2026-01-05T09:00",
        kind="transfer",
        amount=100_000,
        wallet_id=w["id"],
        trading_account_id=acc["id"],
    )
    flows = client.get(f"/api/accounts/{acc['id']}/cashflows").json()
    assert (
        len(flows) == 1
        and flows[0]["amount"] == 100_000
        and flows[0]["fin_operation_id"] == o["id"]
    )
    # связанное движение правится только из «Финансов»
    assert client.delete(f"/api/cashflows/{flows[0]['id']}").status_code == 409
    trade(client, acc["id"], datetime(2026, 1, 6, 10), 5_000)
    ov = client.get("/api/fin/overview").json()
    assert ov["parts"]["totals"]["wallets"] == 100_000
    assert ov["parts"]["totals"]["trading"] == 105_000
    assert ov["capital"] == 205_000 and ov["trading"] == 5_000
    # вывод с торгового счёта в кошелёк
    op(
        client,
        at="2026-01-07T09:00",
        kind="transfer",
        amount=30_000,
        to_wallet_id=w["id"],
        trading_account_id=acc["id"],
    )
    assert (
        sum(f["amount"] for f in client.get(f"/api/accounts/{acc['id']}/cashflows").json())
        == 70_000
    )
    # «доход» со счёта в капитале превращается в перевод - капитал не меняется
    o2 = op(
        client,
        at="2026-01-08T09:00",
        kind="income",
        amount=1_000,
        wallet_id=w["id"],
        trading_account_id=acc["id"],
        category_id=cat_id(client, "income", "Выплата пропа"),
    )
    assert o2["kind"] == "transfer" and o2["to_wallet"]["id"] == w["id"]
    assert client.get("/api/fin/overview").json()["capital"] == 205_000
    # удаление операции удаляет и движение средств
    client.delete(f"/api/fin/operations/{o['id']}")
    assert all(f["amount"] < 0 for f in client.get(f"/api/accounts/{acc['id']}/cashflows").json())


def test_prop_account_outside_capital(client):
    prop = make_account(client, name="Проп", initial_deposit=100_000, in_capital=False)
    assert prop["in_capital"] is False
    w = wallet(client)
    op(
        client,
        at="2026-03-01T09:00",
        kind="expense",
        amount=5_000,
        wallet_id=w["id"],
        category_id=cat_id(client, "expense", "Трейдинг: оплата челленджей"),
    )
    op(
        client,
        at="2026-03-20T09:00",
        kind="income",
        amount=20_000,
        wallet_id=w["id"],
        trading_account_id=prop["id"],
        category_id=cat_id(client, "income", "Выплата пропа"),
    )
    flows = client.get(f"/api/accounts/{prop['id']}/cashflows").json()
    assert flows[0]["kind"] == "payout" and flows[0]["amount"] == -20_000
    ov = client.get("/api/fin/overview").json()
    assert ov["capital"] == 15_000 and ov["income_total"] == 20_000 and ov["expense_total"] == 5_000
    assert ov["parts"]["trading"] == []


def test_budgets(client):
    w = wallet(client, initial=100_000)
    food = cat_id(client, "expense", "Еда")
    today = date.today()
    client.put("/api/fin/budgets", json={"category_id": food, "amount": 10_000})
    op(
        client,
        at=datetime.combine(today, datetime.min.time()).isoformat(),
        kind="expense",
        amount=8_000,
        wallet_id=w["id"],
        category_id=food,
    )
    b = client.get("/api/fin/budgets").json()
    row = next(i for i in b["items"] if i["category"] == "Еда")
    assert row["status"] == "near" and row["remaining"] == 2_000 and not row["custom"]
    client.put(
        "/api/fin/budgets", json={"category_id": food, "month": today.isoformat(), "amount": 5_000}
    )
    row = next(i for i in client.get("/api/fin/budgets").json()["items"] if i["category"] == "Еда")
    assert row["status"] == "over" and row["custom"]


def test_recurring_auto_create_and_run(client):
    w = wallet(client, initial=100_000, opened="2025-01-01")
    start = date.today() - timedelta(days=70)
    r = client.post(
        "/api/fin/recurring",
        json={
            "name": "Подписка",
            "kind": "expense",
            "amount": 500,
            "wallet_id": w["id"],
            "category_id": cat_id(client, "expense", "Подписки"),
            "unit": "month",
            "next_date": start.isoformat(),
            "auto_create": True,
        },
    ).json()
    ops = client.get("/api/fin/operations").json()["items"]
    assert len(ops) == 3 and all(o["recurring_id"] == r["id"] for o in ops)
    assert (
        date.fromisoformat(client.get("/api/fin/recurring").json()[0]["next_date"]) > date.today()
    )
    # ручной: провести и пропустить
    m = client.post(
        "/api/fin/recurring",
        json={
            "name": "Аренда",
            "kind": "expense",
            "amount": 30_000,
            "wallet_id": w["id"],
            "next_date": date.today().isoformat(),
        },
    ).json()
    assert m["overdue"] is False and m["days_left"] == 0
    o = client.post(f"/api/fin/recurring/{m['id']}/run", params={"amount": 31_000}).json()
    assert o["amount"] == 31_000 and o["description"] == "Аренда"
    s = client.post(f"/api/fin/recurring/{m['id']}/skip").json()
    assert date.fromisoformat(s["next_date"]).month != date.today().month


def test_holdings(client):
    w = wallet(client, initial=100_000)
    h = client.post("/api/fin/holdings", json={"name": "SBER", "kind": "stock"}).json()
    op(
        client,
        at="2026-01-10T10:00",
        kind="invest",
        amount=30_000,
        wallet_id=w["id"],
        holding_id=h["id"],
        flow="out",
        quantity=100,
    )
    op(
        client,
        at="2026-02-10T10:00",
        kind="invest",
        amount=20_000,
        wallet_id=w["id"],
        holding_id=h["id"],
        flow="in",
        quantity=50,
    )
    op(
        client,
        at="2026-03-10T10:00",
        kind="income",
        amount=1_000,
        wallet_id=w["id"],
        holding_id=h["id"],
        category_id=cat_id(client, "income", "Дивиденды и купоны"),
    )
    client.put(f"/api/fin/holdings/{h['id']}", json={"name": "SBER", "kind": "stock", "price": 320})
    x = client.get("/api/fin/holdings").json()[0]
    assert x["quantity"] == 50 and x["cost"] == 15_000 and x["value"] == 16_000
    assert x["realized"] == 5_000 and x["income"] == 1_000 and x["total_result"] == 7_000
    ov = client.get("/api/fin/overview").json()
    assert ov["capital"] == 91_000 + 16_000  # кошелёк + рыночная оценка


def test_periods_and_goals(client):
    w = wallet(client, initial=100_000, opened="2026-01-01")
    op(
        client,
        at="2026-01-15T10:00",
        kind="income",
        amount=20_000,
        wallet_id=w["id"],
        category_id=cat_id(client, "income", "Зарплата"),
    )
    client.put("/api/fin/goals", json={"kind": "month", "start": "2026-01-20", "target": 25_000})
    p = client.get("/api/fin/periods/month").json()
    jan = next(r for r in p["items"] if r["start"] == "2026-01-01")
    assert jan["start_capital"] == 100_000 and jan["end_capital"] == 120_000
    assert jan["goal"] == 25_000 and jan["goal_custom"]
    assert (
        jan["goal_progress"] == 0.8 and jan["goal_status"] == "below"
    )  # отложено 20 000 из 25 000
    assert jan["goal_status_book"] == "near"  # формула книги: 120 000 / 125 000
    feb = next(r for r in p["items"] if r["start"] == "2026-02-01")
    assert feb["goal"] == 17_000 and not feb["goal_custom"]
    series = client.get("/api/fin/capital", params={"kind": "month"}).json()
    assert series[0]["capital"] == 120_000


def test_import_finance_workbook_and_export(client):
    import io

    import openpyxl
    from app.config import ROOT_DIR

    path = ROOT_DIR / "samples" / "finance_demo.xlsx"
    files = {"file": ("fin.xlsx", path.read_bytes())}
    r = client.post("/api/fin/import/xlsx", files=files).json()
    assert r["added"] == 1 and r["initial"] == 100000 and r["skipped_sheets"] == ["Фьючерсы"]
    assert r["start"] == "2025-01-01"
    again = client.post("/api/fin/import/xlsx", files=files).json()
    assert again["added"] == 0 and again["duplicates"] == 1
    ws = client.get("/api/fin/wallets").json()
    assert [(w["name"], w["balance"]) for w in ws] == [("Карта", 100000 - 2500)]
    meta = client.get("/api/fin/meta").json()
    assert meta["goal_defaults"]["week"] == 5000 and meta["goal_defaults"]["quarter"] == 60000
    weeks = {p["start"]: p for p in client.get("/api/fin/periods/week").json()["items"]}
    assert (
        weeks["2025-09-01"]["goal"] == 10000 and weeks["2025-09-01"]["trading"] == 0
    )  # фьючерсов нет
    years = {p["start"]: p for p in client.get("/api/fin/periods/year").json()["items"]}
    assert years["2025-01-01"]["start_capital"] == 100000 and years["2026-01-01"]["goal"] == 260000

    x = client.get(
        "/api/fin/export/xlsx", params={"date_from": "2025-01-01", "date_to": "2026-09-30"}
    )
    assert x.status_code == 200
    wb = openpyxl.load_workbook(io.BytesIO(x.content))
    assert "Фьючерсы" not in wb.sheetnames and "Инструкция" not in wb.sheetnames
    assert wb.sheetnames[:7] == ["Дашборд", "Цели", "Операции", "Неделя", "Месяц", "Квартал", "Год"]
    assert {"Кошельки", "Трейдинг", "Бюджеты", "Регулярные платежи", "Инвестиции"} <= set(
        wb.sheetnames
    ) and "Долги и кредиты" not in wb.sheetnames
    dash = wb["Дашборд"]
    assert dash["A2"].value.startswith("Отчёт о финансах с 01.01.2025 по 30.09.2026")
    assert dash["B5"].value == 100000 and dash["B8"].value == 97500 and dash["B10"].value == 2500
    ops = wb["Операции"]
    assert [c.value for c in ops[2]][3:10] == [
        "Расход",
        "Еда",
        "Продукты",
        2500,
        -2500,
        100000,
        97500,
    ]
    text = " ".join(
        str(c.value)
        for s in wb.worksheets
        for row in s.iter_rows(max_row=60)
        for c in row
        if c.value
    )
    assert "фьючерс" not in text.lower()
    assert wb["Неделя"]["G1"].value.startswith("Результат")


def test_capital_milestones(client):
    assert client.get("/api/fin/milestones").json()["total"] == 0
    wallet(client, initial=150_000, opened="2026-01-05")
    r = client.put(
        "/api/fin/milestones",
        json={
            "items": [
                {"name": "Миллион", "target": 1_000_000},
                {"name": "Подушка", "target": 100_000},
            ]
        },
    )
    assert (
        r.status_code == 422 and "«Подушка»" in r.json()["detail"]
    )  # меньшая цель не может идти после большей
    r = client.put(
        "/api/fin/milestones",
        json={
            "items": [
                {"name": "Старт", "target": 50_000},
                {"name": "Подушка", "target": 100_000},
                {"name": "Миллион", "target": 1_000_000},
            ]
        },
    )
    assert r.status_code == 200, r.text
    m = r.json()
    assert [x["name"] for x in m["items"]] == ["Старт", "Подушка", "Миллион"]
    assert m["capital"] == 150_000 and m["done"] == 2 and m["total"] == 3
    assert m["items"][0]["reached_at"] == "2026-01-05" and m["items"][2]["reached_at"] is None
    assert (
        client.put("/api/fin/milestones", json={"items": [{"name": "x", "target": 0}]}).status_code
        == 422
    )
    # равные суммы - в заданном порядке
    r = client.put(
        "/api/fin/milestones",
        json={"items": [{"name": "Б", "target": 10}, {"name": "А", "target": 10}]},
    )
    assert [x["name"] for x in r.json()["items"]] == ["Б", "А"]
    assert client.put("/api/fin/milestones", json={"items": []}).json()["total"] == 0


def test_wishes_with_photo(client):
    import io

    from app import config
    from PIL import Image

    w = wallet(client, name="На Porsche", initial=3_000_000, opened="2026-01-01")
    r = client.post(
        "/api/fin/wishes",
        json={
            "name": "Porsche Panamera",
            "price": 15_000_000,
            "wallet_id": w["id"],
            "target_date": "2030-01-01",
        },
    )
    assert r.status_code == 201, r.text
    g = r.json()
    assert (
        g["saved"] == 3_000_000
        and g["share"] == pytest.approx(0.2)
        and g["remaining"] == 12_000_000
    )
    assert g["monthly_needed"] and g["monthly_needed"] > 0
    buf = io.BytesIO()
    Image.new("RGB", (40, 30), "black").save(buf, "PNG")
    g = client.post(
        f"/api/fin/wishes/{g['id']}/photo", files={"file": ("car.png", buf.getvalue(), "image/png")}
    ).json()
    path = config.MEDIA_DIR / g["photo_url"].removeprefix("/media/")
    assert path.exists() and g["photo_crop"] is None
    body = {
        "name": g["name"],
        "price": g["price"],
        "wallet_id": g["wallet_id"],
        "photo_crop": [0.1, 0.2, 0.5, 0.6],
    }
    assert client.put(f"/api/fin/wishes/{g['id']}", json=body).json()["photo_crop"] == [
        0.1,
        0.2,
        0.5,
        0.6,
    ]
    assert (
        client.put(
            f"/api/fin/wishes/{g['id']}", json={**body, "photo_crop": [0.6, 0, 0.5, 1]}
        ).status_code
        == 422
    )
    manual = client.post(
        "/api/fin/wishes", json={"name": "Часы", "price": 500_000, "saved": 125_000}
    ).json()
    assert manual["share"] == 0.25 and manual["wallet"] is None
    assert client.delete(f"/api/fin/wishes/{g['id']}").status_code == 204
    assert not path.exists()  # фото удалено с диска
    assert [x["name"] for x in client.get("/api/fin/wishes").json()] == ["Часы"]


def test_recurring_transfer_converts_currency(client):
    client.put("/api/settings", json={"default_usd_rate": 80})
    rub, usd = wallet(client, initial=100_000), wallet(client, "Доллары", "USD")
    base = {
        "kind": "transfer",
        "amount": 8_000,
        "wallet_id": rub["id"],
        "to_wallet_id": usd["id"],
        "every": 1,
        "unit": "year",
    }
    balances = lambda: {w["name"]: w["balance"] for w in client.get("/api/fin/wallets").json()}  # noqa: E731
    r = client.post(
        "/api/fin/recurring", json={**base, "name": "Вручную", "next_date": str(date.today())}
    ).json()
    o = client.post(f"/api/fin/recurring/{r['id']}/run", params={"amount": 4_000}).json()
    assert o["amount"] == 4_000 and o["to_amount"] == 50
    assert balances() == {"Карта": 96_000, "Доллары": 50}
    client.post(
        "/api/fin/recurring",
        json={**base, "name": "Сам", "next_date": str(date.today()), "auto_create": True},
    )
    assert balances() == {"Карта": 88_000, "Доллары": 150}


def test_wallet_with_recurring_is_not_deleted(client):
    w, w2 = wallet(client), wallet(client, "Вторая")
    r = client.post(
        "/api/fin/recurring",
        json={
            "name": "Аренда",
            "kind": "transfer",
            "amount": 500,
            "wallet_id": w["id"],
            "to_wallet_id": w2["id"],
            "every": 1,
            "unit": "month",
            "next_date": str(date.today() + timedelta(days=5)),
        },
    ).json()
    for x in (w, w2):
        res = client.delete(f"/api/fin/wallets/{x['id']}")
        assert res.status_code == 409 and "Аренда" in res.json()["detail"]
    client.delete(f"/api/fin/recurring/{r['id']}")
    assert client.delete(f"/api/fin/wallets/{w['id']}").status_code == 204


def test_recurring_without_wallet_creates_nothing(client):
    """Платежи, оставшиеся без кошелька от прежних версий, не проводятся ни сами, ни вручную."""
    from app import db
    from app.models import FinRecurring

    with db.SessionLocal() as s:
        r = FinRecurring(
            name="Старый", kind="expense", amount=500, next_date=date.today(), auto_create=True
        )
        s.add(r)
        s.commit()
        rid = r.id
    assert client.get("/api/fin/recurring").status_code == 200
    assert client.post(f"/api/fin/recurring/{rid}/run").status_code == 422
    assert client.get("/api/fin/operations").json()["total"] == 0
