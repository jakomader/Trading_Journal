"""Сверка calc.py с кэшированными значениями формул книги Excel."""

from __future__ import annotations

from datetime import date, datetime

import pytest
from app import calc

from tests import excel_ref as ref


def approx(v):
    return pytest.approx(v, rel=1e-9, abs=1e-6)


OUTCOME = {"Прибыль": calc.WIN, "Убыток": calc.LOSS, "БУ": calc.BE}
LIMIT_STATUS = {"⛔ Превышен — стоп": calc.STATUS_STOP, "✅ В норме": calc.STATUS_OK, "—": None}
LIMIT_STATUS_3 = {**LIMIT_STATUS, "⚠ Близко к лимиту": calc.STATUS_NEAR}
GOAL_STATUS = {
    "✓ Выше цели": calc.GOAL_ABOVE,
    "≈ Около цели": calc.GOAL_NEAR,
    "↓ Ниже цели": calc.GOAL_BELOW,
}
CONTROL_DATE = date(2026, 10, 3)  # значение =TODAY() на момент сохранения книги


@pytest.fixture(scope="module")
def s():
    return ref.settings()


@pytest.fixture(scope="module")
def rows(s):
    return calc.compute_ledger(ref.trades(), s)


def _d(v):
    return v.date() if isinstance(v, datetime) else v


def test_trade_count(rows):
    assert len(rows) == len(ref.journal()) == 113


def test_journal_rows(rows):
    """Каждая расчётная колонка листа «Журнал сделок»."""
    for row, x in zip(rows, ref.journal(), strict=True):
        assert row.trade.fx_rate == approx(x["курсрасчета"]), row.seq
        assert row.deposit_before == approx(x["депозитдосделки,₽"]), row.seq
        assert row.risk_base == approx(x["рисквденьгах,₽"]), row.seq
        assert row.risk_ccy == approx(x["рискввалютесделки"]), row.seq
        assert row.net_pnl == approx(x["чистыйp&l(ввалютесделки)"]), row.seq
        assert row.net_base == approx(x["чистыйp&l,₽"]), row.seq
        assert row.r == approx(x["rмультипликатор"]), row.seq
        assert row.ret == approx(x["доходностьсделки,%"]), row.seq
        assert row.deposit_after == approx(x["депозитпослесделки,₽"]), row.seq
        assert row.outcome == OUTCOME[x["итог"]], row.seq
        assert row.peak == approx(x["пикбаланса,₽"]), row.seq
        assert row.drawdown == approx(x["просадкаотпика,%"]), row.seq
        assert row.win_streak == x["серияпобед"], row.seq
        assert row.loss_streak == x["серияпоражений"], row.seq
        assert row.day_pnl == approx(x["p&lдня(накоп.),₽"]), row.seq
        assert row.day_ret == approx(x["результатдня,%"]), row.seq
        assert row.week_pnl == approx(x["p&lнедели(накоп.),₽"]), row.seq
        assert row.week_ret == approx(x["результатнедели,%"]), row.seq
        assert row.quarter_pnl == approx(x["p&lквартала(накоп.),₽"]), row.seq
        assert row.quarter_ret == approx(x["результатквартала,%"]), row.seq
        assert (x["лимитыпослесделки"] == "✅ OK") == (not row.limits_after), row.seq
        assert (x["сделкаприпревышенномлимите?"] == "⛔ Да") == row.violation, row.seq


