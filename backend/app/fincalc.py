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
    external: tuple[tuple[datetime, float], ...] = ()  # из них — не переводом из кошелька (деньги извне / наружу)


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
        dates = [w.opened_at for w in self.wallets] + [o.at.date() for o in self.ops] + [t.start for t in self.trading]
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
    elif o.kind == INVEST and o.wallet_id == wallet_id:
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


# --- Инвестиции ---------------------------------------------------------------------------------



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
    by_currency: dict[str, float]
    total_rub: float


def capital_parts(book: Book, rate: RateFn, at: datetime | None = None, market: bool = False) -> CapitalParts:
    """Состав капитала на момент at (None — сейчас). market=True — инвестиции по рыночной цене."""
    day = (at or datetime.now()).date()
    by_ccy: dict[str, float] = defaultdict(float)
    wallets, trading, inv = {}, {}, {}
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
    total = sum(v * rate(day, c) for c, v in by_ccy.items())
    return CapitalParts(wallets, trading, inv, dict(by_ccy), total)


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
    """Начальные остатки кошельков и торговых счетов, заведённых в периоде после его первого дня, ₽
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


# --- Цель дохода в месяц и изменение капитала ---------------------------------------------------------------

# Доходы этих категорий (и любые доходы, привязанные к инвест-позиции) приносит капитал, а не работа
CAPITAL_CATEGORIES = ("Дивиденды и купоны", "Кэшбэк и проценты", "Инвестиции (фондовый рынок)", "Крипто-трейдинг (доп.)",
                      OUTSIDE_PAYOUT)
MAX_MONTHS = 600


def _add_months(d: date, n: int) -> date:
    m = d.month - 1 + n
    y, m = d.year + m // 12, m % 12 + 1
    return date(y, m, min(d.day, calc.month_end(date(y, m, 1)).day))


def capital_start(book: Book, rate: RateFn, ps: date, pe: date) -> float:
    """Капитал на начало периода, включая начальные остатки заведённого внутри периода (это не прирост)."""
    return capital_at(book, rate, _start_of(ps) - timedelta(microseconds=1)) + opening_in(book, rate, ps, pe)


def income_month(book: Book, rate: RateFn, ms: date, until: datetime) -> dict:
    """Месяц: весь доход = работа и прочее + трейдинг + доходы от капитала; расходы; капитал на начало, ₽."""
    start, end = _start_of(ms), min(_end_of(calc.month_end(ms)), until)
    f = flows_in(book, rate, start, end)
    from_capital = sum(v for c, v in f["income"].items() if c in CAPITAL_CATEGORIES)
    for o in book.ops:  # купоны и дивиденды, привязанные к позиции, — доход от капитала при любой категории
        if start <= o.at <= end and o.kind == INCOME and o.holding_id and (o.category or "Прочее") not in CAPITAL_CATEGORIES:
            from_capital += op_rub(o, book, rate)
    income = sum(f["income"].values())
    cap0 = capital_start(book, rate, ms, calc.month_end(ms))
    earned = f["trading"] + from_capital
    return {"start": ms, "label": calc.period_label("month", ms), "work": income - from_capital, "trading": f["trading"],
            "from_capital": from_capital, "total": income + f["trading"], "expense": sum(f["expense"].values()),
            "capital_start": cap0, "yield": earned / cap0 if cap0 > 0 else None}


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


def income_goal(book: Book, rate: RateFn, today: date, goal: float, goal_date: date | None = None,
                scenarios: Sequence[float] = (0.01, 0.02, 0.03, 0.05)) -> dict:
    """Цель дохода в месяц: сколько уже в этом месяце, сколько % капитала нужно добрать, когда выйду на цель.

    Модель срока: доход = работа (средний) + капитал × доходность. Капитал растёт на свою доходность
    и на сбережения от работы (работа − расходы). Цель достигнута, когда работа + капитал × доходность ≥ цели."""
    now = datetime.now()
    parts = capital_parts(book, rate, None, market=True)
    capital = parts.total_rub
    trading_cap = sum(v * rate(today, book.trading_by_id[i].currency) for i, v in parts.trading.items())
    ms_now = date(today.year, today.month, 1)
    months, m = [], max(date(book.start.year, book.start.month, 1), _add_months(ms_now, -12))
    while m <= ms_now:
        months.append(income_month(book, rate, m, now))
        m = _add_months(m, 1)
    cur, full = months[-1], months[:-1]
    lived = [x for x in full if x["total"] or x["expense"]]  # пустые месяцы в начале учёта не размывают темп
    basis = lived[-6:] or [cur]
    y = _median([x["yield"] for x in basis if x["yield"] is not None]) or 0.0
    work = _avg([x["work"] for x in basis])
    expense = _avg([x["expense"] for x in basis])
    saving = work - expense
    avg_total = _avg([x["total"] for x in basis])
    need_from_capital = max(goal - work, 0.0)
    n = grow(capital, y, saving, need_from_capital) if y > 0 or need_from_capital == 0 else None
    # этот месяц
    me = calc.month_end(ms_now)
    days_left = (me - today).days + 1
    tdays = sum(1 for i in range(days_left) if (today + timedelta(days=i)).weekday() < 5)
    remaining = max(goal - cur["total"], 0.0)
    work_expected = max(cur["work"], work)  # зарплата обычно приходит в течение месяца — ждём хотя бы среднюю
    from_capital_left = max(goal - work_expected - cur["trading"] - cur["from_capital"], 0.0)
    base = cur["capital_start"] if cur["capital_start"] > 0 else capital
    month = {
        **cur, "goal": goal, "share": cur["total"] / goal if goal else None, "remaining": remaining,
        "work_expected": work_expected, "capital_month_pct": max(goal - work_expected, 0.0) / base if base > 0 else None,
        "capital_month_pct_trading": max(goal - work_expected, 0.0) / trading_cap if trading_cap > 0 else None,
        "capital_left": from_capital_left, "capital_left_pct": from_capital_left / capital if capital > 0 else None,
        "capital_left_pct_trading": from_capital_left / trading_cap if trading_cap > 0 else None,
        "days_left": days_left, "trading_days_left": tdays,
        "per_day": from_capital_left / tdays if tdays else None,
        "per_day_pct_trading": from_capital_left / tdays / trading_cap if tdays and trading_cap > 0 else None,
    }

    def scen(yy: float) -> dict:
        k = grow(capital, yy, saving, need_from_capital)
        return {"yield": yy, "capital_needed": need_from_capital / yy, "months": k,
                "date": _add_months(today, k) if k is not None else None}

    target = None
    if goal_date and goal_date > today:
        left = (goal_date.year - today.year) * 12 + goal_date.month - today.month
        need_y = yield_for(capital, saving, need_from_capital, left)
        target = {"date": goal_date, "months": left, "yield": need_y,
                  "saving_needed": saving_for(capital, y, need_from_capital, left) if y > 0 else None}
    plan = income_plan(months, today, goal_date, need_from_capital, saving, capital)
    return {
        "goal": goal, "goal_date": goal_date, "capital": capital, "trading_capital": trading_cap,
        "month": month, "months": months, "plan": plan,
        "pace": {"months_used": len(basis), "avg_total": avg_total, "share_of_goal": avg_total / goal if goal else None,
                 "work": work, "expense": expense, "saving": saving, "yield": y, "need_from_capital": need_from_capital,
                 "capital_needed": need_from_capital / y if y > 0 else None, "months": n,
                 "date": _add_months(today, n) if n is not None else None},
        "scenarios": [scen(s) for s in sorted({*scenarios, *([round(y, 4)] if y > 0 else [])})] if need_from_capital > 0 else [],
        "target": target,
    }


def _months_between(a: date, b: date) -> int:
    return (b.year - a.year) * 12 + b.month - a.month


def income_plan(months: Sequence[dict], today: date, goal_date: date | None, need: float, saving: float,
                capital_now: float, future_limit: int = 120) -> dict:
    """План доходности капитала по месяцам: сколько % капитала нужно заработать в каждом месяце, факт, ✓/✗.

    План месяца считается на его начало: от капитала на начало и оставшегося до цели срока. Не выполнили —
    капитал меньше нужного, и план следующих месяцев сам становится выше (перестраивается).
    Без даты цели план месяца — добрать цель дохода в этом же месяце: (цель − работа) / капитал на начало."""
    rows = []
    ms_now = date(today.year, today.month, 1)
    for m in months:
        cap0 = m["capital_start"]
        if goal_date:
            left = _months_between(m["start"], goal_date)
            if left < 0:
                continue
            y = yield_for(cap0, saving, need, max(left, 1)) if cap0 > 0 else None
        else:
            y = need / cap0 if cap0 > 0 else None
        earned = m["trading"] + m["from_capital"]
        plan_rub = cap0 * y if y is not None else None
        running = m["start"] == ms_now
        if not (m["total"] or m["expense"] or running):
            continue  # месяцы до начала учёта
        status = ("no_capital" if cap0 <= 0 else "impossible" if y is None else "done" if plan_rub is not None and earned >= plan_rub
                  else "running" if running else "missed")
        rows.append({"start": m["start"], "label": m["label"], "kind": "current" if running else "past", "status": status,
                     "capital_start": cap0, "plan_pct": y, "plan_rub": plan_rub, "fact_rub": earned,
                     "fact_pct": earned / cap0 if cap0 > 0 else None,
                     "remaining": max(plan_rub - earned, 0.0) if plan_rub is not None else None,
                     "diff": earned - plan_rub if plan_rub is not None else None})
    future = []
    if goal_date and goal_date > today:
        left = _months_between(today, goal_date)
        y = yield_for(capital_now, saving, need, max(left, 1)) if capital_now > 0 else None
        c, m = capital_now, ms_now
        for _ in range(min(left, future_limit) if y is not None else 0):
            m = _add_months(m, 1)
            if y is not None:
                c = c * (1 + y) + saving if m > _add_months(ms_now, 1) else c
            future.append({"start": m, "label": calc.period_label("month", m), "kind": "future", "status": "planned",
                           "capital_start": c, "plan_pct": y, "plan_rub": c * y if y is not None else None,
                           "fact_rub": None, "fact_pct": None, "remaining": None, "diff": None})
    past = [r for r in rows if r["kind"] == "past"]
    first = next((r["plan_pct"] for r in rows if r["plan_pct"] is not None), None)
    cur = next((r for r in rows if r["kind"] == "current"), None)
    return {"mode": "date" if goal_date else "month", "rows": rows + future,
            "done": sum(1 for r in past if r["status"] == "done"), "missed": sum(1 for r in past if r["status"] == "missed"),
            "first_pct": first, "current_pct": cur["plan_pct"] if cur else None,
            "rebuilt": bool(first is not None and cur and cur["plan_pct"] is not None and abs(cur["plan_pct"] - first) > 1e-4)}


def capital_change(book: Book, rate: RateFn, today: date) -> dict:
    """Как менялся капитал: за окна (неделя…всё время) и по месяцам — сколько дали сбережения, трейдинг, ввод/вывод
    денег на торговые счета извне и прочее (переоценка инвестиций, курсы валют); просадка от пика, лучший и худший месяц."""
    now = datetime.now()
    cap_now = capital_parts(book, rate, None, market=True).total_rub

    def split(ps: date, end: datetime, cap0: float, cap1: float) -> dict:
        start = _start_of(ps)
        f = flows_in(book, rate, start, end)
        savings = sum(f["income"].values()) - sum(f["expense"].values())
        moved = sum(v * rate(at.date(), t.currency) for t in book.trading if t.in_capital
                    for at, v in t.external if start <= at <= end)
        delta = cap1 - cap0
        return {"capital_start": cap0, "capital_end": cap1, "delta": delta, "pct": delta / cap0 if cap0 > 0 else None,
                "savings": savings, "trading": f["trading"], "moved": moved, "other": delta - savings - f["trading"] - moved}

    windows = []
    for label, days in (("Неделя", 7), ("Месяц", 30), ("Квартал", 91), ("Год", 365), ("Всё время", None)):
        ps = book.start if days is None else max(today - timedelta(days=days - 1), book.start)
        windows.append({"label": label, "from": ps, "full": days is None or today - timedelta(days=days - 1) >= book.start,
                        **split(ps, now, capital_start(book, rate, ps, today), cap_now)})
    months = []
    m = date(book.start.year, book.start.month, 1)
    ms_now = date(today.year, today.month, 1)
    while m <= ms_now:
        me = calc.month_end(m)
        cap1 = cap_now if m == ms_now else capital_at(book, rate, _end_of(me))
        months.append({"start": m, "label": calc.period_label("month", m), "running": m == ms_now,
                       **split(m, min(_end_of(me), now), capital_start(book, rate, m, me), cap1)})
        m = _add_months(m, 1)
    # просадка капитала от пика — по концам недель и сегодняшнему значению
    series = [(p["start"], p["capital"]) for p in capital_series(book, rate, "week", today)][:-1] + [(today, cap_now)]
    peak, peak_at, worst, worst_at, worst_peak = float("-inf"), None, 0.0, None, None
    for d, v in series:
        if v > peak:
            peak, peak_at = v, d
        dd = (v - peak) / peak if peak > 0 else 0.0
        if dd < worst:
            worst, worst_at, worst_peak = dd, d, peak_at
    done = [x for x in months if not x["running"] and x["pct"] is not None]
    tail = done[-6:]
    year = windows[3]
    return {
        "capital": cap_now, "windows": windows, "months": months[-24:],
        "series": [{"date": d, "capital": v} for d, v in series],
        "drawdown": {"max": worst, "at": worst_at, "from": worst_peak, "peak": peak, "peak_at": peak_at,
                     "current": (cap_now - peak) / peak if peak > 0 else 0.0},
        "best": max(done, key=lambda x: x["pct"], default=None), "worst": min(done, key=lambda x: x["pct"], default=None),
        "avg_delta": _avg([x["delta"] for x in tail]), "avg_pct": _avg([x["pct"] for x in tail]), "avg_months": len(tail),
        "trading_share_year": year["trading"] / year["delta"] if year["delta"] > 0 else None,
    }
