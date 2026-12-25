"""Личные финансы: сборка данных для fincalc, операции со связью с торговыми счетами, регулярные платежи,
цены инвестиций, справочники по умолчанию."""

from __future__ import annotations

import time as _time
from datetime import date, datetime

import httpx
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import calc
from .. import fincalc as fc
from ..models import (
    Account,
    CashFlow,
    FinBudget,
    FinCategory,
    FinHolding,
    FinOperation,
    FinPeriodGoal,
    FinRecurring,
    Wallet,
)
from . import fx
from . import settings as settings_svc
from . import trades as trades_svc

# Категории книги «Личные финансы» + новые для интеграции с трейдингом и инвестициями
DEFAULT_CATEGORIES = {
    "income": [
        "Зарплата",
        "Инвестиции (фондовый рынок)",
        "Крипто-трейдинг (доп.)",
        "Прочее",
        "Выплата пропа",
        "Дивиденды и купоны",
        "Кэшбэк и проценты",
    ],
    "expense": [
        "Жильё",
        "Еда",
        "Транспорт",
        "Здоровье",
        "Развлечения",
        "Подписки",
        "Одежда",
        "Образование",
        "Прочее",
        "Проценты по кредитам",
        "Комиссии и налоги",
        "Трейдинг: оплата челленджей",
    ],
}
WALLET_KINDS = {
    "card": "Карта",
    "cash": "Наличные",
    "bank": "Банковский счёт",
    "broker": "Брокерский счёт",
    "crypto": "Криптокошелёк",
    "other": "Другое",
}


def seed(session: Session) -> None:
    if session.query(FinCategory).first() is None:
        for kind, names in DEFAULT_CATEGORIES.items():
            for i, n in enumerate(names):
                session.add(FinCategory(kind=kind, name=n, position=i))
        session.commit()


def goal_defaults(session: Session) -> dict[str, float]:
    settings = settings_svc.get_all(session)
    return {k: float(settings[f"fin_goal_{k}"]) for k in ("week", "month", "quarter", "year")}


# Курсы

_last_sync: dict[str, float] = {}


def rate_fn(session: Session, start: date | None = None) -> fc.RateFn:
    """Курс ₽ за единицу валюты на дату (кэш ЦБ, при отсутствии - курс по умолчанию)."""
    default = float(settings_svc.get_all(session)["default_usd_rate"])
    if start and _time.time() - _last_sync.get("fin", 0) > 3600:
        _last_sync["fin"] = _time.time()
        try:
            fx.sync_range(session, start, date.today())
            session.commit()
        except Exception:
            session.rollback()
    memo: dict[date, float] = {}

    def rate(day: date, ccy: str) -> float:
        if ccy == "RUB":
            return 1.0
        if day not in memo:
            memo[day] = fx.cached_rate(session, day, default)
        return memo[day]

    return rate


# Сборка книги


def _trading_in(session: Session, account: Account) -> fc.TradingIn:
    ledger = trades_svc.account_ledger(session, account)
    pnl = tuple((r.trade.entry_at, r.net_base) for r in ledger.rows)
    flows = tuple((f.at, f.amount) for f in account.cash_flows)
    linked = set(
        session.scalars(
            select(FinOperation.cash_flow_id).where(FinOperation.cash_flow_id.is_not(None))
        )
    )
    external = tuple(
        (f.at, f.amount) for f in account.cash_flows if f.id not in linked
    )  # не переводом из кошелька - деньги извне
    days = (
        [account.created_at.date()]
        + [r.day for r in ledger.rows]
        + [f.at.date() for f in account.cash_flows]
    )
    return fc.TradingIn(
        account.id,
        account.name,
        account.base_currency,
        bool(account.in_capital) and not account.archived,
        min(days),
        account.initial_deposit,
        pnl,
        flows,
        external,
    )


def op_in(op: FinOperation) -> fc.OpIn:
    return fc.OpIn(
        id=op.id,
        at=op.at,
        kind=op.kind,
        amount=op.amount,
        wallet_id=op.wallet_id,
        flow=op.flow,
        category=op.category.name if op.category else None,
        to_wallet_id=op.to_wallet_id,
        to_amount=op.to_amount,
        trading_account_id=op.trading_account_id,
        holding_id=op.holding_id,
        quantity=op.quantity,
    )


