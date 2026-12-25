"""Расчёты личных финансов: балансы кошельков, капитал, периоды с целями, бюджеты, инвестиции.

Модуль не знает о БД. Формулы периодов повторяют книгу «Личные финансы» (листы Неделя / Квартал / Год):
итог = доходы − расходы + результат трейдинга (по журналу сделок),
капитал на конец = капитал на начало + итог, доходность = итог / капитал на начало,
норма сбережений = итог / доходы, целевой капитал = капитал на начало + целевые сбережения,
выполнение = капитал на конец / целевой капитал; статус ✓ ≥ цели, ≈ ≥ 90 %, ↓ ниже.
Капитал считается по валютам и переводится в рубли по курсу на дату, поэтому дополнительно
показывается «прочее изменение» (курсовая переоценка, новые кошельки).
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

from . import calc

RateFn = Callable[[date, str], float]  # рублей за 1 единицу валюты на дату

INCOME, EXPENSE, TRANSFER, INVEST = "income", "expense", "transfer", "invest"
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
    flow: str | None = None  # invest: in | out (относительно кошелька)
    category: str | None = None
    to_wallet_id: int | None = None
    to_amount: float | None = None
    trading_account_id: int | None = None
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
    external: tuple[
        tuple[datetime, float], ...
    ] = ()  # из них - не переводом из кошелька (деньги извне / наружу)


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
    holdings: list[HoldingIn] = field(default_factory=list)

    def __post_init__(self):
        self.ops = sorted(self.ops, key=lambda o: (o.at, o.id))
        self.wallet_by_id = {w.id: w for w in self.wallets}
        self.holding_by_id = {h.id: h for h in self.holdings}
        self.trading_by_id = {t.id: t for t in self.trading}

    @property
    def start(self) -> date:
        dates = (
            [w.opened_at for w in self.wallets]
            + [o.at.date() for o in self.ops]
            + [t.start for t in self.trading]
        )
        return min(dates) if dates else date.today()


def _end_of(day: date) -> datetime:
    return datetime.combine(day, time.max)


def _start_of(day: date) -> datetime:
    return datetime.combine(day, time.min)


def _not_yet(opened: date, until: datetime | None) -> bool:
    """Начальный остаток действует с начала дня открытия (как «начальный капитал» книги)."""
    return until is not None and opened > (until + timedelta(microseconds=1)).date()


# Кошельки


def wallet_delta(op: OpIn, wallet_id: int) -> float:
    """Изменение баланса кошелька от операции (в валюте кошелька)."""
    d = 0.0
    if op.kind == INCOME and op.wallet_id == wallet_id:
        d += op.amount
    elif op.kind == EXPENSE and op.wallet_id == wallet_id:
        d -= op.amount
    elif op.kind == TRANSFER:
        if op.wallet_id == wallet_id:
            d -= op.amount
        if op.to_wallet_id == wallet_id:
            d += op.to_amount if op.to_amount is not None else op.amount
    elif op.kind == INVEST and op.wallet_id == wallet_id:
        d += op.amount if op.flow == "in" else -op.amount
    return d


def wallet_balance(book: Book, wallet: WalletIn, until: datetime | None = None) -> float:
    if _not_yet(wallet.opened_at, until):
        return 0.0
    bal = wallet.initial
    for op in book.ops:
        if until is not None and op.at > until:
            break
        bal += wallet_delta(op, wallet.id)
    return bal


# Инвестиции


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
        """Рыночная оценка (если цены нет - по стоимости покупки)."""
        if self.holding.price is not None and self.quantity:
            return self.quantity * self.holding.price
        if self.holding.kind == "deposit" and self.holding.price is not None:
            return self.holding.price
        return self.cost

    @property
    def unrealized(self) -> float:
        return self.value - self.cost


def position(book: Book, holding: HoldingIn, until: datetime | None = None) -> Position:
    pos = Position(holding)
    for op in book.ops:
        if until is not None and op.at > until:
            break
        if op.holding_id != holding.id:
            continue
        if op.kind == INVEST:
            qty = op.quantity or 0.0
            if op.flow == "out":  # покупка / пополнение вклада
                pos.quantity += qty
                pos.cost += op.amount
                pos.invested += op.amount
            else:  # продажа / снятие
                if pos.quantity and qty:
                    part = min(qty / pos.quantity, 1.0)
                    sold_cost = pos.cost * part
                    pos.cost -= sold_cost
                    pos.quantity -= qty
                else:  # вклад без количества - снятие по стоимости
                    sold_cost = min(op.amount, pos.cost)
                    pos.cost -= sold_cost
                pos.realized += op.amount - sold_cost
                pos.withdrawn += op.amount
        elif op.kind == INCOME:
            pos.income += op.amount
    return pos


# Капитал


def trading_balance(trading: TradingIn, until: datetime | None = None) -> float:
    if _not_yet(trading.start, until):
        return 0.0
    bal = trading.initial
    for at, v in trading.pnl + trading.flows:
        if until is None or at <= until:
            bal += v
    return bal


@dataclass
class CapitalParts:
    wallets: dict[int, float]
    trading: dict[int, float]
    investments: dict[int, float]
    by_currency: dict[str, float]
    total_rub: float


def capital_parts(
    book: Book, rate: RateFn, at: datetime | None = None, market: bool = False
) -> CapitalParts:
    """Состав капитала на момент at (None - сейчас). market=True - инвестиции по рыночной цене."""
    day = (at or datetime.now()).date()
    by_ccy: dict[str, float] = defaultdict(float)
    wallets, trading, inv = {}, {}, {}
    for wallet in book.wallets:
        if not wallet.in_capital:
            continue
        balance = wallet_balance(book, wallet, at)
        wallets[wallet.id] = balance
        by_ccy[wallet.currency] += balance
    for account in book.trading:
        if not account.in_capital:
            continue
        balance = trading_balance(account, at)
        trading[account.id] = balance
        by_ccy[account.currency] += balance
    for holding in book.holdings:
        pos = position(book, holding, at)
        v = pos.value if market else pos.cost
        if v:
            inv[holding.id] = v
            by_ccy[holding.currency] += v
    total = sum(v * rate(day, c) for c, v in by_ccy.items())
    return CapitalParts(wallets, trading, inv, dict(by_ccy), total)


def capital_at(book: Book, rate: RateFn, at: datetime) -> float:
    return capital_parts(book, rate, at).total_rub


# Потоки за период


def op_rub(op: OpIn, book: Book, rate: RateFn) -> float:
    wallet = book.wallet_by_id.get(op.wallet_id)
    ccy = wallet.currency if wallet else "RUB"
    return op.amount * rate(op.at.date(), ccy)


def flows_in(book: Book, rate: RateFn, start: datetime, end: datetime) -> dict:
    """Доходы по источникам, расходы по категориям и результат трейдинга за [start, end], ₽."""
    income: dict[str, float] = defaultdict(float)
    expense: dict[str, float] = defaultdict(float)
    for op in book.ops:
        if op.at < start:
            continue
        if op.at > end:
            break
        if op.kind == INCOME:
            income[op.category or "Прочее"] += op_rub(op, book, rate)
        elif op.kind == EXPENSE:
            expense[op.category or "Прочее"] += op_rub(op, book, rate)
        elif op.kind == TRANSFER and op.trading_account_id:
            # Торговый счёт вне капитала (проп): пополнение - расход, вывод - доход
            account = book.trading_by_id.get(op.trading_account_id)
            if account is None or account.in_capital:
                continue
            if op.wallet_id is not None:
                expense[OUTSIDE_DEPOSIT] += op_rub(op, book, rate)
            elif op.to_wallet_id is not None:
                wallet = book.wallet_by_id.get(op.to_wallet_id)
                got = op.to_amount if op.to_amount is not None else op.amount
                income[OUTSIDE_PAYOUT] += got * rate(
                    op.at.date(), wallet.currency if wallet else "RUB"
                )
    trading = 0.0
    trading_by: dict[str, float] = defaultdict(float)
    for account in book.trading:
        if not account.in_capital:
            continue
        for at, v in account.pnl:
            if start <= at <= end:
                x = v * rate(at.date(), account.currency)
                trading += x
                trading_by[account.name] += x
    return {
        "income": dict(income),
        "expense": dict(expense),
        "trading": trading,
        "trading_by": dict(trading_by),
    }


def goal_state(actual: float, target: float) -> str:
    return calc.goal_state(actual, target)


def opening_in(book: Book, rate: RateFn, period_start: date, period_end: date) -> float:
    """Начальные остатки кошельков и торговых счетов, заведённых в периоде после его первого дня, ₽
    (открытые в первый день и так входят в капитал на начало - остаток действует с начала дня открытия).

    Это деньги, которые были и до начала учёта, а не сбережения периода, поэтому они относятся
    к капиталу на начало периода - иначе новый кошелёк с остатком «выполняет» цель сам по себе."""
    total = 0.0
    for wallet in book.wallets:
        if wallet.in_capital and period_start < wallet.opened_at <= period_end:
            total += wallet.initial * rate(wallet.opened_at, wallet.currency)
    for trading in book.trading:
        if trading.in_capital and period_start < trading.start <= period_end:
            total += trading.initial * rate(trading.start, trading.currency)
    return total


def period_row(
    book: Book, rate: RateFn, kind: str, day: date, target: float | None, custom: bool = False
) -> dict:
    """Строка периода, содержащего day. Капитал на начало включает начальные остатки заведённого в периоде."""
    period_start, period_end = calc.period_bounds(kind, day)
    opening = opening_in(book, rate, period_start, period_end)
    start_cap = (
        capital_at(book, rate, _start_of(period_start) - timedelta(microseconds=1)) + opening
    )
    end_cap = capital_at(book, rate, _end_of(period_end))
    flows = flows_in(book, rate, _start_of(period_start), _end_of(period_end))
    income_total = sum(flows["income"].values())
    expense_total = sum(flows["expense"].values())
    result = income_total - expense_total + flows["trading"]
    item = {
        "kind": kind,
        "start": period_start,
        "end": period_end,
        "label": calc.period_label(kind, period_start),
        "income": flows["income"],
        "income_total": income_total,
        "expense": flows["expense"],
        "expense_total": expense_total,
        "trading": flows["trading"],
        "trading_by": flows["trading_by"],
        "result": result,
        "start_capital": start_cap,
        "opening": opening,
        "end_capital": end_cap,
        "other_change": end_cap - start_cap - result,
        "return": result / start_cap if start_cap else 0.0,
        "savings_rate": result / income_total if income_total else 0.0,
        "goal": target,
        "goal_custom": custom,
    }
    if target is not None:
        # выполнение цели - сколько отложено за период: итог (доходы − расходы + трейдинг) / цель
        item.update(
            goal_progress=result / target if target else 0.0, goal_status=goal_state(result, target)
        )
        # формула книги «Личные финансы» (капитал на конец / (капитал на начало + цель)) - для Excel-экспорта
        goal_cap = start_cap + target
        item.update(
            goal_capital=goal_cap,
            goal_progress_book=end_cap / goal_cap if goal_cap else 0.0,
            goal_status_book=goal_state(end_cap, goal_cap),
        )
    return item


def period_table(
    book: Book,
    rate: RateFn,
    kind: str,
    default_goal: float | None,
    goals: dict[date, float],
    until: date | None = None,
) -> list[dict]:
    """Строки листа периода (неделя / месяц / квартал / год) от начала учёта до until (сегодня)."""
    until = until or date.today()
    out = []
    cur = calc.period_bounds(kind, book.start)[0]
    while cur <= until:
        out.append(period_row(book, rate, kind, cur, goals.get(cur, default_goal), cur in goals))
        cur = calc.next_period_start(kind, cur)
    return out


def summary(
    book: Book, rate: RateFn, start: datetime | None = None, end: datetime | None = None
) -> dict:
    """Показатели листа «Дашборд»: капитал, доходы, расходы, трейдинг, чистые накопления, норма сбережений."""
    start = start or _start_of(book.start)
    end = end or datetime.now()
    flows = flows_in(book, rate, start, end)
    income_total = sum(flows["income"].values())
    expense_total = sum(flows["expense"].values())
    net = income_total - expense_total + flows["trading"]
    now = capital_parts(book, rate, None, market=True)
    initial = capital_at(book, rate, start - timedelta(microseconds=1))
    return {
        "capital": now.total_rub,
        "initial_capital": initial,
        "income_total": income_total,
        "expense_total": expense_total,
        "trading": flows["trading"],
        "trading_by": flows["trading_by"],
        "net_savings": net,
        "savings_rate": net / (income_total + flows["trading"])
        if (income_total + flows["trading"])
        else 0.0,
        "income": flows["income"],
        "expense": flows["expense"],
        "parts": now,
    }


# Бюджеты


def budget_status(
    book: Book, rate: RateFn, month: date, budgets: dict[str, float], near: float = 0.75
) -> list[dict]:
    month_start, month_end = calc.period_bounds("month", month)
    spent = flows_in(book, rate, _start_of(month_start), _end_of(month_end))["expense"]
    out = []
    for cat in sorted(set(budgets) | set(spent), key=lambda c: (-(budgets.get(c) or 0), c)):
        balance = budgets.get(cat)
        s = spent.get(cat, 0.0)
        used = s / balance if balance else None
        state = (
            None
            if balance is None
            else "over"
            if s > balance
            else "near"
            if used is not None and used >= near
            else "ok"
        )
        out.append(
            {
                "category": cat,
                "budget": balance,
                "spent": s,
                "remaining": (balance - s) if balance is not None else None,
                "used": used,
                "status": state,
            }
        )
    return out


# Регулярные платежи


def advance(on_day: date, every: int, unit: str) -> date:
    if unit == "day":
        return on_day + timedelta(days=every)
    if unit == "week":
        return on_day + timedelta(weeks=every)
    if unit == "year":
        try:
            return on_day.replace(year=on_day.year + every)
        except ValueError:  # 29 февраля
            return on_day.replace(year=on_day.year + every, day=28)
    month = on_day.month - 1 + every
    y, month = on_day.year + month // 12, month % 12 + 1
    day = min(on_day.day, calc.month_end(date(y, month, 1)).day)
    return date(y, month, day)


def occurrences(
    next_date: date,
    every: int,
    unit: str,
    until: date,
    end_date: date | None = None,
    limit: int = 500,
) -> list[date]:
    out, day = [], next_date
    while day <= until and (end_date is None or day <= end_date) and len(out) < limit:
        out.append(day)
        day = advance(day, every, unit)
    return out


def monthly_equivalent(amount: float, every: int, unit: str) -> float:
    per_year = {"day": 365, "week": 52, "month": 12, "year": 1}[unit] / max(every, 1)
    return amount * per_year / 12


# Серии для графиков


def capital_series(
    book: Book, rate: RateFn, kind: str = "week", until: date | None = None
) -> list[dict]:
    until = until or date.today()
    out, cur = [], calc.period_bounds(kind, book.start)[0]
    while cur <= until:
        period_start, period_end = calc.period_bounds(kind, cur)
        parts = capital_parts(book, rate, _end_of(min(period_end, until)))
        out.append(
            {
                "start": period_start,
                "label": calc.period_label(kind, period_start),
                "capital": parts.total_rub,
                "by_currency": parts.by_currency,
            }
        )
        cur = calc.next_period_start(kind, period_start)
    return out


def iter_categories(items: Iterable[dict], key: str) -> Sequence[str]:
    cats: dict[str, float] = defaultdict(float)
    for item in items:
        for k, v in item[key].items():
            cats[k] += v
    return sorted(cats, key=lambda k: -cats[k])


# Цель дохода в месяц и изменение капитала

# Доходы этих категорий (и любые доходы, привязанные к инвест-позиции) приносит капитал, а не работа
CAPITAL_CATEGORIES = (
    "Дивиденды и купоны",
    "Кэшбэк и проценты",
    "Инвестиции (фондовый рынок)",
    "Крипто-трейдинг (доп.)",
    OUTSIDE_PAYOUT,
)
MAX_MONTHS = 600


def _add_months(day: date, n: int) -> date:
    month = day.month - 1 + n
    y, month = day.year + month // 12, month % 12 + 1
    return date(y, month, min(day.day, calc.month_end(date(y, month, 1)).day))


def capital_start(book: Book, rate: RateFn, period_start: date, period_end: date) -> float:
    """Капитал на начало периода, включая начальные остатки заведённого внутри периода (это не прирост)."""
    return capital_at(book, rate, _start_of(period_start) - timedelta(microseconds=1)) + opening_in(
        book, rate, period_start, period_end
    )


def income_month(book: Book, rate: RateFn, month_start: date, until: datetime) -> dict:
    """Месяц: весь доход = работа и прочее + трейдинг + доходы от капитала; расходы; капитал на начало, ₽."""
    start, end = _start_of(month_start), min(_end_of(calc.month_end(month_start)), until)
    flows = flows_in(book, rate, start, end)
    from_capital = sum(v for c, v in flows["income"].items() if c in CAPITAL_CATEGORIES)
    for op in (
        book.ops
    ):  # купоны и дивиденды, привязанные к позиции, - доход от капитала при любой категории
        if (
            start <= op.at <= end
            and op.kind == INCOME
            and op.holding_id
            and (op.category or "Прочее") not in CAPITAL_CATEGORIES
        ):
            from_capital += op_rub(op, book, rate)
    income = sum(flows["income"].values())
    cap0 = capital_start(book, rate, month_start, calc.month_end(month_start))
    earned = flows["trading"] + from_capital
    return {
        "start": month_start,
        "label": calc.period_label("month", month_start),
        "work": income - from_capital,
        "trading": flows["trading"],
        "from_capital": from_capital,
        "total": income + flows["trading"],
        "expense": sum(flows["expense"].values()),
        "capital_start": cap0,
        "yield": earned / cap0 if cap0 > 0 else None,
    }


def grow(capital: float, y: float, saving: float, goal: float) -> int | None:
    """Месяцев, пока капитал × месячная доходность не дорастёт до goal; доход капитала реинвестируется, сбережения добавляются."""
    c = capital
    for m in range(MAX_MONTHS + 1):
        if c * y >= goal:
            return m
        c = c * (1 + y) + saving
        if c <= 0:
            return None
    return None


def yield_for(capital: float, saving: float, goal: float, months: int) -> float | None:
    """Какая месячная доходность капитала нужна, чтобы выйти на goal за months месяцев (поиск делением пополам)."""
    if goal <= 0:
        return 0.0
    if months <= 0 or capital <= 0 and saving <= 0:
        return None
    lo, hi = 0.0, 1.0
    top = grow(capital, hi, saving, goal)
    if top is None or top > months:
        return None
    for _ in range(50):
        mid = (lo + hi) / 2
        n = grow(capital, mid, saving, goal)
        if n is not None and n <= months:
            hi = mid
        else:
            lo = mid
    return hi


def saving_for(capital: float, y: float, goal: float, months: int) -> float | None:
    """Сколько откладывать в месяц при доходности y, чтобы выйти на goal за months месяцев."""
    if goal <= 0:
        return 0.0
    if y <= 0 or months <= 0:
        return None
    free = grow(capital, y, 0.0, goal)
    if free is not None and free <= months:
        return 0.0
    lo, hi = 0.0, goal / y
    for _ in range(60):
        mid = (lo + hi) / 2
        n = grow(capital, y, mid, goal)
        if n is not None and n <= months:
            hi = mid
        else:
            lo = mid
    return hi


def _avg(xs: Sequence[float]) -> float:
    return sum(xs) / len(xs) if xs else 0.0


def _median(xs: Sequence[float]) -> float | None:
    s = sorted(xs)
    if not s:
        return None
    k = len(s) // 2
    return s[k] if len(s) % 2 else (s[k - 1] + s[k]) / 2


def _months_between(a: date, b: date) -> int:
    return (b.year - a.year) * 12 + b.month - a.month


def portfolio_month(book: Book, rate: RateFn, month_start: date, until: datetime) -> dict:
    """Торговый портфель за месяц (счета, входящие в капитал), ₽: стоимость на начало, пополнения/выводы, результат сделок.

    Начальный депозит счёта, открытого внутри месяца, - стоимость на начало, а не пополнение."""
    start, end = _start_of(month_start), min(_end_of(calc.month_end(month_start)), until)
    cap0 = flows = pnl = 0.0
    for trading in book.trading:
        if not trading.in_capital:
            continue
        cap0 += trading_balance(trading, start - timedelta(microseconds=1)) * rate(
            month_start, trading.currency
        )
        if month_start < trading.start <= end.date():
            cap0 += trading.initial * rate(trading.start, trading.currency)
        flows += sum(
            v * rate(at.date(), trading.currency) for at, v in trading.flows if start <= at <= end
        )
        pnl += sum(
            v * rate(at.date(), trading.currency) for at, v in trading.pnl if start <= at <= end
        )
    base = cap0 + flows
    return {
        "start": month_start,
        "label": calc.period_label("month", month_start),
        "capital_start": cap0,
        "flows": flows,
        "base": base,
        "pnl": pnl,
        "yield": pnl / base if base > 0 else None,
    }


def income_goal(
    book: Book,
    rate: RateFn,
    today: date,
    goal: float,
    goal_date: date | None = None,
    plan_start: date | None = None,
    count_work: bool = True,
    tax: float = 0.13,
    scenarios: Sequence[float] = (0.01, 0.02, 0.03, 0.05),
) -> dict:
    """Цель дохода в месяц и план торгового портфеля: сколько % портфеля нужно зарабатывать сделками.

    Портфелю нужно приносить цель минус средний доход от работы (если count_work). В прогнозе портфель растёт
    только на результат сделок (реинвестируется); пополнения не выдумываются - учитываются, когда сделаны. Цель достигнута, когда портфель × % ≥ нужного."""
    now = datetime.now()
    ms_now = date(today.year, today.month, 1)
    first = max(date(book.start.year, book.start.month, 1), _add_months(ms_now, -12))
    months, pm, m = [], [], first
    while m <= ms_now:
        months.append(income_month(book, rate, m, now))
        pm.append(portfolio_month(book, rate, m, now))
        m = _add_months(m, 1)
    cur = months[-1]
    lived = [x for x in months[:-1] if x["total"] or x["expense"]]
    basis = lived[-6:] or [cur]
    work = _avg([x["work"] for x in basis])
    expense = _avg([x["expense"] for x in basis])
    avg_total = _avg([x["total"] for x in basis])
    need_net = max(goal - (work if count_work else 0.0), 0.0)  # на руки
    need = need_net / (
        1 - tax
    )  # до налога: столько должны дать сделки, чтобы после налога осталось need_net
    k0 = next(
        (i for i, x in enumerate(pm[:-1]) if x["pnl"]), len(pm) - 1
    )  # с первого месяца со сделками
    plived = [x for x in pm[k0:-1] if x["base"] > 0]
    pbasis = plived[-6:] or pm[-1:]
    y = _median([x["yield"] for x in pbasis if x["yield"] is not None]) or 0.0
    deposits = 0.0  # будущих пополнений в прогнозе нет: план меняют только реальные пополнения
    port = sum(
        trading_balance(t, None) * rate(today, t.currency) for t in book.trading if t.in_capital
    )
    n = grow(port, y, deposits, need) if y > 0 or need == 0 else None

    def scen(yy: float) -> dict:
        k = grow(port, yy, deposits, need)
        return {
            "yield": yy,
            "capital_needed": need / yy,
            "months": k,
            "date": _add_months(today, k) if k is not None else None,
        }

    target = None
    if goal_date and goal_date > today:
        left = _months_between(today, goal_date)
        need_y = yield_for(port, deposits, need, max(left, 1))
        target = {
            "date": goal_date,
            "months": left,
            "yield": need_y,
            "saving_needed": saving_for(port, y, need, max(left, 1)) if y > 0 else None,
        }
    plan = portfolio_plan(pm, today, goal_date, need, deposits, port, plan_start, tax=tax)
    return {
        "goal": goal,
        "goal_date": goal_date,
        "count_work": count_work,
        "tax": tax,
        "portfolio": port,
        "month": cur,
        "months": months,
        "plan": plan,
        "pace": {
            "months_used": len(pbasis),
            "avg_total": avg_total,
            "share_of_goal": avg_total / goal if goal else None,
            "work": work,
            "expense": expense,
            "yield": y,
            "need": need,
            "need_net": need_net,
            "need_tax": need - need_net,
            "capital_needed": need / y if y > 0 else None,
            "months": n,
            "date": _add_months(today, n) if n is not None else None,
        },
        "scenarios": [scen(x) for x in sorted({*scenarios, *([round(y, 4)] if y > 0 else [])})]
        if need > 0
        else [],
        "target": target,
    }


def portfolio_plan(
    pm: Sequence[dict],
    today: date,
    goal_date: date | None,
    need: float,
    deposits: float,
    port_now: float,
    plan_start: date | None = None,
    future_limit: int = 120,
    tax: float = 0.0,
) -> dict:
    """План портфеля по месяцам: % от стоимости портфеля на начало месяца, факт - только сделки, ✓/✗.

    Базовый % - тот, что нужен на старте плана, чтобы выйти на цель к дате. Отстали - % растёт, чтобы успеть
    к дате; перевыполнили - % не снижается, а цель достигается раньше (меньше месяцев).
    Пополнение не меняет план текущего месяца (он от стоимости на начало), а со следующего месяца портфель больше:
    пересчитываются нужный % и срок. Без даты цели план месяца - сразу заработать нужное: need / портфель на начало.
    need - до налога; у строк есть суммы на руки: план и факт за вычетом налога с прибыли."""
    net = lambda v: None if v is None else v * (1 - tax) if v > 0 else v  # noqa: E731
    ms_now = date(today.year, today.month, 1)
    start = date(plan_start.year, plan_start.month, 1) if plan_start else None
    months = [
        x
        for x in pm
        if (start is None or x["start"] >= start)
        and (x["capital_start"] > 0 or x["start"] == ms_now)
    ]
    rows, y_base = [], None
    for x in months:
        running = x["start"] == ms_now
        cap0 = x["capital_start"]
        if goal_date:
            left = max(_months_between(x["start"], goal_date), 1)
            y_req = yield_for(cap0, deposits, need, left) if cap0 > 0 else None
            if y_base is None and y_req is not None:
                y_base = y_req
            y = None if y_req is None else max(y_req, y_base or 0.0)
        else:
            y = need / cap0 if cap0 > 0 else None
        target = cap0 * y if y is not None else None
        if cap0 <= 0:
            status = "no_capital"
        elif y is None:
            status = "impossible"
        elif x["pnl"] >= target:
            status = "done"
        else:
            status = "running" if running else "missed"
        finish = None
        if goal_date and y:
            k = grow(cap0, y, deposits, need)
            finish = _add_months(x["start"], k) if k is not None else None
        rows.append(
            {
                "start": x["start"],
                "label": x["label"],
                "kind": "current" if running else "past",
                "status": status,
                "capital_start": cap0,
                "flows": x["flows"],
                "plan_pct": y,
                "plan_rub": target,
                "fact_rub": x["pnl"],
                "fact_pct": x["pnl"] / cap0 if cap0 > 0 else None,
                "plan_net": net(target),
                "fact_net": net(x["pnl"]),
                "tax_rub": max(x["pnl"], 0.0) * tax,
                "remaining": max(target - x["pnl"], 0.0) if target is not None else None,
                "diff": x["pnl"] - target if target is not None else None,
                "finish": finish,
            }
        )
    # прогноз: со следующего месяца, от сегодняшнего портфеля, пока портфель × % не дорастёт до нужного
    future, finish = [], None
    if goal_date and port_now > 0 and need > 0:
        nxt = _add_months(ms_now, 1)
        y_req = yield_for(port_now, deposits, need, max(_months_between(nxt, goal_date), 1))
        y = None if y_req is None else max(y_req, y_base or 0.0)
        if y_base is None:
            y_base = y  # план начинается со следующего месяца
        if y is not None:
            c, m = port_now, nxt
            for _ in range(future_limit):
                reached = c * y >= need  # в этом месяце план уже даёт цель - последняя строка
                if (
                    start is None or m >= start
                ):  # до начала плана строки не показываем, но капитал растёт
                    future.append(
                        {
                            "start": m,
                            "label": calc.period_label("month", m),
                            "kind": "future",
                            "status": "goal" if reached else "planned",
                            "capital_start": c,
                            "flows": 0.0,
                            "plan_pct": y,
                            "plan_rub": c * y,
                            "plan_net": net(c * y),
                            "fact_net": None,
                            "tax_rub": None,
                            "fact_rub": None,
                            "fact_pct": None,
                            "remaining": None,
                            "diff": None,
                            "finish": None,
                        }
                    )
                if reached:
                    finish = m
                    break
                c = c * (1 + y) + deposits
                m = _add_months(m, 1)
    past = [r for r in rows if r["kind"] == "past"]
    cur = next((r for r in rows if r["kind"] == "current"), None)
    ahead = _months_between(finish, goal_date) if finish and goal_date else None
    return {
        "mode": "date" if goal_date else "month",
        "rows": rows + future,
        "start": months[0]["start"] if months else start,
        "done": sum(1 for r in past if r["status"] == "done"),
        "missed": sum(1 for r in past if r["status"] == "missed"),
        "base_pct": y_base,
        "current_pct": cur["plan_pct"] if cur else (future[0]["plan_pct"] if future else None),
        "finish": finish,
        "months_left": _months_between(ms_now, finish) if finish else None,
        "ahead": ahead,
    }


def capital_change(book: Book, rate: RateFn, today: date) -> dict:
    """Как менялся капитал: за окна (неделя…всё время) и по месяцам - сколько дали сбережения, трейдинг, ввод/вывод
    денег на торговые счета извне и прочее (переоценка инвестиций, курсы валют); просадка от пика, лучший и худший месяц."""
    now = datetime.now()
    cap_now = capital_parts(book, rate, None, market=True).total_rub

    def split(period_start: date, end: datetime, cap0: float, cap1: float) -> dict:
        start = _start_of(period_start)
        flows = flows_in(book, rate, start, end)
        savings = sum(flows["income"].values()) - sum(flows["expense"].values())
        moved = sum(
            v * rate(at.date(), t.currency)
            for t in book.trading
            if t.in_capital
            for at, v in t.external
            if start <= at <= end
        )
        delta = cap1 - cap0
        return {
            "capital_start": cap0,
            "capital_end": cap1,
            "delta": delta,
            "pct": delta / cap0 if cap0 > 0 else None,
            "savings": savings,
            "trading": flows["trading"],
            "moved": moved,
            "other": delta - savings - flows["trading"] - moved,
        }

    windows = []
    for label, days in (
        ("Неделя", 7),
        ("Месяц", 30),
        ("Квартал", 91),
        ("Год", 365),
        ("Всё время", None),
    ):
        period_start = (
            book.start if days is None else max(today - timedelta(days=days - 1), book.start)
        )
        windows.append(
            {
                "label": label,
                "from": period_start,
                "full": days is None or today - timedelta(days=days - 1) >= book.start,
                **split(period_start, now, capital_start(book, rate, period_start, today), cap_now),
            }
        )
    months = []
    month = date(book.start.year, book.start.month, 1)
    ms_now = date(today.year, today.month, 1)
    while month <= ms_now:
        month_end = calc.month_end(month)
        cap1 = cap_now if month == ms_now else capital_at(book, rate, _end_of(month_end))
        months.append(
            {
                "start": month,
                "label": calc.period_label("month", month),
                "running": month == ms_now,
                **split(
                    month,
                    min(_end_of(month_end), now),
                    capital_start(book, rate, month, month_end),
                    cap1,
                ),
            }
        )
        month = _add_months(month, 1)
    # просадка капитала от пика - по концам недель и сегодняшнему значению
    series = [(p["start"], p["capital"]) for p in capital_series(book, rate, "week", today)][
        :-1
    ] + [(today, cap_now)]
    peak, peak_at, worst, worst_at, worst_peak = float("-inf"), None, 0.0, None, None
    for d, v in series:
        if v > peak:
            peak, peak_at = v, d
        drawdown = (v - peak) / peak if peak > 0 else 0.0
        if drawdown < worst:
            worst, worst_at, worst_peak = drawdown, d, peak_at
    done = [x for x in months if not x["running"] and x["pct"] is not None]
    tail = done[-6:]
    year = windows[3]
    return {
        "capital": cap_now,
        "windows": windows,
        "months": months[-24:],
        "series": [{"date": d, "capital": v} for d, v in series],
        "drawdown": {
            "max": worst,
            "at": worst_at,
            "from": worst_peak,
            "peak": peak,
            "peak_at": peak_at,
            "current": (cap_now - peak) / peak if peak > 0 else 0.0,
        },
        "best": max(done, key=lambda x: x["pct"], default=None),
        "worst": min(done, key=lambda x: x["pct"], default=None),
        "avg_delta": _avg([x["delta"] for x in tail]),
        "avg_pct": _avg([x["pct"] for x in tail]),
        "avg_months": len(tail),
        "trading_share_year": year["trading"] / year["delta"] if year["delta"] > 0 else None,
    }
