"""Личные финансы: кошельки, операции, бюджеты, регулярные платежи, инвестиции, периоды и капитал."""

from __future__ import annotations

from datetime import date, datetime, timedelta

from fastapi import APIRouter, File, HTTPException, Query, Response, UploadFile
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import calc
from .. import fincalc as fc
from ..models import (
    FinBudget,
    FinCategory,
    FinHolding,
    FinMilestone,
    FinOperation,
    FinPeriodGoal,
    FinRecurring,
    FinWish,
    Instrument,
    Setting,
    Wallet,
)
from ..schemas import (
    FinBudgetIn,
    FinCategoryIn,
    FinGoalIn,
    FinHoldingIn,
    FinIncomeGoalIn,
    FinMilestonesIn,
    FinOperationIn,
    FinRecurringIn,
    FinWishIn,
    PeriodKind,
    WalletIn,
)
from ..services import finance as fin
from ..services import settings as settings_svc
from ..services import trades as trades_svc
from .deps import SessionDep, not_found

router = APIRouter(prefix="/api/fin", tags=["Финансы"])

OP_KINDS = {"income": "Доход", "expense": "Расход", "transfer": "Перевод", "invest": "Инвестиция"}
HOLDING_KINDS = {
    "stock": "Акция",
    "bond": "Облигация",
    "fund": "Фонд",
    "crypto": "Крипта",
    "deposit": "Вклад",
    "other": "Другое",
}
UNITS = {"day": "день", "week": "неделя", "month": "месяц", "year": "год"}
PERIODS = {"week": "Неделя", "month": "Месяц", "quarter": "Квартал", "year": "Год"}


class Ctx:
    """Книга и курсы на один запрос."""

    def __init__(self, session: Session, sync: bool = True):
        fin.process_due(session)
        self.book = fin.build_book(session)
        self.rate = fin.rate_fn(session, self.book.start if sync else None)
        self.today = date.today()

    def rub(self, amount: float, ccy: str, day: date | None = None) -> float:
        return amount * self.rate(day or self.today, ccy)


def _get(session: Session, model, oid: int, what: str):
    obj = session.get(model, oid)
    if obj is None:
        raise not_found(what)
    return obj


def _commit(session: Session, msg: str = "Такая запись уже есть") -> None:
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(409, msg)


@router.get("/meta")
def meta(session: Session = SessionDep):
    return {
        "wallet_kinds": fin.WALLET_KINDS,
        "op_kinds": OP_KINDS,
        "holding_kinds": HOLDING_KINDS,
        "units": UNITS,
        "periods": PERIODS,
        "goal_defaults": fin.goal_defaults(session),
    }


# Кошельки


def wallet_out(wallet: Wallet, ctx: Ctx) -> dict:
    wallet_in = ctx.book.wallet_by_id.get(wallet.id) or fc.WalletIn(
        wallet.id, wallet.name, wallet.currency, wallet.initial_balance, wallet.opened_at
    )
    bal = fc.wallet_balance(ctx.book, wallet_in)
    ops = [o for o in ctx.book.ops if o.wallet_id == wallet.id or o.to_wallet_id == wallet.id]
    return {
        "id": wallet.id,
        "name": wallet.name,
        "kind": wallet.kind,
        "currency": wallet.currency,
        "initial_balance": wallet.initial_balance,
        "opened_at": wallet.opened_at,
        "in_capital": wallet.in_capital,
        "color": wallet.color,
        "position": wallet.position,
        "archived": wallet.archived,
        "comment": wallet.comment,
        "balance": bal,
        "balance_rub": ctx.rub(bal, wallet.currency),
        "operations": len(ops),
        "last_at": ops[-1].at if ops else None,
    }


@router.get("/wallets")
def list_wallets(session: Session = SessionDep):
    ctx = Ctx(session)
    ws = session.scalars(select(Wallet).order_by(Wallet.archived, Wallet.position, Wallet.id))
    return [wallet_out(w, ctx) for w in ws]


@router.post("/wallets", status_code=201)
def create_wallet(data: WalletIn, session: Session = SessionDep):
    wallet = Wallet(**data.model_dump())
    session.add(wallet)
    _commit(session, "Кошелёк с таким названием уже есть")
    return wallet_out(wallet, Ctx(session, sync=False))


@router.put("/wallets/{wid}")
def update_wallet(wid: int, data: WalletIn, session: Session = SessionDep):
    wallet = _get(session, Wallet, wid, "Кошелёк")
    for k, v in data.model_dump().items():
        setattr(wallet, k, v)
    _commit(session, "Кошелёк с таким названием уже есть")
    return wallet_out(wallet, Ctx(session, sync=False))


