"""Сделки: связь моделей БД с calc.py, сохранение, фильтры, сериализация."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import calc
from ..models import Instrument, Media, Note, Setup, Tag, Trade
from . import fx
from . import settings as settings_svc


# ---------------------------------------------------------------------------
# Справочники
# ---------------------------------------------------------------------------


def get_or_create(session: Session, model, name: str):
    name = name.strip()
    obj = session.scalar(select(model).where(model.name == name))
    if obj is None:
        obj = model(name=name)
        session.add(obj)
        session.flush()
    return obj


def tags_by_names(session: Session, names: list[str]) -> list[Tag]:
    seen, out = set(), []
    for n in names:
        n = n.strip()
        if n and n.lower() not in seen:
            seen.add(n.lower())
            out.append(get_or_create(session, Tag, n))
    return out


# ---------------------------------------------------------------------------
# Леджер
# ---------------------------------------------------------------------------


def to_calc(t: Trade) -> calc.TradeIn:
    return calc.TradeIn(
        id=t.id,
        entry_at=t.entry_at,
        exit_at=t.exit_at,
        currency=t.currency,
        fx_rate=t.fx_rate,
        risk_pct=t.risk_pct,
        pnl=t.pnl,
        commission=t.commission,
        plan_followed=t.plan_followed,
        grade=t.grade,
        instrument=t.instrument.name if t.instrument else None,
        setup=t.setup.name if t.setup else None,
        direction=t.direction,
        tags=tuple(tag.name for tag in t.tags),
    )


@dataclass
class Ledger:
    settings: calc.CalcSettings
    rows: list[calc.Row]
    trades: dict[int, Trade]
    by_id: dict[int, calc.Row] = field(default_factory=dict)

    def __post_init__(self):
        self.by_id = {r.id: r for r in self.rows}


def load_ledger(session: Session) -> Ledger:
    s = settings_svc.calc_settings(session)
    trades = session.scalars(select(Trade)).unique().all()
    rows = calc.compute_ledger([to_calc(t) for t in trades], s)
    return Ledger(s, rows, {t.id: t for t in trades})


# ---------------------------------------------------------------------------
# Фильтры
# ---------------------------------------------------------------------------


@dataclass
class Filters:
    date_from: date | None = None
    date_to: date | None = None
    instruments: list[str] = field(default_factory=list)
    setups: list[str] = field(default_factory=list)
    grades: list[str] = field(default_factory=list)
    currencies: list[str] = field(default_factory=list)
    directions: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    outcome: str | None = None
    plan: str | None = None  # yes | no
    violations: bool = False
    q: str | None = None

    @property
    def active(self) -> bool:
        return any([self.date_from, self.date_to, self.instruments, self.setups, self.grades, self.currencies,
                    self.directions, self.tags, self.outcome, self.plan, self.violations, self.q])

    def match(self, r: calc.Row) -> bool:
        t = r.trade
        if self.date_from and r.day < self.date_from:
            return False
        if self.date_to and r.day > self.date_to:
            return False
        if self.instruments and t.instrument not in self.instruments:
            return False
        if self.setups and (t.setup or "—") not in self.setups:
            return False
        if self.grades and (t.grade or "—") not in self.grades:
            return False
        if self.currencies and t.currency not in self.currencies:
            return False
        if self.directions and t.direction not in self.directions:
            return False
        if self.tags and not set(self.tags) & set(t.tags):
            return False
        if self.outcome and r.outcome != self.outcome:
            return False
        if self.plan == "yes" and t.plan_followed is not True:
            return False
        if self.plan == "no" and t.plan_followed is not False:
            return False
        if self.violations and not r.violation:
            return False
        return True


def _split(v: str | None) -> list[str]:
    return [x for x in (v or "").split(",") if x]


def filters_from_query(
    date_from: date | None = None,
    date_to: date | None = None,
    instruments: str | None = None,
    setups: str | None = None,
    grades: str | None = None,
    currencies: str | None = None,
    directions: str | None = None,
    tags: str | None = None,
    outcome: str | None = None,
    plan: str | None = None,
    violations: bool = False,
    q: str | None = None,
) -> Filters:
    """FastAPI-зависимость: общие фильтры для сделок, статистики и графиков."""
    return Filters(date_from, date_to, _split(instruments), _split(setups), _split(grades), _split(currencies),
                   _split(directions), _split(tags), outcome or None, plan or None, violations, q or None)


def apply_filters(ledger: Ledger, f: Filters) -> list[calc.Row]:
    rows = [r for r in ledger.rows if f.match(r)]
    if f.q:
        needle = f.q.casefold()
        rows = [
            r for r in rows
            if needle in (ledger.trades[r.id].comment or "").casefold()
            or needle in (r.trade.instrument or "").casefold()
            or needle in (r.trade.setup or "").casefold()
        ]
    return rows


# ---------------------------------------------------------------------------
# Сохранение
# ---------------------------------------------------------------------------


def resolve_fx(session: Session, trade: Trade, default_rate: float) -> list[str]:
    """Определить курс расчёта: RUB → 1, ручной курс, курс ЦБ на дату сделки, курс по умолчанию."""
    if trade.currency == "RUB":
        trade.fx_rate, trade.fx_source = 1.0, "fixed"
        return []
    if trade.fx_rate_manual:
        trade.fx_rate, trade.fx_source = float(trade.fx_rate_manual), "manual"
        return []
    res = fx.get_usd_rate(session, trade.entry_at.date(), default_rate)
    trade.fx_rate, trade.fx_source = res.rate, res.source
    return [res.warning] if res.warning else []


def apply_payload(session: Session, trade: Trade, data) -> list[str]:
    """Заполнить модель из schemas.TradeIn. Возвращает предупреждения."""
    trade.entry_at = data.entry_at.replace(tzinfo=None)
    trade.exit_at = data.exit_at.replace(tzinfo=None) if data.exit_at else None
    trade.instrument = get_or_create(session, Instrument, data.instrument)
    trade.direction = data.direction
    trade.setup = get_or_create(session, Setup, data.setup) if data.setup else None
    trade.grade = data.grade
    trade.currency = data.currency
    trade.fx_rate_manual = data.fx_rate_manual if data.currency == "USD" else None
    trade.risk_pct = data.risk_pct
    trade.entry_price = data.entry_price
    trade.exit_price = data.exit_price
    trade.stop_loss = data.stop_loss
    trade.volume = data.volume
    trade.pnl = data.pnl
    trade.commission = data.commission or 0.0
    trade.plan_followed = data.plan_followed
    trade.comment = data.comment
    trade.tags = tags_by_names(session, data.tags)
    trade.notes = list(session.scalars(select(Note).where(Note.id.in_(data.note_ids)))) if data.note_ids else []
    default_rate = float(settings_svc.get_all(session)["default_usd_rate"])
    return resolve_fx(session, trade, default_rate)


# ---------------------------------------------------------------------------
# Сериализация
# ---------------------------------------------------------------------------


def media_out(m: Media) -> dict:
    return {
        "id": m.id,
        "trade_id": m.trade_id,
        "note_id": m.note_id,
        "kind": m.kind,
        "caption": m.caption,
        "position": m.position,
        "url": f"/media/{m.file_path}" if m.file_path else None,
        "thumb_url": f"/media/{m.thumb_path}" if m.thumb_path else (f"/media/{m.file_path}" if m.file_path else None),
        "width": m.width,
        "height": m.height,
        "source_url": m.source_url,
        "link_only": m.link_only,
    }


def row_calc(r: calc.Row) -> dict:
    return {
        "seq": r.seq,
        "deposit_before": r.deposit_before,
        "risk_rub": r.risk_rub,
        "risk_ccy": r.risk_ccy,
        "net_pnl": r.net_pnl,
        "net_pnl_rub": r.net_pnl_rub,
        "r": r.r,
        "ret": r.ret,
        "deposit_after": r.deposit_after,
        "outcome": r.outcome,
        "peak": r.peak,
        "drawdown": r.drawdown,
        "win_streak": r.win_streak,
        "loss_streak": r.loss_streak,
        "day_pnl": r.day_pnl,
        "day_ret": r.day_ret,
        "week_pnl": r.week_pnl,
        "week_ret": r.week_ret,
        "quarter_pnl": r.quarter_pnl,
        "quarter_ret": r.quarter_ret,
        "limits_after": r.limits_after,
        "violation": r.violation,
        "violation_periods": r.violation_periods,
    }


def trade_out(t: Trade, row: calc.Row | None, s: calc.CalcSettings, full: bool = True) -> dict:
    out = {
        "id": t.id,
        "entry_at": t.entry_at,
        "exit_at": t.exit_at,
        "instrument": t.instrument.name if t.instrument else None,
        "direction": t.direction,
        "setup": t.setup.name if t.setup else None,
        "grade": t.grade,
        "currency": t.currency,
        "fx_rate_manual": t.fx_rate_manual,
        "fx_rate": t.fx_rate,
        "fx_source": t.fx_source,
        "risk_pct": t.risk_pct,
        "expected_risk": s.grade_risk.get(t.grade) if t.grade else None,
        "risk_mismatch": calc.risk_mismatch(t.grade, t.risk_pct, s),
        "entry_price": t.entry_price,
        "exit_price": t.exit_price,
        "stop_loss": t.stop_loss,
        "volume": t.volume,
        "pnl": t.pnl,
        "commission": t.commission,
        "plan_followed": t.plan_followed,
        "comment": t.comment,
        "source": t.source,
        "tags": [tag.name for tag in t.tags],
        "media": [media_out(m) for m in t.media],
        "notes": [{"id": n.id, "title": n.title, "type": n.type} for n in t.notes],
        "calc": row_calc(row) if row else None,
    }
    if not full:
        out["comment"] = (t.comment or "")[:300]
    return out
