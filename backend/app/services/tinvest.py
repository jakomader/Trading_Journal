"""T-Invest API (Т-Инвестиции): клиент REST, сборка сделок из исполнений брокера, синхронизация счёта.

Токен — «только чтение» из настроек Т-Инвестиций, хранится локально в базе (settings, ключ secret.tinvest_token).
Сервер API подписан сертификатом НУЦ Минцифры («Russian Trusted Root CA»), которого нет в системных хранилищах,
поэтому для запросов к T-Invest к стандартному набору сертификатов добавляется этот корневой сертификат.
"""
from __future__ import annotations

import hashlib
import ssl
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Iterable

import certifi
import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Account, CashFlow, DeletedImport, Instrument, Trade
from . import settings as settings_svc
from . import trades as trades_svc

BASE_URL = "https://invest-public-api.tinkoff.ru/rest/"
SERVICE = "tinkoff.public.invest.api.contract.v1."
CA_FILE = Path(__file__).resolve().parent.parent / "assets" / "russian_trusted_root_ca.pem"
TOKEN_KEY = "tinvest_token"

TRADE_OPS = {"OPERATION_TYPE_BUY": 1, "OPERATION_TYPE_BUY_CARD": 1, "OPERATION_TYPE_SELL": -1, "OPERATION_TYPE_SELL_CARD": -1}
FEE_OP = "OPERATION_TYPE_BROKER_FEE"
CASH_OPS = {"OPERATION_TYPE_INPUT": "deposit", "OPERATION_TYPE_OUTPUT": "withdrawal"}
INSTRUMENT_TYPES = {"share": "stock", "futures": "futures", "bond": "bond", "etf": "fund", "currency": "forex",
                    "option": "option", "sp": "structured"}
CURRENCIES = {"rub": "RUB", "usd": "USD"}
AUTO_SYNC_EVERY = timedelta(minutes=5)


class TInvestError(Exception):
    """Ошибка обращения к T-Invest с понятным пользователю текстом."""


# ---------------------------------------------------------------------------
# Преобразование типов API
# ---------------------------------------------------------------------------


def g(obj: dict | None, name: str, default=None):
    """Поле ответа: REST отдаёт lowerCamelCase, но на всякий случай принимаем и snake_case."""
    if not obj:
        return default
    if name in obj:
        return obj[name]
    camel = name.split("_")[0] + "".join(p.title() for p in name.split("_")[1:])
    return obj.get(camel, default)


def num(q: dict | None) -> float | None:
    """Quotation / MoneyValue → число (units — int64, в JSON строкой; nano — миллиардные доли)."""
    if not q:
        return None
    return int(q.get("units") or 0) + int(q.get("nano") or 0) / 1e9


def ts(value: str | None) -> datetime | None:
    """Timestamp API (UTC, RFC 3339) → aware datetime."""
    if not value:
        return None
    v = value.replace("Z", "+00:00")
    if "." in v:  # наносекунды → микросекунды
        head, tail = v.split(".", 1)
        frac, _, tz = tail.partition("+")
        v = f"{head}.{frac[:6]}+{tz}" if tz else f"{head}.{frac[:6]}"
    return datetime.fromisoformat(v)


def to_local(dt: datetime) -> datetime:
    """Время в журнале хранится локальным без часового пояса — как вводит пользователь."""
    return dt.astimezone().replace(tzinfo=None)