@router.delete("/wallets/{wid}", status_code=204)
def delete_wallet(wid: int, session: Session = SessionDep):
    wallet = _get(session, Wallet, wid, "Кошелёк")
    n = session.scalar(
        select(func.count(FinOperation.id)).where(
            or_(FinOperation.wallet_id == wid, FinOperation.to_wallet_id == wid)
        )
    )
    if n:
        raise HTTPException(
            409, f"В кошельке {n} операций — удалите их или отправьте кошелёк в архив"
        )
    used = session.scalars(
        select(FinRecurring.name).where(
            or_(FinRecurring.wallet_id == wid, FinRecurring.to_wallet_id == wid)
        )
    ).all()
    if used:
        names = ", ".join(f"«{x}»" for x in used)
        raise HTTPException(
            409,
            f"Кошелёк используется в регулярных платежах: {names} — выберите в них другой кошелёк "
            "или удалите их",
        )
    session.delete(wallet)
    session.commit()


# Категории


def category_out(category: FinCategory, used: dict[int, int]) -> dict:
    return {
        "id": category.id,
        "kind": category.kind,
        "name": category.name,
        "color": category.color,
        "position": category.position,
        "archived": category.archived,
        "operations": used.get(category.id, 0),
    }


@router.get("/categories")
def list_categories(session: Session = SessionDep):
    used = dict(
        session.execute(
            select(FinOperation.category_id, func.count(FinOperation.id)).group_by(
                FinOperation.category_id
            )
        ).all()
    )
    query = select(FinCategory).order_by(
        FinCategory.kind, FinCategory.archived, FinCategory.position, FinCategory.id
    )
    return [category_out(c, used) for c in session.scalars(query)]


@router.post("/categories", status_code=201)
def create_category(data: FinCategoryIn, session: Session = SessionDep):
    category = FinCategory(**data.model_dump())
    if not data.position:
        category.position = (
            session.scalar(
                select(func.max(FinCategory.position)).where(FinCategory.kind == data.kind)
            )
            or 0
        ) + 1
    session.add(category)
    _commit(session, "Такая категория уже есть")
    return category_out(category, {})


@router.put("/categories/{cid}")
def update_category(cid: int, data: FinCategoryIn, session: Session = SessionDep):
    category = _get(session, FinCategory, cid, "Категория")
    for k, v in data.model_dump().items():
        setattr(category, k, v)
    _commit(session, "Такая категория уже есть")
    return category_out(category, {})


@router.delete("/categories/{cid}", status_code=204)
def delete_category(cid: int, session: Session = SessionDep):
    category = _get(session, FinCategory, cid, "Категория")
    n = session.scalar(select(func.count(FinOperation.id)).where(FinOperation.category_id == cid))
    if n:
        raise HTTPException(409, f"Категория используется в {n} операциях — отправьте её в архив")
    session.delete(category)
    session.commit()


# Операции


def _brief(obj, *extra: str) -> dict | None:
    if obj is None:
        return None
    return {"id": obj.id, "name": obj.name, **{k: getattr(obj, k) for k in extra}}


def op_out(op: FinOperation, ctx: Ctx | None = None) -> dict:
    ccy = (
        op.wallet.currency
        if op.wallet
        else (op.trading_account.base_currency if op.trading_account else "RUB")
    )
    to_ccy = (
        op.to_wallet.currency
        if op.to_wallet
        else (op.trading_account.base_currency if op.trading_account else None)
    )
    return {
        "id": op.id,
        "at": op.at,
        "kind": op.kind,
        "amount": op.amount,
        "currency": ccy,
        "flow": op.flow,
        "wallet": _brief(op.wallet, "currency"),
        "to_wallet": _brief(op.to_wallet, "currency"),
        "to_amount": op.to_amount,
        "to_currency": to_ccy,
        "category": _brief(op.category, "kind"),
        "description": op.description,
        "comment": op.comment,
        "trading_account": _brief(op.trading_account, "base_currency"),
        "cash_flow_id": op.cash_flow_id,
        "holding": _brief(op.holding, "kind"),
        "quantity": op.quantity,
        "recurring_id": op.recurring_id,
        "amount_rub": ctx.rub(op.amount, ccy, op.at.date()) if ctx else None,
    }


def _need(cond, msg: str) -> None:
    if not cond:
        raise HTTPException(422, msg)


