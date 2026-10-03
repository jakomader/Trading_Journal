"""Счета и портфель."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import calc
from ..models import Account, Trade
from ..schemas import AccountIn
from ..services import fx, trades as trades_svc
from ..services import settings as settings_svc
from .deps import SessionDep

router = APIRouter(prefix="/api", tags=["Счета"])


def account_out(session: Session, a: Account, ledger: trades_svc.Ledger | None = None) -> dict:
    ledger = ledger or trades_svc.account_ledger(session, a)
    balance = ledger.rows[-1].deposit_after if ledger.rows else a.initial_deposit
    return {
        "id": a.id,
        "name": a.name,
        "base_currency": a.base_currency,
        "broker": a.broker,
        "description": a.description,
        "color": a.color,
        "initial_deposit": a.initial_deposit,
        "limit_day": a.limit_day,
        "limit_week": a.limit_week,
        "limit_quarter": a.limit_quarter,
        "near_ratio": a.near_ratio,
        "grade_risk": a.grade_risk,
        "goal_week": a.goal_week,
        "goal_year": a.goal_year,
        "position": a.position,
        "archived": a.archived,
        "trades": len(ledger.rows),
        "balance": balance,
        "pnl": balance - a.initial_deposit,
        "return": (balance - a.initial_deposit) / a.initial_deposit if a.initial_deposit else 0.0,
    }


@router.get("/accounts")
def list_accounts(include_archived: bool = True, session: Session = SessionDep):
    q = select(Account).order_by(Account.archived, Account.position, Account.id)
    if not include_archived:
        q = q.where(Account.archived.is_(False))
    return [account_out(session, a) for a in session.scalars(q)]


def _apply(a: Account, data: AccountIn, creating: bool) -> None:
    values = data.model_dump(exclude_unset=not creating)
    defaults = settings_svc.ACCOUNT_DEFAULTS
    for k, v in values.items():
        if v is None and creating and k in defaults:
            v = defaults[k]
        if v is not None or k in ("broker", "description", "color"):
            setattr(a, k, v)


@router.post("/accounts", status_code=201)
def create_account(data: AccountIn, session: Session = SessionDep):
    if session.scalar(select(Account).where(Account.name == data.name.strip())):
        raise HTTPException(409, "Счёт с таким названием уже есть")
    a = Account()
    _apply(a, data, creating=True)
    a.name = data.name.strip()
    a.position = (session.scalar(select(func.max(Account.position))) or 0) + 1
    session.add(a)
    session.commit()
    return account_out(session, a)


@router.put("/accounts/{account_id}")
def update_account(account_id: int, data: AccountIn, session: Session = SessionDep):
    a = trades_svc.get_account(session, account_id)
    other = session.scalar(select(Account).where(Account.name == data.name.strip(), Account.id != account_id))
    if other:
        raise HTTPException(409, "Счёт с таким названием уже есть")
    currency_changed = data.base_currency != a.base_currency
    _apply(a, data, creating=False)
    session.flush()
    if currency_changed:
        # Курс пересчёта сделок в новую валюту счёта
        default_rate = float(settings_svc.get_all(session)["default_usd_rate"])
        for t in session.scalars(select(Trade).where(Trade.account_id == a.id)):
            trades_svc.resolve_fx(session, t, a, default_rate)
    session.commit()
    return account_out(session, a)


@router.delete("/accounts/{account_id}", status_code=204)
def delete_account(account_id: int, session: Session = SessionDep):
    a = trades_svc.get_account(session, account_id)
    n = session.scalar(select(func.count()).select_from(Trade).where(Trade.account_id == a.id))
    if n:
        raise HTTPException(409, f"На счёте {n} сделок. Перенесите или удалите их, либо отправьте счёт в архив.")
    session.delete(a)
    session.commit()


@router.get("/portfolio")
def portfolio(session: Session = SessionDep):
    """Текущие балансы всех счетов в RUB / USD / USDT по текущему курсу ЦБ."""
    default_rate = float(settings_svc.get_all(session)["default_usd_rate"])
    rate = fx.current_usd_rate(session, default_rate)
    currencies = ["RUB", "USD", "USDT"]
    items = []
    totals = {c: 0.0 for c in currencies}
    totals_pnl = {c: 0.0 for c in currencies}
    for a in session.scalars(select(Account).order_by(Account.archived, Account.position, Account.id)):
        info = account_out(session, a)
        conv = {c: info["balance"] * calc.conversion_rate(a.base_currency, c, rate.rate) for c in currencies}
        conv_pnl = {c: info["pnl"] * calc.conversion_rate(a.base_currency, c, rate.rate) for c in currencies}
        if not a.archived:
            for c in currencies:
                totals[c] += conv[c]
                totals_pnl[c] += conv_pnl[c]
        items.append({**info, "balance_in": conv, "pnl_in": conv_pnl})
    return {
        "date": date.today(),
        "usd_rub": rate.rate,
        "rate_source": rate.source,
        "rate_date": rate.cbr_date,
        "warning": rate.warning,
        "accounts": items,
        "totals": totals,
        "totals_pnl": totals_pnl,
    }
