"""«Поделиться» без денег: один HTML-файл со скриншотами внутри. Только R, % риска и ваш текст -
ни сумм, ни балансов, ни объёма, ни названия счёта. Открывается офлайн, печатается в PDF."""

from __future__ import annotations

import base64
import html
import mimetypes
from datetime import datetime

from .. import config
from ..calc import LOSS, WIN, _avg, _safe_div

CSS = """
body{font:14px/1.5 -apple-system,system-ui,'Segoe UI',sans-serif;background:#0f1115;color:#e9eaee;margin:0;padding:28px}
h1{font-size:22px;margin:0 0 4px}.sub{color:#8b8f99;margin-bottom:18px}
.tiles{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:10px;margin-bottom:20px}
.tile{background:#171a20;border:1px solid #262a33;border-radius:12px;padding:10px 12px}.tile b{display:block;font-size:20px}
.tile span{color:#8b8f99;font-size:12px}table{width:100%;border-collapse:collapse}
th,td{padding:8px 10px;border-bottom:1px solid #22262e;text-align:left;vertical-align:top}th{color:#8b8f99;font-size:12px;font-weight:600}
.r{text-align:right;font-variant-numeric:tabular-nums}.pos{color:#3fc48a}.neg{color:#f0605d}.muted{color:#8b8f99}
details{margin:6px 0 2px}summary{cursor:pointer;color:#8ab4ff}.txt{white-space:pre-wrap;margin:6px 0}
img{max-width:100%;border-radius:8px;margin:6px 0;border:1px solid #262a33}
@media print{body{background:#fff;color:#111}.tile{background:#f5f5f5;border-color:#ddd}th,td{border-color:#ddd}summary{display:none}details{display:block}}
"""


def _img(rel: str | None) -> str:
    if not rel:
        return ""
    path = config.MEDIA_DIR / rel
    if not path.is_file():
        return ""
    mime = mimetypes.guess_type(path.name)[0] or "image/png"
    return f'<img src="data:{mime};base64,{base64.b64encode(path.read_bytes()).decode()}" alt="">'


def _r(v: float | None) -> str:
    if v is None:
        return "—"
    return f'<span class="{"pos" if v > 0 else "neg" if v < 0 else ""}">{v:+.2f} R</span>'


def build(title: str, rows: list, trades: dict, shots: bool, opened: list | None = None) -> str:
    """rows - закрытые сделки леджера (calc.Row), trades - модели по id, opened - открытые сделки (модели)."""
    esc = html.escape
    wins = [r for r in rows if r.outcome == WIN]
    losses = [r for r in rows if r.outcome == LOSS]
    tiles = [
        ("Сделок", str(len(rows))),
        ("Итог", _r(sum(r.r for r in rows))),
        ("Win rate", f"{_safe_div(len(wins), len(wins) + len(losses)):.0%}"),
        ("Матожидание", _r(_avg([r.r for r in rows]))),
        ("Лучшая", _r(max((r.r for r in rows), default=None))),
        ("Худшая", _r(min((r.r for r in rows), default=None))),
    ]
    body = []
    for row in reversed(rows):
        trade = trades[row.id]
        body.append(_row(trade, row.r, row.outcome, shots))
    for trade in opened or []:
        body.append(_row(trade, None, "open", shots))
    period = ""
    if rows:
        period = f"{rows[0].day:%d.%m.%Y} — {rows[-1].day:%d.%m.%Y}"
    return f"""<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(title)}</title><style>{CSS}</style></head><body>
<h1>{esc(title)}</h1><div class="sub">{period} · без сумм: результат в R, риск в % · {datetime.now():%d.%m.%Y %H:%M}</div>
<div class="tiles">{"".join(f'<div class="tile"><span>{k}</span><b>{v}</b></div>' for k, v in tiles)}</div>
<table><thead><tr><th>Дата</th><th>Инструмент</th><th>Сторона</th><th>Сетап</th><th>Оценка</th><th class="r">Риск</th><th class="r">Результат</th></tr></thead>
<tbody>{"".join(body)}</tbody></table></body></html>"""


def _row(t, r_value: float | None, outcome: str, shots: bool) -> str:
    esc = html.escape
    extra = []
    if t.comment:
        extra.append(f'<div class="txt">{esc(t.comment)}</div>')
    if t.review_text:
        extra.append(f'<div class="txt">{esc(t.review_text)}</div>')
    for update in t.updates:
        extra.append(f'<div class="txt muted">{update.at:%d.%m %H:%M} — {esc(update.text)}</div>')
    if t.checklist:
        extra.append(
            "<div>"
            + " · ".join(("✓ " if ok else "✗ ") + esc(k) for k, ok in t.checklist.items())
            + "</div>"
        )
    if shots:
        extra += [_img(m.file_path) for m in t.media if m.file_path]
    details = f"<details><summary>подробнее</summary>{''.join(extra)}</details>" if extra else ""
    res = "открыта" if outcome == "open" else _r(r_value)
    return (
        f"<tr><td>{t.entry_at:%d.%m.%Y %H:%M}</td><td>{esc(t.instrument.symbol if t.instrument else '—')}{details}</td>"
        f"<td>{'Лонг' if t.direction == 'long' else 'Шорт'}</td><td>{esc(t.setup.name if t.setup else '—')}</td>"
        f"<td>{esc(t.grade or '—')}</td><td class='r'>{(t.risk_pct or 0) * 100:g}%</td><td class='r'>{res}</td></tr>"
    )
