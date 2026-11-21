"""Расчёты личных финансов: сверка с книгой «Личные финансы» и юнит-тесты модулей."""
from __future__ import annotations

from datetime import date, datetime, timedelta

import openpyxl
import pytest

from app import fincalc as fc
from app.config import ROOT_DIR

FIN_XLSX = ROOT_DIR / "samples" / "finance_demo.xlsx"


def rub(_d, ccy):
    return {"RUB": 1.0, "USD": 90.0, "USDT": 90.0}[ccy]


def approx(v):
    return pytest.approx(v, rel=1e-9, abs=1e-6)


@pytest.fixture(scope="module")
def excel():
    return openpyxl.load_workbook(FIN_XLSX, data_only=True)


@pytest.fixture(scope="module")
def book(excel):
    """Книга из Excel: начальный капитал — в кошельке с начала учёта, фьючерсы — торговый счёт."""
    initial = excel["Дашборд"]["B5"].value
    ops = []
    for i, r in enumerate(excel["Операции"].iter_rows(min_row=2, values_only=True), start=1):
        if not r[1]:
            continue
        ops.append(fc.OpIn(id=i, at=r[1], kind="income" if r[3] == "Доход" else "expense", amount=r[6], wallet_id=1,
                           category=r[4]))
    fut = tuple((r[1], float(r[3])) for r in excel["Фьючерсы"].iter_rows(min_row=2, values_only=True) if r[1])
    start = date(2025, 1, 1)
    return fc.Book(
        wallets=[fc.WalletIn(1, "Карта", "RUB", initial, start)],
        ops=ops,
        trading=[fc.TradingIn(1, "Фьючерсы", "RUB", True, start, 0.0, pnl=fut)],
    )


def rows(excel, sheet):
    ws = excel[sheet]
    return [r for r in ws.iter_rows(min_row=2, values_only=True) if r[0] is not None]


def test_week_sheet(excel, book):
    goals = {r[2].date(): r[11] for r in rows(excel, "Неделя")}
    table = {p["start"]: p for p in fc.period_table(book, rub, "week", 4000, goals, until=date(2026, 10, 3))}
    for r in rows(excel, "Неделя"):
        p = table[r[2].date()]
        assert p["income_total"] == approx(r[4])
        assert p["expense_total"] == approx(r[5])
        assert p["trading"] == approx(r[6])
        assert p["result"] == approx(r[7])
        assert p["start_capital"] == approx(r[8])
        assert p["end_capital"] == approx(r[9])
        assert p["return"] == approx(r[10])
        assert p["goal"] == r[11] and p["goal_capital"] == approx(r[12])
        assert p["goal_progress_book"] == approx(r[13])
        assert {"above": "✓ Выше цели", "near": "≈ Около цели", "below": "↓ Ниже цели"}[p["goal_status_book"]] == r[14]


@pytest.mark.parametrize("sheet,kind,start_col,goal_col", [("Квартал", "quarter", 2, 16), ("Год", "year", None, 16)])
def test_quarter_and_year_sheets(excel, book, sheet, kind, start_col, goal_col):
    data = rows(excel, sheet)
    goals = {(r[start_col].date() if start_col else date(r[1], 1, 1)): r[goal_col] for r in data}
    table = {p["start"]: p for p in fc.period_table(book, rub, kind, None, goals, until=date(2026, 10, 3))}
    for r in data:
        p = table[r[start_col].date() if start_col else date(r[1], 1, 1)]
        income_by = p["income"]
        assert income_by.get("Зарплата", 0) == approx(r[4])
        assert income_by.get("Инвестиции (фондовый рынок)", 0) == approx(r[5])
        assert p["income_total"] == approx(r[8])
        assert p["expense_total"] == approx(r[9])
        assert p["trading"] == approx(r[10])
        assert p["result"] == approx(r[11])
        assert p["start_capital"] == approx(r[12])
        assert p["end_capital"] == approx(r[13])
        assert p["return"] == approx(r[14])
        assert p["savings_rate"] == approx(r[15])
        assert p["goal_capital"] == approx(r[17])
        assert p["goal_progress_book"] == approx(r[18])
        assert p["other_change"] == approx(0)


def test_dashboard(excel, book):
    d = excel["Дашборд"]
    s = fc.summary(book, rub, datetime(2025, 1, 1), datetime(2026, 10, 3, 23, 59))
    assert s["income_total"] == approx(d["B9"].value)
    assert s["expense_total"] == approx(d["B10"].value)
    assert s["trading"] == approx(d["B11"].value)
    assert s["net_savings"] == approx(d["B12"].value)
    assert s["savings_rate"] == approx(d["B13"].value)
    assert s["expense"]["Еда"] == approx(d["B23"].value)
    # «Текущий капитал» в книге берётся из последней строки листа «Неделя» и не видит операцию 2026 года;
    # в приложении капитал считается по всем операциям: 100000 + 16 000 − 4 700
    assert s["capital"] == approx(109500)