def test_dashboard(rows, s):
    """Лист «Дашборд»: итоговый баланс, win rate, профит-фактор, макс. просадка и т.д."""
    m = calc.summary(rows, s)
    lv = lambda label: ref.label_value("Дашборд", label)  # noqa: E731
    assert m["current_balance"] == approx(lv("Текущий баланс"))
    assert m["total_pnl"] == approx(lv("Общая прибыль"))
    assert m["total_return"] == approx(lv("Общая доходность"))
    assert m["trades"] == lv("Всего сделок")
    assert m["wins"] == lv("Прибыльных сделок")
    assert m["losses"] == lv("Убыточных сделок")
    assert m["win_rate"] == approx(lv("Win rate"))
    assert m["profit_factor"] == approx(lv("Профит-фактор"))
    assert m["avg_r"] == approx(lv("Средний R (все"))
    assert m["avg_r_win"] == approx(lv("Средний R прибыльных"))
    assert m["avg_r_loss"] == approx(lv("Средний R убыточных"))
    assert m["expectancy"] == approx(lv("Матожидание"))
    assert m["avg_win"] == approx(lv("Средняя прибыль"))
    assert m["avg_loss"] == approx(lv("Средний убыток"))
    assert m["best_trade"] == approx(lv("Лучшая сделка"))
    assert m["worst_trade"] == approx(lv("Худшая сделка"))
    assert m["max_drawdown"] == approx(lv("Макс. просадка"))
    assert m["max_win_streak"] == lv("Макс. серия побед")
    assert m["max_loss_streak"] == lv("Макс. серия поражений")
    assert m["plan_followed_pct"] == approx(lv("Соблюдение торгового плана"))
    assert m["avg_risk"] == approx(lv("Средний риск"))
    assert m["days_limit_exceeded"] == lv("Дней с превышением")
    assert m["weeks_limit_exceeded"] == lv("Недель с превышением")
    assert m["quarters_limit_exceeded"] == lv("Кварталов с превышением")
    assert m["violations"] == lv("Сделок при уже превышенном")
    cur = {c["currency"]: c for c in m["currencies"]}
    assert cur.get("RUB", {"trades": 0})["trades"] == lv("Сделок в RUB")
    assert cur["USD"]["trades"] == lv("Сделок в USD")
    assert cur.get("RUB", {"pnl_base": 0})["pnl_base"] == approx(lv("Чистый P&L RUB-сделок"))
    assert cur["USD"]["pnl_trade_ccy"] == approx(lv("Чистый P&L USD-сделок, $"))
    assert cur["USD"]["pnl_base"] == approx(lv("Чистый P&L USD-сделок в пересчёте"))
    assert cur["USD"]["avg_rate"] == approx(lv("Средний курс"))


def _check_common(p, x, pre: str):
    assert p["trades"] == x["колвосделок"]
    assert p["wins"] == x["прибыльных"]
    assert p["losses"] == x["убыточных"]
    assert p["win_rate"] == approx(x["winrate,%"])
    assert p["start_balance"] == approx(x[f"баланснаначало{pre},₽"])
    assert p["end_balance"] == approx(x[f"баланснаконец{pre},₽"])
    assert p["avg_r"] == approx(x["среднийr"])
    assert p["best_trade"] == approx(x["лучшаясделка,₽"])
    assert p["worst_trade"] == approx(x["худшаясделка,₽"])


def test_day_sheet(rows, s):
    table = {p["start"]: p for p in calc.period_table("day", rows, s)}
    xs = ref.sheet_records("День")
    assert len(table) == len(xs) == 93
    for x in xs:
        p = table[_d(x["дата"])]
        _check_common(p, x, "дня")
        assert p["weekday"] == x["деньнедели"]
        assert p["pnl"] == approx(x["p&lзадень,₽"])
        assert p["return"] == approx(x["доходностьзадень,%"])
        assert p["max_drawdown"] == approx(x["просадка(мин.),%"])
        assert p["plan_followed_pct"] == approx(x["соблюдениеплана,%"])
        assert p["limit_status"] == LIMIT_STATUS[x["статуслимитадня"]]


def test_week_sheet(rows, s):
    table = {p["start"]: p for p in calc.period_table("week", rows, s)}
    checked = 0
    for x in ref.sheet_records("Неделя"):
        start = _d(x["началонедели"])
        if start not in table:  # в Excel есть пустая неделя после последней сделки
            assert x["колвосделок"] == 0
            continue
        p = table[start]
        checked += 1
        _check_common(p, x, "недели")
        assert p["label"] == x["неделя"]
        assert p["week_no"] == x["№недели"]
        assert p["pnl"] == approx(x["p&lзанеделю,₽"])
        assert p["return"] == approx(x["доходностьзанеделю,%"])
        assert (p["profit_factor"] or 0) == approx(x["профитфактор"])
        assert p["max_drawdown"] == approx(x["макс.просадказанеделю,%"])
        assert p["goal_balance"] == approx(x["целевойбаланснаконецнедели,₽"])
        assert p["goal_progress"] == approx(x["выполнениецели,%"])
        assert p["goal_status"] == GOAL_STATUS[x["статус"]]
        assert p["limit_status"] == LIMIT_STATUS[x["статуслимитанедели"]] or p["trades"] == 0
    assert checked == len(table) == 42


