"""Личные финансы: сборка данных для fincalc, операции со связью с торговыми счетами, регулярные платежи,
цены инвестиций, справочники по умолчанию."""
from __future__ import annotations

import time as _time
from datetime import date, datetime

import httpx
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import calc, fincalc as fc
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
from . import fx, settings as settings_svc, trades as trades_svc

# Категории книги «Личные финансы» + новые для интеграции с трейдингом и инвестициями
DEFAULT_CATEGORIES = {
    "income": ["Зарплата", "Инвестиции (фондовый рынок)", "Крипто-трейдинг (доп.)", "Прочее", "Выплата пропа",
               "Дивиденды и купоны", "Кэшбэк и проценты"],
    "expense": ["Жильё", "Еда", "Транспорт", "Здоровье", "Развлечения", "Подписки", "Одежда", "Образование", "Прочее",
                "Проценты по кредитам", "Комиссии и налоги", "Трейдинг: оплата челленджей"],
}
WALLET_KINDS = {"card": "Карта", "cash": "Наличные", "bank": "Банковский счёт", "broker": "Брокерский счёт",
                "crypto": "Криптокошелёк", "other": "Другое"}


def seed(session: Session) -> None:
    if session.query(FinCategory).first() is None:
        for kind, names in DEFAULT_CATEGORIES.items():
            for i, n in enumerate(names):
                session.add(FinCategory(kind=kind, name=n, position=i))
        session.commit()


def goal_defaults(session: Session) -> dict[str, float]:
    s = settings_svc.get_all(session)
    return {k: float(s[f"fin_goal_{k}"]) for k in ("week", "month", "quarter", "year")}


# --- Курсы -----------------------------------------------------------------------------------------------

_last_sync: dict[str, float] = {}


def rate_fn(session: Session, start: date | None = None) -> fc.RateFn:
    """Курс ₽ за единицу валюты на дату (кэш ЦБ, при отсутствии — курс по умолчанию)."""
    default = float(settings_svc.get_all(session)["default_usd_rate"])
    if start and _time.time() - _last_sync.get("fin", 0) > 3600:
        _last_sync["fin"] = _time.time()
        try:
            fx.sync_range(session, start, date.today())
            session.commit()
        except Exception:
            session.rollback()
    memo: dict[date, float] = {}

    def rate(d: date, ccy: str) -> float:
        if ccy == "RUB":
            return 1.0
        if d not in memo:
            memo[d] = fx.cached_rate(session, d, default)
        return memo[d]

    return rate


# --- Сборка книги ---------------------------------------------------------------------------------------


def _trading_in(session: Session, a: Account) -> fc.TradingIn:
    lg = trades_svc.account_ledger(session, a)
    pnl = tuple((r.trade.entry_at, r.net_base) for r in lg.rows)
    flows = tuple((f.at, f.amount) for f in a.cash_flows)
    linked = set(session.scalars(select(FinOperation.cash_flow_id).where(FinOperation.cash_flow_id.is_not(None))))
    external = tuple((f.at, f.amount) for f in a.cash_flows if f.id not in linked)  # не переводом из кошелька — деньги извне
    days = [a.created_at.date()] + [r.day for r in lg.rows] + [f.at.date() for f in a.cash_flows]
    return fc.TradingIn(a.id, a.name, a.base_currency, bool(a.in_capital) and not a.archived, min(days),
                        a.initial_deposit, pnl, flows, external)


def op_in(o: FinOperation) -> fc.OpIn:
    return fc.OpIn(id=o.id, at=o.at, kind=o.kind, amount=o.amount, wallet_id=o.wallet_id, flow=o.flow,
                   category=o.category.name if o.category else None, to_wallet_id=o.to_wallet_id,
                   to_amount=o.to_amount, trading_account_id=o.trading_account_id,
                   holding_id=o.holding_id, quantity=o.quantity)


