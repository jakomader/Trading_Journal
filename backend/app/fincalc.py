"""Расчёты личных финансов: балансы кошельков, капитал, периоды с целями, бюджеты, долги, инвестиции.

Модуль не знает о БД. Формулы периодов повторяют книгу «Личные финансы» (листы Неделя / Квартал / Год):
итог = доходы − расходы + результат трейдинга (по журналу сделок),
капитал на конец = капитал на начало + итог, доходность = итог / капитал на начало,
норма сбережений = итог / доходы, целевой капитал = капитал на начало + целевые сбережения,
выполнение = капитал на конец / целевой капитал; статус ✓ ≥ цели, ≈ ≥ 90 %, ↓ ниже.
Капитал считается по валютам и переводится в рубли по курсу на дату, поэтому дополнительно
показывается «прочее изменение» (курсовая переоценка, новые кошельки, старые долги).
"""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

from . import calc

RateFn = Callable[[date, str], float]  # рублей за 1 единицу валюты на дату

INCOME, EXPENSE, TRANSFER, DEBT, INVEST = "income", "expense", "transfer", "debt", "invest"
OUTSIDE_DEPOSIT = "Трейдинг: пополнение счёта вне капитала"
OUTSIDE_PAYOUT = "Выплата пропа"


@dataclass(frozen=True)
class WalletIn:
    id: int
    name: str
    currency: str
    initial: float
    opened_at: date
    in_capital: bool = True


@dataclass(frozen=True)
class OpIn:
    id: int
    at: datetime
    kind: str
    amount: float
    wallet_id: int | None = None
    flow: str | None = None  # debt/invest: in | out (относительно кошелька)
    category: str | None = None
    to_wallet_id: int | None = None
    to_amount: float | None = None
    trading_account_id: int | None = None
    debt_id: int | None = None
    holding_id: int | None = None
    quantity: float | None = None


@dataclass(frozen=True)
class TradingIn:
    """Торговый счёт глазами финансов: события баланса в валюте счёта."""

    id: int
    name: str
    currency: str
    in_capital: bool
    start: date
    initial: float
    pnl: tuple[tuple[datetime, float], ...] = ()  # результат сделок
    flows: tuple[tuple[datetime, float], ...] = ()  # пополнения (+) / выводы и выплаты (−)


@dataclass(frozen=True)
class DebtIn:
    id: int
    name: str
    direction: str  # borrowed | lent
    currency: str
    initial: float
    opened_at: date


@dataclass(frozen=True)
class HoldingIn:
    id: int
    name: str
    currency: str
    price: float | None = None
    kind: str = "stock"


@dataclass
class Book:
    wallets: list[WalletIn]
    ops: list[OpIn]
    trading: list[TradingIn] = field(default_factory=list)
    debts: list[DebtIn] = field(default_factory=list)
    holdings: list[HoldingIn] = field(default_factory=list)

    def __post_init__(self):
        self.ops = sorted(self.ops, key=lambda o: (o.at, o.id))
        self.wallet_by_id = {w.id: w for w in self.wallets}
        self.debt_by_id = {d.id: d for d in self.debts}
        self.holding_by_id = {h.id: h for h in self.holdings}
        self.trading_by_id = {t.id: t for t in self.trading}

    @property
    def start(self) -> date:
        dates = [w.opened_at for w in self.wallets] + [o.at.date() for o in self.ops] + [t.start for t in self.trading] \
            + [d.opened_at for d in self.debts]
        return min(dates) if dates else date.today()


def _end_of(d: date) -> datetime:
    return datetime.combine(d, time.max)


def _start_of(d: date) -> datetime:
    return datetime.combine(d, time.min)


def _not_yet(opened: date, until: datetime | None) -> bool:
    """Начальный остаток действует с начала дня открытия (как «начальный капитал» книги)."""
    return until is not None and opened > (until + timedelta(microseconds=1)).date()


# --- Кошельки ---------------------------------------------------------------------------------------


def wallet_delta(o: OpIn, wallet_id: int) -> float:
    """Изменение баланса кошелька от операции (в валюте кошелька)."""
    d = 0.0
    if o.kind == INCOME and o.wallet_id == wallet_id:
        d += o.amount
    elif o.kind == EXPENSE and o.wallet_id == wallet_id:
        d -= o.amount
    elif o.kind == TRANSFER:
        if o.wallet_id == wallet_id:
            d -= o.amount
        if o.to_wallet_id == wallet_id:
            d += o.to_amount if o.to_amount is not None else o.amount
    elif o.kind in (DEBT, INVEST) and o.wallet_id == wallet_id:
        d += o.amount if o.flow == "in" else -o.amount
    return d


