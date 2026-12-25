"""Счета и портфель."""

from __future__ import annotations

from datetime import date, datetime

from fastapi import APIRouter, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import calc
from ..models import Account, CashFlow, FinOperation, Trade
from ..schemas import AccountIn, CashFlowIn, ReconcileIn
from ..services import fx
from ..services import prop as prop_svc
from ..services import settings as settings_svc
from ..services import trades as trades_svc
from .deps import SessionDep

router = APIRouter(prefix="/api", tags=["Счета"])


PROP_FIELDS = (
    "prop_max_loss",
    "prop_max_loss_kind",
    "prop_target",
    "prop_min_days",
    "prop_daily_loss",
    "prop_tz",
    "prop_day_start",
)


def account_out(
    session: Session, account: Account, ledger: trades_svc.Ledger | None = None
) -> dict:
    ledger = ledger or trades_svc.account_ledger(session, account)
    open_risk = calc.others_summary(ledger.others, ledger.rows, ledger.settings)["open_risk"]
    metrics = calc.summary(ledger.rows, ledger.settings)
    flows = [f.amount for f in account.cash_flows]
    balance = account.initial_deposit + metrics["total_pnl"] + sum(flows)
    pnl = metrics["total_pnl"]
    return {
        "id": account.id,
        "name": account.name,
        "base_currency": account.base_currency,
        "broker": account.broker,
        "description": account.description,
        "color": account.color,
        "initial_deposit": account.initial_deposit,
        "limit_day": account.limit_day,
        "limit_week": account.limit_week,
        "limit_quarter": account.limit_quarter,
        "near_ratio": account.near_ratio,
        "grade_risk": account.grade_risk,
        "goal_week": account.goal_week,
        "goal_year": account.goal_year,
        "position": account.position,
        "archived": account.archived,
        "status": account.status,
        "in_capital": account.in_capital,
        **{k: getattr(account, k) for k in PROP_FIELDS},
        "prop": prop_svc.prop_status(account, ledger, open_risk),
        "corrections": sum(f.amount for f in account.cash_flows if f.kind == "correction"),
        "trades": len(ledger.rows),
        "open_trades": sum(1 for t in ledger.others if t.status == "open"),
        "balance": balance,
        "pnl": pnl,
        "return": pnl / account.initial_deposit if account.initial_deposit else 0.0,
        "win_rate": metrics["win_rate"],
        "max_drawdown": metrics["max_drawdown"],
        "deposits": sum(x for x in flows if x > 0),
        "withdrawals": -sum(x for x in flows if x < 0),
        "payouts": -sum(f.amount for f in account.cash_flows if f.kind == "payout"),
    }


@router.get("/accounts")
def list_accounts(include_archived: bool = True, session: Session = SessionDep):
    query = select(Account).order_by(Account.archived, Account.position, Account.id)
    if not include_archived:
        query = query.where(Account.archived.is_(False))
    return [account_out(session, a) for a in session.scalars(query)]


def _apply(account: Account, data: AccountIn, creating: bool) -> None:
    values = data.model_dump(exclude_unset=not creating)
    defaults = settings_svc.ACCOUNT_DEFAULTS
    for k, v in values.items():
        if v is None and creating and k in defaults:
            v = defaults[k]
        if v is not None or k in ("broker", "description", "color", *PROP_FIELDS):
            setattr(account, k, v)


@router.post("/accounts", status_code=201)
def create_account(data: AccountIn, session: Session = SessionDep):
    if session.scalar(select(Account).where(Account.name == data.name.strip())):
        raise HTTPException(409, "Счёт с таким названием уже есть")
    account = Account()
    _apply(account, data, creating=True)
    account.name = data.name.strip()
    account.position = (session.scalar(select(func.max(Account.position))) or 0) + 1
    session.add(account)
    session.commit()
    return account_out(session, account)


@router.put("/accounts/{account_id}")
def update_account(account_id: int, data: AccountIn, session: Session = SessionDep):
    account = trades_svc.get_account(session, account_id)
    other = session.scalar(
        select(Account).where(Account.name == data.name.strip(), Account.id != account_id)
    )
    if other:
        raise HTTPException(409, "Счёт с таким названием уже есть")
    currency_changed = data.base_currency != account.base_currency
    _apply(account, data, creating=False)
    session.flush()
    if currency_changed:
        # Курс пересчёта сделок в новую валюту счёта
        default_rate = float(settings_svc.get_all(session)["default_usd_rate"])
        for trade in session.scalars(select(Trade).where(Trade.account_id == account.id)):
            trades_svc.resolve_fx(session, trade, account, default_rate)
    session.commit()
    return account_out(session, account)


