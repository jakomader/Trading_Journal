"""Все расчёты журнала: P&L, R, баланс, просадки, серии, лимиты, статистика, цели, ряды для графиков.

Модуль не знает о БД: на вход - список TradeIn и CalcSettings, на выход - dataclass'ы и словари.
Все суммы - в базовой валюте счёта (для рублёвого счёта это ₽, как в Excel).
fx_rate сделки - курс пересчёта валюты сделки в валюту счёта.
Формулы повторяют книгу Excel «Торговый журнал (RUB + USD)» (см. docs/calculations.md).
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta

EPS = 1e-12

WIN, LOSS, BE = "win", "loss", "be"
OUTCOME_RU = {WIN: "Прибыль", LOSS: "Убыток", BE: "БУ"}
PERIOD_RU = {"day": "день", "week": "неделя", "quarter": "квартал"}
WEEKDAYS_RU = ["Понедельник", "Вторник", "Среда", "Четверг", "Пятница", "Суббота", "Воскресенье"]
MONTHS_RU = [
    "Январь",
    "Февраль",
    "Март",
    "Апрель",
    "Май",
    "Июнь",
    "Июль",
    "Август",
    "Сентябрь",
    "Октябрь",
    "Ноябрь",
    "Декабрь",
]

STATUS_OK, STATUS_NEAR, STATUS_STOP = "ok", "near", "stop"
GOAL_ABOVE, GOAL_NEAR, GOAL_BELOW = "above", "near", "below"


# Входные данные


@dataclass(frozen=True)
class CalcSettings:
    initial_deposit: float = 420_000.0
    limit_day: float = 0.03
    limit_week: float = 0.06
    limit_quarter: float = 0.12
    near_ratio: float = 0.75
    goal_week: float = 0.015
    goal_year: float = 0.30
    grade_risk: dict = field(
        default_factory=lambda: {"A+": 0.02, "A": 0.015, "B+": 0.01, "B": 0.005}
    )
    # Движения средств счёта [(время, сумма в валюте счёта)]: + пополнение, − вывод/выплата.
    cash_flows: tuple = ()

    def limit(self, kind: str) -> float:
        return {"day": self.limit_day, "week": self.limit_week, "quarter": self.limit_quarter}[kind]


@dataclass(frozen=True)
class TradeIn:
    id: int
    entry_at: datetime
    currency: str
    fx_rate: float
    risk_pct: float
    pnl: float
    commission: float = 0.0
    plan_followed: bool | None = None
    grade: str | None = None
    instrument: str | None = None
    setup: str | None = None
    direction: str | None = None
    tags: tuple[str, ...] = ()
    exit_at: datetime | None = None
    status: str = "closed"  # closed | open | missed
    result_r: float | None = None  # результат в R: P&L = R × риск в деньгах
    timeframe: str | None = None
    style: str | None = None
    executions: tuple[str, ...] = ()
    account: str | None = None
    is_copy: bool = False
    breakeven: bool = False  # стоп перенесён на вход - позиция больше не рискует депозитом

    @property
    def duration_min(self) -> float | None:
        if self.exit_at is None or self.exit_at < self.entry_at:
            return None
        return (self.exit_at - self.entry_at).total_seconds() / 60


USD_LIKE = ("USD", "USDT")


def conversion_rate(src: str, dst: str, usd_rub: float | None) -> float:
    """Курс пересчёта суммы из валюты src в dst. USDT = USD 1:1; usd_rub - ₽ за 1 $."""
    if src == dst or (src in USD_LIKE and dst in USD_LIKE):
        return 1.0
    if not usd_rub:
        return 0.0
    if src in USD_LIKE and dst == "RUB":
        return float(usd_rub)
    if src == "RUB" and dst in USD_LIKE:
        return 1.0 / float(usd_rub)
    raise ValueError(f"Неизвестная пара валют {src}/{dst}")


def needs_usd_rub(src: str, dst: str) -> bool:
    """Нужен ли курс USD/RUB для пересчёта src → dst."""
    return src != dst and "RUB" in (src, dst)


def risk_mismatch(grade: str | None, risk_pct: float, settings: CalcSettings) -> bool:
    if not grade or grade not in settings.grade_risk:
        return False
    return abs(float(settings.grade_risk[grade]) - float(risk_pct)) > 1e-9


# Периоды


def week_start(day: date) -> date:
    return day - timedelta(days=day.weekday())


def quarter_start(day: date) -> date:
    return date(day.year, (day.month - 1) // 3 * 3 + 1, 1)


def month_end(day: date) -> date:
    nxt = date(day.year + (day.month == 12), day.month % 12 + 1, 1)
    return nxt - timedelta(days=1)


def period_bounds(kind: str, day: date) -> tuple[date, date]:
    if kind == "day":
        return day, day
    if kind == "week":
        s = week_start(day)
        return s, s + timedelta(days=6)
    if kind == "month":
        s = date(day.year, day.month, 1)
        return s, month_end(s)
    if kind == "quarter":
        s = quarter_start(day)
        return s, month_end(date(s.year, s.month + 2, 1))
    if kind == "year":
        return date(day.year, 1, 1), date(day.year, 12, 31)
    raise ValueError(kind)


def next_period_start(kind: str, start: date) -> date:
    return period_bounds(kind, start)[1] + timedelta(days=1)


def period_label(kind: str, start: date) -> str:
    if kind == "day":
        return start.strftime("%d.%m.%Y")
    if kind == "week":
        end = start + timedelta(days=6)
        return f"{start:%d.%m} – {end:%d.%m.%Y}"
    if kind == "month":
        return f"{MONTHS_RU[start.month - 1]} {start.year}"
    if kind == "quarter":
        return f"Q{(start.month - 1) // 3 + 1} {start.year}"
    return str(start.year)


# Леджер: построчный расчёт как в листе «Журнал сделок»


@dataclass
class Row:
    trade: TradeIn
    seq: int
    deposit_before: float
    risk_base: float
    risk_ccy: float
    net_pnl: float
    net_base: float
    r: float
    ret: float
    deposit_after: float
    outcome: str
    peak: float
    drawdown: float
    win_streak: int
    loss_streak: int
    day_pnl: float
    day_ret: float
    week_pnl: float
    week_ret: float
    quarter_pnl: float
    quarter_ret: float
    limits_after: list[str]
    violation: bool
    violation_periods: list[str]
    cum_flows: float = 0.0

    @property
    def id(self) -> int:
        return self.trade.id

    @property
    def day(self) -> date:
        return self.trade.entry_at.date()


def sort_key(trade: TradeIn) -> tuple[datetime, int]:
    return (trade.entry_at, trade.id)


def outcome_of(net_amt: float) -> str:
    if net_amt > EPS:
        return WIN
    if net_amt < -EPS:
        return LOSS
    return BE


def _safe_div(a: float, b: float) -> float:
    return a / b if b else 0.0


def _period_keys_of(day: date) -> tuple[tuple[str, date], ...]:
    return (("day", day), ("week", week_start(day)), ("quarter", quarter_start(day)))


def sorted_flows(settings: CalcSettings) -> list[tuple[datetime, float]]:
    return sorted((at, float(amt)) for at, amt in settings.cash_flows)


def compute_ledger(trades: Iterable[TradeIn], settings: CalcSettings) -> list[Row]:
    """Хронологический расчёт закрытых сделок (открытые и пропущенные в баланс не входят).
    Порядок ввода не важен. Движения средств меняют депозит, но не считаются просадкой."""
    ordered = sorted((t for t in trades if t.status == "closed"), key=sort_key)
    flows = sorted_flows(settings)
    fi = 0
    rows: list[Row] = []
    deposit = float(settings.initial_deposit)
    cum_flows = 0.0
    peak: float | None = None
    win_streak = loss_streak = 0
    cum: dict[tuple[str, date], float] = defaultdict(float)
    flow_cum: dict[tuple[str, date], float] = defaultdict(float)

    for i, trade in enumerate(ordered, start=1):
        while fi < len(flows) and flows[fi][0] <= trade.entry_at:
            at, amt = flows[fi]
            deposit += amt
            cum_flows += amt
            for key in _period_keys_of(at.date()):
                flow_cum[key] += amt
            fi += 1
        rate = float(trade.fx_rate or 0.0)
        risk_base = deposit * float(trade.risk_pct or 0.0)
        risk_ccy = _safe_div(risk_base, rate)
        if trade.result_r is not None:
            net_amt = float(trade.result_r) * risk_base
            net = _safe_div(net_amt, rate)
        else:
            net = float(trade.pnl or 0.0) - float(trade.commission or 0.0)
            net_amt = net * rate
        r_value = (
            float(trade.result_r) if trade.result_r is not None else _safe_div(net_amt, risk_base)
        )
        ret = _safe_div(net_amt, deposit)
        after = deposit + net_amt
        outcome = outcome_of(net_amt)
        # Пик - максимум балансов после сделок (Excel: =MAX($X$2:Xn)), начальный депозит не входит.
        # Пополнения и выводы исключаются, чтобы вывод денег не выглядел как просадка.
        adj = after - cum_flows
        peak = adj if peak is None else max(peak, adj)
        drawdown = _safe_div(adj - peak, peak)
        win_streak = win_streak + 1 if outcome == WIN else 0
        loss_streak = loss_streak + 1 if outcome == LOSS else 0

        day = trade.entry_at.date()
        per: dict[str, tuple[float, float, float]] = {}
        for kind, key in (("day", day), ("week", week_start(day)), ("quarter", quarter_start(day))):
            prior = cum[(kind, key)]
            cum[(kind, key)] = prior + net_amt
            total = cum[(kind, key)]
            start_bal = (
                after - total - flow_cum[(kind, key)]
            )  # баланс на начало периода (Excel: X - AI)
            per[kind] = (total, _safe_div(total, start_bal), _safe_div(prior, start_bal))

        limits_after = [k for k in ("day", "week", "quarter") if per[k][1] <= -settings.limit(k)]
        violation_periods = [
            k for k in ("day", "week", "quarter") if per[k][2] <= -settings.limit(k)
        ]

        rows.append(
            Row(
                trade=trade,
                seq=i,
                deposit_before=deposit,
                risk_base=risk_base,
                risk_ccy=risk_ccy,
                net_pnl=net,
                net_base=net_amt,
                r=r_value,
                ret=ret,
                deposit_after=after,
                outcome=outcome,
                peak=peak,
                drawdown=drawdown,
                win_streak=win_streak,
                loss_streak=loss_streak,
                day_pnl=per["day"][0],
                day_ret=per["day"][1],
                week_pnl=per["week"][0],
                week_ret=per["week"][1],
                quarter_pnl=per["quarter"][0],
                quarter_ret=per["quarter"][1],
                limits_after=limits_after,
                violation=bool(violation_periods),
                violation_periods=violation_periods,
                cum_flows=cum_flows,
            )
        )
        deposit = after
    return rows


# Кривая баланса по подмножеству (для фильтров)


@dataclass
class EquityPoint:
    seq: int
    trade_id: int
    at: datetime
    balance: float
    peak: float
    drawdown: float
    is_peak: bool
    cum_r: float


def equity_path(rows: Sequence[Row], settings: CalcSettings | None = None) -> list[EquityPoint]:
    """Баланс по выбранным сделкам: от депозита до первой из них + накопленный P&L подмножества
    (+ движения средств между ними). Пик и просадка - без учёта пополнений/выводов.
    Без фильтров и движений совпадает со столбцами X/AE/AF Excel."""
    if not rows:
        return []
    flows = sorted_flows(settings) if settings else []
    bal = rows[0].deposit_before
    prev_at = rows[0].trade.entry_at
    flows_since = 0.0
    peak: float | None = None
    cum_r = 0.0
    out: list[EquityPoint] = []
    for i, row in enumerate(rows):
        if i:
            add = sum(a for at, a in flows if prev_at < at <= row.trade.entry_at)
            bal += add
            flows_since += add
            prev_at = row.trade.entry_at
        bal += row.net_base
        cum_r += row.r
        adj = bal - flows_since
        is_peak = peak is None or adj > peak
        peak = adj if peak is None else max(peak, adj)
        out.append(
            EquityPoint(
                row.seq,
                row.id,
                row.trade.entry_at,
                bal,
                peak + flows_since,
                _safe_div(adj - peak, peak),
                is_peak,
                cum_r,
            )
        )
    return out


def streak_runs(rows: Sequence[Row]) -> list[dict]:
    """Серии подряд идущих одинаковых исходов."""
    runs: list[dict] = []
    for row in rows:
        if runs and runs[-1]["type"] == row.outcome:
            run = runs[-1]
            run["length"] += 1
            run["end_seq"] = row.seq
            run["end"] = row.day
            run["pnl"] += row.net_base
        else:
            runs.append(
                {
                    "type": row.outcome,
                    "length": 1,
                    "start_seq": row.seq,
                    "end_seq": row.seq,
                    "start": row.day,
                    "end": row.day,
                    "pnl": row.net_base,
                }
            )
    return runs


def max_streaks(rows: Sequence[Row]) -> tuple[int, int]:
    w = l_ = best_w = best_l = 0
    for row in rows:
        w = w + 1 if row.outcome == WIN else 0
        l_ = l_ + 1 if row.outcome == LOSS else 0
        best_w, best_l = max(best_w, w), max(best_l, l_)
    return best_w, best_l


# Сводные метрики (лист «Дашборд»)


def _avg(xs: Sequence[float]) -> float:
    return sum(xs) / len(xs) if xs else 0.0


def profit_factor(rows: Sequence[Row]) -> float | None:
    gross_win = sum(r.net_base for r in rows if r.outcome == WIN)
    gross_loss = abs(sum(r.net_base for r in rows if r.outcome == LOSS))
    if gross_loss < EPS:
        return None
    return gross_win / gross_loss


def summary(
    rows: Sequence[Row], settings: CalcSettings, all_rows: Sequence[Row] | None = None
) -> dict:
    """Метрики дашборда по набору сделок (rows - уже отфильтрованные, в хронологическом порядке).
    all_rows - полный леджер, нужен для текущего баланса и истории лимитов."""
    all_rows = rows if all_rows is None else all_rows
    n = len(rows)
    wins = [r for r in rows if r.outcome == WIN]
    losses = [r for r in rows if r.outcome == LOSS]
    equity = equity_path(rows, settings)
    start_balance = rows[0].deposit_before if rows else float(settings.initial_deposit)
    end_balance = equity[-1].balance if equity else start_balance
    total_pnl = sum(r.net_base for r in rows)
    flows_all = sorted_flows(settings)
    durations = [r.trade.duration_min for r in rows if r.trade.duration_min is not None]
    months = {(r.day.year, r.day.month) for r in rows}
    if rows:
        first, last = rows[0].day, rows[-1].day
        month_span = (last.year - first.year) * 12 + last.month - first.month + 1
    else:
        month_span = 0
    max_w, max_l = max_streaks(rows)
    plan_known = [r for r in rows if r.trade.plan_followed is not None]

    filtered_ids = {r.id for r in rows}
    hist = limit_history(all_rows, settings)
    days = [p for p in hist["days"] if any(i in filtered_ids for i in p["trade_ids"])]
    weeks = [p for p in hist["weeks"] if any(i in filtered_ids for i in p["trade_ids"])]
    quarters = [p for p in hist["quarters"] if any(i in filtered_ids for i in p["trade_ids"])]

    return {
        "current_balance": float(settings.initial_deposit)
        + sum(r.net_base for r in all_rows)
        + sum(a for _, a in flows_all),
        "start_balance": start_balance,
        "end_balance": end_balance,
        "total_pnl": total_pnl,
        "total_return": _safe_div(total_pnl, start_balance),
        "deposits": sum(a for _, a in flows_all if a > 0),
        "withdrawals": -sum(a for _, a in flows_all if a < 0),
        "avg_duration_min": _avg(durations) if durations else None,
        "avg_monthly_pnl": _safe_div(total_pnl, month_span),
        "months_traded": len(months),
        "trades": n,
        "wins": len(wins),
        "losses": len(losses),
        "breakeven": n - len(wins) - len(losses),
        "win_rate": _safe_div(len(wins), n),
        "profit_factor": profit_factor(rows),
        "avg_r": _avg([r.r for r in rows]),
        "avg_r_win": _avg([r.r for r in wins]),
        "avg_r_loss": _avg([r.r for r in losses]),
        "total_r": sum(r.r for r in rows),
        "expectancy": _avg([r.net_base for r in rows]),
        "avg_win": _avg([r.net_base for r in wins]),
        "avg_loss": _avg([r.net_base for r in losses]),
        "avg_win_pct": _avg([r.ret for r in wins]),
        "avg_loss_pct": _avg([r.ret for r in losses]),
        "best_trade": max((r.net_base for r in rows), default=0.0),
        "worst_trade": min((r.net_base for r in rows), default=0.0),
        "max_drawdown": min((p.drawdown for p in equity), default=0.0),
        "max_win_streak": max_w,
        "max_loss_streak": max_l,
        "plan_followed_pct": _safe_div(sum(1 for r in plan_known if r.trade.plan_followed), n),
        "avg_risk": _avg([r.trade.risk_pct for r in rows]),
        "days_limit_exceeded": len(days),
        "weeks_limit_exceeded": len(weeks),
        "quarters_limit_exceeded": len(quarters),
        "violations": sum(1 for r in rows if r.violation),
        "currencies": currency_breakdown(rows),
    }


def currency_breakdown(rows: Sequence[Row]) -> list[dict]:
    """Разбивка по валютам сделок: количество, P&L в валюте сделки и в валюте счёта, средний курс."""
    groups: dict[str, list[Row]] = defaultdict(list)
    for row in rows:
        groups[row.trade.currency].append(row)
    order = ["RUB", "USD", "USDT"]
    keys = [k for k in order if k in groups] + sorted(k for k in groups if k not in order)
    return [
        {
            "currency": k,
            "trades": len(groups[k]),
            "pnl_trade_ccy": sum(r.net_pnl for r in groups[k]),
            "pnl_base": sum(r.net_base for r in groups[k]),
            "avg_rate": _avg([r.trade.fx_rate for r in groups[k]]),
        }
        for k in keys
    ]


# Таблицы по периодам (листы День / Неделя / Месяц / Квартал / Год)


def balance_before(all_rows: Sequence[Row], day: date, settings: CalcSettings) -> float:
    """Начальный депозит + чистый P&L всех сделок с датой раньше d + движения средств до d."""
    flows = sum(a for at, a in settings.cash_flows if at.date() < day)
    return (
        float(settings.initial_deposit) + sum(r.net_base for r in all_rows if r.day < day) + flows
    )


def flows_between(settings: CalcSettings, start: date, end: date) -> float:
    return sum(a for at, a in settings.cash_flows if start <= at.date() <= end)


def balance_at(all_rows: Sequence[Row], at: datetime, settings: CalcSettings) -> float:
    """Баланс счёта на момент времени (для оценки R пропущенных и открытых сделок)."""
    pnl = sum(r.net_base for r in all_rows if r.trade.entry_at < at)
    flows = sum(a for t, a in settings.cash_flows if t <= at)
    return float(settings.initial_deposit) + pnl + flows


def _period_keys(kind: str, rows: Sequence[Row], contiguous: bool) -> list[date]:
    starts = sorted({period_bounds(kind, r.day)[0] for r in rows})
    if not contiguous or not starts:
        return starts
    out, cur = [], starts[0]
    while cur <= starts[-1]:
        out.append(cur)
        cur = next_period_start(kind, cur)
    return out


def limit_state(result: float, limit: float, near_ratio: float) -> str:
    if result <= -limit:
        return STATUS_STOP
    if result <= -limit * near_ratio:
        return STATUS_NEAR
    return STATUS_OK


def goal_state(actual: float, target: float) -> str:
    if actual >= target:
        return GOAL_ABOVE
    if actual >= target * 0.9:
        return GOAL_NEAR
    return GOAL_BELOW


def period_table(
    kind: str,
    rows: Sequence[Row],
    settings: CalcSettings,
    all_rows: Sequence[Row] | None = None,
) -> list[dict]:
    """Строки таблицы периода. День - только дни со сделками; остальные периоды - сплошной ряд."""
    all_rows = rows if all_rows is None else all_rows
    by_period: dict[date, list[Row]] = defaultdict(list)
    for row in rows:
        by_period[period_bounds(kind, row.day)[0]].append(row)
    keys = _period_keys(kind, rows, contiguous=kind != "day")
    first_week = week_start(all_rows[0].day) if all_rows else None

    out = []
    for start in keys:
        p_start, p_end = period_bounds(kind, start)
        period_rows = by_period.get(start, [])
        n = len(period_rows)
        wins = sum(1 for r in period_rows if r.outcome == WIN)
        losses = sum(1 for r in period_rows if r.outcome == LOSS)
        start_bal = balance_before(all_rows, p_start, settings)
        pnl = sum(r.net_base for r in period_rows)
        period_flows = flows_between(settings, p_start, p_end)
        end_bal = start_bal + pnl + period_flows
        ret = _safe_div(pnl, start_bal)
        durs = [r.trade.duration_min for r in period_rows if r.trade.duration_min is not None]
        item = {
            "kind": kind,
            "start": p_start,
            "end": p_end,
            "label": period_label(kind, p_start),
            "trades": n,
            "wins": wins,
            "losses": losses,
            "win_rate": _safe_div(wins, n),
            "start_balance": start_bal,
            "end_balance": end_bal,
            "pnl": pnl,
            "return": ret,
            "avg_r": _avg([r.r for r in period_rows]),
            "total_r": sum(r.r for r in period_rows),
            "best_trade": max((r.net_base for r in period_rows), default=None),
            "worst_trade": min((r.net_base for r in period_rows), default=None),
            "profit_factor": profit_factor(period_rows) if period_rows else None,
            "max_drawdown": min((r.drawdown for r in period_rows), default=None),
            "plan_followed_pct": _safe_div(sum(1 for r in period_rows if r.trade.plan_followed), n),
            "violations": sum(1 for r in period_rows if r.violation),
            "flows": period_flows,
            "avg_duration_min": _avg(durs) if durs else None,
            "trade_ids": [r.id for r in period_rows],
        }
        if kind == "day":
            item["weekday"] = WEEKDAYS_RU[p_start.weekday()]
        if kind in ("day", "week", "quarter"):
            lim = settings.limit(kind)
            item["limit"] = lim
            item["limit_rub"] = start_bal * lim
            item["limit_status"] = (STATUS_STOP if ret <= -lim else STATUS_OK) if n else None
        if kind == "week" and first_week is not None:
            idx = (p_start - first_week).days // 7
            target = float(settings.initial_deposit) * (1 + settings.goal_week) ** (idx + 1)
            item["week_no"] = idx + 1
            item["goal_return"] = settings.goal_week
            item["goal_balance"] = target
            item["goal_progress"] = _safe_div(end_bal, target)
            item["goal_status"] = goal_state(end_bal, target)
        if kind == "year":
            target = start_bal * (1 + settings.goal_year)
            item["goal_return"] = settings.goal_year
            item["goal_balance"] = target
            item["goal_progress"] = _safe_div(end_bal, target)
            item["goal_status"] = goal_state(end_bal, target)
        out.append(item)
    return out


# Лимиты (лист «Лимиты») и блокировка


def limit_status(
    all_rows: Sequence[Row],
    settings: CalcSettings,
    on: date,
    before: tuple[datetime, float] | None = None,
    exclude_id: int | None = None,
) -> dict:
    """Статус лимитов на дату контроля.
    before=(entry_at, id) - учитывать только сделки, стоящие в хронологии раньше указанной позиции."""
    rows = [r for r in all_rows if r.id != exclude_id]
    if before is not None:
        rows = [r for r in rows if (r.trade.entry_at, r.id) < before]
    periods = []
    for kind in ("day", "week", "quarter"):
        p_start, p_end = period_bounds(kind, on)
        start_bal = balance_before(rows, p_start, settings)
        pnl = sum(r.net_base for r in rows if p_start <= r.day <= p_end)
        result = _safe_div(pnl, start_bal)
        lim = settings.limit(kind)
        limit_rub = start_bal * lim
        periods.append(
            {
                "kind": kind,
                "name": PERIOD_RU[kind],
                "start": p_start,
                "end": p_end,
                "start_balance": start_bal,
                "pnl": pnl,
                "result": result,
                "limit": lim,
                "limit_rub": limit_rub,
                "remaining": max(0.0, limit_rub + pnl),
                "used": _safe_div(-pnl, limit_rub) if pnl < 0 else 0.0,
                "status": limit_state(result, lim, settings.near_ratio),
            }
        )
    exceeded = [p for p in periods if p["status"] == STATUS_STOP]
    near = [p for p in periods if p["status"] == STATUS_NEAR]
    overall = STATUS_STOP if exceeded else STATUS_NEAR if near else STATUS_OK
    blocked_until = max((p["end"] for p in exceeded), default=None)
    if blocked_until is not None:
        blocked_until = blocked_until + timedelta(days=1)
    if exceeded:
        message = "⛔ СТОП — превышен лимит (" + ", ".join(p["name"] for p in exceeded) + ")"
    elif near:
        message = "⚠ Лимит почти исчерпан — снизьте риск"
    else:
        message = "✅ Торговля разрешена"
    return {
        "date": on,
        "periods": periods,
        "status": overall,
        "exceeded": [p["kind"] for p in exceeded],
        "blocked_until": blocked_until,
        "message": message,
    }


def check_new_trade(
    all_rows: Sequence[Row],
    settings: CalcSettings,
    entry_at: datetime,
    today: date,
    trade_id: int | None = None,
) -> dict:
    """Проверка сделки перед сохранением.
    blocked - сделка попадает в текущий (или будущий) период, лимит которого уже превышен к моменту входа.
    violation - сделка в прошлом периоде при превышенном лимите: сохраняется, но помечается нарушением."""
    position = (entry_at, trade_id if trade_id is not None else math.inf)
    status = limit_status(all_rows, settings, entry_at.date(), before=position, exclude_id=trade_id)
    exceeded = [p for p in status["periods"] if p["status"] == STATUS_STOP]
    blocking = [p for p in exceeded if p["end"] >= today]
    blocked = bool(blocking)
    until = max((p["end"] for p in blocking), default=None)
    until = until + timedelta(days=1) if until else None
    if blocked:
        names = ", ".join(p["name"] for p in blocking)
        message = (
            f"⛔ Лимит убытка превышен ({names}). Новые сделки в этом периоде запрещены "
            f"до {until:%d.%m.%Y}."
        )
    elif exceeded:
        names = ", ".join(p["name"] for p in exceeded)
        message = f"Сделка будет помечена как нарушение: на момент входа лимит уже был превышен ({names})."
    else:
        message = ""
    return {
        "blocked": blocked,
        "violation": bool(exceeded),
        "blocked_until": until,
        "periods": status["periods"],
        "exceeded": [p["kind"] for p in exceeded],
        "message": message,
    }


def limit_history(all_rows: Sequence[Row], settings: CalcSettings) -> dict:
    """Дни / недели / кварталы с превышением лимита и сделки-нарушения."""
    res = {}
    for kind, key in (("day", "days"), ("week", "weeks"), ("quarter", "quarters")):
        res[key] = [
            p
            for p in period_table(kind, all_rows, settings, all_rows)
            if p.get("limit_status") == STATUS_STOP
        ]
    res["violating_trades"] = [r.id for r in all_rows if r.violation]
    return res


# Разбивки (оценки, сетапы, инструменты, направления, дни недели, часы...)


def group_stats(rows: Sequence[Row]) -> dict:
    n = len(rows)
    wins = sum(1 for r in rows if r.outcome == WIN)
    losses = sum(1 for r in rows if r.outcome == LOSS)
    return {
        "trades": n,
        "wins": wins,
        "losses": losses,
        "win_rate": _safe_div(wins, n),
        "pnl": sum(r.net_base for r in rows),
        "avg_pnl": _avg([r.net_base for r in rows]),
        "avg_r": _avg([r.r for r in rows]),
        "total_r": sum(r.r for r in rows),
        "profit_factor": profit_factor(rows),
        "plan_followed_pct": _safe_div(sum(1 for r in rows if r.trade.plan_followed), n),
        "avg_duration_min": _avg(
            [r.trade.duration_min for r in rows if r.trade.duration_min is not None]
        )
        or None,
    }


def breakdown(
    rows: Sequence[Row], key: Callable[[Row], object], order: Sequence | None = None
) -> list[dict]:
    groups: dict[object, list[Row]] = defaultdict(list)
    for row in rows:
        k = key(row)
        if isinstance(k, (list, tuple)):
            for kk in k:
                groups[kk].append(row)
        else:
            groups[k].append(row)
    keys = list(groups)
    if order is not None:
        keys = [k for k in order if k in groups] + [k for k in keys if k not in order]
    else:
        keys.sort(key=lambda k: (k is None, str(k)))
    return [{"key": k, **group_stats(groups[k])} for k in keys]


BREAKDOWN_KEYS: dict[str, tuple[Callable[[Row], object], Sequence | None]] = {
    "grade": (lambda r: r.trade.grade or "—", ["A+", "A", "B+", "B", "—"]),
    "setup": (lambda r: r.trade.setup or "—", None),
    "instrument": (lambda r: r.trade.instrument or "—", None),
    "direction": (lambda r: r.trade.direction or "—", ["long", "short"]),
    "weekday": (lambda r: r.trade.entry_at.weekday(), list(range(7))),
    "hour": (lambda r: r.trade.entry_at.hour, list(range(24))),
    "currency": (lambda r: r.trade.currency, ["RUB", "USD"]),
    "plan": (
        lambda r: {True: "Да", False: "Нет", None: "—"}[r.trade.plan_followed],
        ["Да", "Нет", "—"],
    ),
    "tag": (lambda r: list(r.trade.tags) or ["—"], None),
    "timeframe": (lambda r: r.trade.timeframe or "—", None),
    "style": (lambda r: r.trade.style or "—", None),
    "execution": (lambda r: list(r.trade.executions) or ["—"], None),
    "account": (lambda r: r.trade.account or "—", None),
}


def breakdown_by(rows: Sequence[Row], field_name: str) -> list[dict]:
    key, order = BREAKDOWN_KEYS[field_name]
    return breakdown(rows, key, order)


# Ряды для графиков


def r_histogram(rows: Sequence[Row], step: float = 0.5) -> list[dict]:
    if not rows:
        return []
    lo = math.floor(min(r.r for r in rows) / step) * step
    hi = math.floor(max(r.r for r in rows) / step) * step
    bins = []
    x = lo
    while x <= hi + EPS:
        bins.append({"from": round(x, 6), "to": round(x + step, 6), "count": 0})
        x += step
    for row in rows:
        idx = min(int(math.floor((row.r - lo) / step + EPS)), len(bins) - 1)
        bins[idx]["count"] += 1
    return bins


def rolling(rows: Sequence[Row], window: int) -> list[dict]:
    out = []
    for i in range(len(rows)):
        win = rows[max(0, i - window + 1) : i + 1]
        out.append(
            {
                "seq": rows[i].seq,
                "date": rows[i].day,
                "win_rate": _safe_div(sum(1 for r in win if r.outcome == WIN), len(win)),
                "avg_r": _avg([r.r for r in win]),
                "full": len(win) == window,
            }
        )
    return out


def heatmap_weekday_hour(rows: Sequence[Row]) -> list[dict]:
    cells: dict[tuple[int, int], list[Row]] = defaultdict(list)
    for row in rows:
        cells[(row.trade.entry_at.weekday(), row.trade.entry_at.hour)].append(row)
    return [
        {
            "weekday": wd,
            "hour": h,
            "trades": len(rs),
            "pnl": sum(x.net_base for x in rs),
            "avg_r": _avg([x.r for x in rs]),
        }
        for (wd, h), rs in sorted(cells.items())
    ]


def chart_series(
    rows: Sequence[Row], settings: CalcSettings, all_rows: Sequence[Row], window: int = 20
) -> dict:
    equity = equity_path(rows, settings)
    days = period_table("day", rows, settings, all_rows)
    weeks = period_table("week", rows, settings, all_rows)
    return {
        "equity": [
            {
                "seq": p.seq,
                "trade_id": p.trade_id,
                "at": p.at,
                "balance": p.balance,
                "peak": p.peak,
                "drawdown": p.drawdown,
                "is_peak": p.is_peak,
                "cum_r": p.cum_r,
            }
            for p in equity
        ],
        "start_balance": rows[0].deposit_before if rows else float(settings.initial_deposit),
        "daily": [
            {"date": d["start"], "pnl": d["pnl"], "return": d["return"], "trades": d["trades"]}
            for d in days
        ],
        "weekly": [_period_point(p) for p in weeks],
        "monthly": [_period_point(p) for p in period_table("month", rows, settings, all_rows)],
        "quarterly": [_period_point(p) for p in period_table("quarter", rows, settings, all_rows)],
        "r_hist": r_histogram(rows),
        "rolling": rolling(rows, window),
        "window": window,
        "streaks": streak_runs(rows),
        "by_grade": breakdown_by(rows, "grade"),
        "by_setup": breakdown_by(rows, "setup"),
        "by_instrument": breakdown_by(rows, "instrument"),
        "by_direction": breakdown_by(rows, "direction"),
        "by_weekday": breakdown_by(rows, "weekday"),
        "by_hour": breakdown_by(rows, "hour"),
        "by_plan": breakdown_by(rows, "plan"),
        "by_timeframe": breakdown_by(rows, "timeframe"),
        "by_style": breakdown_by(rows, "style"),
        "by_execution": breakdown_by(rows, "execution"),
        "heatmap": heatmap_weekday_hour(rows),
        "limit_day": settings.limit_day,
        "goal_weeks": [
            {
                "label": p["label"],
                "start": p["start"],
                "return": p["return"],
                "goal_return": p["goal_return"],
                "end_balance": p["end_balance"],
                "goal_balance": p["goal_balance"],
            }
            for p in weeks
            if "goal_balance" in p
        ],
        "trades": [
            {
                "seq": r.seq,
                "id": r.id,
                "date": r.day,
                "r": r.r,
                "pnl": r.net_base,
                "outcome": r.outcome,
                "plan": r.trade.plan_followed,
            }
            for r in rows
        ],
    }


def _period_point(p: dict) -> dict:
    return {
        "label": p["label"],
        "start": p["start"],
        "pnl": p["pnl"],
        "return": p["return"],
        "trades": p["trades"],
        "win_rate": p["win_rate"],
        "avg_r": p["avg_r"],
    }


# Цели (лист «Цели»)


def implied_year(week_ret: float) -> float:
    return (1 + week_ret) ** 52 - 1


def implied_week(year_ret: float) -> float:
    return (1 + year_ret) ** (1 / 52) - 1


def goals(all_rows: Sequence[Row], settings: CalcSettings, today: date) -> dict:
    y_start, y_end = period_bounds("year", today)
    year_rows = [r for r in all_rows if y_start <= r.day <= y_end]
    start_bal = balance_before(all_rows, y_start, settings)
    pnl = sum(r.net_base for r in year_rows)
    actual = start_bal + pnl + flows_between(settings, y_start, y_end)
    target = start_bal * (1 + settings.goal_year) + flows_between(settings, y_start, y_end)
    year_ret = _safe_div(pnl, start_bal)

    weeks = period_table("week", all_rows, settings, all_rows)
    w_start, w_end = period_bounds("week", today)
    cur_rows = [r for r in all_rows if w_start <= r.day <= w_end]
    w_bal = balance_before(all_rows, w_start, settings)
    w_pnl = sum(r.net_base for r in cur_rows)
    w_ret = _safe_div(w_pnl, w_bal)
    last_week = weeks[-1] if weeks else None

    return {
        "goal_week": settings.goal_week,
        "goal_year": settings.goal_year,
        "implied_year_from_week": implied_year(settings.goal_week),
        "implied_week_from_year": implied_week(settings.goal_year),
        "year": {
            "year": today.year,
            "start_balance": start_bal,
            "target_balance": target,
            "actual_balance": actual,
            "remaining": max(target - actual, 0.0),
            "return": year_ret,
            "progress_balance": _safe_div(actual, target),  # как в Excel: баланс / целевой баланс
            "progress_return": _safe_div(year_ret, settings.goal_year),
            "status": goal_state(actual, target),
            "trades": len(year_rows),
        },
        "week": {
            "start": w_start,
            "end": w_end,
            "label": period_label("week", w_start),
            "start_balance": w_bal,
            "pnl": w_pnl,
            "return": w_ret,
            "goal_return": settings.goal_week,
            "progress_return": _safe_div(w_ret, settings.goal_week),
            "status": goal_state(w_bal + w_pnl, w_bal * (1 + settings.goal_week)),
            "trades": len(cur_rows),
        },
        "last_journal_week": last_week
        and {
            k: last_week[k]
            for k in (
                "label",
                "return",
                "goal_progress",
                "goal_status",
                "end_balance",
                "goal_balance",
            )
        },
        "weeks_above_goal_pct": _safe_div(
            sum(1 for w in weeks if w["goal_status"] == GOAL_ABOVE), len(weeks)
        ),
        "weeks_above_weekly_target_pct": _safe_div(
            sum(1 for w in weeks if w["return"] >= settings.goal_week), len(weeks)
        ),
        "avg_week_return": _avg([w["return"] for w in weeks]),
        "weeks": [
            {
                "label": w["label"],
                "start": w["start"],
                "return": w["return"],
                "goal_return": settings.goal_week,
                "end_balance": w["end_balance"],
                "goal_balance": w["goal_balance"],
                "goal_status": w["goal_status"],
            }
            for w in weeks
        ],
    }


# Несколько счетов: объединённый леджер в валюте отображения


def combine_ledgers(
    parts: Sequence[tuple[Row, float]], initial_deposit: float, settings: CalcSettings
) -> list[Row]:
    """Объединить строки разных счетов. parts - (строка счёта, множитель пересчёта валюты счёта
    в валюту отображения на дату сделки). Баланс и просадка пересчитываются для портфеля целиком,
    R, риск % и нарушения лимитов остаются такими, как на своём счёте."""
    if not parts:
        return []
    orig = {row.id: (row, factor) for row, factor in parts}
    # P&L берётся уже посчитанным на своём счёте (в т.ч. для сделок, введённых в R),
    # чтобы риск не пересчитывался от депозита всего портфеля.
    trades = [
        replace(
            row.trade,
            fx_rate=row.trade.fx_rate * factor,
            result_r=None,
            pnl=row.net_pnl,
            commission=0.0,
        )
        for row, factor in parts
    ]
    combined = compute_ledger(trades, replace(settings, initial_deposit=initial_deposit))
    for row in combined:
        src, factor = orig[row.id]
        row.r = src.r
        row.risk_base = src.risk_base * factor
        row.limits_after = src.limits_after
        row.violation = src.violation
        row.violation_periods = src.violation_periods
    return combined


# Открытые и пропущенные сделки (In Progress / Missed в Notion)


def potential_r(trade: TradeIn, all_rows: Sequence[Row], settings: CalcSettings) -> float | None:
    """R пропущенной/открытой сделки: введённый R или P&L / риск от баланса на момент входа."""
    if trade.result_r is not None:
        return float(trade.result_r)
    if not trade.pnl:
        return None
    risk = balance_at(all_rows, trade.entry_at, settings) * float(trade.risk_pct or 0)
    return _safe_div(
        (float(trade.pnl) - float(trade.commission or 0)) * float(trade.fx_rate or 0), risk
    )


def others_summary(
    others: Sequence[TradeIn], all_rows: Sequence[Row], settings: CalcSettings
) -> dict:
    missed = [t for t in others if t.status == "missed"]
    opened = [t for t in others if t.status == "open"]
    results = [r for r in (potential_r(t, all_rows, settings) for t in missed) if r is not None]
    return {
        "open_trades": len(opened),
        "open_risk": sum(
            balance_at(all_rows, t.entry_at, settings) * float(t.risk_pct or 0)
            for t in opened
            if not t.breakeven
        ),
        "missed_trades": len(missed),
        "missed_r": sum(results),
        "missed_wins": sum(1 for r in results if r > 0),
    }
