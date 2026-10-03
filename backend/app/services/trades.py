"""Сделки: связь моделей БД с calc.py, сохранение, фильтры, сериализация, режим «Все счета»."""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import date

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import calc
from ..models import Account, Instrument, Media, Note, Setup, Tag, Trade
from . import fx
from . import settings as settings_svc

CURRENCIES = ("RUB", "USD", "USDT")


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


def get_or_create_instrument(session: Session, symbol: str, exchange: str | None = None, **meta) -> Instrument:
    symbol = symbol.strip().upper()
    q = select(Instrument).where(Instrument.symbol == symbol)
    q = q.where(Instrument.exchange == exchange) if exchange else q.order_by(Instrument.exchange.is_not(None))
    obj = session.scalars(q).first()
    if obj is None:
        obj = Instrument(symbol=symbol, exchange=exchange, **{k: v for k, v in meta.items() if v is not None})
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


def get_account(session: Session, account_id: int) -> Account:
    acc = session.get(Account, account_id)
    if acc is None:
        raise HTTPException(404, "Счёт не найден")
    return acc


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
        instrument=t.instrument.symbol if t.instrument else None,
        setup=t.setup.name if t.setup else None,
        direction=t.direction,
        tags=tuple(tag.name for tag in t.tags),
    )


@dataclass
class Ledger:
    """Расчёт по одному счёту (в валюте счёта) или по всем счетам (в валюте отображения)."""

    settings: calc.CalcSettings
    rows: list[calc.Row]
    trades: dict[int, Trade]
    currency: str
    account: Account | None = None
    accounts: list[Account] = field(default_factory=list)
    account_ledgers: dict[int, "Ledger"] = field(default_factory=dict)
    by_id: dict[int, calc.Row] = field(default_factory=dict)

    def __post_init__(self):
        self.by_id = {r.id: r for r in self.rows}

    @property
    def is_combined(self) -> bool:
        return self.account is None


def account_ledger(session: Session, account: Account) -> Ledger:
    s = settings_svc.calc_settings(account)
    trades = session.scalars(select(Trade).where(Trade.account_id == account.id)).unique().all()
    rows = calc.compute_ledger([to_calc(t) for t in trades], s)
    return Ledger(s, rows, {t.id: t for t in trades}, account.base_currency, account, [account])


def accounts_exist(session: Session) -> bool:
    return session.scalar(select(Account.id).limit(1)) is not None


def deposit_rate_date(ledger: Ledger) -> date:
    return ledger.rows[0].day if ledger.rows else date.today()


def load_ledger(session: Session, account_id: int | None, currency: str | None = None) -> Ledger:
    """account_id задан и валюта не указана (или совпадает) — леджер счёта как есть.
    Иначе — объединение счетов с пересчётом в валюту отображения по курсу на дату сделки."""
    if not accounts_exist(session):
        s = calc.CalcSettings(initial_deposit=0.0)
        return Ledger(s, [], {}, currency or "RUB")
    if account_id:
        acc = get_account(session, account_id)
        led = account_ledger(session, acc)
        if not currency or currency == acc.base_currency:
            return led
        accounts = [acc]
    else:
        accounts = list(session.scalars(select(Account).where(Account.archived.is_(False)).order_by(Account.position,
                                                                                                    Account.id)))
        led = None
    display = currency or settings_svc.get_all(session)["display_currency"]
    if not accounts:
        return Ledger(calc.CalcSettings(initial_deposit=0.0), [], {}, display)
    default_rate = float(settings_svc.get_all(session)["default_usd_rate"])
    ledgers = {a.id: (led if led and led.account.id == a.id else account_ledger(session, a)) for a in accounts}

    parts: list[tuple[calc.Row, float]] = []
    initial = 0.0
    trades: dict[int, Trade] = {}
    for a in accounts:
        lg = ledgers[a.id]
        d0 = deposit_rate_date(lg)
        initial += a.initial_deposit * calc.conversion_rate(
            a.base_currency, display, fx.cached_rate(session, d0, default_rate))
        for r in lg.rows:
            t = lg.trades[r.id]
            usd_rub = t.usd_rub or fx.cached_rate(session, r.day, default_rate)
            parts.append((r, calc.conversion_rate(a.base_currency, display, usd_rub)))
        trades.update(lg.trades)
    # Лимиты и цели объединённого вида — как у единственного счёта либо значения по умолчанию.
    base_s = settings_svc.calc_settings(accounts[0]) if len(accounts) == 1 else calc.CalcSettings()
    s = replace(base_s, initial_deposit=initial)
    rows = calc.combine_ledgers(parts, initial, s)
    return Ledger(s, rows, trades, display, accounts[0] if account_id else None, accounts, ledgers)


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