def build_book(session: Session) -> fc.Book:
    wallets = session.scalars(select(Wallet)).all()
    return fc.Book(
        wallets=[fc.WalletIn(w.id, w.name, w.currency, w.initial_balance, w.opened_at, w.in_capital and not w.archived)
                 for w in wallets],
        ops=[op_in(o) for o in session.scalars(select(FinOperation)).unique()],
        trading=[_trading_in(session, a) for a in session.scalars(select(Account))],
        holdings=[fc.HoldingIn(h.id, h.name, h.currency, h.price, h.kind) for h in session.scalars(select(FinHolding))],
    )


def period_goals(session: Session, kind: str) -> dict[date, float]:
    return {g.start: g.target for g in session.scalars(select(FinPeriodGoal).where(FinPeriodGoal.kind == kind))}


def budgets_for(session: Session, month: date) -> dict[str, float]:
    """Бюджеты месяца: общий бюджет категории, переопределённый бюджетом конкретного месяца."""
    ms = date(month.year, month.month, 1)
    out: dict[str, float] = {}
    for b, cat in session.execute(select(FinBudget, FinCategory).join(FinCategory, FinBudget.category_id == FinCategory.id)):
        if b.month is None and cat.name not in out:
            out[cat.name] = b.amount
    for b, cat in session.execute(select(FinBudget, FinCategory).join(FinCategory, FinBudget.category_id == FinCategory.id)):
        if b.month == ms:
            out[cat.name] = b.amount
    return out


# --- Операции и связь с торговыми счетами -----------------------------------------------------------------


def _wallet(session: Session, wid: int | None) -> Wallet | None:
    if wid is None:
        return None
    w = session.get(Wallet, wid)
    if w is None:
        raise HTTPException(404, "Кошелёк не найден")
    return w


def _amount_in(amount: float, src: str, dst: str, at: datetime, session: Session) -> float:
    if src == dst or (src in calc.USD_LIKE and dst in calc.USD_LIKE):
        return amount
    rate = fx.get_usd_rate(session, at.date(), float(settings_svc.get_all(session)["default_usd_rate"])).rate
    return round(amount * calc.conversion_rate(src, dst, rate), 2)


def sync_cash_flow(session: Session, o: FinOperation) -> None:
    """Перевод на/с торгового счёта и выплата пропа отражаются движением средств торгового счёта."""
    if o.cash_flow_id:
        old = session.get(CashFlow, o.cash_flow_id)
        if old is not None:
            session.delete(old)
        o.cash_flow_id = None
        session.flush()
    if not o.trading_account_id:
        return
    acc = trades_svc.get_account(session, o.trading_account_id)
    if o.kind == "transfer" and o.wallet_id and not o.to_wallet_id:  # кошелёк → торговый счёт
        src = _wallet(session, o.wallet_id)
        amount = o.to_amount if o.to_amount is not None else _amount_in(o.amount, src.currency, acc.base_currency, o.at, session)
        o.to_amount = amount
        cf = CashFlow(account_id=acc.id, at=o.at, amount=amount, kind="deposit", comment=o.description or "Перевод из кошелька")
    elif o.kind == "transfer" and o.to_wallet_id and not o.wallet_id:  # торговый счёт → кошелёк
        dst = _wallet(session, o.to_wallet_id)
        # amount — списано с торгового счёта (в его валюте), to_amount — зачислено в кошелёк
        if o.to_amount is None:
            o.to_amount = _amount_in(o.amount, acc.base_currency, dst.currency, o.at, session)
        cf = CashFlow(account_id=acc.id, at=o.at, amount=-o.amount, kind="withdrawal", comment=o.description or "Вывод в кошелёк")
    elif o.kind == "income":  # выплата с торгового (проп) счёта
        w = _wallet(session, o.wallet_id)
        paid = o.to_amount if o.to_amount is not None else _amount_in(o.amount, w.currency, acc.base_currency, o.at, session)
        o.to_amount = paid
        cf = CashFlow(account_id=acc.id, at=o.at, amount=-paid, kind="payout", comment=o.description or "Выплата")
    else:
        return
    session.add(cf)
    session.flush()
    o.cash_flow_id = cf.id