def wallet_balance(book: Book, w: WalletIn, until: datetime | None = None) -> float:
    if _not_yet(w.opened_at, until):
        return 0.0
    bal = w.initial
    for o in book.ops:
        if until is not None and o.at > until:
            break
        bal += wallet_delta(o, w.id)
    return bal


# --- Долги и инвестиции ---------------------------------------------------------------------------------


def debt_balance(book: Book, d: DebtIn, until: datetime | None = None) -> float:
    """Остаток долга (> 0 — долг ещё не погашен). borrowed: я должен, lent: мне должны."""
    if _not_yet(d.opened_at, until):
        return 0.0
    bal = d.initial
    for o in book.ops:
        if until is not None and o.at > until:
            break
        if o.kind != DEBT or o.debt_id != d.id:
            continue
        got = o.amount if o.flow == "in" else -o.amount  # деньги пришли в кошелёк / ушли
        bal += got if d.direction == "borrowed" else -got
    return bal


@dataclass
class Position:
    holding: HoldingIn
    quantity: float = 0.0
    cost: float = 0.0  # стоимость покупки оставшихся бумаг
    realized: float = 0.0  # реализованный результат продаж
    income: float = 0.0  # дивиденды, купоны (операции-доходы, привязанные к позиции)
    invested: float = 0.0  # всего вложено
    withdrawn: float = 0.0  # всего получено от продаж

    @property
    def avg_price(self) -> float | None:
        return self.cost / self.quantity if self.quantity else None

    @property
    def value(self) -> float:
        """Рыночная оценка (если цены нет — по стоимости покупки)."""
        if self.holding.price is not None and self.quantity:
            return self.quantity * self.holding.price
        if self.holding.kind == "deposit" and self.holding.price is not None:
            return self.holding.price
        return self.cost

    @property
    def unrealized(self) -> float:
        return self.value - self.cost


def position(book: Book, h: HoldingIn, until: datetime | None = None) -> Position:
    p = Position(h)
    for o in book.ops:
        if until is not None and o.at > until:
            break
        if o.holding_id != h.id:
            continue
        if o.kind == INVEST:
            qty = o.quantity or 0.0
            if o.flow == "out":  # покупка / пополнение вклада
                p.quantity += qty
                p.cost += o.amount
                p.invested += o.amount
            else:  # продажа / снятие
                if p.quantity and qty:
                    part = min(qty / p.quantity, 1.0)
                    sold_cost = p.cost * part
                    p.cost -= sold_cost
                    p.quantity -= qty
                else:  # вклад без количества — снятие по стоимости
                    sold_cost = min(o.amount, p.cost)
                    p.cost -= sold_cost
                p.realized += o.amount - sold_cost
                p.withdrawn += o.amount
        elif o.kind == INCOME:
            p.income += o.amount
    return p


# --- Капитал ------------------------------------------------------------------------------------------------


def trading_balance(t: TradingIn, until: datetime | None = None) -> float:
    if _not_yet(t.start, until):
        return 0.0
    bal = t.initial
    for at, v in t.pnl + t.flows:
        if until is None or at <= until:
            bal += v
    return bal


@dataclass
class CapitalParts:
    wallets: dict[int, float]
    trading: dict[int, float]
    investments: dict[int, float]
    receivables: dict[int, float]  # мне должны
    liabilities: dict[int, float]  # я должен
    by_currency: dict[str, float]
    total_rub: float


def capital_parts(book: Book, rate: RateFn, at: datetime | None = None, market: bool = False) -> CapitalParts:
    """Состав капитала на момент at (None — сейчас). market=True — инвестиции по рыночной цене."""
    day = (at or datetime.now()).date()
    by_ccy: dict[str, float] = defaultdict(float)
    wallets, trading, inv, rec, liab = {}, {}, {}, {}, {}
    for w in book.wallets:
        if not w.in_capital:
            continue
        b = wallet_balance(book, w, at)
        wallets[w.id] = b
        by_ccy[w.currency] += b
    for t in book.trading:
        if not t.in_capital:
            continue
        b = trading_balance(t, at)
        trading[t.id] = b
        by_ccy[t.currency] += b
    for h in book.holdings:
        p = position(book, h, at)
        v = p.value if market else p.cost
        if v:
            inv[h.id] = v
            by_ccy[h.currency] += v
    for d in book.debts:
        b = debt_balance(book, d, at)
        if abs(b) < 1e-9:
            continue
        if d.direction == "lent":
            rec[d.id] = b
            by_ccy[d.currency] += b
        else:
            liab[d.id] = b
            by_ccy[d.currency] -= b
    total = sum(v * rate(day, c) for c, v in by_ccy.items())
    return CapitalParts(wallets, trading, inv, rec, liab, dict(by_ccy), total)


