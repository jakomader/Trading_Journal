"""Счета и портфель."""
from __future__ import annotations

from datetime import date, datetime

from fastapi import APIRouter, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import calc
from ..models import Account, CashFlow, FinOperation, Trade
from ..schemas import AccountIn, CashFlowIn, ReconcileIn
from ..services import fx, prop as prop_svc, trades as trades_svc
from ..services import settings as settings_svc
from .deps import SessionDep

router = APIRouter(prefix="/api", tags=["Счета"])


PROP_FIELDS = ("prop_max_loss", "prop_max_loss_kind", "prop_target", "prop_min_days", "prop_daily_loss", "prop_tz", "prop_day_start")


def account_out(session: Session, a: Account, ledger: trades_svc.Ledger | None = None) -> dict:
    ledger = ledger or trades_svc.account_ledger(session, a)
    open_risk = calc.others_summary(ledger.others, ledger.rows, ledger.settings)["open_risk"]
    m = calc.summary(ledger.rows, ledger.settings)
    flows = [f.amount for f in a.cash_flows]
    balance = a.initial_deposit + m["total_pnl"] + sum(flows)
    pnl = m["total_pnl"]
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
        "status": a.status,
        "in_capital": a.in_capital,
        **{k: getattr(a, k) for k in PROP_FIELDS},
        "prop": prop_svc.prop_status(a, ledger, open_risk),
        "corrections": sum(f.amount for f in a.cash_flows if f.kind == "correction"),
        "trades": len(ledger.rows),
        "open_trades": sum(1 for t in ledger.others if t.status == "open"),
        "balance": balance,
        "pnl": pnl,
        "return": pnl / a.initial_deposit if a.initial_deposit else 0.0,
        "win_rate": m["win_rate"],
        "max_drawdown": m["max_drawdown"],
        "deposits": sum(x for x in flows if x > 0),
        "withdrawals": -sum(x for x in flows if x < 0),
        "payouts": -sum(f.amount for f in a.cash_flows if f.kind == "payout"),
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
        if v is not None or k in ("broker", "description", "color", *PROP_FIELDS):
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


# --- Движения средств: пополнения, выводы, выплаты (Payouts в Notion) -------------------


def cash_flow_out(f: CashFlow, linked: dict[int, int] | None = None) -> dict:
    return {"id": f.id, "account_id": f.account_id, "at": f.at, "amount": f.amount, "kind": f.kind,
            "comment": f.comment, "fin_operation_id": (linked or {}).get(f.id)}


def _linked_ops(session: Session) -> dict[int, int]:
    """Движения, созданные операциями «Финансов» (перевод с/на кошелёк, выплата)."""
    rows = session.execute(select(FinOperation.cash_flow_id, FinOperation.id).where(FinOperation.cash_flow_id.is_not(None)))
    return dict(rows.all())


def _editable(session: Session, f: CashFlow | None) -> CashFlow:
    if f is None:
        raise HTTPException(404, "Операция не найдена")
    if f.id in _linked_ops(session):
        raise HTTPException(409, "Движение создано операцией в разделе «Финансы» — измените или удалите его там")
    return f


@router.get("/accounts/{account_id}/cashflows")
def list_cash_flows(account_id: int, session: Session = SessionDep):
    a = trades_svc.get_account(session, account_id)
    linked = _linked_ops(session)
    return [cash_flow_out(f, linked) for f in a.cash_flows]


def _signed(data: CashFlowIn) -> float:
    return data.amount if data.kind == "deposit" else -data.amount


@router.post("/accounts/{account_id}/cashflows", status_code=201)
def add_cash_flow(account_id: int, data: CashFlowIn, session: Session = SessionDep):
    a = trades_svc.get_account(session, account_id)
    f = CashFlow(account_id=a.id, at=data.at.replace(tzinfo=None), amount=_signed(data), kind=data.kind,
                 comment=data.comment)
    session.add(f)
    session.commit()
    return cash_flow_out(f)


@router.post("/accounts/{account_id}/reconcile", status_code=201)
def reconcile(account_id: int, data: ReconcileIn, session: Session = SessionDep):
    """Сверка с брокером: разница между реальным балансом и расчётным записывается корректировкой —
    история сделок не правится."""
    a = trades_svc.get_account(session, account_id)
    diff = round(data.balance - account_out(session, a)["balance"], 2)
    if abs(diff) < 0.005:
        return {"diff": 0.0}
    session.add(CashFlow(account_id=a.id, at=(data.at or datetime.now()).replace(tzinfo=None, microsecond=0), amount=diff,
                         kind="correction", comment=data.comment or "Сверка с брокером"))
    session.commit()
    return {"diff": diff}


@router.put("/cashflows/{flow_id}")
def update_cash_flow(flow_id: int, data: CashFlowIn, session: Session = SessionDep):
    f = _editable(session, session.get(CashFlow, flow_id))
    f.at, f.amount, f.kind, f.comment = data.at.replace(tzinfo=None), _signed(data), data.kind, data.comment
    session.commit()
    return cash_flow_out(f)


@router.delete("/cashflows/{flow_id}", status_code=204)
def delete_cash_flow(flow_id: int, session: Session = SessionDep):
    f = _editable(session, session.get(CashFlow, flow_id))
    session.delete(f)
    session.commit()