def iso(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.astimezone()
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


# ---------------------------------------------------------------------------
# Клиент
# ---------------------------------------------------------------------------


def _ssl_context() -> ssl.SSLContext:
    ctx = ssl.create_default_context(cafile=certifi.where())
    ctx.load_verify_locations(cafile=str(CA_FILE))
    return ctx


class Client:
    def __init__(self, token: str, transport: httpx.BaseTransport | None = None, timeout: float = 20.0):
        self._http = httpx.Client(base_url=BASE_URL, timeout=timeout, transport=transport,
                                  verify=_ssl_context() if transport is None else True,
                                  headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})

    def close(self) -> None:
        self._http.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def call(self, method: str, body: dict | None = None) -> dict:
        try:
            r = self._http.post(SERVICE + method, json=body or {})
        except httpx.HTTPError as e:
            raise TInvestError(f"Нет связи с T-Invest: {e.__class__.__name__}") from e
        if r.status_code == 200:
            return r.json()
        try:
            detail = r.json().get("message") or r.text
        except ValueError:
            detail = r.text
        if r.status_code == 401:
            raise TInvestError("T-Invest не принял токен: проверьте его или выпустите новый")
        if r.status_code == 403:
            raise TInvestError("У токена нет доступа к этому счёту или методу")
        if r.status_code == 429:
            raise TInvestError("T-Invest ограничил частоту запросов — повторите через минуту")
        raise TInvestError(f"T-Invest ответил ошибкой {r.status_code}: {detail[:200]}")

    # --- методы ---

    def accounts(self) -> list[dict]:
        data = self.call("UsersService/GetAccounts", {"status": "ACCOUNT_STATUS_ALL"})
        out = []
        for a in data.get("accounts", []):
            opened = ts(g(a, "opened_date"))
            out.append({"id": g(a, "id"), "name": g(a, "name") or g(a, "id"), "type": g(a, "type"),
                        "status": g(a, "status"), "opened": opened.date() if opened else None,
                        "access": g(a, "access_level")})
        return out

    def operations(self, account_id: str, start: datetime | None = None, end: datetime | None = None) -> list[dict]:
        """Все исполненные операции счёта (страницами по 1000) — покупки, продажи, комиссии, пополнения, выводы."""
        body: dict = {"accountId": account_id, "limit": 1000, "state": "OPERATION_STATE_EXECUTED",
                      "operationTypes": [*TRADE_OPS, FEE_OP, *CASH_OPS], "withoutTrades": True}
        if start:
            body["from"] = iso(start)
        if end:
            body["to"] = iso(end)
        out: list[dict] = []
        for _ in range(500):
            data = self.call("OperationsService/GetOperationsByCursor", body)
            out.extend(data.get("items", []))
            if not g(data, "has_next"):
                break
            body["cursor"] = g(data, "next_cursor")
        return out

    def instrument(self, uid: str) -> dict:
        return self.call("InstrumentsService/GetInstrumentBy", {"idType": "INSTRUMENT_ID_TYPE_UID", "id": uid}).get("instrument", {})

    def future(self, uid: str) -> dict:
        return self.call("InstrumentsService/FutureBy", {"idType": "INSTRUMENT_ID_TYPE_UID", "id": uid}).get("instrument", {})

    def find(self, query: str) -> list[dict]:
        return self.call("InstrumentsService/FindInstrument", {"query": query}).get("instruments", [])

    def candles(self, uid: str, start: datetime, end: datetime, interval: str) -> list[dict]:
        data = self.call("MarketDataService/GetCandles",
                         {"instrumentId": uid, "from": iso(start), "to": iso(end), "interval": interval})
        return data.get("candles", [])

    def last_prices(self, uids: list[str]) -> list[dict]:
        if not uids:
            return []
        return self.call("MarketDataService/GetLastPrices", {"instrumentId": uids}).get("lastPrices", [])


def get_token(session: Session) -> str | None:
    return settings_svc.get_secret(session, TOKEN_KEY)


def client(session: Session) -> Client:
    token = get_token(session)
    if not token:
        raise TInvestError("Токен T-Invest не задан — добавьте его в «Настройках»")
    return Client(token)


# ---------------------------------------------------------------------------
# Сборка сделок из исполнений (чистая логика, без сети)
# ---------------------------------------------------------------------------


@dataclass
class Fill:
    id: str
    at: datetime  # aware, UTC
    uid: str
    qty: int  # со знаком: + покупка, − продажа (в штуках)
    price: float  # цена в единицах котировки (пункты для фьючерсов)
    value: float  # деньги за 1 шт. (валюта инструмента) — для расчёта P&L
    fee: float = 0.0
    currency: str = "rub"


@dataclass
class Leg:
    fill: Fill
    qty: int  # сколько штук этого исполнения относится к сделке (без знака)

    @property
    def fee(self) -> float:
        return self.fill.fee * self.qty / abs(self.fill.qty) if self.fill.qty else 0.0