def build_book(session: Session) -> fc.Book:
    wallets = session.scalars(select(Wallet)).all()
    return fc.Book(
        wallets=[
            fc.WalletIn(
                w.id,
                w.name,
                w.currency,
                w.initial_balance,
                w.opened_at,
                w.in_capital and not w.archived,
            )
            for w in wallets
        ],
        ops=[op_in(o) for o in session.scalars(select(FinOperation)).unique()],
        trading=[_trading_in(session, a) for a in session.scalars(select(Account))],
        holdings=[
            fc.HoldingIn(h.id, h.name, h.currency, h.price, h.kind)
            for h in session.scalars(select(FinHolding))
        ],
    )


def period_goals(session: Session, kind: str) -> dict[date, float]:
    return {
        g.start: g.target
        for g in session.scalars(select(FinPeriodGoal).where(FinPeriodGoal.kind == kind))
    }


def budgets_for(session: Session, month: date) -> dict[str, float]:
    """Бюджеты месяца: общий бюджет категории, переопределённый бюджетом конкретного месяца."""
    month_start = date(month.year, month.month, 1)
    out: dict[str, float] = {}
    for budget, cat in session.execute(
        select(FinBudget, FinCategory).join(FinCategory, FinBudget.category_id == FinCategory.id)
    ):
        if budget.month is None and cat.name not in out:
            out[cat.name] = budget.amount
    for budget, cat in session.execute(
        select(FinBudget, FinCategory).join(FinCategory, FinBudget.category_id == FinCategory.id)
    ):
        if budget.month == month_start:
            out[cat.name] = budget.amount
    return out


# Операции и связь с торговыми счетами


def _wallet(session: Session, wid: int | None) -> Wallet | None:
    if wid is None:
        return None
    wallet = session.get(Wallet, wid)
    if wallet is None:
        raise HTTPException(404, "Кошелёк не найден")
    return wallet


def _amount_in(amount: float, src: str, dst: str, at: datetime, session: Session) -> float:
    if src == dst or (src in calc.USD_LIKE and dst in calc.USD_LIKE):
        return amount
    rate = fx.get_usd_rate(
        session, at.date(), float(settings_svc.get_all(session)["default_usd_rate"])
    ).rate
    return round(amount * calc.conversion_rate(src, dst, rate), 2)


def sync_cash_flow(session: Session, op: FinOperation) -> None:
    """Перевод на/с торгового счёта и выплата пропа отражаются движением средств торгового счёта."""
    if op.cash_flow_id:
        old = session.get(CashFlow, op.cash_flow_id)
        if old is not None:
            session.delete(old)
        op.cash_flow_id = None
        session.flush()
    if not op.trading_account_id:
        return
    acc = trades_svc.get_account(session, op.trading_account_id)
    if op.kind == "transfer" and op.wallet_id and not op.to_wallet_id:  # кошелёк → торговый счёт
        src = _wallet(session, op.wallet_id)
        amount = (
            op.to_amount
            if op.to_amount is not None
            else _amount_in(op.amount, src.currency, acc.base_currency, op.at, session)
        )
        op.to_amount = amount
        cash_flow = CashFlow(
            account_id=acc.id,
            at=op.at,
            amount=amount,
            kind="deposit",
            comment=op.description or "Перевод из кошелька",
        )
    elif op.kind == "transfer" and op.to_wallet_id and not op.wallet_id:  # торговый счёт → кошелёк
        dst = _wallet(session, op.to_wallet_id)
        # amount - списано с торгового счёта (в его валюте), to_amount - зачислено в кошелёк
        if op.to_amount is None:
            op.to_amount = _amount_in(op.amount, acc.base_currency, dst.currency, op.at, session)
        cash_flow = CashFlow(
            account_id=acc.id,
            at=op.at,
            amount=-op.amount,
            kind="withdrawal",
            comment=op.description or "Вывод в кошелёк",
        )
    elif op.kind == "income":  # выплата с торгового (проп) счёта
        wallet = _wallet(session, op.wallet_id)
        paid = (
            op.to_amount
            if op.to_amount is not None
            else _amount_in(op.amount, wallet.currency, acc.base_currency, op.at, session)
        )
        op.to_amount = paid
        cash_flow = CashFlow(
            account_id=acc.id,
            at=op.at,
            amount=-paid,
            kind="payout",
            comment=op.description or "Выплата",
        )
    else:
        return
    session.add(cash_flow)
    session.flush()
    op.cash_flow_id = cash_flow.id