def capital_at(book: Book, rate: RateFn, at: datetime) -> float:
    return capital_parts(book, rate, at).total_rub


# --- Потоки за период ---------------------------------------------------------------------------------------


def op_rub(o: OpIn, book: Book, rate: RateFn) -> float:
    w = book.wallet_by_id.get(o.wallet_id)
    ccy = w.currency if w else "RUB"
    return o.amount * rate(o.at.date(), ccy)


def flows_in(book: Book, rate: RateFn, start: datetime, end: datetime) -> dict:
    """Доходы по источникам, расходы по категориям и результат трейдинга за [start, end], ₽."""
    income: dict[str, float] = defaultdict(float)
    expense: dict[str, float] = defaultdict(float)
    for o in book.ops:
        if o.at < start:
            continue
        if o.at > end:
            break
        if o.kind == INCOME:
            income[o.category or "Прочее"] += op_rub(o, book, rate)
        elif o.kind == EXPENSE:
            expense[o.category or "Прочее"] += op_rub(o, book, rate)
        elif o.kind == TRANSFER and o.trading_account_id:
            # Торговый счёт вне капитала (проп): пополнение — расход, вывод — доход
            t = book.trading_by_id.get(o.trading_account_id)
            if t is None or t.in_capital:
                continue
            if o.wallet_id is not None:
                expense[OUTSIDE_DEPOSIT] += op_rub(o, book, rate)
            elif o.to_wallet_id is not None:
                w = book.wallet_by_id.get(o.to_wallet_id)
                got = o.to_amount if o.to_amount is not None else o.amount
                income[OUTSIDE_PAYOUT] += got * rate(o.at.date(), w.currency if w else "RUB")
    trading = 0.0
    trading_by: dict[str, float] = defaultdict(float)
    for t in book.trading:
        if not t.in_capital:
            continue
        for at, v in t.pnl:
            if start <= at <= end:
                x = v * rate(at.date(), t.currency)
                trading += x
                trading_by[t.name] += x
    return {"income": dict(income), "expense": dict(expense), "trading": trading, "trading_by": dict(trading_by)}


def goal_state(actual: float, target: float) -> str:
    return calc.goal_state(actual, target)


def opening_in(book: Book, rate: RateFn, ps: date, pe: date) -> float:
    """Начальные остатки кошельков, торговых счетов и долгов, заведённых в периоде после его первого дня, ₽
    (открытые в первый день и так входят в капитал на начало — остаток действует с начала дня открытия).

    Это деньги, которые были и до начала учёта, а не сбережения периода, поэтому они относятся
    к капиталу на начало периода — иначе новый кошелёк с остатком «выполняет» цель сам по себе."""
    total = 0.0
    for w in book.wallets:
        if w.in_capital and ps < w.opened_at <= pe:
            total += w.initial * rate(w.opened_at, w.currency)
    for t in book.trading:
        if t.in_capital and ps < t.start <= pe:
            total += t.initial * rate(t.start, t.currency)
    for d in book.debts:
        if ps < d.opened_at <= pe:
            total += (d.initial if d.direction == "lent" else -d.initial) * rate(d.opened_at, d.currency)
    return total


def period_row(book: Book, rate: RateFn, kind: str, day: date, target: float | None, custom: bool = False) -> dict:
    """Строка периода, содержащего day. Капитал на начало включает начальные остатки заведённого в периоде."""
    ps, pe = calc.period_bounds(kind, day)
    opening = opening_in(book, rate, ps, pe)
    start_cap = capital_at(book, rate, _start_of(ps) - timedelta(microseconds=1)) + opening
    end_cap = capital_at(book, rate, _end_of(pe))
    f = flows_in(book, rate, _start_of(ps), _end_of(pe))
    income_total = sum(f["income"].values())
    expense_total = sum(f["expense"].values())
    result = income_total - expense_total + f["trading"]
    item = {
        "kind": kind, "start": ps, "end": pe, "label": calc.period_label(kind, ps),
        "income": f["income"], "income_total": income_total, "expense": f["expense"], "expense_total": expense_total,
        "trading": f["trading"], "trading_by": f["trading_by"], "result": result,
        "start_capital": start_cap, "opening": opening, "end_capital": end_cap, "other_change": end_cap - start_cap - result,
        "return": result / start_cap if start_cap else 0.0,
        "savings_rate": result / income_total if income_total else 0.0,
        "goal": target, "goal_custom": custom,
    }
    if target is not None:
        # выполнение цели — сколько отложено за период: итог (доходы − расходы + трейдинг) / цель
        item.update(goal_progress=result / target if target else 0.0, goal_status=goal_state(result, target))
        # формула книги «Личные финансы» (капитал на конец / (капитал на начало + цель)) — для Excel-экспорта
        goal_cap = start_cap + target
        item.update(goal_capital=goal_cap, goal_progress_book=end_cap / goal_cap if goal_cap else 0.0,
                    goal_status_book=goal_state(end_cap, goal_cap))
    return item