@dataclass
class RoundTrip:
    uid: str
    direction: str  # long | short
    entries: list[Leg] = field(default_factory=list)
    exits: list[Leg] = field(default_factory=list)

    @property
    def closed(self) -> bool:
        return sum(x.qty for x in self.entries) == sum(x.qty for x in self.exits) and bool(self.exits)

    @property
    def volume(self) -> int:
        return sum(x.qty for x in self.entries)

    @staticmethod
    def _vwap(legs: list[Leg], attr: str) -> float | None:
        n = sum(x.qty for x in legs)
        return sum(getattr(x.fill, attr) * x.qty for x in legs) / n if n else None

    @property
    def entry_at(self) -> datetime:
        return self.entries[0].fill.at

    @property
    def exit_at(self) -> datetime | None:
        return self.exits[-1].fill.at if self.closed else None

    @property
    def entry_price(self) -> float | None:
        return self._vwap(self.entries, "price")

    @property
    def exit_price(self) -> float | None:
        return self._vwap(self.exits, "price")

    @property
    def pnl(self) -> float:
        """Реализованный результат (для открытой — по уже закрытой части), без комиссий."""
        closed_qty = sum(x.qty for x in self.exits)
        if not closed_qty:
            return 0.0
        avg_in = self._vwap(self.entries, "value") or 0.0
        avg_out = self._vwap(self.exits, "value") or 0.0
        sign = 1 if self.direction == "long" else -1
        return sign * (avg_out - avg_in) * closed_qty

    @property
    def commission(self) -> float:
        return sum(x.fee for x in self.entries + self.exits)

    @property
    def currency(self) -> str:
        return self.entries[0].fill.currency

    @property
    def key(self) -> str:
        raw = f"tinvest:{self.uid}:{self.entry_at.isoformat()}:{self.direction}"
        return "ti:" + hashlib.sha1(raw.encode()).hexdigest()


def build_round_trips(fills: Iterable[Fill]) -> list[RoundTrip]:
    """Сделка = позиция по инструменту от открытия (из нуля) до полного закрытия (в ноль).
    Доливки входят в сделку (средняя цена входа), частичные выходы — в выход; переворот позиции
    закрывает сделку и открывает новую в другую сторону."""
    out: list[RoundTrip] = []
    by_uid: dict[str, list[Fill]] = {}
    for f in sorted(fills, key=lambda x: (x.at, x.id)):
        if f.qty:
            by_uid.setdefault(f.uid, []).append(f)
    for uid, items in by_uid.items():
        pos = 0
        cur: RoundTrip | None = None
        for f in items:
            q = f.qty
            if pos == 0 or (pos > 0) == (q > 0):
                if pos == 0:
                    cur = RoundTrip(uid, "long" if q > 0 else "short")
                    out.append(cur)
                cur.entries.append(Leg(f, abs(q)))
                pos += q
                continue
            close = min(abs(q), abs(pos))
            cur.exits.append(Leg(f, close))
            pos += close if q > 0 else -close
            rest = abs(q) - close
            if pos == 0 and rest:
                cur = RoundTrip(uid, "long" if q > 0 else "short", [Leg(f, rest)])
                out.append(cur)
                pos = rest if q > 0 else -rest
    return out


# ---------------------------------------------------------------------------
# Инструменты
# ---------------------------------------------------------------------------


def exchange_for(class_code: str | None) -> str:
    """Биржа по классу инструмента T-Invest: SPB… — СПБ биржа (кроме SPBFUT/SPBOPT — это срочный рынок Мосбиржи)."""
    c = (class_code or "").upper()
    return "SPB" if c.startswith("SPB") and c not in ("SPBFUT", "SPBOPT") else "MOEX"


def instrument_for(session: Session, api: Client, uid: str, cache: dict) -> Instrument:
    """Инструмент журнала по UID T-Invest: найти привязанный или по тикеру Мосбиржи, иначе создать."""
    if uid in cache:
        return cache[uid]
    inst = session.scalar(select(Instrument).where(Instrument.tinvest_uid == uid))
    if inst is None:
        info = api.instrument(uid)
        ticker = (g(info, "ticker") or uid).upper()
        kind = g(info, "instrument_type") or ""
        exch = exchange_for(g(info, "class_code"))
        names = ("MOEX", "RUS") if exch == "MOEX" else ("SPB", "SPBX", "SPBXM")
        inst = session.scalar(select(Instrument).where(Instrument.symbol == ticker, Instrument.exchange.in_(names)))
        if inst is None:
            inst = Instrument(symbol=ticker, exchange=exch, source="tinvest")
            session.add(inst)
        inst.tinvest_uid = uid
        inst.figi = g(info, "figi")
        inst.class_code = g(info, "class_code")
        inst.lot = int(g(info, "lot") or 1)
        inst.description = inst.description or g(info, "name")
        inst.type = inst.type or INSTRUMENT_TYPES.get(kind, kind or None)
        inst.currency = inst.currency or (g(info, "currency") or "").upper() or None
        inst.point_value = 1.0
        if kind == "futures":  # стоимость шага цены в справочнике — в рублях; уточняется суммами операций
            fut = api.future(uid)
            step, step_value = num(g(fut, "min_price_increment")), num(g(fut, "min_price_increment_amount"))
            if step and step_value:
                inst.point_value = step_value / step
        session.flush()
    elif inst.source == "tinvest" and inst.class_code and inst.exchange != exchange_for(inst.class_code):
        inst.exchange = exchange_for(inst.class_code)  # раньше всё помечалось MOEX — поправить
    cache[uid] = inst
    return inst


