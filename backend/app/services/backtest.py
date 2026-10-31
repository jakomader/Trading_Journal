"""Статистика бэктеста: R-метрики журнала (rstats), симуляция счёта с риском на сделку, SQN, Монте-Карло."""
from __future__ import annotations

import math
import random
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Sequence

from .. import rstats
from ..calc import BE, LOSS, WIN, _avg, _safe_div
from ..models import Backtest, BacktestTrade

BE_R = 0.05  # |R| не больше — безубыток
MC_RUNS = 1000


@dataclass
class _Trade:  # то, что rstats читает из сделки журнала
    instrument: str | None
    entry_at: datetime
    tags: list = field(default_factory=list)
    direction: str = "long"


@dataclass
class _Row:  # то, что rstats читает из строки леджера
    id: int
    r: float
    outcome: str
    day: date
    net_base: float
    trade: _Trade


def r_from_prices(direction: str, entry: float, stop: float, exit_: float) -> float:
    risk = entry - stop if direction == "long" else stop - entry
    if risk <= 0:
        raise ValueError("Стоп должен быть ниже входа для лонга и выше — для шорта")
    return (exit_ - entry) / risk if direction == "long" else (entry - exit_) / risk


def planned_rr(t: BacktestTrade) -> float | None:
    if t.entry is None or t.stop is None or t.take is None or t.entry == t.stop:
        return None
    return abs(t.take - t.entry) / abs(t.entry - t.stop)


def outcome(r: float) -> str:
    return WIN if r > BE_R else LOSS if r < -BE_R else BE


def net_r(bt: Backtest, t: BacktestTrade) -> float:
    return t.r - (bt.fee_r or 0.0)


def simulate(bt: Backtest, trades: Sequence[BacktestTrade]) -> tuple[list[_Row], list[dict], dict]:
    """Строки для rstats, кривая (накопленный R и баланс) и итоги счёта."""
    bal = peak = bt.start_balance
    cum, rows, curve = 0.0, [], []
    dd_pct, dd_money = 0.0, 0.0
    for t in trades:
        r = net_r(bt, t)
        risk = (bal if bt.compounding else bt.start_balance) * bt.risk_pct
        pnl = r * risk
        bal += pnl
        cum += r
        peak = max(peak, bal)
        dd_money = min(dd_money, bal - peak)
        dd_pct = min(dd_pct, (bal - peak) / peak if peak else 0.0)
        rows.append(_Row(t.id, r, outcome(r), t.at.date(), pnl, _Trade(bt.instrument, t.at, t.tags or [], t.direction)))
        curve.append({"id": t.id, "at": t.at, "cum_r": round(cum, 4), "balance": round(bal, 2)})
    account = {"start": bt.start_balance, "final": bal, "pnl": bal - bt.start_balance,
               "return": _safe_div(bal - bt.start_balance, bt.start_balance), "max_dd_pct": dd_pct, "max_dd": dd_money}
    return rows, curve, account


def _max_dd(rs: Sequence[float]) -> float:
    cum = peak = worst = 0.0
    for r in rs:
        cum += r
        peak = max(peak, cum)
        worst = min(worst, cum - peak)
    return worst


def _loss_streak(rs: Sequence[float]) -> int:
    best = cur = 0
    for r in rs:
        cur = cur + 1 if r < -BE_R else 0
        best = max(best, cur)
    return best