def test_wallets_transfers_and_fx():
    b = fc.Book(
        wallets=[fc.WalletIn(1, "Карта", "RUB", 100_000, date(2026, 1, 1)),
                 fc.WalletIn(2, "USDT", "USDT", 0, date(2026, 1, 1))],
        ops=[fc.OpIn(1, datetime(2026, 1, 5), "transfer", 9_000, wallet_id=1, to_wallet_id=2, to_amount=100),
             fc.OpIn(2, datetime(2026, 1, 6), "expense", 10, wallet_id=2, category="Подписки")],
        trading=[fc.TradingIn(7, "Bybit", "USDT", True, date(2026, 1, 1), 0.0,
                              pnl=((datetime(2026, 1, 8), 50.0),), flows=((datetime(2026, 1, 7), 80.0),))],
    )
    assert fc.wallet_balance(b, b.wallets[0]) == 91_000
    assert fc.wallet_balance(b, b.wallets[1]) == 90
    parts = fc.capital_parts(b, rub)
    assert parts.by_currency == {"RUB": 91_000, "USDT": 90 + 130}
    # перевод не меняет итог, но курс перевода (90 ₽) совпал с ЦБ — прочее изменение 0
    p = fc.period_table(b, rub, "month", None, {}, until=date(2026, 1, 31))[0]
    assert p["expense_total"] == 900 and p["trading"] == 4500
    assert p["result"] == 3600
    # начальный остаток кошелька действует с начала дня открытия; пополнение торгового счёта на 80 USDT
    # «извне» (без перевода из кошелька) — прочее изменение капитала
    assert p["start_capital"] == 100_000
    assert p["other_change"] == pytest.approx(80 * 90)


def test_investments():
    b = fc.Book(
        wallets=[fc.WalletIn(1, "Карта", "RUB", 500_000, date(2026, 1, 1))],
        holdings=[fc.HoldingIn(1, "SBER", "RUB", price=300)],
        ops=[fc.OpIn(4, datetime(2026, 1, 5), "invest", 25_000, wallet_id=1, flow="out", holding_id=1, quantity=100),
             fc.OpIn(5, datetime(2026, 1, 6), "invest", 13_000, wallet_id=1, flow="in", holding_id=1, quantity=50),
             fc.OpIn(6, datetime(2026, 1, 7), "income", 700, wallet_id=1, holding_id=1, category="Дивиденды и купоны")],
    )
    pos = fc.position(b, b.holdings[0])
    assert pos.quantity == 50 and pos.cost == 12_500 and pos.realized == 500 and pos.income == 700
    assert pos.value == 15_000 and pos.unrealized == 2_500
    parts = fc.capital_parts(b, rub, market=True)
    assert parts.total_rub == pytest.approx(500_000 - 25_000 + 13_000 + 700 + 15_000)
    # покупки и продажи не являются доходом/расходом: итог месяца = только дивиденды
    p = fc.period_table(b, rub, "month", None, {}, until=date(2026, 1, 31))[0]
    assert p["result"] == 700


def test_budgets_and_recurring():
    b = fc.Book(wallets=[fc.WalletIn(1, "Карта", "RUB", 0, date(2026, 1, 1))],
                ops=[fc.OpIn(1, datetime(2026, 3, 3), "expense", 8_000, wallet_id=1, category="Еда"),
                     fc.OpIn(2, datetime(2026, 3, 9), "expense", 3_000, wallet_id=1, category="Еда"),
                     fc.OpIn(3, datetime(2026, 3, 9), "expense", 500, wallet_id=1, category="Такси")])
    st = {x["category"]: x for x in fc.budget_status(b, rub, date(2026, 3, 15), {"Еда": 10_000, "Подписки": 1_000})}
    assert st["Еда"]["status"] == "over" and st["Еда"]["remaining"] == -1_000
    assert st["Подписки"]["status"] == "ok" and st["Такси"]["budget"] is None
    assert fc.occurrences(date(2026, 1, 31), 1, "month", date(2026, 5, 1)) == [
        date(2026, 1, 31), date(2026, 2, 28), date(2026, 3, 28), date(2026, 4, 28)]
    assert fc.monthly_equivalent(1200, 1, "year") == 100


def test_wallet_opened_mid_period_is_not_savings():
    """Новый кошелёк с остатком посреди недели — не сбережения: цель периода не «выполняется» сама."""
    b = fc.Book(wallets=[fc.WalletIn(1, "Карта", "RUB", 20_807, date(2026, 10, 4))], ops=[])
    p = fc.period_row(b, rub, "week", date(2026, 10, 4), 4_000)
    assert p["opening"] == 20_807 and p["start_capital"] == 20_807 and p["other_change"] == 0
    assert p["result"] == 0 and p["goal_status"] == "below" and p["goal_progress"] == 0  # ничего не отложено — 0%