def _validate(session: Session, data: FinOperationIn) -> FinOperationIn:
    d = data.model_copy()
    if d.wallet_id is not None:
        _get(session, Wallet, d.wallet_id, "Кошелёк")
    if d.to_wallet_id is not None:
        _get(session, Wallet, d.to_wallet_id, "Кошелёк получателя")
    acc = trades_svc.get_account(session, d.trading_account_id) if d.trading_account_id else None
    if d.category_id is not None:
        cat = _get(session, FinCategory, d.category_id, "Категория")
        _need(d.kind not in ("income", "expense") or cat.kind == d.kind, "Категория не того типа")
    if d.kind == "income" and acc is not None and acc.in_capital:
        # Вывод с торгового счёта, который входит в капитал, - это перевод между своими счетами, а не доход
        d.kind, d.to_wallet_id, d.wallet_id, d.category_id = "transfer", d.wallet_id, None, None
        if d.to_amount is not None:  # для дохода to_amount - сколько списано со счёта
            d.amount, d.to_amount = d.to_amount, d.amount
    if d.kind in ("income", "expense"):
        _need(d.wallet_id, "Укажите кошелёк")
        _need(d.kind == "income" or acc is None, "Расход не связывается с торговым счётом")
        d.to_wallet_id = d.flow = None
    elif d.kind == "transfer":
        d.category_id = d.holding_id = d.flow = None
        if acc is not None:
            _need(
                bool(d.wallet_id) != bool(d.to_wallet_id),
                "Перевод с торговым счётом: укажите либо кошелёк-источник, либо кошелёк-получатель",
            )
        else:
            _need(d.wallet_id and d.to_wallet_id, "Укажите оба кошелька")
            _need(d.wallet_id != d.to_wallet_id, "Кошельки должны различаться")
            src, dst = session.get(Wallet, d.wallet_id), session.get(Wallet, d.to_wallet_id)
            if d.to_amount is None and src.currency != dst.currency:
                d.to_amount = fin._amount_in(d.amount, src.currency, dst.currency, d.at, session)
    elif d.kind == "invest":
        _need(
            d.wallet_id and d.holding_id and d.flow,
            "Укажите кошелёк, позицию и направление (покупка/продажа)",
        )
        _get(session, FinHolding, d.holding_id, "Позиция")
        d.trading_account_id = d.to_wallet_id = d.category_id = None
    if d.holding_id is not None and d.kind not in ("invest", "income"):
        d.holding_id = None
    return d


def _save_op(session: Session, op: FinOperation, data: FinOperationIn) -> FinOperation:
    day = _validate(session, data)
    for k, v in day.model_dump().items():
        setattr(op, k, v)
    session.add(op)
    session.flush()
    fin.sync_cash_flow(session, op)
    session.commit()
    session.refresh(op)
    return op


@router.get("/operations")
def list_operations(
    date_from: date | None = None,
    date_to: date | None = None,
    kind: str | None = Query(default=None, description="через запятую"),
    wallet_id: int | None = None,
    category_id: int | None = None,
    trading_account_id: int | None = None,
    holding_id: int | None = None,
    q: str | None = None,
    limit: int = Query(default=200, le=5000),
    offset: int = 0,
    session: Session = SessionDep,
):
    query = select(FinOperation)
    if date_from:
        query = query.where(FinOperation.at >= datetime.combine(date_from, datetime.min.time()))
    if date_to:
        query = query.where(
            FinOperation.at < datetime.combine(date_to + timedelta(days=1), datetime.min.time())
        )
    if kind:
        query = query.where(FinOperation.kind.in_(kind.split(",")))
    if wallet_id:
        query = query.where(
            or_(FinOperation.wallet_id == wallet_id, FinOperation.to_wallet_id == wallet_id)
        )
    if category_id:
        query = query.where(FinOperation.category_id == category_id)
    if trading_account_id:
        query = query.where(FinOperation.trading_account_id == trading_account_id)
    if holding_id:
        query = query.where(FinOperation.holding_id == holding_id)
    query = query.order_by(FinOperation.at.desc(), FinOperation.id.desc())
    if q:  # SQLite не сравнивает кириллицу без учёта регистра - ищем в Python
        needle = q.strip().casefold()

        def hit(op: FinOperation) -> bool:
            text = " ".join(
                filter(
                    None,
                    (
                        op.description,
                        op.comment,
                        op.category and op.category.name,
                        op.wallet and op.wallet.name,
                        op.to_wallet and op.to_wallet.name,
                    ),
                )
            )
            return needle in text.casefold()

        found = [o for o in session.scalars(query).unique() if hit(o)]
        total, ops = len(found), found[offset : offset + limit]
    else:
        total = session.scalar(select(func.count()).select_from(query.subquery()))
        ops = session.scalars(query.limit(limit).offset(offset)).unique().all()
    ctx = Ctx(session, sync=False)
    items = [op_out(o, ctx) for o in ops]
    return {"total": total, "items": items}


@router.post("/operations", status_code=201)
def create_operation(data: FinOperationIn, session: Session = SessionDep):
    return op_out(_save_op(session, FinOperation(), data))


@router.put("/operations/{oid}")
def update_operation(oid: int, data: FinOperationIn, session: Session = SessionDep):
    return op_out(_save_op(session, _get(session, FinOperation, oid, "Операция"), data))


@router.delete("/operations/{oid}", status_code=204)
def delete_operation(oid: int, session: Session = SessionDep):
    fin.delete_operation(session, _get(session, FinOperation, oid, "Операция"))
    session.commit()


# Бюджеты