def _empty_ok(p, x):
    return p["trades"] == 0 and x["колвосделок"] == 0


def test_month_quarter_year_sheets(rows, s):
    for kind, sheet, start_key, pre, gen in (
        ("month", "Месяц", "началомесяца", "месяц", "месяца"),
        ("quarter", "Квартал", "началоквартала", "квартал", "квартала"),
        ("year", "Год", "началогода", "год", "года"),
    ):
        table = {p["start"]: p for p in calc.period_table(kind, rows, s)}
        xs = ref.sheet_records(sheet)
        for x in xs:
            start = _d(x[start_key]) if kind != "year" else date(int(x["год"]), 1, 1)
            p = table[start]
            _check_common(p, x, gen)
            assert p["pnl"] == approx(x[f"p&lза{pre},₽"])
            assert p["return"] == approx(x[f"доходностьза{pre},%"])
            pf = x["профитфактор"]
            assert (p["profit_factor"] or 0) == approx(pf)
            assert p["max_drawdown"] == approx(x[f"макс.просадказа{pre},%"])
            assert p["plan_followed_pct"] == approx(x["соблюдениеплана,%"])
            if kind == "quarter":
                assert p["limit_rub"] == approx(x["лимитубытка,₽"])
                assert p["limit_status"] == LIMIT_STATUS[x["статуслимитаквартала"]]
            if kind == "year":
                assert p["goal_balance"] == approx(x["целевойбаланснаконецгода,₽"])
                assert p["goal_progress"] == approx(x["выполнениецели,%"])
                assert p["goal_status"] == GOAL_STATUS[x["статус"]]


def test_limits_sheet(rows, s):
    st = calc.limit_status(rows, s, CONTROL_DATE)
    ws = ref.workbook()["Лимиты"]
    for i, p in enumerate(st["periods"]):
        x = [c.value for c in ws[13 + i]]
        assert p["start"] == _d(x[1]) and p["end"] == _d(x[2])
        assert p["start_balance"] == approx(x[3])
        assert p["pnl"] == approx(x[4])
        assert p["result"] == approx(x[5])
        assert p["limit_rub"] == approx(x[7])
        assert p["remaining"] == approx(x[8])
        assert p["status"] == LIMIT_STATUS_3[x[9]]
    assert ws["A18"].value.startswith("✅") and st["status"] == calc.STATUS_OK


def test_limits_on_past_dates_match_day_sheet(rows, s):
    """Статус лимита дня на каждую торговую дату совпадает со статусом листа «День»."""
    for x in ref.sheet_records("День"):
        st = calc.limit_status(rows, s, _d(x["дата"]))
        day = st["periods"][0]
        expected = LIMIT_STATUS[x["статуслимитадня"]]
        assert (day["status"] == calc.STATUS_STOP) == (expected == calc.STATUS_STOP)
        assert day["result"] == approx(x["доходностьзадень,%"])


def test_goals_sheet(rows, s):
    g = calc.goals(rows, s, CONTROL_DATE)
    lv = lambda label: ref.label_value("Цели", label)  # noqa: E731
    assert g["implied_year_from_week"] == approx(lv("→ подразумевает годовую"))
    assert g["implied_week_from_year"] == approx(lv("→ подразумевает недельную"))
    assert g["year"]["start_balance"] == approx(lv("Баланс на начало года"))
    assert g["year"]["target_balance"] == approx(lv("Целевой баланс на конец года"))
    assert g["year"]["actual_balance"] == approx(lv("Факт. баланс сейчас"))
    assert g["year"]["remaining"] == approx(lv("Осталось до цели"))
    assert g["year"]["progress_balance"] == approx(lv("Выполнение годовой цели"))
    assert g["year"]["status"] == GOAL_STATUS[lv("Статус")]
    assert g["avg_week_return"] == pytest.approx(lv("Средняя факт. доходность в неделю"), rel=0.05)