def _futures_price(api: Client, inst: Instrument, op_price: float, at: datetime, memo: dict) -> float:
    """Цена фьючерса в пунктах. Документация API называет цены фьючерсов пунктами; на случай, если
    в операции цена пришла в рублях, сверяемся со свечой дня: какая трактовка ближе к рынку."""
    k = inst.point_value or 1.0
    if abs(k - 1.0) < 1e-9 or not inst.tinvest_uid:
        return op_price
    day = at.date()
    if (inst.id, day) not in memo:
        start = datetime.combine(day, time.min, tzinfo=timezone.utc)
        try:
            cs = api.candles(inst.tinvest_uid, start, start + timedelta(days=1), "CANDLE_INTERVAL_DAY")
            memo[(inst.id, day)] = num(g(cs[-1], "close")) if cs else None
        except TInvestError:
            memo[(inst.id, day)] = None
    ref = memo[(inst.id, day)]
    if ref and abs(op_price / k - ref) < abs(op_price - ref):
        return op_price / k
    return op_price


# ---------------------------------------------------------------------------
# Синхронизация счёта
# ---------------------------------------------------------------------------


def _fills(session: Session, api: Client, ops: list[dict], inst_cache: dict) -> tuple[list[Fill], list[str]]:
    fees: dict[str, float] = {}
    for op in ops:
        if g(op, "type") == FEE_OP and g(op, "parent_operation_id"):
            pid = g(op, "parent_operation_id")
            fees[pid] = fees.get(pid, 0.0) + abs(num(g(op, "payment")) or 0.0)
    fills, skipped, memo = [], [], {}
    for op in ops:
        sign = TRADE_OPS.get(g(op, "type"))
        uid = g(op, "instrument_uid")
        if not sign or not uid:
            continue
        qty = int(g(op, "quantity_done") or g(op, "quantity") or 0)
        price_mv = g(op, "price") or {}
        price = num(price_mv) or 0.0
        if not qty or not price:
            continue
        inst = instrument_for(session, api, uid, inst_cache)
        at = ts(g(op, "date"))
        pay_mv = g(op, "payment") or {}
        payment = abs(num(pay_mv) or 0.0)
        if payment:
            # сумма операции — в её валюте (у вечных фьючерсов СПБ — в долларах: кол-во × цена × размер контракта),
            # отсюда и деньги за 1 шт., и стоимость пункта цены в валюте сделки
            ccy = (pay_mv.get("currency") or price_mv.get("currency") or "rub").lower()
            pv = float(f"{payment / (qty * price):.4g}")  # размер контракта: 907,89 / (59 × 1,5388) = 9,99997 → 10
            if inst.type == "futures":
                inst.point_value = pv
                value = price * pv  # как считает брокер: по ценам, без округления сумм до центов
            else:
                value = payment / qty
                if inst.point_value is None:
                    inst.point_value = pv
        else:
            # без суммы (фьючерсы срочного рынка): цена в пунктах × стоимость пункта из справочника, она в рублях
            price = _futures_price(api, inst, price, at, memo) if inst.type == "futures" else price
            value = price * (inst.point_value or 1.0)
            ccy = "rub" if inst.type == "futures" else (price_mv.get("currency") or "rub").lower()
        fee = fees.get(g(op, "id"), abs(num(g(op, "commission")) or 0.0))
        fills.append(Fill(g(op, "id"), at, uid, sign * qty, price, value, fee, ccy))
    return fills, skipped


def _upsert_trade(session: Session, acc: Account, rt: RoundTrip, inst: Instrument, default_rate: float) -> str:
    t = session.scalar(select(Trade).where(Trade.import_hash == rt.key))
    if t is None:
        # сделка уже внесена вручную (тот же инструмент и направление, вход в пределах 10 минут) — связать
        entry = to_local(rt.entry_at)
        t = session.scalar(select(Trade).join(Instrument).where(
            Trade.account_id == acc.id, Trade.import_hash.is_(None), Trade.direction == rt.direction,
            Instrument.symbol == inst.symbol, Trade.entry_at.between(entry - timedelta(minutes=10), entry + timedelta(minutes=10))))
        if t is not None:
            t.import_hash = rt.key
    created = t is None
    if created:
        t = Trade(account=acc, account_id=acc.id, source="tinvest", import_hash=rt.key, risk_pct=0.0,
                  instrument=inst, direction=rt.direction)
        session.add(t)
    elif t.account_id != acc.id:
        return "skip"
    t.entry_at = to_local(rt.entry_at)
    t.exit_at = to_local(rt.exit_at) if rt.exit_at else None
    t.instrument = inst
    t.direction = rt.direction
    t.currency = CURRENCIES[rt.currency]
    t.entry_price = round(rt.entry_price, 8) if rt.entry_price is not None else None
    t.exit_price = round(rt.exit_price, 8) if rt.closed and rt.exit_price is not None else None
    t.volume = float(rt.volume)
    t.pnl = round(rt.pnl, 2)
    t.commission = round(rt.commission, 2)
    if t.status != "missed":
        t.status = "closed" if rt.closed else "open"
    if not created and (t.excursion_at and t.exit_at and t.excursion_at < t.exit_at):
        t.mae = t.mfe = t.excursion_at = None  # сделка изменилась — MAE/MFE пересчитаются
    trades_svc.resolve_fx(session, t, acc, default_rate)
    return "new" if created else "updated"


