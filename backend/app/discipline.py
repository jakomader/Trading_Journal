"""Дисциплина трейдера: чек-лист входа, цена ошибок, MAE/MFE.

Работает по уже рассчитанным строкам леджера (calc.Row, результат в валюте счёта/отображения)
и моделям сделок (чек-лист, цены, стоп, MAE/MFE)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from .calc import Row, _avg, _safe_div, group_stats

MISTAKE_KINDS = ("mistake", "emotion")


def checklist_stats(rows: Sequence[Row], trades: Mapping[int, object]) -> dict:
    """Сделки с заполненным чек-листом: все правила соблюдены против нарушений, и какие правила нарушают чаще."""
    with_list = [r for r in rows if getattr(trades.get(r.id), "checklist", None)]
    clean = [r for r in with_list if all(trades[r.id].checklist.values())]
    broken = [r for r in with_list if not all(trades[r.id].checklist.values())]
    by_rule: dict[str, list[Row]] = {}
    for row in broken:
        for rule, ok in trades[row.id].checklist.items():
            if not ok:
                by_rule.setdefault(rule, []).append(row)
    rules = sorted(
        ({"rule": k, **group_stats(v)} for k, v in by_rule.items()),
        key=lambda x: (-x["trades"], x["pnl"]),
    )
    return {
        "trades": len(with_list),
        "total": len(rows),
        "followed": {**group_stats(clean)},
        "violated": {**group_stats(broken)},
        "discipline": _safe_div(len(clean), len(with_list)),
        "rules": rules,
    }


def mistakes(rows: Sequence[Row], tag_kinds: Mapping[str, str | None]) -> dict:
    """Цена ошибки = (средний результат сделок без ошибок − средний результат сделок с ошибкой) × число таких сделок:
    сколько денег не хватает из-за того, что сделки с этой ошибкой хуже «чистых»."""

    def marks(row: Row) -> list[str]:
        return [t for t in row.trade.tags if tag_kinds.get(t) in MISTAKE_KINDS]

    clean = [r for r in rows if not marks(r)]
    clean_avg = _avg([r.net_base for r in clean])
    groups: dict[str, list[Row]] = {}
    for row in rows:
        for t in marks(row):
            groups.setdefault(t, []).append(row)
    items = []
    for tag, results in groups.items():
        stats = group_stats(results)
        items.append(
            {
                "tag": tag,
                "kind": tag_kinds.get(tag),
                **stats,
                "cost": (clean_avg - stats["avg_pnl"]) * len(results),
            }
        )
    items.sort(key=lambda x: -x["cost"])
    with_marks = [r for r in rows if marks(r)]
    return {
        "items": items,
        "clean": group_stats(clean),
        "with_mistakes": group_stats(with_marks),
        "share": _safe_div(len(with_marks), len(rows)),
        "total_cost": sum(max(x["cost"], 0.0) for x in items),
    }


def excursions(rows: Sequence[Row], trades: Mapping[int, object]) -> dict:
    """MAE/MFE в R (через расстояние до стопа). Эффективность выхода - какую часть максимального
    движения в вашу сторону вы забрали."""
    pts = []
    for row in rows:
        trade = trades.get(row.id)
        if trade is None or trade.mae is None or trade.mfe is None or trade.entry_price is None:
            continue
        dist = abs(trade.entry_price - trade.stop_loss) if trade.stop_loss is not None else 0.0
        sign = 1 if trade.direction == "long" else -1
        move = (
            sign * (trade.exit_price - trade.entry_price) if trade.exit_price is not None else None
        )
        pts.append(
            {
                "id": row.id,
                "r": row.r,
                "outcome": row.outcome,
                "pnl": row.net_base,
                "mae_r": trade.mae / dist if dist else None,
                "mfe_r": trade.mfe / dist if dist else None,
                "mae_pct": trade.mae / trade.entry_price if trade.entry_price else None,
                "mfe_pct": trade.mfe / trade.entry_price if trade.entry_price else None,
                "capture": (move / trade.mfe) if (move is not None and trade.mfe > 0) else None,
            }
        )
    in_r = [p for p in pts if p["mae_r"] is not None]
    wins = [p for p in in_r if p["outcome"] == "win"]
    losses = [p for p in in_r if p["outcome"] == "loss"]
    caps = [p["capture"] for p in pts if p["capture"] is not None and p["outcome"] == "win"]
    return {
        "measured": len(pts),
        "with_stop": len(in_r),
        "total": len(rows),
        "win_mae_r": _avg([p["mae_r"] for p in wins]),
        "win_mfe_r": _avg([p["mfe_r"] for p in wins]),
        "loss_mae_r": _avg([p["mae_r"] for p in losses]),
        "loss_mfe_r": _avg([p["mfe_r"] for p in losses]),
        # убыточные сделки, которые успели пройти 1R в плюс, - кандидаты на перевод в безубыток
        "losses_were_1r": _safe_div(sum(1 for p in losses if p["mfe_r"] >= 1), len(losses)),
        # прибыльные сделки, где цена почти дошла до стопа, - стоп впритык
        "wins_near_stop": _safe_div(sum(1 for p in wins if p["mae_r"] >= 0.8), len(wins)),
        "capture": _avg(caps) if caps else None,
        "points": pts[-500:],
    }