def monte_carlo(rs: list[float]) -> dict | None:
    """Те же сделки в случайном порядке: какой просадки и серии убытков ждать — не только той, что выпала."""
    if len(rs) < 10:
        return None
    rnd = random.Random(42)  # одинаковый ответ при каждом открытии
    dds, streaks = [], []
    xs = list(rs)
    for _ in range(MC_RUNS):
        rnd.shuffle(xs)
        dds.append(_max_dd(xs))
        streaks.append(_loss_streak(xs))
    dds.sort()  # от худшей к лучшей
    streaks.sort()
    return {"runs": MC_RUNS, "dd_median": dds[MC_RUNS // 2], "dd_95": dds[int(MC_RUNS * 0.05)],
            "dd_worst": dds[0], "streak_median": streaks[MC_RUNS // 2], "streak_95": streaks[int(MC_RUNS * 0.95)]}


def _group(rows: Sequence[_Row], key) -> list[dict]:
    g: dict = defaultdict(list)
    for r in rows:
        for k in key(r):
            g[k].append(r)
    return [{"name": k, "trades": len(v), "win_rate": _safe_div(sum(1 for r in v if r.outcome == WIN), sum(1 for r in v if r.outcome != BE)),
             "ev": _avg([r.r for r in v]), "sum_r": sum(r.r for r in v)} for k, v in g.items()]


def stats(bt: Backtest, trades: Sequence[BacktestTrade]) -> dict:
    trades = sorted(trades, key=lambda t: (t.at, t.id))
    rows, curve, account = simulate(bt, trades)
    rs = [r.r for r in rows]
    head = rstats.headline(rows, {}, {})
    sd = math.sqrt(sum((x - head["ev"]) ** 2 for x in rs) / (len(rs) - 1)) if len(rs) > 1 else None
    best = cur = 0
    for r in rows:
        cur = cur + 1 if r.outcome == WIN else 0
        best = max(best, cur)
    gross_win = sum(x for x in rs if x > 0)
    gross_loss = -sum(x for x in rs if x < 0)
    rr = [x for x in (planned_rr(t) for t in trades) if x is not None]
    has_time = any(t.at.hour or t.at.minute for t in trades)
    days = (trades[-1].at.date() - trades[0].at.date()).days if len(trades) > 1 else 0
    return {
        "headline": {**head, "profit_factor": _safe_div(gross_win, gross_loss) if gross_loss else None,
                     "win_streak": best, "std_r": sd, "sqn": math.sqrt(min(len(rs), 100)) * head["ev"] / sd if sd else None,
                     "avg_planned_rr": _avg(rr) if rr else None, "first": trades[0].at if trades else None,
                     "last": trades[-1].at if trades else None,
                     "per_month": _safe_div(len(rs), days / 30.44) if days >= 28 else None},
        "account": account,
        "curve": curve,
        "monte_carlo": monte_carlo(rs),
        "distribution": rstats.distribution(rows),
        "bars": rstats.bars(rows[-400:]),
        "weekday": rstats.by_weekday(rows),
        "hours": sorted(_group(rows, lambda r: [r.trade.entry_at.hour]), key=lambda x: x["name"]) if has_time else [],
        "direction": _group(rows, lambda r: ["Лонг" if r.trade.direction == "long" else "Шорт"]),
        "tags": sorted(_group(rows, lambda r: r.trade.tags), key=lambda x: -x["trades"]),
        "months": [{"month": k, "trades": len(v), "sum_r": sum(r.r for r in v)}
                   for k, v in sorted(_by_month(rows).items())],
    }


def _by_month(rows: Sequence[_Row]) -> dict:
    g: dict = defaultdict(list)
    for r in rows:
        g[r.day.strftime("%Y-%m")].append(r)
    return g


def brief(bt: Backtest, trades: Sequence[BacktestTrade]) -> dict:
    """Строка списка бэктестов — для сравнения между собой."""
    trades = sorted(trades, key=lambda t: (t.at, t.id))
    rows, _, account = simulate(bt, trades)
    rs = [r.r for r in rows]
    wins = sum(1 for r in rows if r.outcome == WIN)
    decided = sum(1 for r in rows if r.outcome != BE)
    gross_loss = -sum(x for x in rs if x < 0)
    return {"trades": len(rs), "win_rate": _safe_div(wins, decided), "ev": _avg(rs), "sum_r": sum(rs),
            "profit_factor": _safe_div(sum(x for x in rs if x > 0), gross_loss) if gross_loss else None,
            "dd_r": _max_dd(rs), "return": account["return"], "path": rstats.path(rows)}
