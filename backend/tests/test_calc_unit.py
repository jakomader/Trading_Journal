"""Юнит-тесты calc.py: блокировка, нарушения, порядок ввода, валюты, объединение счетов."""

from __future__ import annotations

import random
from datetime import date, datetime

import pytest
from app import calc

S = calc.CalcSettings(initial_deposit=100_000, limit_day=0.03, limit_week=0.06, limit_quarter=0.12)


def t(i, when, pnl, risk=0.01, currency="RUB", fx=1.0, commission=0.0, **kw):
    return calc.TradeIn(
        id=i,
        entry_at=when,
        currency=currency,
        fx_rate=fx,
        risk_pct=risk,
        pnl=pnl,
        commission=commission,
        **kw,
    )


def test_basic_formulas():
    rows = calc.compute_ledger([t(1, datetime(2026, 1, 5, 10), 1500, risk=0.01, commission=100)], S)
    r = rows[0]
    assert r.risk_base == 1000
    assert r.net_pnl == 1400
    assert r.r == pytest.approx(1.4)
    assert r.ret == pytest.approx(0.014)
    assert r.deposit_after == 101_400
    assert r.outcome == calc.WIN


def test_usd_trade_conversion_and_r_independent_of_rate():
    a = calc.compute_ledger(
        [t(1, datetime(2026, 1, 5), 100, currency="USD", fx=80.0, risk=0.02)], S
    )[0]
    b = calc.compute_ledger(
        [t(1, datetime(2026, 1, 5), 100, currency="USD", fx=90.0, risk=0.02)], S
    )[0]
    assert a.net_base == 8000 and b.net_base == 9000
    assert a.risk_ccy == pytest.approx(2000 / 80)
    assert a.r == pytest.approx(8000 / 2000)


def test_conversion_rate_rules():
    assert calc.conversion_rate("USD", "RUB", 90) == 90
    assert calc.conversion_rate("USDT", "RUB", 90) == 90
    assert calc.conversion_rate("RUB", "USD", 80) == pytest.approx(1 / 80)
    assert calc.conversion_rate("USDT", "USD", None) == 1
    assert calc.conversion_rate("RUB", "RUB", None) == 1
    assert calc.needs_usd_rub("USD", "RUB") and not calc.needs_usd_rub("USDT", "USD")


def test_breakeven_resets_streaks():
    rows = calc.compute_ledger(
        [
            t(1, datetime(2026, 1, 5), 10),
            t(2, datetime(2026, 1, 6), 10),
            t(3, datetime(2026, 1, 7), 0),
            t(4, datetime(2026, 1, 8), 10),
        ],
        S,
    )
    assert [r.win_streak for r in rows] == [1, 2, 0, 1]
    assert rows[2].outcome == calc.BE


def test_order_of_input_does_not_matter():
    trades = [
        t(i, datetime(2026, 1, 1 + i % 20, i % 24), (-1) ** i * 100 * i) for i in range(1, 60)
    ]
    a = calc.compute_ledger(trades, S)
    shuffled = trades[:]
    random.Random(1).shuffle(shuffled)
    b = calc.compute_ledger(shuffled, S)
    assert [r.id for r in a] == [r.id for r in b]
    assert [r.deposit_after for r in a] == [r.deposit_after for r in b]
    assert all(x.trade.entry_at <= y.trade.entry_at for x, y in zip(a, a[1:]))


def test_violation_flag_after_day_limit():
    day = datetime(2026, 1, 5)
    rows = calc.compute_ledger(
        [t(1, day.replace(hour=10), -3000), t(2, day.replace(hour=12), 500)], S
    )
    assert rows[0].limits_after == ["day"] and not rows[0].violation
    assert rows[1].violation and rows[1].violation_periods == ["day"]


def test_limit_status_near_and_stop():
    d = date(2026, 1, 5)
    near = calc.compute_ledger([t(1, datetime(2026, 1, 5, 10), -2300)], S)
    st = calc.limit_status(near, S, d)
    assert st["periods"][0]["status"] == calc.STATUS_NEAR and st["status"] == calc.STATUS_NEAR
    stop = calc.compute_ledger([t(1, datetime(2026, 1, 5, 10), -3000)], S)
    st = calc.limit_status(stop, S, d)
    assert st["status"] == calc.STATUS_STOP and st["exceeded"] == ["day"]
    assert st["blocked_until"] == date(2026, 1, 6)
    assert st["periods"][0]["remaining"] == 0