@router.get("/budgets")
def budgets(month: date | None = None, session: Session = SessionDep):
    month = month or date.today()
    ctx = Ctx(session)
    near = float(settings_svc.get_all(session)["fin_budget_near"])
    plan = fin.budgets_for(session, month)
    rows = fc.budget_status(ctx.book, ctx.rate, month, plan, near)
    cats = {
        c.name: c for c in session.scalars(select(FinCategory).where(FinCategory.kind == "expense"))
    }
    month_start = date(month.year, month.month, 1)
    custom = {
        b.category_id
        for b in session.scalars(select(FinBudget).where(FinBudget.month == month_start))
    }
    for row in rows:
        category = cats.get(row["category"])
        row["category_id"] = category.id if category else None
        row["custom"] = category is not None and category.id in custom
    # Сравнение с прошлым месяцем и средним за 3 месяца
    prev = [calc.period_bounds("month", month_start - timedelta(days=1))[0]]
    for _ in range(2):
        prev.append(calc.period_bounds("month", prev[-1] - timedelta(days=1))[0])
    hist = [
        fc.flows_in(ctx.book, ctx.rate, fc._start_of(p), fc._end_of(calc.month_end(p)))["expense"]
        for p in prev
    ]
    for row in rows:
        row["prev"] = hist[0].get(row["category"], 0.0)
        row["avg3"] = sum(h.get(row["category"], 0.0) for h in hist) / 3
    total_b = sum(r["budget"] or 0 for r in rows)
    total_s = sum(r["spent"] for r in rows)
    return {
        "month": month_start,
        "label": calc.period_label("month", month_start),
        "items": rows,
        "budget_total": total_b,
        "spent_total": total_s,
        "near": near,
    }


@router.put("/budgets")
def set_budget(data: FinBudgetIn, session: Session = SessionDep):
    cat = _get(session, FinCategory, data.category_id, "Категория")
    if cat.kind != "expense":
        raise HTTPException(422, "Бюджет задаётся для категорий расходов")
    month = date(data.month.year, data.month.month, 1) if data.month else None
    cond = FinBudget.month.is_(None) if month is None else FinBudget.month == month
    budget = session.scalar(select(FinBudget).where(FinBudget.category_id == cat.id, cond))
    if data.amount is None:
        if budget is not None:
            session.delete(budget)
    elif budget is None:
        session.add(FinBudget(category_id=cat.id, month=month, amount=data.amount))
    else:
        budget.amount = data.amount
    session.commit()
    return {"ok": True}


# Регулярные платежи


def recurring_out(recurring: FinRecurring, session: Session, today: date) -> dict:
    wallet = session.get(Wallet, recurring.wallet_id) if recurring.wallet_id else None
    target_wallet = session.get(Wallet, recurring.to_wallet_id) if recurring.to_wallet_id else None
    cat = session.get(FinCategory, recurring.category_id) if recurring.category_id else None
    return {
        "id": recurring.id,
        "name": recurring.name,
        "kind": recurring.kind,
        "amount": recurring.amount,
        "currency": wallet.currency if wallet else "RUB",
        "wallet": _brief(wallet, "currency"),
        "to_wallet": _brief(target_wallet, "currency"),
        "category": _brief(cat, "kind"),
        "wallet_id": recurring.wallet_id,
        "to_wallet_id": recurring.to_wallet_id,
        "category_id": recurring.category_id,
        "every": recurring.every,
        "unit": recurring.unit,
        "next_date": recurring.next_date,
        "end_date": recurring.end_date,
        "auto_create": recurring.auto_create,
        "active": recurring.active,
        "comment": recurring.comment,
        "overdue": recurring.active and recurring.next_date < today,
        "days_left": (recurring.next_date - today).days,
        "monthly": fc.monthly_equivalent(recurring.amount, recurring.every, recurring.unit),
    }


@router.get("/recurring")
def list_recurring(session: Session = SessionDep):
    fin.process_due(session)
    today = date.today()
    items = session.scalars(
        select(FinRecurring).order_by(FinRecurring.active.desc(), FinRecurring.next_date)
    )
    return [recurring_out(r, session, today) for r in items]


def _check_recurring(session: Session, data: FinRecurringIn) -> None:
    if data.kind == "transfer" and not (data.wallet_id and data.to_wallet_id):
        raise HTTPException(422, "Для перевода укажите оба кошелька")
    if data.kind != "transfer" and not data.wallet_id:
        raise HTTPException(422, "Укажите кошелёк")
    for wid in (data.wallet_id, data.to_wallet_id):
        if wid:
            _get(session, Wallet, wid, "Кошелёк")


@router.post("/recurring", status_code=201)
def create_recurring(data: FinRecurringIn, session: Session = SessionDep):
    _check_recurring(session, data)
    recurring = FinRecurring(**data.model_dump())
    session.add(recurring)
    session.commit()
    fin.process_due(session)
    return recurring_out(recurring, session, date.today())


