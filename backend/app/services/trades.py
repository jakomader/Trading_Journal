"""Сделки: связь моделей БД с calc.py, сохранение, фильтры, сериализация, режим «Все счета»."""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import date, datetime

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import calc
from ..models import Account, Instrument, Media, Note, Setup, Tag, Trade, TradeAttr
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


def get_attr(session: Session, kind: str, name: str) -> TradeAttr:
    name = name.strip()
    obj = session.scalar(select(TradeAttr).where(TradeAttr.kind == kind, TradeAttr.name == name))
    if obj is None:
        pos = session.scalar(select(func.max(TradeAttr.position)).where(TradeAttr.kind == kind)) or 0
        obj = TradeAttr(kind=kind, name=name, position=pos + 1)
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
        status=t.status or "closed",
        result_r=t.result_r,
        timeframe=t.timeframe.name if t.timeframe else None,
        style=t.style.name if t.style else None,
        executions=tuple(e.name for e in t.executions),
        account=t.account.name if t.account else None,
        is_copy=t.parent_id is not None,
        breakeven=t.breakeven_at is not None,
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
    others: list[calc.TradeIn] = field(default_factory=list)  # открытые и пропущенные
    by_id: dict[int, calc.Row] = field(default_factory=dict)

    def __post_init__(self):
        self.by_id = {r.id: r for r in self.rows}

    @property
    def is_combined(self) -> bool:
        return self.account is None


def account_ledger(session: Session, account: Account) -> Ledger:
    s = settings_svc.calc_settings(account)
    trades = session.scalars(select(Trade).where(Trade.account_id == account.id)).unique().all()
    items = [to_calc(t) for t in trades]
    rows = calc.compute_ledger(items, s)
    others = sorted((x for x in items if x.status != "closed"), key=calc.sort_key)
    return Ledger(s, rows, {t.id: t for t in trades}, account.base_currency, account, [account], others=others)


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
    flows: list[tuple] = []
    others: list[calc.TradeIn] = []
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
        for at, amount in lg.settings.cash_flows:
            k = calc.conversion_rate(a.base_currency, display, fx.cached_rate(session, at.date(), default_rate))
            flows.append((at, amount * k))
        for o in lg.others:
            t = lg.trades[o.id]
            usd_rub = t.usd_rub or fx.cached_rate(session, o.entry_at.date(), default_rate)
            others.append(replace(o, fx_rate=o.fx_rate * calc.conversion_rate(a.base_currency, display, usd_rub)))
        trades.update(lg.trades)
    # Лимиты и цели объединённого вида — как у единственного счёта либо значения по умолчанию.
    base_s = settings_svc.calc_settings(accounts[0]) if len(accounts) == 1 else calc.CalcSettings()
    s = replace(base_s, initial_deposit=initial, cash_flows=tuple(flows))
    rows = calc.combine_ledgers(parts, initial, s)
    others.sort(key=calc.sort_key)
    return Ledger(s, rows, trades, display, accounts[0] if account_id else None, accounts, ledgers, others=others)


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
    outcome: str | None = None  # win | loss | be | open | missed
    plan: str | None = None  # yes | no
    violations: bool = False
    q: str | None = None
    timeframes: list[str] = field(default_factory=list)
    styles: list[str] = field(default_factory=list)
    executions: list[str] = field(default_factory=list)
    copies: str | None = None  # exclude — без копий сделок
    last: int | None = None  # последние N закрытых сделок

    @property
    def active(self) -> bool:
        return any([self.date_from, self.date_to, self.instruments, self.setups, self.grades, self.currencies,
                    self.directions, self.tags, self.outcome, self.plan, self.violations, self.q, self.timeframes,
                    self.styles, self.executions, self.copies, self.last])

    def match_trade(self, t: calc.TradeIn) -> bool:
        """Фильтры по атрибутам сделки (без итога), годятся и для открытых/пропущенных."""
        d = t.entry_at.date()
        if self.date_from and d < self.date_from:
            return False
        if self.date_to and d > self.date_to:
            return False
        if self.timeframes and (t.timeframe or "—") not in self.timeframes:
            return False
        if self.styles and (t.style or "—") not in self.styles:
            return False
        if self.executions and not set(self.executions) & set(t.executions):
            return False
        if self.copies == "exclude" and t.is_copy:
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
        if self.plan == "yes" and t.plan_followed is not True:
            return False
        if self.plan == "no" and t.plan_followed is not False:
            return False
        return True

    def match(self, r: calc.Row) -> bool:
        if not self.match_trade(r.trade):
            return False
        if self.outcome and r.outcome != self.outcome:
            return False
        if self.violations and not r.violation:
            return False
        return True

    def match_other(self, t: calc.TradeIn) -> bool:
        if self.violations or (self.outcome and self.outcome != t.status) or self.last:
            return False
        return self.match_trade(t)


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
    timeframes: str | None = None,
    styles: str | None = None,
    executions: str | None = None,
    copies: str | None = None,
    last: int | None = None,
) -> Filters:
    """FastAPI-зависимость: общие фильтры для сделок, статистики и графиков."""
    return Filters(date_from, date_to, _split(instruments), _split(setups), _split(grades), _split(currencies),
                   _split(directions), _split(tags), outcome or None, plan or None, violations, q or None,
                   _split(timeframes), _split(styles), _split(executions), copies or None, last or None)


def _text_match(ledger: Ledger, t: calc.TradeIn, needle: str) -> bool:
    return (needle in (ledger.trades[t.id].comment or "").casefold()
            or needle in (t.instrument or "").casefold()
            or needle in (t.setup or "").casefold())