def resolve_fx(session: Session, trade: Trade, account: Account, default_rate: float) -> list[str]:
    """Курс пересчёта валюты сделки в валюту счёта.
    Нужен USD/RUB → ручной курс сделки, иначе курс ЦБ на дату входа, иначе курс по умолчанию."""
    src, dst = trade.currency, account.base_currency
    if not calc.needs_usd_rub(src, dst):
        trade.fx_rate, trade.fx_source = calc.conversion_rate(src, dst, None), "fixed"
        trade.usd_rub = trade.fx_rate_manual or None
        return []
    warnings: list[str] = []
    if trade.fx_rate_manual:
        usd_rub, source = float(trade.fx_rate_manual), "manual"
    else:
        res = fx.get_usd_rate(session, trade.entry_at.date(), default_rate)
        usd_rub, source = res.rate, res.source
        if res.warning:
            warnings.append(res.warning)
    trade.usd_rub = usd_rub
    trade.fx_rate = calc.conversion_rate(src, dst, usd_rub)
    trade.fx_source = source
    return warnings


def apply_payload(session: Session, trade: Trade, data) -> list[str]:
    """Заполнить модель из schemas.TradeIn. Возвращает предупреждения."""
    account = get_account(session, data.account_id)
    trade.account = account
    trade.account_id = account.id
    trade.entry_at = data.entry_at.replace(tzinfo=None)
    trade.exit_at = data.exit_at.replace(tzinfo=None) if data.exit_at else None
    if data.instrument_id:
        inst = session.get(Instrument, data.instrument_id)
        if inst is None:
            raise HTTPException(422, "Инструмент не найден")
        trade.instrument = inst
    elif data.instrument:
        trade.instrument = get_or_create_instrument(session, data.instrument)
    else:
        raise HTTPException(422, "Укажите инструмент")
    trade.direction = data.direction
    trade.setup = get_or_create(session, Setup, data.setup) if data.setup else None
    trade.grade = data.grade
    trade.currency = data.currency
    trade.fx_rate_manual = data.fx_rate_manual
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
    return resolve_fx(session, trade, account, default_rate)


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


def instrument_out(i: Instrument | None) -> dict | None:
    if i is None:
        return None
    return {
        "id": i.id,
        "symbol": i.symbol,
        "exchange": i.exchange,
        "description": i.description,
        "type": i.type,
        "currency": i.currency,
        "logo_id": i.logo_id,
        "logo_url": f"/api/instruments/logo/{i.logo_id}" if i.logo_id else None,
        "source": i.source,
    }


def account_brief(a: Account) -> dict:
    return {"id": a.id, "name": a.name, "base_currency": a.base_currency, "color": a.color}


def row_calc(r: calc.Row) -> dict:
    return {
        "seq": r.seq,
        "deposit_before": r.deposit_before,
        "risk_base": r.risk_base,
        "risk_ccy": r.risk_ccy,
        "net_pnl": r.net_pnl,
        "net_base": r.net_base,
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
    acc_s = settings_svc.calc_settings(t.account) if t.account else s
    out = {
        "id": t.id,
        "account": account_brief(t.account) if t.account else None,
        "account_id": t.account_id,
        "entry_at": t.entry_at,
        "exit_at": t.exit_at,
        "instrument": instrument_out(t.instrument),
        "direction": t.direction,
        "setup": t.setup.name if t.setup else None,
        "grade": t.grade,
        "currency": t.currency,
        "fx_rate_manual": t.fx_rate_manual,
        "usd_rub": t.usd_rub,
        "fx_rate": t.fx_rate,
        "fx_source": t.fx_source,
        "risk_pct": t.risk_pct,
        "expected_risk": acc_s.grade_risk.get(t.grade) if t.grade else None,
        "risk_mismatch": calc.risk_mismatch(t.grade, t.risk_pct, acc_s),
        "entry_price": t.entry_price,
        "exit_price": t.exit_price,
        "stop_loss": t.stop_loss,
        "volume": t.volume,
        "pnl": t.pnl,
        "commission": t.commission,
        "plan_followed": t.plan_followed,
        "comment": t.comment if full else (t.comment or "")[:300],
        "source": t.source,
        "tags": [tag.name for tag in t.tags],
        "media": [media_out(m) for m in t.media],
        "notes": [{"id": n.id, "title": n.title, "type": n.type} for n in t.notes],
        "calc": row_calc(row) if row else None,
    }
    return out