@router.put("/recurring/{rid}")
def update_recurring(rid: int, data: FinRecurringIn, session: Session = SessionDep):
    recurring = _get(session, FinRecurring, rid, "Регулярный платёж")
    _check_recurring(session, data)
    for k, v in data.model_dump().items():
        setattr(recurring, k, v)
    session.commit()
    fin.process_due(session)
    return recurring_out(recurring, session, date.today())


@router.delete("/recurring/{rid}", status_code=204)
def delete_recurring(rid: int, session: Session = SessionDep):
    session.delete(_get(session, FinRecurring, rid, "Регулярный платёж"))
    session.commit()


@router.post("/recurring/{rid}/run")
def run_recurring(rid: int, amount: float | None = None, session: Session = SessionDep):
    """Провести ближайший платёж (сумму можно поправить) и перейти к следующей дате."""
    recurring = _get(session, FinRecurring, rid, "Регулярный платёж")
    if not fin.recurring_ready(recurring):
        raise HTTPException(422, "Кошелёк платежа удалён — выберите другой в настройках платежа")
    op = fin.make_recurring_op(session, recurring, recurring.next_date, amount)
    session.add(op)
    recurring.next_date = fc.advance(recurring.next_date, recurring.every, recurring.unit)
    if recurring.end_date and recurring.next_date > recurring.end_date:
        recurring.active = False
    session.commit()
    session.refresh(op)
    return op_out(op)


@router.post("/recurring/{rid}/skip")
def skip_recurring(rid: int, session: Session = SessionDep):
    recurring = _get(session, FinRecurring, rid, "Регулярный платёж")
    recurring.next_date = fc.advance(recurring.next_date, recurring.every, recurring.unit)
    if recurring.end_date and recurring.next_date > recurring.end_date:
        recurring.active = False
    session.commit()
    return recurring_out(recurring, session, date.today())


# Инвестиции


def holding_out(holding: FinHolding, ctx: Ctx) -> dict:
    hi = ctx.book.holding_by_id.get(holding.id) or fc.HoldingIn(
        holding.id, holding.name, holding.currency, holding.price, holding.kind
    )
    position = fc.position(ctx.book, hi)
    inst = holding.instrument
    return {
        "id": holding.id,
        "name": holding.name,
        "kind": holding.kind,
        "currency": holding.currency,
        "price": holding.price,
        "price_at": holding.price_at,
        "archived": holding.archived,
        "comment": holding.comment,
        "instrument_id": holding.instrument_id,
        "instrument": trades_svc.instrument_out(inst) if inst else None,
        "quantity": position.quantity,
        "avg_price": position.avg_price,
        "cost": position.cost,
        "value": position.value,
        "value_rub": ctx.rub(position.value, holding.currency),
        "unrealized": position.unrealized,
        "unrealized_pct": position.unrealized / position.cost if position.cost else None,
        "realized": position.realized,
        "income": position.income,
        "invested": position.invested,
        "withdrawn": position.withdrawn,
        "total_result": position.unrealized + position.realized + position.income,
    }


@router.get("/holdings")
def list_holdings(session: Session = SessionDep):
    ctx = Ctx(session)
    items = [
        holding_out(h, ctx)
        for h in session.scalars(select(FinHolding).order_by(FinHolding.archived, FinHolding.id))
    ]
    total = sum(i["value_rub"] for i in items if not i["archived"])
    for i in items:
        i["share"] = i["value_rub"] / total if total and not i["archived"] else None
    return items


@router.post("/holdings", status_code=201)
def create_holding(data: FinHoldingIn, session: Session = SessionDep):
    if data.instrument_id:
        _get(session, Instrument, data.instrument_id, "Инструмент")
    holding = FinHolding(
        **data.model_dump(), price_at=datetime.now() if data.price is not None else None
    )
    session.add(holding)
    session.commit()
    return holding_out(holding, Ctx(session, sync=False))


@router.put("/holdings/{hid}")
def update_holding(hid: int, data: FinHoldingIn, session: Session = SessionDep):
    holding = _get(session, FinHolding, hid, "Позиция")
    if data.price != holding.price:
        holding.price_at = datetime.now() if data.price is not None else None
    for k, v in data.model_dump().items():
        setattr(holding, k, v)
    session.commit()
    return holding_out(holding, Ctx(session, sync=False))


@router.delete("/holdings/{hid}", status_code=204)
def delete_holding(hid: int, session: Session = SessionDep):
    holding = _get(session, FinHolding, hid, "Позиция")
    if session.scalar(select(func.count(FinOperation.id)).where(FinOperation.holding_id == hid)):
        raise HTTPException(
            409, "По позиции есть операции — удалите их или отправьте позицию в архив"
        )
    session.delete(holding)
    session.commit()


@router.post("/holdings/refresh")
def refresh_holdings(session: Session = SessionDep):
    return fin.refresh_prices(session)


# Периоды, цели, капитал