def delete_operation(session: Session, op: FinOperation) -> None:
    if op.cash_flow_id:
        cash_flow = session.get(CashFlow, op.cash_flow_id)
        if cash_flow is not None:
            session.delete(cash_flow)
    session.delete(op)


# Регулярные платежи


def recurring_ready(recurring: FinRecurring) -> bool:
    """Кошельки платежа на месте (удалённый кошелёк обнуляет ссылку - провести такой платёж нельзя)."""
    return recurring.wallet_id is not None and (
        recurring.kind != "transfer" or recurring.to_wallet_id is not None
    )


def make_recurring_op(
    session: Session, recurring: FinRecurring, on: date, amount: float | None = None
) -> FinOperation:
    at = datetime.combine(on, datetime.min.time()).replace(hour=12)
    amount = amount or recurring.amount
    to_amount = None
    if (
        recurring.kind == "transfer"
    ):  # зачисление в валюте получателя - по курсу на дату платежа, как в ручном переводе
        src, dst = _wallet(session, recurring.wallet_id), _wallet(session, recurring.to_wallet_id)
        if src.currency != dst.currency:
            to_amount = _amount_in(amount, src.currency, dst.currency, at, session)
    return FinOperation(
        at=at,
        kind=recurring.kind,
        amount=amount,
        to_amount=to_amount,
        wallet_id=recurring.wallet_id,
        to_wallet_id=recurring.to_wallet_id if recurring.kind == "transfer" else None,
        category_id=recurring.category_id if recurring.kind != "transfer" else None,
        description=recurring.name,
        comment=recurring.comment,
        recurring_id=recurring.id,
    )


def process_due(session: Session, today: date | None = None) -> int:
    """Автосоздание операций по наступившим регулярным платежам с флагом auto_create."""
    today = today or date.today()
    created = 0
    for recurring in session.scalars(
        select(FinRecurring).where(
            FinRecurring.active.is_(True), FinRecurring.auto_create.is_(True)
        )
    ).all():
        if not recurring_ready(recurring):
            continue
        for day in fc.occurrences(
            recurring.next_date, recurring.every, recurring.unit, today, recurring.end_date
        ):
            session.add(make_recurring_op(session, recurring, day))
            recurring.next_date = fc.advance(day, recurring.every, recurring.unit)
            created += 1
        if recurring.end_date and recurring.next_date > recurring.end_date:
            recurring.active = False
    if created:
        session.commit()
    return created


# Цены инвестиций (Мосбиржа)

MOEX_URL = "https://iss.moex.com/iss/engines/stock/markets/{market}/securities/{secid}.json"


def moex_price(secid: str) -> float | None:
    for market in ("shares", "bonds"):
        try:
            response = httpx.get(
                MOEX_URL.format(market=market, secid=secid),
                params={
                    "iss.meta": "off",
                    "iss.only": "marketdata,securities",
                    "marketdata.columns": "BOARDID,LAST,MARKETPRICE,LCURRENTPRICE",
                    "securities.columns": "BOARDID,FACEVALUE,PREVPRICE",
                },
                timeout=5,
            )
            data = response.json()
        except Exception:
            continue
        market_data = data.get("marketdata", {}).get("data", [])
        sec = {row[0]: row for row in data.get("securities", {}).get("data", [])}
        for row in market_data:
            board, last, mprice, lcur = row
            price = last or mprice or lcur or (sec.get(board) or [None, None, None])[2]
            if price:
                if market == "bonds":  # цена облигации - в % от номинала
                    face = (sec.get(board) or [None, 1000])[1] or 1000
                    price = price * face / 100
                return float(price)
    return None


def refresh_prices(session: Session) -> dict:
    """Обновить цены позиций с инструментом Мосбиржи. Остальные цены вводятся вручную."""
    updated, skipped = 0, []
    for holding in session.scalars(select(FinHolding).where(FinHolding.archived.is_(False))):
        inst = holding.instrument
        if (
            inst
            and (inst.exchange or "").upper() in ("MOEX", "RUS", "MOEX_BONDS")
            and holding.currency == "RUB"
        ):
            price = moex_price(inst.symbol)
            if price:
                holding.price, holding.price_at = price, datetime.now()
                updated += 1
                continue
        skipped.append(holding.name)
    session.commit()
    return {"updated": updated, "skipped": skipped}