def _sync_cash(session: Session, acc: Account, ops: list[dict], since: date) -> int:
    added = 0
    for op in ops:
        kind = CASH_OPS.get(g(op, "type"))
        if not kind:
            continue
        pay = g(op, "payment") or {}
        amount = num(pay) or 0.0
        at = to_local(ts(g(op, "date")))
        if not amount or at.date() < since or CURRENCIES.get((pay.get("currency") or "").lower()) != acc.base_currency:
            continue
        ext = g(op, "id") or f"{kind}:{at.isoformat()}:{amount}"
        if session.scalar(select(CashFlow.id).where(CashFlow.account_id == acc.id, CashFlow.external_id == ext)):
            continue
        # то же пополнение уже внесено вручную или переводом из «Финансов» — связать, а не дублировать
        twin = next((f for f in acc.cash_flows if f.external_id is None and abs(f.amount - amount) < 0.01
                     and abs((f.at.date() - at.date()).days) <= 3), None)
        if twin is not None:
            twin.external_id = ext
            continue
        session.add(CashFlow(account_id=acc.id, at=at, amount=amount, kind=kind, comment="T-Invest", external_id=ext))
        added += 1
    return added


def sync_account(session: Session, acc: Account, api: Client | None = None, now: datetime | None = None) -> dict:
    """Импорт сделок, комиссий и движений средств счёта. Исполнение (время, цены, объём, P&L, комиссия)
    обновляется из брокера; разбор, сетап, оценка, теги, стоп и прочие поля журнала не трогаются."""
    if not acc.tinvest_account_id:
        raise TInvestError(f"Счёт «{acc.name}» не привязан к счёту T-Invest")
    own = api is None
    api = api or client(session)
    try:
        since = acc.sync_from or date.today()
        ops = api.operations(acc.tinvest_account_id)  # вся история — чтобы позиции до даты начала считались верно
        inst_cache: dict = {}
        fills, skipped = _fills(session, api, ops, inst_cache)
        default_rate = float(settings_svc.get_all(session)["default_usd_rate"])
        counts = {"new": 0, "updated": 0, "open": 0, "skip": 0}
        deleted = set(session.scalars(select(DeletedImport.hash)))
        for rt in build_round_trips(fills):
            if to_local(rt.entry_at).date() < since or rt.key in deleted:  # удалённые вами сделки не возвращаются
                continue
            if rt.currency not in CURRENCIES:
                skipped.append(f"{inst_cache[rt.uid].symbol}: валюта {rt.currency.upper()} не поддерживается журналом")
                continue
            res = _upsert_trade(session, acc, rt, inst_cache[rt.uid], default_rate)
            counts[res] += 1
            counts["open"] += 0 if rt.closed else 1
        cash = _sync_cash(session, acc, ops, since)
        info = {"at": (now or datetime.now()).replace(microsecond=0).isoformat(), "ok": True,
                "trades_new": counts["new"], "trades_updated": counts["updated"], "open": counts["open"],
                "cash_new": cash, "skipped": skipped[:20]}
        acc.last_sync_at = now or datetime.now()
        acc.last_sync_info = info
        session.commit()
        return info
    except TInvestError as e:
        session.rollback()
        acc.last_sync_at = now or datetime.now()
        acc.last_sync_info = {"at": acc.last_sync_at.replace(microsecond=0).isoformat(), "ok": False, "error": str(e)}
        session.commit()
        raise
    finally:
        if own:
            api.close()


def due_accounts(session: Session, now: datetime | None = None) -> list[Account]:
    now = now or datetime.now()
    return [a for a in session.scalars(select(Account).where(Account.api_enabled.is_(True), Account.archived.is_(False)))
            if a.tinvest_account_id and (a.last_sync_at is None or now - a.last_sync_at >= AUTO_SYNC_EVERY)]

