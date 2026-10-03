"""Статистика, таблицы периодов, лимиты, цели, ряды для графиков."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import calc
from ..services import settings as settings_svc, trades as trades_svc
from .deps import Scope, SessionDep, ledger_for, scope

router = APIRouter(prefix="/api", tags=["Статистика"])

PERIODS = ("day", "week", "month", "quarter", "year")


def _limit_counts(ledger: trades_svc.Ledger, ids: set[int]) -> dict:
    """Нарушения лимитов считаются по каждому счёту отдельно."""
    out = {"days_limit_exceeded": 0, "weeks_limit_exceeded": 0, "quarters_limit_exceeded": 0}
    for lg in ledger.account_ledgers.values() or [ledger]:
        hist = calc.limit_history(lg.rows, lg.settings)
        for key, name in (("days", "days_limit_exceeded"), ("weeks", "weeks_limit_exceeded"),
                          ("quarters", "quarters_limit_exceeded")):
            out[name] += sum(1 for p in hist[key] if set(p["trade_ids"]) & ids)
    return out


@router.get("/stats/summary")
def stats_summary(sc: Scope = Depends(scope), f: trades_svc.Filters = Depends(trades_svc.filters_from_query),
                  session: Session = SessionDep):
    ledger = ledger_for(session, sc)
    rows = trades_svc.apply_filters(ledger, f)
    m = calc.summary(rows, ledger.settings, ledger.rows)
    m.update(calc.others_summary(trades_svc.apply_filters_others(ledger, f), ledger.rows, ledger.settings))
    if ledger.account_ledgers:
        m.update(_limit_counts(ledger, {r.id for r in rows}))
    m["currency"] = ledger.currency
    m["filtered"] = f.active
    m["initial_deposit"] = ledger.settings.initial_deposit
    m["by_grade"] = calc.breakdown_by(rows, "grade")
    m["by_tag"] = calc.breakdown_by(rows, "tag")
    m["sparkline"] = [p.balance for p in calc.equity_path(rows)][-200:]
    return m


@router.get("/stats/periods/{kind}")
def stats_periods(kind: str, sc: Scope = Depends(scope),
                  f: trades_svc.Filters = Depends(trades_svc.filters_from_query), session: Session = SessionDep):
    if kind not in PERIODS:
        raise HTTPException(404, "Неизвестный период")
    ledger = ledger_for(session, sc)
    rows = trades_svc.apply_filters(ledger, f)
    table = calc.period_table(kind, rows, ledger.settings, ledger.rows)
    if ledger.is_combined and len(ledger.accounts) > 1:
        for p in table:  # лимиты задаются на каждом счёте — в сводном виде статус не показываем
            for k in ("limit", "limit_rub", "limit_status"):
                p.pop(k, None)
    return {"currency": ledger.currency, "kind": kind, "items": list(reversed(table))}


@router.get("/stats/breakdown/{field}")
def stats_breakdown(field: str, sc: Scope = Depends(scope),
                    f: trades_svc.Filters = Depends(trades_svc.filters_from_query), session: Session = SessionDep):
    if field not in calc.BREAKDOWN_KEYS:
        raise HTTPException(404, "Неизвестная разбивка")
    ledger = ledger_for(session, sc)
    rows = trades_svc.apply_filters(ledger, f)
    return {"currency": ledger.currency, "field": field, "items": calc.breakdown_by(rows, field)}


def _account_limits(lg: trades_svc.Ledger, on: date) -> dict:
    st = calc.limit_status(lg.rows, lg.settings, on)
    st["account"] = trades_svc.account_brief(lg.account)
    st["currency"] = lg.currency
    return st


@router.get("/limits/status")
def limits_status(account_id: int | None = None, on: date | None = None, session: Session = SessionDep):
    """Статус лимитов на дату (по умолчанию — сегодня). Без account_id — по всем активным счетам."""
    on = on or date.today()
    ledger = trades_svc.load_ledger(session, account_id)
    ledgers = [ledger] if account_id else list(ledger.account_ledgers.values())
    items = [_account_limits(lg, on) for lg in ledgers]
    rank = {calc.STATUS_OK: 0, calc.STATUS_NEAR: 1, calc.STATUS_STOP: 2}
    worst = max((i["status"] for i in items), key=lambda s: rank[s], default=calc.STATUS_OK)
    if account_id and items:
        message = items[0]["message"]
    elif worst == calc.STATUS_STOP:
        names = ", ".join(i["account"]["name"] for i in items if i["status"] == calc.STATUS_STOP)
        message = f"⛔ СТОП — превышен лимит на счёте: {names}"
    elif worst == calc.STATUS_NEAR:
        names = ", ".join(i["account"]["name"] for i in items if i["status"] == calc.STATUS_NEAR)
        message = f"⚠ Лимит почти исчерпан: {names}"
    else:
        message = "✅ Торговля разрешена"
    return {"date": on, "status": worst, "message": message, "accounts": items}


@router.get("/limits/history")
def limits_history(account_id: int | None = None, session: Session = SessionDep):
    ledger = trades_svc.load_ledger(session, account_id)
    ledgers = [ledger] if account_id else list(ledger.account_ledgers.values())
    out = []
    for lg in ledgers:
        hist = calc.limit_history(lg.rows, lg.settings)
        violating = [
            trades_svc.trade_out(lg.trades[i], lg.by_id[i], lg.settings, full=False) for i in hist["violating_trades"]
        ]
        out.append({
            "account": trades_svc.account_brief(lg.account),
            "currency": lg.currency,
            "days": [_strip(p) for p in reversed(hist["days"])],
            "weeks": [_strip(p) for p in reversed(hist["weeks"])],
            "quarters": [_strip(p) for p in reversed(hist["quarters"])],
            "violating_trades": violating,
        })
    return {"accounts": out}


def _strip(p: dict) -> dict:
    return {k: p.get(k) for k in ("kind", "start", "end", "label", "trades", "pnl", "return", "limit",
                                  "limit_rub", "start_balance", "violations")}


@router.get("/goals")
def goals(account_id: int | None = None, currency: str | None = None, session: Session = SessionDep):
    ledger = trades_svc.load_ledger(session, account_id, currency)
    g = calc.goals(ledger.rows, ledger.settings, date.today())
    g["currency"] = ledger.currency
    g["combined"] = ledger.is_combined and len(ledger.accounts) > 1
    return g


@router.get("/charts")
def charts(window: int | None = None, sc: Scope = Depends(scope),
           f: trades_svc.Filters = Depends(trades_svc.filters_from_query), session: Session = SessionDep):
    ledger = ledger_for(session, sc)
    rows = trades_svc.apply_filters(ledger, f)
    window = window or int(settings_svc.get_all(session)["rolling_window"])
    data = calc.chart_series(rows, ledger.settings, ledger.rows, window)
    data["currency"] = ledger.currency
    data["combined"] = ledger.is_combined and len(ledger.accounts) > 1
    return data