def delete_operation(session: Session, o: FinOperation) -> None:
    if o.cash_flow_id:
        cf = session.get(CashFlow, o.cash_flow_id)
        if cf is not None:
            session.delete(cf)
    session.delete(o)


# --- Регулярные платежи ---------------------------------------------------------------------------------


def recurring_ready(r: FinRecurring) -> bool:
    """Кошельки платежа на месте (удалённый кошелёк обнуляет ссылку — провести такой платёж нельзя)."""
    return r.wallet_id is not None and (r.kind != "transfer" or r.to_wallet_id is not None)


def make_recurring_op(session: Session, r: FinRecurring, on: date, amount: float | None = None) -> FinOperation:
    at = datetime.combine(on, datetime.min.time()).replace(hour=12)
    amount = amount or r.amount
    to_amount = None
    if r.kind == "transfer":  # зачисление в валюте получателя — по курсу на дату платежа, как в ручном переводе
        src, dst = _wallet(session, r.wallet_id), _wallet(session, r.to_wallet_id)
        if src.currency != dst.currency:
            to_amount = _amount_in(amount, src.currency, dst.currency, at, session)
    return FinOperation(at=at, kind=r.kind, amount=amount, to_amount=to_amount,
                        wallet_id=r.wallet_id, to_wallet_id=r.to_wallet_id if r.kind == "transfer" else None,
                        category_id=r.category_id if r.kind != "transfer" else None, description=r.name,
                        comment=r.comment, recurring_id=r.id)


def process_due(session: Session, today: date | None = None) -> int:
    """Автосоздание операций по наступившим регулярным платежам с флагом auto_create."""
    today = today or date.today()
    created = 0
    for r in session.scalars(select(FinRecurring).where(FinRecurring.active.is_(True), FinRecurring.auto_create.is_(True))).all():
        if not recurring_ready(r):
            continue
        for d in fc.occurrences(r.next_date, r.every, r.unit, today, r.end_date):
            session.add(make_recurring_op(session, r, d))
            r.next_date = fc.advance(d, r.every, r.unit)
            created += 1
        if r.end_date and r.next_date > r.end_date:
            r.active = False
    if created:
        session.commit()
    return created


# --- Цены инвестиций (Мосбиржа) -----------------------------------------------------------------------

MOEX_URL = "https://iss.moex.com/iss/engines/stock/markets/{market}/securities/{secid}.json"


def moex_price(secid: str) -> float | None:
    for market in ("shares", "bonds"):
        try:
            r = httpx.get(MOEX_URL.format(market=market, secid=secid),
                          params={"iss.meta": "off", "iss.only": "marketdata,securities",
                                  "marketdata.columns": "BOARDID,LAST,MARKETPRICE,LCURRENTPRICE",
                                  "securities.columns": "BOARDID,FACEVALUE,PREVPRICE"}, timeout=5)
            data = r.json()
        except Exception:
            continue
        md = data.get("marketdata", {}).get("data", [])
        sec = {row[0]: row for row in data.get("securities", {}).get("data", [])}
        for row in md:
            board, last, mprice, lcur = row
            price = last or mprice or lcur or (sec.get(board) or [None, None, None])[2]
            if price:
                if market == "bonds":  # цена облигации — в % от номинала
                    face = (sec.get(board) or [None, 1000])[1] or 1000
                    price = price * face / 100
                return float(price)
    return None


def refresh_prices(session: Session) -> dict:
    """Обновить цены позиций с инструментом Мосбиржи. Остальные цены вводятся вручную."""
    updated, skipped = 0, []
    for h in session.scalars(select(FinHolding).where(FinHolding.archived.is_(False))):
        inst = h.instrument
        if inst and (inst.exchange or "").upper() in ("MOEX", "RUS", "MOEX_BONDS") and h.currency == "RUB":
            p = moex_price(inst.symbol)
            if p:
                h.price, h.price_at = p, datetime.now()
                updated += 1
                continue
        skipped.append(h.name)
    session.commit()
    return {"updated": updated, "skipped": skipped}