@router.delete("/accounts/{account_id}", status_code=204)
def delete_account(account_id: int, session: Session = SessionDep):
    account = trades_svc.get_account(session, account_id)
    n = session.scalar(
        select(func.count()).select_from(Trade).where(Trade.account_id == account.id)
    )
    if n:
        raise HTTPException(
            409, f"На счёте {n} сделок. Перенесите или удалите их, либо отправьте счёт в архив."
        )
    session.delete(account)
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
    for account in session.scalars(
        select(Account).order_by(Account.archived, Account.position, Account.id)
    ):
        info = account_out(session, account)
        conv = {
            c: info["balance"] * calc.conversion_rate(account.base_currency, c, rate.rate)
            for c in currencies
        }
        conv_pnl = {
            c: info["pnl"] * calc.conversion_rate(account.base_currency, c, rate.rate)
            for c in currencies
        }
        if not account.archived:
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


# Движения средств: пополнения, выводы, выплаты (Payouts в Notion)


def cash_flow_out(flow: CashFlow, linked: dict[int, int] | None = None) -> dict:
    return {
        "id": flow.id,
        "account_id": flow.account_id,
        "at": flow.at,
        "amount": flow.amount,
        "kind": flow.kind,
        "comment": flow.comment,
        "fin_operation_id": (linked or {}).get(flow.id),
    }


def _linked_ops(session: Session) -> dict[int, int]:
    """Движения, созданные операциями «Финансов» (перевод с/на кошелёк, выплата)."""
    rows = session.execute(
        select(FinOperation.cash_flow_id, FinOperation.id).where(
            FinOperation.cash_flow_id.is_not(None)
        )
    )
    return dict(rows.all())


def _editable(session: Session, flow: CashFlow | None) -> CashFlow:
    if flow is None:
        raise HTTPException(404, "Операция не найдена")
    if flow.id in _linked_ops(session):
        raise HTTPException(
            409, "Движение создано операцией в разделе «Финансы» — измените или удалите его там"
        )
    return flow


@router.get("/accounts/{account_id}/cashflows")
def list_cash_flows(account_id: int, session: Session = SessionDep):
    account = trades_svc.get_account(session, account_id)
    linked = _linked_ops(session)
    return [cash_flow_out(f, linked) for f in account.cash_flows]


def _signed(data: CashFlowIn) -> float:
    return data.amount if data.kind == "deposit" else -data.amount


@router.post("/accounts/{account_id}/cashflows", status_code=201)
def add_cash_flow(account_id: int, data: CashFlowIn, session: Session = SessionDep):
    account = trades_svc.get_account(session, account_id)
    flow = CashFlow(
        account_id=account.id,
        at=data.at.replace(tzinfo=None),
        amount=_signed(data),
        kind=data.kind,
        comment=data.comment,
    )
    session.add(flow)
    session.commit()
    return cash_flow_out(flow)


@router.post("/accounts/{account_id}/reconcile", status_code=201)
def reconcile(account_id: int, data: ReconcileIn, session: Session = SessionDep):
    """Сверка с брокером: разница между реальным балансом и расчётным записывается корректировкой -
    история сделок не правится."""
    account = trades_svc.get_account(session, account_id)
    diff = round(data.balance - account_out(session, account)["balance"], 2)
    if abs(diff) < 0.005:
        return {"diff": 0.0}
    session.add(
        CashFlow(
            account_id=account.id,
            at=(data.at or datetime.now()).replace(tzinfo=None, microsecond=0),
            amount=diff,
            kind="correction",
            comment=data.comment or "Сверка с брокером",
        )
    )
    session.commit()
    return {"diff": diff}


@router.put("/cashflows/{flow_id}")
def update_cash_flow(flow_id: int, data: CashFlowIn, session: Session = SessionDep):
    flow = _editable(session, session.get(CashFlow, flow_id))
    flow.at, flow.amount, flow.kind, flow.comment = (
        data.at.replace(tzinfo=None),
        _signed(data),
        data.kind,
        data.comment,
    )
    session.commit()
    return cash_flow_out(flow)


@router.delete("/cashflows/{flow_id}", status_code=204)
def delete_cash_flow(flow_id: int, session: Session = SessionDep):
    flow = _editable(session, session.get(CashFlow, flow_id))
    session.delete(flow)
    session.commit()