def test_passive_goal_math():
    # 1 млн при 5% в месяц без взносов: 1 000 000 × 1,05^n × 0,05 ≥ 100 000 → 1,05^n ≥ 2 → n = 15
    assert fc.grow(1_000_000, 0.05, 0, 100_000) == 15
    assert fc.grow(2_000_000, 0.05, 0, 100_000) == 0
    assert fc.grow(1_000_000, 0.0, 0, 100_000) is None
    y = fc.yield_for(1_000_000, 0, 100_000, 15)
    assert y == pytest.approx(0.05, abs=2e-3) and fc.grow(1_000_000, y, 0, 100_000) <= 15
    s = fc.saving_for(1_000_000, 0.03, 100_000, 24)
    assert fc.grow(1_000_000, 0.03, s, 100_000) <= 24 < fc.grow(1_000_000, 0.03, s * 0.9, 100_000)


def test_income_goal_and_capital_change():
    """Доход = работа + трейдинг + доходы от капитала; капиталу нужно добрать цель за вычетом ожидаемой зарплаты."""
    today = date.today()
    ms = date(today.year, today.month, 1)
    prev = (ms - timedelta(days=1)).replace(day=1)
    p0 = datetime.combine(prev, datetime.min.time())
    b = fc.Book(
        wallets=[fc.WalletIn(1, "Карта", "RUB", 1_000_000, prev - timedelta(days=60))],
        trading=[fc.TradingIn(1, "Счёт", "RUB", True, prev - timedelta(days=60), 1_000_000,
                              pnl=((p0 + timedelta(days=3), 40_000), (datetime.combine(ms, datetime.min.time()), 10_000)))],
        ops=[fc.OpIn(1, p0 + timedelta(days=4), "income", 200_000, wallet_id=1, category="Зарплата"),
             fc.OpIn(2, p0 + timedelta(days=5), "income", 10_000, wallet_id=1, category="Дивиденды и купоны"),
             fc.OpIn(3, p0 + timedelta(days=6), "expense", 120_000, wallet_id=1, category="Еда")],
    )
    g = fc.income_goal(b, rub, today, 300_000)
    last = g["months"][-2]
    assert (last["work"], last["trading"], last["from_capital"], last["total"]) == (200_000, 40_000, 10_000, 250_000)
    assert last["yield"] == pytest.approx(50_000 / 2_000_000)
    cur = g["month"]
    assert cur["total"] == 10_000 and cur["remaining"] == 290_000
    # зарплата этого месяца ещё не пришла — ждём среднюю 200 000; капиталу нужно 100 000 от капитала на начало месяца
    assert cur["work_expected"] == 200_000 and cur["capital_month_pct"] == pytest.approx(100_000 / 2_130_000)
    assert cur["capital_left"] == 90_000
    assert g["pace"]["saving"] == 80_000 and g["pace"]["need_from_capital"] == 100_000 and g["pace"]["months"] is not None

    ch = fc.capital_change(b, rub, today)
    month = ch["windows"][1]
    assert month["label"] == "Месяц"
    prev_row = ch["months"][-2]
    assert prev_row["delta"] == pytest.approx(130_000) and prev_row["savings"] == 90_000 and prev_row["trading"] == 40_000
    assert prev_row["other"] == pytest.approx(0) and prev_row["pct"] == pytest.approx(130_000 / 2_000_000)
    assert ch["drawdown"]["max"] == 0 and ch["best"]["start"] == prev


def test_income_plan_rebuilds_after_miss():
    """План месяца — от капитала на его начало: месяц не выполнен → капитал ниже пути → план следующих выше."""
    today = date(2026, 3, 10)
    goal_date = date(2027, 12, 31)
    need, saving = 200_000, 50_000

    def month(ms, cap0, earned, total=1):
        return {"start": ms, "label": str(ms), "capital_start": cap0, "trading": earned, "from_capital": 0.0,
                "total": total, "expense": 0.0}
    y1 = fc.yield_for(3_000_000, saving, need, fc._months_between(date(2026, 1, 1), goal_date))
    ok = 3_000_000 * y1 + 10  # январь выполнен
    months = [month(date(2026, 1, 1), 3_000_000, ok),
              month(date(2026, 2, 1), 3_000_000 + ok + saving, 0.0),  # февраль провален
              month(date(2026, 3, 1), 3_000_000 + ok + 2 * saving, 0.0)]
    p = fc.income_plan(months, today, goal_date, need, saving, 3_000_000 + ok + 2 * saving)
    jan, feb, mar = p["rows"][:3]
    assert jan["status"] == "done" and feb["status"] == "missed" and mar["status"] == "running"
    assert mar["plan_pct"] > feb["plan_pct"] > 0 and p["rebuilt"] and p["done"] == 1 and p["missed"] == 1
    assert mar["remaining"] == pytest.approx(mar["plan_rub"])
    fut = [r for r in p["rows"] if r["kind"] == "future"]
    assert fut and fut[0]["start"] == date(2026, 4, 1) and fut[-1]["start"] <= date(2027, 12, 1)
    # без даты цели: план месяца — добрать цель в этом же месяце
    q = fc.income_plan(months, today, None, need, saving, 0)
    assert q["mode"] == "month" and q["rows"][0]["plan_pct"] == pytest.approx(need / 3_000_000)