def apply_filters(ledger: Ledger, f: Filters) -> list[calc.Row]:
    rows = [r for r in ledger.rows if f.match(r)]
    if f.q:
        needle = f.q.casefold()
        rows = [r for r in rows if _text_match(ledger, r.trade, needle)]
    if f.last:
        rows = rows[-f.last:]
    return rows


def apply_filters_others(ledger: Ledger, f: Filters) -> list[calc.TradeIn]:
    """Открытые и пропущенные сделки, прошедшие фильтры."""
    items = [t for t in ledger.others if f.match_other(t)]
    if f.q:
        needle = f.q.casefold()
        items = [t for t in items if _text_match(ledger, t, needle)]
    return items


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
    moved = (trade.entry_at, trade.exit_at, trade.entry_price, trade.direction, trade.instrument_id)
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
    trade.take_profit = data.take_profit
    trade.volume = data.volume
    trade.leverage = data.leverage
    trade.pnl = data.pnl
    trade.commission = data.commission or 0.0
    trade.plan_followed = data.plan_followed
    trade.checklist = {k.strip(): bool(v) for k, v in data.checklist.items() if k.strip()} if data.checklist else None
    trade.manage_checklist = {k.strip(): bool(v) for k, v in data.manage_checklist.items() if k.strip()} if data.manage_checklist else None
    unmet = {k for k, v in {**(trade.checklist or {}), **(trade.manage_checklist or {})}.items() if not v}
    reasons = {k: v.strip() for k, v in (data.checklist_reasons or {}).items() if k in unmet and v and v.strip()}
    trade.checklist_reasons = reasons or None
    if trade.checklist and trade.setup is not None:
        trade.setup_version = trade.setup_version if trade.setup_version and not moved_setup(trade) else trade.setup.version
    trade.comment = data.comment
    trade.status = data.status
    trade.result_r = data.result_r
    trade.timeframe = get_attr(session, "timeframe", data.timeframe) if data.timeframe else None
    trade.style = get_attr(session, "style", data.style) if data.style else None
    trade.executions = [get_attr(session, "execution", n) for n in dict.fromkeys(x.strip() for x in data.executions) if n]
    if data.review_html is not None:
        from ..api.notes import html_to_text

        trade.review_html = data.review_html
        trade.review_text = html_to_text(data.review_html)
    if moved != (trade.entry_at, trade.exit_at, trade.entry_price, trade.direction, trade.instrument.id if trade.instrument else None):
        trade.mae = trade.mfe = trade.excursion_at = None  # время, цена или инструмент изменились — пересчитать MAE/MFE
    if trade.entry_price is not None and (data.best_price is not None or data.worst_price is not None):
        # лучшая/худшая цена записаны вручную — это и есть MFE/MAE (свечами не пересчитываются)
        sign = 1 if trade.direction == "long" else -1
        if data.best_price is not None:
            trade.mfe = max(sign * (data.best_price - trade.entry_price), 0.0)
        if data.worst_price is not None:
            trade.mae = max(-sign * (data.worst_price - trade.entry_price), 0.0)
        trade.excursion_at = trade.excursion_at or datetime.now()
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
        "favorite": bool(i.favorite),
    }


def account_brief(a: Account) -> dict:
    return {"id": a.id, "name": a.name, "base_currency": a.base_currency, "color": a.color, "status": a.status}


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


def _price_at(t: Trade, excursion: float | None, side: int) -> float | None:
    """Лучшая (side=1) или худшая (side=-1) цена из MFE/MAE."""
    if excursion is None or t.entry_price is None:
        return None
    sign = 1 if t.direction == "long" else -1
    return t.entry_price + side * sign * excursion


def moved_setup(trade: Trade) -> bool:
    """Сделку перевели на другой сетап — версия правил берётся у нового."""
    from sqlalchemy import inspect

    hist = inspect(trade).attrs.setup.history
    return bool(hist.added and hist.deleted)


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
        "take_profit": t.take_profit,
        "volume": t.volume,
        "leverage": t.leverage,
        "pnl": t.pnl,
        "commission": t.commission,
        "plan_followed": t.plan_followed,
        "checklist": t.checklist,
        "manage_checklist": t.manage_checklist,
        "checklist_reasons": t.checklist_reasons,
        "setup_version": t.setup_version,
        "setup_rules": (t.setup.rules or []) if t.setup else [],
        "setup_manage_rules": (t.setup.manage_rules or []) if t.setup else [],
        "breakeven_at": t.breakeven_at,
        "updates": [{"id": u.id, "at": u.at, "text": u.text} for u in t.updates] if full else [],
        "mae": t.mae,
        "mfe": t.mfe,
        "best_price": _price_at(t, t.mfe, 1),
        "worst_price": _price_at(t, t.mae, -1),
        "planned_rr": abs(t.take_profit - t.entry_price) / abs(t.entry_price - t.stop_loss)
        if None not in (t.take_profit, t.entry_price, t.stop_loss) and t.entry_price != t.stop_loss else None,
        "comment": t.comment if full else (t.comment or "")[:300],
        "status": t.status,
        "result_r": t.result_r,
        "timeframe": t.timeframe.name if t.timeframe else None,
        "style": t.style.name if t.style else None,
        "executions": [e.name for e in t.executions],
        "parent_id": t.parent_id,
        "copies": [{"id": c.id, "account_id": c.account_id} for c in t.copies],
        "duration_min": to_calc(t).duration_min,
        "review_html": t.review_html if full else None,
        "has_review": bool(t.review_text and t.review_text.strip()),
        "source": t.source,
        "tags": [tag.name for tag in t.tags],
        "media": [media_out(m) for m in t.media],
        "notes": [{"id": n.id, "title": n.title, "type": n.type} for n in t.notes],
        "calc": row_calc(row) if row else None,
    }
    return out