def test_block_new_trade_in_current_period_only():
    rows = calc.compute_ledger(
        [t(1, datetime(2026, 1, 5, 10), -7000)], S
    )  # день и неделя превышены
    today = date(2026, 1, 7)  # среда той же недели
    chk = calc.check_new_trade(rows, S, datetime(2026, 1, 7, 11), today)
    assert chk["blocked"] and chk["blocked_until"] == date(2026, 1, 12)
    assert "12.01.2026" in chk["message"]
    # задним числом в тот же (прошедший) день - не блокируем, но это нарушение
    chk_past = calc.check_new_trade(rows, S, datetime(2026, 1, 5, 15), date(2026, 1, 20))
    assert not chk_past["blocked"] and chk_past["violation"]
    # сделка раньше убыточной по времени - лимит ещё не был превышен
    chk_before = calc.check_new_trade(rows, S, datetime(2026, 1, 5, 9), date(2026, 1, 5))
    assert not chk_before["blocked"] and not chk_before["violation"]
    # следующая неделя - свободно
    assert not calc.check_new_trade(rows, S, datetime(2026, 1, 12, 9), date(2026, 1, 12))["blocked"]


def test_edit_existing_trade_excludes_itself():
    rows = calc.compute_ledger([t(1, datetime(2026, 1, 5, 10), -3500)], S)
    chk = calc.check_new_trade(rows, S, datetime(2026, 1, 5, 10), date(2026, 1, 5), trade_id=1)
    assert not chk["blocked"]


def test_quarter_status_and_week_goal():
    rows = calc.compute_ledger(
        [t(1, datetime(2026, 1, 5), 2000), t(2, datetime(2026, 1, 13), 1000)], S
    )
    weeks = calc.period_table("week", rows, S)
    assert [w["week_no"] for w in weeks] == [1, 2]
    assert weeks[1]["goal_balance"] == pytest.approx(100_000 * 1.015**2)
    q = calc.period_table("quarter", rows, S)[0]
    assert q["limit_status"] == calc.STATUS_OK and q["pnl"] == 3000


def test_filtered_summary_uses_subset_equity():
    rows = calc.compute_ledger(
        [
            t(1, datetime(2026, 1, 5), 1000, instrument="A"),
            t(2, datetime(2026, 1, 6), -500, instrument="B"),
            t(3, datetime(2026, 1, 7), 300, instrument="A"),
        ],
        S,
    )
    sub = [r for r in rows if r.trade.instrument == "A"]
    m = calc.summary(sub, S, rows)
    assert m["total_pnl"] == 1300
    assert m["current_balance"] == 100_800
    assert m["max_drawdown"] == 0


def test_combine_ledgers_keeps_r_and_converts():
    rub = calc.compute_ledger([t(1, datetime(2026, 1, 5), 1000, risk=0.01)], S)
    usd_s = calc.CalcSettings(initial_deposit=1000)
    usd = calc.compute_ledger([t(2, datetime(2026, 1, 6), 20, risk=0.01, currency="USDT")], usd_s)
    combined = calc.combine_ledgers([(rub[0], 1.0), (usd[0], 90.0)], 100_000 + 1000 * 90, S)
    assert [r.id for r in combined] == [1, 2]
    assert combined[1].net_base == pytest.approx(1800)
    assert combined[1].r == pytest.approx(usd[0].r) == pytest.approx(2.0)
    assert combined[-1].deposit_after == pytest.approx(190_000 + 1000 + 1800)


def test_rolling_and_histogram():
    rows = calc.compute_ledger(
        [t(i, datetime(2026, 1, i), 1000 if i % 2 else -500) for i in range(1, 11)], S
    )
    roll = calc.rolling(rows, 4)
    assert roll[3]["full"] and roll[3]["win_rate"] == 0.5
    hist = calc.r_histogram(rows)
    assert sum(b["count"] for b in hist) == 10


def test_risk_mismatch():
    assert calc.risk_mismatch("A", 0.02, S)
    assert not calc.risk_mismatch("A", 0.015, S)
    assert not calc.risk_mismatch(None, 0.5, S)