@router.get("/periods/{kind}")
def periods(kind: PeriodKind, session: Session = SessionDep):
    ctx = Ctx(session)
    rows = fc.period_table(
        ctx.book, ctx.rate, kind, fin.goal_defaults(session)[kind], fin.period_goals(session, kind)
    )
    rows.reverse()
    done = [r for r in rows if r["end"] < ctx.today and r.get("goal_status")]
    return {
        "kind": kind,
        "items": rows,
        "goal_default": fin.goal_defaults(session)[kind],
        "income_categories": fc.iter_categories(rows, "income"),
        "expense_categories": fc.iter_categories(rows, "expense"),
        "goals_done": sum(1 for r in done if r["goal_status"] == calc.GOAL_ABOVE),
        "goals_total": len(done),
    }


@router.put("/goals")
def set_goal(data: FinGoalIn, session: Session = SessionDep):
    start = calc.period_bounds(data.kind, data.start)[0]
    goal = session.scalar(
        select(FinPeriodGoal).where(FinPeriodGoal.kind == data.kind, FinPeriodGoal.start == start)
    )
    if data.target is None:
        if goal is not None:
            session.delete(goal)
    elif goal is None:
        session.add(FinPeriodGoal(kind=data.kind, start=start, target=data.target))
    else:
        goal.target = data.target
    session.commit()
    return {"ok": True}


def _milestones_out(session: Session) -> dict:
    ctx = Ctx(session)
    capital = fc.capital_parts(
        ctx.book, ctx.rate, None, market=True
    ).total_rub  # как «Капитал» на главной
    rows = session.scalars(
        select(FinMilestone).order_by(FinMilestone.position, FinMilestone.id)
    ).all()
    series = fc.capital_series(ctx.book, ctx.rate, "week", ctx.today) if rows else []
    items = []
    for m in rows:
        reached = capital >= m.target
        first = (
            next((p["start"] for p in series if p["capital"] >= m.target), None)
            if reached
            else None
        )
        items.append(
            {
                "id": m.id,
                "name": m.name,
                "target": m.target,
                "reached": reached,
                "reached_at": first,
            }
        )
    return {
        "capital": capital,
        "start": ctx.book.start,
        "items": items,
        "done": sum(1 for x in items if x["reached"]),
        "total": len(items),
    }


@router.get("/milestones")
def milestones(session: Session = SessionDep):
    """Цель по капиталу: этапы-флажки, пройденные этапы и текущий капитал."""
    return _milestones_out(session)


# Цели-покупки


def _wish_out(w: FinWish, ctx: Ctx) -> dict:
    saved, source = w.saved or 0.0, None
    wallet = ctx.book.wallet_by_id.get(w.wallet_id) if w.wallet_id else None
    if wallet is not None:  # накопление - баланс кошелька в валюте цели
        bal = fc.wallet_balance(ctx.book, wallet)
        saved = bal * ctx.rate(ctx.today, wallet.currency) / (ctx.rate(ctx.today, w.currency) or 1)
        source = {"id": wallet.id, "name": wallet.name, "currency": wallet.currency, "balance": bal}
    saved = max(saved, 0.0)
    remaining = max(w.price - saved, 0.0)
    months_left = None
    if w.target_date and not w.done_at:
        months_left = max(
            (w.target_date.year - ctx.today.year) * 12 + w.target_date.month - ctx.today.month, 0
        )
    return {
        "id": w.id,
        "name": w.name,
        "price": w.price,
        "currency": w.currency,
        "wallet_id": w.wallet_id,
        "wallet": source,
        "saved_manual": w.saved,
        "saved": saved,
        "remaining": remaining,
        "share": saved / w.price if w.price else 0.0,
        "target_date": w.target_date,
        "months_left": months_left,
        "monthly_needed": remaining / months_left
        if months_left
        else (remaining if months_left == 0 and remaining else None),
        "url": w.url,
        "comment": w.comment,
        "position": w.position,
        "done_at": w.done_at,
        "photo_url": f"/media/{w.photo_path}" if w.photo_path else None,
        "thumb_url": f"/media/{w.thumb_path}" if w.thumb_path else None,
        "photo_crop": w.photo_crop if w.photo_path else None,
        "price_rub": w.price * ctx.rate(ctx.today, w.currency),
    }


@router.get("/wishes")
def wishes(session: Session = SessionDep):
    ctx = Ctx(session, sync=False)
    rows = session.scalars(
        select(FinWish).order_by(FinWish.done_at.is_not(None), FinWish.position, FinWish.id)
    ).all()
    return [_wish_out(w, ctx) for w in rows]


def _wish_apply(session: Session, w: FinWish, data: FinWishIn) -> None:
    if data.wallet_id is not None:
        _get(session, Wallet, data.wallet_id, "Кошелёк")
    for k, v in data.model_dump().items():
        setattr(w, k, v.strip() if isinstance(v, str) else v)
    w.url = w.url or None
    w.comment = w.comment or None


