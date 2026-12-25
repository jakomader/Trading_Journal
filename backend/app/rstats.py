"""Статистика в R: матожидание, win rate безубыточности, payoff, просадка, распределение, уход за стоп,
перенос в безубыток, дни недели. Работает по строкам леджера (calc.Row) и моделям сделок."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence

from .calc import BE, LOSS, WIN, Row, _avg, _safe_div, profit_factor

STOP_EDGE = (
    1.2  # убыток больше 1,2R - ушли за стоп (проскальзывание, перенос стопа, отсутствие стопа)
)
LOSS_BUCKETS = [
    ("до −0,5R", -0.5, 0.0),
    ("−0,5…−1R", -1.0, -0.5),
    (f"−1…−{STOP_EDGE:g}R".replace(".", ","), -STOP_EDGE, -1.0),
    (f"хуже −{STOP_EDGE:g}R".replace(".", ","), float("-inf"), -STOP_EDGE),
]
WIN_BUCKETS = [
    ("до +0,5R", 0.0, 0.5),
    ("+0,5…+1R", 0.5, 1.0),
    ("+1…+2R", 1.0, 2.0),
    ("+2…+3R", 2.0, 3.0),
    ("+3R и больше", 3.0, float("inf")),
]
WEEKDAYS = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]


def _label(row: Row) -> str:
    return f"{row.trade.instrument or '—'} · {row.trade.entry_at:%d.%m}"


def drawdown_r(rows: Sequence[Row]) -> dict:
    """Самое глубокое падение накопленного R от максимума: величина, даты, отыграно ли."""
    cum, peak, peak_day = [], 0.0, None
    worst, start, end, level, trough = 0.0, None, None, 0.0, -1
    total = 0.0
    for i, row in enumerate(rows):
        total += row.r
        cum.append(total)
        if total > peak:
            peak, peak_day = total, row.day
        if total - peak < worst:
            worst, start, end, level, trough = (
                total - peak,
                peak_day or rows[0].day,
                row.day,
                peak,
                i,
            )
    recovered = worst == 0 or any(c >= level - 1e-9 for c in cum[trough + 1 :])
    return {"r": worst, "from": start, "to": end, "recovered": recovered}


def streak_losses(rows: Sequence[Row]) -> int:
    best = cur = 0
    for row in rows:
        cur = cur + 1 if row.outcome == LOSS else 0
        best = max(best, cur)
    return best


def mistakes_of(
    row: Row, trades: Mapping[int, object], tag_kinds: Mapping[str, str | None]
) -> bool:
    trade = trades.get(row.id)
    unmet = any(
        not v
        for v in (
            {
                **(getattr(trade, "checklist", None) or {}),
                **(getattr(trade, "manage_checklist", None) or {}),
            }
        ).values()
    )
    tagged = any(tag_kinds.get(x) in ("mistake", "emotion") for x in row.trade.tags)
    return unmet or tagged or row.r < -STOP_EDGE


def headline(
    rows: Sequence[Row], trades: Mapping[int, object], tag_kinds: Mapping[str, str | None]
) -> dict:
    """Плитки: итог в R и деньгах, win rate и EV, безубыточный win rate, payoff, PF, просадка, ошибки, лучшая/худшая."""
    wins = [r for r in rows if r.outcome == WIN]
    losses = [r for r in rows if r.outcome == LOSS]
    avg_win, avg_loss = _avg([r.r for r in wins]), abs(_avg([r.r for r in losses]))
    best = max(rows, key=lambda r: r.r, default=None)
    worst = min(rows, key=lambda r: r.r, default=None)
    broke_rule = [
        r
        for r in rows
        if any(
            not v
            for v in (
                {
                    **(getattr(trades.get(r.id), "checklist", None) or {}),
                    **(getattr(trades.get(r.id), "manage_checklist", None) or {}),
                }
            ).values()
        )
    ]
    overrun = [r for r in rows if r.r < -STOP_EDGE]
    return {
        "trades": len(rows),
        "wins": len(wins),
        "losses": len(losses),
        "be": sum(1 for r in rows if r.outcome == BE),
        "sum_r": sum(r.r for r in rows),
        "pnl": sum(r.net_base for r in rows),
        "ev": _avg([r.r for r in rows]),
        "win_rate": _safe_div(len(wins), len(wins) + len(losses)),
        "breakeven_win_rate": _safe_div(avg_loss, avg_win + avg_loss) if wins and losses else None,
        "payoff": _safe_div(avg_win, avg_loss) if losses else None,
        "avg_win_r": avg_win,
        "avg_loss_r": -avg_loss,
        "profit_factor": profit_factor(rows),
        "drawdown": drawdown_r(rows),
        "loss_streak": streak_losses(rows),
        "mistakes": sum(1 for r in rows if mistakes_of(r, trades, tag_kinds)),
        "broke_rule": len(broke_rule),
        "broke_rule_r": sum(r.r for r in broke_rule),
        "overrun": len(overrun),
        "overrun_r": sum(r.r + 1 for r in overrun),  # сколько потеряно сверх −1R
        "best": {"id": best.id, "r": best.r, "label": _label(best)} if best else None,
        "worst": {"id": worst.id, "r": worst.r, "label": _label(worst)} if worst else None,
    }


def distribution(rows: Sequence[Row]) -> dict:
    """Каждая сделка - точка на оси R; корзины убытков и прибылей с долей и суммой."""

    def bucket(items, defs, sign):
        n = len(items)
        out = []
        for name, lo, hi in defs:
            sel = [r for r in items if (lo < r.r <= hi if sign < 0 else lo <= r.r < hi)]
            out.append(
                {
                    "name": name,
                    "count": len(sel),
                    "share": _safe_div(len(sel), n),
                    "sum_r": sum(r.r for r in sel),
                }
            )
        return out

    losses = [r for r in rows if r.outcome == LOSS]
    wins = [r for r in rows if r.outcome == WIN]
    return {
        "points": [
            {"id": r.id, "r": round(r.r, 3), "outcome": r.outcome, "label": _label(r)} for r in rows
        ],
        "losses": bucket(losses, LOSS_BUCKETS, -1),
        "wins": bucket(wins, WIN_BUCKETS, 1),
        "losses_total": {"count": len(losses), "sum_r": sum(r.r for r in losses)},
        "wins_total": {"count": len(wins), "sum_r": sum(r.r for r in wins)},
        "be": {
            "count": sum(1 for r in rows if r.outcome == BE),
            "sum_r": sum(r.r for r in rows if r.outcome == BE),
        },
        "stop_edge": STOP_EDGE,
    }


def bars(rows: Sequence[Row]) -> list[dict]:
    return [
        {"id": r.id, "r": round(r.r, 3), "outcome": r.outcome, "day": r.day, "label": _label(r)}
        for r in rows
    ]


def by_weekday(rows: Sequence[Row]) -> list[dict]:
    groups: dict[int, list[Row]] = defaultdict(list)
    for row in rows:
        groups[row.day.weekday()].append(row)
    return [
        {
            "day": WEEKDAYS[i],
            "trades": len(groups[i]),
            "ev": _avg([r.r for r in groups[i]]),
            "sum_r": sum(r.r for r in groups[i]),
            "win_rate": _safe_div(sum(1 for r in groups[i] if r.outcome == WIN), len(groups[i])),
        }
        for i in range(7)
        if groups[i] or i < 5
    ]


def breakeven_effect(rows: Sequence[Row], trades: Mapping[int, object]) -> dict:
    """Что дал перенос стопа в безубыток: сделки с переносом против оставивших стоп."""
    moved = [r for r in rows if getattr(trades.get(r.id), "breakeven_at", None)]
    kept = [r for r in rows if not getattr(trades.get(r.id), "breakeven_at", None)]

    def st(results):
        return {
            "trades": len(results),
            "ev": _avg([r.r for r in results]),
            "sum_r": sum(r.r for r in results),
            "win_rate": _safe_div(sum(1 for r in results if r.outcome == WIN), len(results)),
            "be_share": _safe_div(sum(1 for r in results if abs(r.r) < 0.15), len(results)),
        }

    return {"moved": st(moved), "kept": st(kept)}


def days(rows: Sequence[Row]) -> list[dict]:
    groups: dict = defaultdict(lambda: {"r": 0.0, "pnl": 0.0, "trades": 0})
    for row in rows:
        d = groups[row.day]
        d["r"] += row.r
        d["pnl"] += row.net_base
        d["trades"] += 1
    return [{"date": k, **v} for k, v in sorted(groups.items())]


def path(rows: Sequence[Row]) -> list[float]:
    out, cum = [], 0.0
    for row in rows:
        cum += row.r
        out.append(round(cum, 3))
    return out