def period_table(book: Book, rate: RateFn, kind: str, default_goal: float | None, goals: dict[date, float],
                 until: date | None = None) -> list[dict]:
    """Строки листа периода (неделя / месяц / квартал / год) от начала учёта до until (сегодня)."""
    until = until or date.today()
    out = []
    cur = calc.period_bounds(kind, book.start)[0]
    while cur <= until:
        out.append(period_row(book, rate, kind, cur, goals.get(cur, default_goal), cur in goals))
        cur = calc.next_period_start(kind, cur)
    return out


def summary(book: Book, rate: RateFn, start: datetime | None = None, end: datetime | None = None) -> dict:
    """Показатели листа «Дашборд»: капитал, доходы, расходы, трейдинг, чистые накопления, норма сбережений."""
    start = start or _start_of(book.start)
    end = end or datetime.now()
    f = flows_in(book, rate, start, end)
    income_total = sum(f["income"].values())
    expense_total = sum(f["expense"].values())
    net = income_total - expense_total + f["trading"]
    now = capital_parts(book, rate, None, market=True)
    initial = capital_at(book, rate, start - timedelta(microseconds=1))
    return {
        "capital": now.total_rub,
        "initial_capital": initial,
        "income_total": income_total,
        "expense_total": expense_total,
        "trading": f["trading"],
        "trading_by": f["trading_by"],
        "net_savings": net,
        "savings_rate": net / (income_total + f["trading"]) if (income_total + f["trading"]) else 0.0,
        "income": f["income"],
        "expense": f["expense"],
        "parts": now,
    }


# --- Бюджеты ---------------------------------------------------------------------------------------------


def budget_status(book: Book, rate: RateFn, month: date, budgets: dict[str, float], near: float = 0.75) -> list[dict]:
    ms, me = calc.period_bounds("month", month)
    spent = flows_in(book, rate, _start_of(ms), _end_of(me))["expense"]
    out = []
    for cat in sorted(set(budgets) | set(spent), key=lambda c: (-(budgets.get(c) or 0), c)):
        b = budgets.get(cat)
        s = spent.get(cat, 0.0)
        used = s / b if b else None
        state = None if b is None else "over" if s > b else "near" if used is not None and used >= near else "ok"
        out.append({"category": cat, "budget": b, "spent": s, "remaining": (b - s) if b is not None else None,
                    "used": used, "status": state})
    return out


# --- Регулярные платежи -------------------------------------------------------------------------------------


def advance(d: date, every: int, unit: str) -> date:
    if unit == "day":
        return d + timedelta(days=every)
    if unit == "week":
        return d + timedelta(weeks=every)
    if unit == "year":
        try:
            return d.replace(year=d.year + every)
        except ValueError:  # 29 февраля
            return d.replace(year=d.year + every, day=28)
    m = d.month - 1 + every
    y, m = d.year + m // 12, m % 12 + 1
    day = min(d.day, calc.month_end(date(y, m, 1)).day)
    return date(y, m, day)


def occurrences(next_date: date, every: int, unit: str, until: date, end_date: date | None = None,
                limit: int = 500) -> list[date]:
    out, d = [], next_date
    while d <= until and (end_date is None or d <= end_date) and len(out) < limit:
        out.append(d)
        d = advance(d, every, unit)
    return out


def monthly_equivalent(amount: float, every: int, unit: str) -> float:
    per_year = {"day": 365, "week": 52, "month": 12, "year": 1}[unit] / max(every, 1)
    return amount * per_year / 12


# --- Серии для графиков ---------------------------------------------------------------------------------


def capital_series(book: Book, rate: RateFn, kind: str = "week", until: date | None = None) -> list[dict]:
    until = until or date.today()
    out, cur = [], calc.period_bounds(kind, book.start)[0]
    while cur <= until:
        ps, pe = calc.period_bounds(kind, cur)
        parts = capital_parts(book, rate, _end_of(min(pe, until)))
        out.append({"start": ps, "label": calc.period_label(kind, ps), "capital": parts.total_rub,
                    "by_currency": parts.by_currency})
        cur = calc.next_period_start(kind, ps)
    return out


def iter_categories(items: Iterable[dict], key: str) -> Sequence[str]:
    cats: dict[str, float] = defaultdict(float)
    for it in items:
        for k, v in it[key].items():
            cats[k] += v
    return sorted(cats, key=lambda k: -cats[k])