@router.post("/wishes", status_code=201)
def create_wish(data: FinWishIn, session: Session = SessionDep):
    w = FinWish()
    _wish_apply(session, w, data)
    w.position = data.position or (session.scalar(select(func.max(FinWish.position))) or 0) + 1
    session.add(w)
    session.commit()
    return _wish_out(w, Ctx(session, sync=False))


@router.put("/wishes/{wid}")
def update_wish(wid: int, data: FinWishIn, session: Session = SessionDep):
    w = _get(session, FinWish, wid, "Цель")
    pos = w.position
    _wish_apply(session, w, data)
    w.position = data.position or pos
    session.commit()
    return _wish_out(w, Ctx(session, sync=False))


def _drop_photo(w: FinWish) -> None:
    from ..services import media as media_svc

    for rel in (w.photo_path, w.thumb_path):
        if rel:
            path = media_svc.media_path(rel)
            if path.exists():
                path.unlink()
    w.photo_path = w.thumb_path = None
    w.photo_crop = None


@router.post("/wishes/{wid}/photo")
async def wish_photo(wid: int, file: UploadFile = File(...), session: Session = SessionDep):
    from ..services import media as media_svc

    w = _get(session, FinWish, wid, "Цель")
    try:
        rel, thumb, _w, _h = media_svc._save_image(await file.read())
    except media_svc.MediaError as e:
        raise HTTPException(422, str(e)) from None
    _drop_photo(w)  # прежнее фото удаляется с диска
    w.photo_path, w.thumb_path = rel, thumb
    session.commit()
    return _wish_out(w, Ctx(session, sync=False))


@router.delete("/wishes/{wid}/photo")
def delete_wish_photo(wid: int, session: Session = SessionDep):
    w = _get(session, FinWish, wid, "Цель")
    _drop_photo(w)
    session.commit()
    return _wish_out(w, Ctx(session, sync=False))


@router.delete("/wishes/{wid}", status_code=204)
def delete_wish(wid: int, session: Session = SessionDep):
    w = _get(session, FinWish, wid, "Цель")
    _drop_photo(w)
    session.delete(w)
    session.commit()


@router.put("/milestones")
def set_milestones(data: FinMilestonesIn, session: Session = SessionDep):
    """Этапы в заданном порядке; сумма каждого не меньше предыдущего (цель на 1 тыс не может идти после цели на 2 тыс)."""
    for prev, x in zip(data.items, data.items[1:]):
        if x.target < prev.target:
            raise HTTPException(
                422,
                f"Этап «{x.name.strip()}» ({x.target:,.0f} ₽) не может идти после «{prev.name.strip()}» "
                f"({prev.target:,.0f} ₽): суммы этапов идут по возрастанию".replace(",", " "),
            )
    for milestone in session.scalars(select(FinMilestone)):
        session.delete(milestone)
    for i, x in enumerate(data.items):
        session.add(FinMilestone(name=x.name.strip(), target=x.target, position=i))
    session.commit()
    return _milestones_out(session)


def _parts_out(session: Session, ctx: Ctx, parts: fc.CapitalParts) -> dict:
    def item(obj, ccy: str, bal: float, **extra) -> dict:
        return {
            "id": obj.id,
            "name": obj.name,
            "currency": ccy,
            "balance": bal,
            "rub": ctx.rub(bal, ccy),
            **extra,
        }

    wallets = [
        item(
            ctx.book.wallet_by_id[i],
            ctx.book.wallet_by_id[i].currency,
            b,
            kind=session.get(Wallet, i).kind,
        )
        for i, b in parts.wallets.items()
    ]
    trading = [
        item(ctx.book.trading_by_id[i], ctx.book.trading_by_id[i].currency, b)
        for i, b in parts.trading.items()
    ]
    inv = [
        item(ctx.book.holding_by_id[i], ctx.book.holding_by_id[i].currency, b)
        for i, b in parts.investments.items()
    ]
    groups = {"wallets": wallets, "trading": trading, "investments": inv}
    totals = {k: sum(x["rub"] for x in v) for k, v in groups.items()}
    usd = ctx.rate(ctx.today, "USD")
    return {
        **groups,
        "totals": totals,
        "by_currency": parts.by_currency,
        "total_rub": parts.total_rub,
        "total_usd": parts.total_rub / usd if usd else None,
        "usd_rate": usd,
    }


