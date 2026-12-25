"""Правила проп-фирмы на счёте: дневной убыток по часам фирмы, макс. убыток (фиксированный или плавающий),
цель по прибыли, минимум торговых дней. Считается из сделок на каждый запрос."""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from ..models import Account


def _state(used_share: float | None, near: float) -> str:
    if used_share is None:
        return "ok"
    return "stop" if used_share >= 1 - 1e-9 else "near" if used_share >= near else "ok"


def firm_day(account: Account, now: datetime | None = None) -> tuple[datetime, datetime]:
    """Начало и конец текущего «дня» фирмы в локальном времени компьютера (как хранятся сделки)."""
    try:
        zone = ZoneInfo(account.prop_tz) if account.prop_tz else None
    except ZoneInfoNotFoundError:
        zone = None
    hour = account.prop_day_start or 0
    local_now = (now or datetime.now()).astimezone()
    firm_now = local_now.astimezone(zone) if zone else local_now
    start = firm_now.replace(hour=hour, minute=0, second=0, microsecond=0)
    if firm_now < start:
        start -= timedelta(days=1)
    end = start + timedelta(days=1)
    to_local = lambda d: d.astimezone().replace(tzinfo=None)  # noqa: E731
    return to_local(start), to_local(end)


def prop_status(
    account: Account, ledger, open_risk: float, now: datetime | None = None
) -> dict | None:
    if not any(
        [account.prop_max_loss, account.prop_target, account.prop_min_days, account.prop_daily_loss]
    ):
        return None
    start_bal = float(account.initial_deposit)
    flows = sum(f.amount for f in account.cash_flows)
    rows = ledger.rows
    balance = start_bal + sum(r.net_base for r in rows) + flows
    near = float(account.near_ratio or 0.75)
    out: dict = {"balance": balance, "start": start_bal, "open_risk": open_risk}

    if account.prop_daily_loss:
        first_day, today = firm_day(account, now)
        limit = start_bal * account.prop_daily_loss
        realized = sum(
            r.net_base for r in rows if first_day <= (r.trade.exit_at or r.trade.entry_at) < today
        )
        used = max(-realized, 0.0) + open_risk
        out["daily"] = {
            "limit": limit,
            "realized": realized,
            "used": used,
            "left": limit - used,
            "share": used / limit if limit else None,
            "state": _state(used / limit if limit else None, near),
            "day_from": first_day,
            "day_to": today,
            "tz": account.prop_tz or "локальное время",
            "day_start": account.prop_day_start or 0,
        }
    if account.prop_max_loss:
        amount = start_bal * account.prop_max_loss
        high = start_bal
        bal = start_bal
        for row in rows:  # максимум баланса по закрытым сделкам (движения средств сдвигают базу)
            bal = row.deposit_after
            high = max(high, bal)
        kind = account.prop_max_loss_kind or "static"
        floor = start_bal - amount if kind == "static" else high - amount
        if kind == "trailing_lock":
            floor = min(floor, start_bal)  # плавает за максимумом, пока не дойдёт до уровня старта
        room = balance - floor
        out["max_loss"] = {
            "kind": kind,
            "amount": amount,
            "floor": floor,
            "high": high,
            "room": room,
            "room_at_stops": room - open_risk,
            "share": 1 - room / amount if amount else None,
            "state": _state(1 - (room - open_risk) / amount if amount else None, near),
        }
    if account.prop_target:
        goal = start_bal * account.prop_target
        made = balance - start_bal - flows
        out["target"] = {
            "amount": goal,
            "made": made,
            "share": made / goal if goal else None,
            "state": "done" if made >= goal else "ok",
        }
    if account.prop_min_days:
        days = len({r.day for r in rows})
        out["days"] = {
            "min": account.prop_min_days,
            "done": days,
            "state": "done" if days >= account.prop_min_days else "ok",
        }
    return out