@router.get("/overview")
def overview(
    date_from: date | None = None, date_to: date | None = None, session: Session = SessionDep
):
    """Главная «Капитал»: состав капитала, показатели периода, месяцы, бюджеты, ближайшие платежи."""
    ctx = Ctx(session)
    today = ctx.today
    start = datetime.combine(date_from, datetime.min.time()) if date_from else None
    end = datetime.combine(date_to, datetime.max.time()) if date_to else None
    summary = fc.summary(ctx.book, ctx.rate, start, end)
    parts = _parts_out(session, ctx, summary.pop("parts"))
    month_start = date(today.year, today.month, 1)
    month = fc.flows_in(
        ctx.book, ctx.rate, fc._start_of(month_start), fc._end_of(calc.month_end(month_start))
    )
    months = fc.period_table(
        ctx.book,
        ctx.rate,
        "month",
        fin.goal_defaults(session)["month"],
        fin.period_goals(session, "month"),
    )[-12:]
    near = float(settings_svc.get_all(session)["fin_budget_near"])
    budget = fc.budget_status(ctx.book, ctx.rate, today, fin.budgets_for(session, today), near)
    upcoming = [
        recurring_out(r, session, today)
        for r in session.scalars(
            select(FinRecurring)
            .where(
                FinRecurring.active.is_(True), FinRecurring.next_date <= today + timedelta(days=30)
            )
            .order_by(FinRecurring.next_date)
        )
    ]
    cur_goals = {}
    defaults = fin.goal_defaults(session)
    for kind in ("week", "month", "quarter", "year"):
        period_start = calc.period_bounds(kind, today)[0]
        goals = fin.period_goals(session, kind)
        cur_goals[kind] = fc.period_row(
            ctx.book,
            ctx.rate,
            kind,
            today,
            goals.get(period_start, defaults[kind]),
            period_start in goals,
        )
    return {
        **summary,
        "parts": parts,
        "month": {
            "start": month_start,
            "label": calc.period_label("month", month_start),
            "income": sum(month["income"].values()),
            "expense": sum(month["expense"].values()),
            "trading": month["trading"],
            "result": sum(month["income"].values())
            - sum(month["expense"].values())
            + month["trading"],
        },
        "months": months,
        "budget": budget,
        "upcoming": upcoming,
        "current": cur_goals,
        "start": ctx.book.start,
    }


@router.get("/income-goal")
def income_goal(session: Session = SessionDep):
    """Цель дохода в месяц и план торгового портфеля по месяцам."""
    ctx = Ctx(session)
    settings = settings_svc.get_all(session)
    day = lambda k: date.fromisoformat(settings[k]) if settings.get(k) else None  # noqa: E731
    return fc.income_goal(
        ctx.book,
        ctx.rate,
        ctx.today,
        float(settings["fin_income_goal"]),
        day("fin_income_goal_date"),
        day("fin_income_plan_start"),
        bool(settings.get("fin_income_count_work", True)),
        float(settings.get("fin_income_tax", 0.13)),
    )


@router.put("/income-goal")
def set_income_goal(data: FinIncomeGoalIn, session: Session = SessionDep):
    """Сохранить цель. Новая сумма, дата или «с начала» - план стартует с текущего месяца."""
    settings = settings_svc.get_all(session)
    old = (
        float(settings["fin_income_goal"]),
        settings.get("fin_income_goal_date"),
        bool(settings.get("fin_income_count_work", True)),
    )
    new_date = data.goal_date.isoformat() if data.goal_date else None
    values = {
        "fin_income_goal": data.goal,
        "fin_income_goal_date": new_date,
        "fin_income_count_work": data.count_work,
        "fin_income_tax": data.tax,
    }
    if data.plan_start:
        values["fin_income_plan_start"] = data.plan_start.replace(day=1).isoformat()
    elif old != (data.goal, new_date, data.count_work) or not settings.get("fin_income_plan_start"):
        values["fin_income_plan_start"] = date.today().replace(day=1).isoformat()
    for key, value in values.items():
        row = session.get(Setting, key)
        if row is None:
            session.add(Setting(key=key, value=value))
        else:
            row.value = value
    session.commit()
    return income_goal(session)


@router.get("/capital/change")
def capital_change(session: Session = SessionDep):
    """Изменение капитала за периоды и по месяцам: сбережения, трейдинг, переоценка; просадка от пика."""
    ctx = Ctx(session)
    return fc.capital_change(ctx.book, ctx.rate, ctx.today)


@router.get("/capital")
def capital(kind: PeriodKind = "week", session: Session = SessionDep):
    ctx = Ctx(session)
    return fc.capital_series(ctx.book, ctx.rate, kind)


# Импорт и экспорт Excel


@router.post("/import/xlsx")
async def import_xlsx(
    file: UploadFile = File(...), initial_wallet: str = "Карта", session: Session = SessionDep
):
    """Импорт книги «Личные финансы». Лист «Фьючерсы» не импортируется."""
    from ..services import import_finance

    content = await file.read()
    return import_finance.commit(session, content, initial_wallet.strip() or "Карта")


@router.get("/export/xlsx")
def export_xlsx(
    date_from: date | None = None, date_to: date | None = None, session: Session = SessionDep
):
    from ..services import fin_report
    from .io import _disposition

    data, period = fin_report.build(session, date_from, date_to)
    name = f"Личные_финансы_с {period[0]:%d.%m.%Y} по {period[1]:%d.%m.%Y}.xlsx"
    return Response(
        data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers=_disposition(name),
    )
