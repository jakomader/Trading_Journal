"""Импорт книги Excel «Торговый журнал»: только вводимые столбцы, сопоставление по заголовкам."""

from __future__ import annotations

import html
import uuid
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

import openpyxl
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import calc, config
from ..models import Account, CashFlow, Setup, Trade
from . import fx
from . import instruments as instruments_svc
from . import media as media_svc
from . import settings as settings_svc
from . import trades as trades_svc
from .parsing import (
    ParseError,
    is_blank,
    norm_header,
    parse_bool,
    parse_currency,
    parse_datetime,
    parse_direction,
    parse_grade,
    parse_number,
    parse_percent,
    parse_result,
    parse_tags,
    parse_time,
    row_hash,
    split_multi,
)

JOURNAL_SHEET = "Журнал сделок"

# Поле → варианты заголовков (сравниваются после norm_header). Формульные столбцы не импортируются.
HEADER_ALIASES: dict[str, list[str]] = {
    "entry_at": ["Дата", "Дата входа", "Дата и время входа", "Вход"],
    "entry_time": ["Время", "Время входа"],
    "exit_at": ["Дата выхода", "Дата и время выхода", "Выход"],
    "exit_time": ["Время выхода"],
    "instrument": ["Инструмент", "Тикер", "Актив", "Символ"],
    "direction": ["Направление", "Позиция"],
    "setup": ["Сетап"],
    "grade": ["Оценка", "Оценка сетапа"],
    "currency": ["Валюта сделки", "Валюта"],
    "fx_rate_manual": ["Курс USD/RUB (для USD)", "Курс USD/RUB", "Курс USD"],
    "risk_pct": ["Риск, % от депозита", "Риск %", "Риск, %"],
    "entry_price": ["Цена входа"],
    "exit_price": ["Цена выхода"],
    "stop_loss": ["Стоп-лосс", "Стоп"],
    "volume": ["Объём позиции", "Объём", "Объем"],
    "pnl": ["Результат P&L (в валюте сделки)", "Результат P&L", "Результат", "P&L"],
    "commission": ["Комиссия (в валюте сделки)", "Комиссия"],
    "plan_followed": ["Соблюдение плана"],
    "comment": ["Комментарий"],
    "tags": ["Теги"],
    "screenshot_url": ["Ссылка на скрин (TradingView / файл)", "Ссылка на скрин", "Скриншот"],
    # Дополнительные столбцы выгрузки приложения
    "status": ["Статус"],
    "result_r": ["Результат в R"],
    "timeframe": ["Таймфрейм входа", "Таймфрейм"],
    "style": ["Стиль", "Стиль торговли"],
    "executions": ["Модели входа"],
    "review": ["Разбор сделки"],
    "exchange": ["Биржа"],
    "leverage": ["Плечо", "Leverage"],
}
FIELD_RU = {
    "entry_at": "Дата",
    "instrument": "Инструмент",
    "direction": "Направление",
    "risk_pct": "Риск %",
    "pnl": "Результат P&L",
}
REQUIRED = ("entry_at", "instrument", "direction")
ALIAS_INDEX = {norm_header(a): f for f, aliases in HEADER_ALIASES.items() for a in aliases}


@dataclass
class ParsedRow:
    row: int
    data: dict = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    hash: str | None = None
    duplicate: bool = False


@dataclass
class ParsedBook:
    rows: list[ParsedRow]
    columns: dict[str, str]  # поле → исходный заголовок
    ignored: list[str]
    params: dict
    images: dict[int, list[tuple[str, bytes]]]  # номер строки журнала → [(тип, байты)]
    sheet: str
    account_meta: dict = field(default_factory=dict)
    cash_flows: list[dict] = field(default_factory=list)


def _find_sheet(wb) -> openpyxl.worksheet.worksheet.Worksheet:
    if JOURNAL_SHEET in wb.sheetnames:
        return wb[JOURNAL_SHEET]
    for ws in wb.worksheets:
        heads = {norm_header(c.value) for c in ws[1]}
        if {"дата", "инструмент"} <= heads or {"датавхода", "инструмент"} <= heads:
            return ws
    raise ParseError(
        f"Не найден лист «{JOURNAL_SHEET}» или лист с заголовками «Дата» и «Инструмент» в строке 1"
    )


def _label_params(wb) -> dict:
    """Параметры со служебных листов (ищем по подписи в столбце A)."""
    labels = {
        "initial_deposit": ("Дашборд", "Начальный депозит"),
        "default_usd_rate": ("Дашборд", "Курс USD/RUB по умолчанию"),
        "limit_day": ("Лимиты", "Макс. убыток за день"),
        "limit_week": ("Лимиты", "Макс. убыток за неделю"),
        "limit_quarter": ("Лимиты", "Макс. убыток за квартал"),
        "goal_week": ("Цели", "Целевая доходность в неделю"),
        "goal_year": ("Цели", "Целевая доходность в год"),
        "base_currency": ("Дашборд", "Валюта счёта"),
        "account_name": ("Дашборд", "Счёт"),
    }
    out = {}
    for key, (sheet, label) in labels.items():
        if sheet not in wb.sheetnames:
            continue
        for a, b in wb[sheet].iter_rows(min_row=1, max_row=80, max_col=2, values_only=True):
            if isinstance(a, str) and a.strip().startswith(label):
                if isinstance(b, (int, float)) and not isinstance(b, bool):
                    out[key] = float(b)
                elif key == "base_currency" and str(b).strip().upper() in ("RUB", "USD", "USDT"):
                    out[key] = str(b).strip().upper()
                elif key == "account_name" and isinstance(b, str) and b.strip():
                    out[key] = b.strip()
                else:
                    continue
                break
    return out


def _sheet_dicts(wb, name: str) -> list[dict]:
    """Строки листа как словари по нормализованным заголовкам первой строки."""
    if name not in wb.sheetnames:
        return []
    ws = wb[name]
    heads = [norm_header(c.value) for c in ws[1]]
    return [
        dict(zip(heads, r))
        for r in ws.iter_rows(min_row=2, values_only=True)
        if any(v is not None for v in r)
    ]


STATUS_BY_RU = {
    "не начат": "not_started",
    "демо": "demo",
    "активен": "ongoing",
    "live": "live",
    "ожидает выплату": "waiting_payment",
}
FLOW_BY_RU = {"пополнение": "deposit", "вывод": "withdrawal", "выплата": "payout"}


def _account_meta(wb, name: str | None) -> dict:
    """Параметры счёта из листа «Счета» выгрузки приложения (брокер, статус, риски по оценкам)."""
    rows = _sheet_dicts(wb, "Счета")
    row = next((r for r in rows if name and str(r.get("счет") or "") == name), None)
    if row is None:
        return {}
    meta = {
        "broker": row.get("брокер/проп"),
        "description": row.get("описание"),
        "status": STATUS_BY_RU.get(str(row.get("статус") or "").lower()),
        "near_ratio": row.get("близкоклимитуот"),
    }
    risks = {g: row.get(f"риск{g.lower()}") for g in ("A+", "A", "B+", "B")}
    if all(isinstance(v, (int, float)) for v in risks.values()):
        meta["grade_risk"] = {k: float(v) for k, v in risks.items()}
    return {k: v for k, v in meta.items() if v is not None}


def _cash_flows(wb, name: str | None) -> list[dict]:
    """Движения средств из листа «Движения средств» (только выбранного счёта, если их несколько)."""
    rows = _sheet_dicts(wb, "Движения средств")
    names = {str(r.get("счет")) for r in rows}
    out = []
    for row in rows:
        if len(names) > 1 and str(row.get("счет")) != name:
            continue
        at, amount = row.get("дата"), row.get("сумма")
        kind = FLOW_BY_RU.get(str(row.get("тип") or "").lower())
        if isinstance(at, datetime) and isinstance(amount, (int, float)) and kind:
            out.append(
                {"at": at, "amount": float(amount), "kind": kind, "comment": row.get("комментарий")}
            )
    return out


def _images(wb, ws) -> dict[int, list[tuple[str, bytes]]]:
    """Картинки «поверх ячеек»: лист «Скрины» (G - вход, H - выход) и столбец скрина в журнале."""
    out: dict[int, list[tuple[str, bytes]]] = {}

    def collect(sheet, kind_by_col):
        for img in getattr(sheet, "_images", []):
            try:
                anchor = img.anchor._from
                row, col = anchor.row + 1, anchor.col + 1
                out.setdefault(row, []).append((kind_by_col(col), img._data()))
            except Exception:
                continue

    if "Скрины" in wb.sheetnames:
        collect(wb["Скрины"], lambda c: {7: "entry", 8: "exit"}.get(c, "other"))
    collect(ws, lambda c: "other")
    return out


def parse_workbook(path: Path) -> ParsedBook:
    wb = openpyxl.load_workbook(path, data_only=True)
    ws = _find_sheet(wb)
    headers = [c.value for c in ws[1]]
    col_of: dict[str, int] = {}
    columns: dict[str, str] = {}
    ignored: list[str] = []
    for idx, h in enumerate(headers):
        if is_blank(h):
            continue
        field_name = ALIAS_INDEX.get(norm_header(h))
        if field_name and field_name not in col_of:
            col_of[field_name] = idx
            columns[field_name] = str(h).replace("\n", " ")
        else:
            ignored.append(str(h).replace("\n", " "))
    missing = [FIELD_RU.get(f, f) for f in REQUIRED if f not in col_of]
    if missing:
        raise ParseError("В строке заголовков нет обязательных столбцов: " + ", ".join(missing))

    params = _label_params(wb)
    default_rate = params.get("default_usd_rate")
    rows: list[ParsedRow] = []
    seen: Counter = Counter()
    for r_idx, values in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
        get = lambda f: values[col_of[f]] if f in col_of and col_of[f] < len(values) else None  # noqa: E731
        if all(is_blank(get(f)) for f in ("entry_at", "instrument", "pnl")):
            continue
        parsed = ParsedRow(row=r_idx)
        data = parsed.data

        def take(f, parser, *args):
            try:
                return parser(get(f), *args) if f in col_of else None
            except ParseError as exc:
                parsed.errors.append(f"{columns.get(f, f)}: {exc}")
                return None

        data["entry_at"] = take("entry_at", parse_datetime, "дату входа")
        time_value = take("entry_time", parse_time)
        if data["entry_at"] and time_value:
            data["entry_at"] = datetime.combine(data["entry_at"].date(), time_value)
        data["exit_at"] = take("exit_at", parse_datetime, "дату выхода")
        time_value = take("exit_time", parse_time)
        if data["exit_at"] and time_value:
            data["exit_at"] = datetime.combine(data["exit_at"].date(), time_value)
        inst = get("instrument")
        data["instrument"] = str(inst).strip().upper() if not is_blank(inst) else None
        data["direction"] = take("direction", parse_direction)
        data["setup"] = str(get("setup")).strip() if not is_blank(get("setup")) else None
        data["grade"] = take("grade", parse_grade)
        data["currency"] = take("currency", parse_currency) or "RUB"
        data["fx_rate_manual"] = take("fx_rate_manual", parse_number)
        data["risk_pct"] = take("risk_pct", parse_percent)
        for field_name in ("entry_price", "exit_price", "stop_loss", "volume", "pnl", "commission"):
            data[field_name] = take(field_name, parse_number)
        data["plan_followed"] = take("plan_followed", parse_bool)
        status = take("status", parse_result)
        data["status"] = status[0] if status else "closed"
        data["result_r"] = take("result_r", parse_number)
        data["timeframe"] = (
            str(get("timeframe")).strip() if not is_blank(get("timeframe")) else None
        )
        data["style"] = str(get("style")).strip() if not is_blank(get("style")) else None
        data["executions"] = split_multi(get("executions"))
        review = get("review")
        data["review"] = str(review) if not is_blank(review) else None
        data["leverage"] = take("leverage", parse_number)
        ex = get("exchange")
        data["exchange"] = str(ex).strip() if not is_blank(ex) else None
        data["comment"] = str(get("comment")).strip() if not is_blank(get("comment")) else None
        data["tags"] = parse_tags(get("tags"))
        url = get("screenshot_url")
        data["screenshot_url"] = (
            str(url).strip() if not is_blank(url) and str(url).startswith("http") else None
        )

        for field_name in REQUIRED:
            if data.get(field_name) in (None, "") and not any(
                e.startswith(columns.get(field_name, field_name)) for e in parsed.errors
            ):
                parsed.errors.append(f"{FIELD_RU.get(field_name, field_name)}: пусто")
        if (
            data["status"] == "closed"
            and data.get("pnl") is None
            and data.get("result_r") is None
            and not any(e.startswith(columns.get("pnl", "pnl")) for e in parsed.errors)
        ):
            parsed.errors.append("Результат P&L: пусто")
        if data.get("pnl") is None:
            data["pnl"] = 0.0
        if data.get("risk_pct") is None:
            data["risk_pct"] = 0.0
            parsed.warnings.append("Риск % не указан — R будет 0")
        if data.get("commission") is None:
            data["commission"] = 0.0
        if data["currency"] in calc.USD_LIKE and not data["fx_rate_manual"] and default_rate:
            data["file_default_rate"] = default_rate
        if not parsed.errors:
            base = row_hash(data, 0)
            parsed.hash = row_hash(
                data, seen[base]
            )  # одинаковые строки в файле различаем порядковым номером
            seen[base] += 1
        rows.append(parsed)
    name = params.get("account_name")
    return ParsedBook(
        rows,
        columns,
        ignored,
        params,
        _images(wb, ws),
        ws.title,
        _account_meta(wb, name),
        _cash_flows(wb, name),
    )


# Предпросмотр и запись


def tmp_path(token: str) -> Path:
    if not token.isalnum():
        raise ParseError("Некорректный токен импорта")
    return config.TMP_DIR / f"{token}.xlsx"


def save_upload(data: bytes) -> str:
    config.TMP_DIR.mkdir(parents=True, exist_ok=True)
    token = uuid.uuid4().hex
    tmp_path(token).write_bytes(data)
    return token


def existing_hashes(session: Session, account_id: int | None) -> set[str]:
    query = select(Trade.import_hash).where(Trade.import_hash.is_not(None))
    if account_id:
        query = query.where(Trade.account_id == account_id)
    return set(session.scalars(query))


def _jsonable(data: dict) -> dict:
    return {k: (v.isoformat() if isinstance(v, (date, datetime)) else v) for k, v in data.items()}


def preview(session: Session, token: str, account_id: int | None = None) -> dict:
    book = parse_workbook(tmp_path(token))
    hashes = existing_hashes(session, account_id)
    for row in book.rows:
        row.duplicate = bool(row.hash and row.hash in hashes)
    valid_rows = [r for r in book.rows if not r.errors]
    return {
        "token": token,
        "sheet": book.sheet,
        "columns": book.columns,
        "ignored_columns": book.ignored,
        "params": book.params,
        "total": len(book.rows),
        "valid": len(valid_rows),
        "duplicates": sum(1 for r in book.rows if r.duplicate),
        "errors": sum(1 for r in book.rows if r.errors),
        "images": sum(len(v) for v in book.images.values()),
        "rows": [
            {
                "row": r.row,
                "data": _jsonable(r.data),
                "errors": r.errors,
                "warnings": r.warnings,
                "duplicate": r.duplicate,
            }
            for r in book.rows
        ],
    }


def commit(session: Session, opts) -> dict:
    """opts: schemas.ImportCommitIn."""
    path = tmp_path(opts.token)
    book = parse_workbook(path)
    params = book.params
    created_account = False
    if opts.account_id:
        account = trades_svc.get_account(session, opts.account_id)
        if opts.apply_settings:
            for k in (
                "initial_deposit",
                "limit_day",
                "limit_week",
                "limit_quarter",
                "goal_week",
                "goal_year",
            ):
                if k in params:
                    setattr(account, k, params[k])
    else:
        name = (
            (opts.account_name or "").strip()
            or params.get("account_name")
            or f"Excel-журнал {date.today():%d.%m.%Y}"
        )
        if session.scalar(select(Account).where(Account.name == name)):
            name = f"{name} ({uuid.uuid4().hex[:4]})"
        defaults = settings_svc.ACCOUNT_DEFAULTS
        account = Account(
            name=name,
            base_currency=params.get("base_currency", "RUB"),
            initial_deposit=params.get("initial_deposit", defaults["initial_deposit"]),
            limit_day=params.get("limit_day", defaults["limit_day"]),
            limit_week=params.get("limit_week", defaults["limit_week"]),
            limit_quarter=params.get("limit_quarter", defaults["limit_quarter"]),
            goal_week=params.get("goal_week", defaults["goal_week"]),
            goal_year=params.get("goal_year", defaults["goal_year"]),
            grade_risk=dict(defaults["grade_risk"]),
            near_ratio=defaults["near_ratio"],
        )
        for k, v in book.account_meta.items():
            setattr(account, k, v)
        session.add(account)
        session.flush()
        created_account = True
    if opts.apply_settings and "default_usd_rate" in params:
        settings_svc.update(session, {"default_usd_rate": params["default_usd_rate"]})

    flows_added = 0
    known = {(f.at, round(f.amount, 6)) for f in account.cash_flows}
    for flow in book.cash_flows:
        if (flow["at"], round(flow["amount"], 6)) not in known:
            session.add(
                CashFlow(
                    account=account,
                    at=flow["at"],
                    amount=flow["amount"],
                    kind=flow["kind"],
                    comment=flow["comment"],
                )
            )
            known.add((flow["at"], round(flow["amount"], 6)))
            flows_added += 1
    hashes = existing_hashes(session, account.id)
    valid = [r for r in book.rows if not r.errors]
    to_import = [r for r in valid if not (opts.skip_duplicates and r.hash in hashes)]
    default_rate = float(settings_svc.get_all(session)["default_usd_rate"])

    # Курсы ЦБ одним запросом на весь диапазон
    fx_warning = None
    need_cbr = [
        r
        for r in to_import
        if calc.needs_usd_rub(r.data["currency"], account.base_currency)
        and not r.data.get("fx_rate_manual")
        and not (opts.blank_rate == "default" and r.data.get("file_default_rate"))
    ]
    if need_cbr:
        days = [r.data["entry_at"].date() for r in need_cbr]
        try:
            fx.sync_range(session, min(days), max(days))
        except Exception as exc:
            fx_warning = f"Курсы ЦБ не загружены ({type(exc).__name__}) — для USD-сделок без курса взят курс по умолчанию"

    # Инструменты: дополняем данными TradingView (биржа, тип, логотип), если есть сеть
    symbols = sorted(
        {(r.data["instrument"], r.data.get("exchange")) for r in to_import},
        key=lambda x: (x[0], x[1] or ""),
    )
    inst_cache = {}
    for sym, exch in symbols:
        inst = trades_svc.get_or_create_instrument(session, sym, exch, source="import")
        if not inst.logo_id:
            try:
                found = [
                    x for x in instruments_svc.tv_search(sym, timeout=3.0) if x["symbol"] == sym
                ]
                if found:
                    meta = found[0]
                    for k in ("description", "type", "currency", "logo_id", "country"):
                        if meta.get(k) and not getattr(inst, k):
                            setattr(inst, k, meta[k])
            except Exception:
                pass
        inst_cache[(sym, exch)] = inst

    errors = [{"row": r.row, "errors": r.errors} for r in book.rows if r.errors]
    imported, warnings, media_count = 0, [], 0
    for row in to_import:
        values = row.data
        trade = Trade(
            account=account,
            entry_at=values["entry_at"],
            exit_at=values.get("exit_at"),
            instrument=inst_cache[(values["instrument"], values.get("exchange"))],
            direction=values["direction"],
            setup=trades_svc.get_or_create(session, Setup, values["setup"])
            if values.get("setup")
            else None,
            grade=values.get("grade"),
            currency=values["currency"],
            fx_rate_manual=values.get("fx_rate_manual"),
            risk_pct=values["risk_pct"],
            entry_price=values.get("entry_price"),
            exit_price=values.get("exit_price"),
            stop_loss=values.get("stop_loss"),
            volume=values.get("volume"),
            leverage=values.get("leverage"),
            pnl=values["pnl"],
            commission=values.get("commission") or 0.0,
            plan_followed=values.get("plan_followed"),
            comment=values.get("comment"),
            source="excel",
            import_hash=row.hash,
            status=values.get("status") or "closed",
            result_r=values.get("result_r"),
            timeframe=trades_svc.get_attr(session, "timeframe", values["timeframe"])
            if values.get("timeframe")
            else None,
            style=trades_svc.get_attr(session, "style", values["style"])
            if values.get("style")
            else None,
        )
        trade.executions = [
            trades_svc.get_attr(session, "execution", x) for x in values.get("executions") or []
        ]
        if values.get("review"):
            trade.review_text = values["review"]
            trade.review_html = "".join(
                f"<p>{html.escape(line)}</p>"
                for line in values["review"].splitlines()
                if line.strip()
            )
        trade.tags = trades_svc.tags_by_names(session, values.get("tags") or [])
        from_default = False
        if (
            opts.blank_rate == "default"
            and values.get("file_default_rate")
            and not values.get("fx_rate_manual")
        ):
            trade.fx_rate_manual = values["file_default_rate"]
            from_default = True
        w = trades_svc.resolve_fx(session, trade, account, default_rate)
        if from_default:
            trade.fx_source = "default"
        if w and not fx_warning:
            warnings.extend(f"Строка {row.row}: {x}" for x in w)
        session.add(trade)
        session.flush()
        if values.get("screenshot_url"):
            if opts.fetch_previews:
                media_svc.add_link(
                    session, values["screenshot_url"], trade_id=trade.id, kind="entry"
                )
            else:
                media_svc.add_link_only(
                    session, values["screenshot_url"], trade_id=trade.id, kind="entry"
                )
            media_count += 1
        for kind, data in book.images.get(row.row, []):
            try:
                media_svc.add_image(session, data, trade_id=trade.id, kind=kind)
                media_count += 1
            except media_svc.MediaError as exc:
                warnings.append(f"Строка {row.row}: картинка не сохранена ({exc})")
        imported += 1
    session.commit()
    path.unlink(missing_ok=True)
    if fx_warning:
        warnings.insert(0, fx_warning)
    return {
        "account_id": account.id,
        "account_name": account.name,
        "created_account": created_account,
        "imported": imported,
        "duplicates_skipped": len(valid) - len(to_import),
        "errors": errors,
        "warnings": warnings[:200],
        "media": media_count,
        "cash_flows": flows_added,
    }


def import_file(session: Session, path: Path, **opts) -> dict:
    """Импорт без предпросмотра (сид демо-данных)."""
    from ..schemas import ImportCommitIn

    token = save_upload(Path(path).read_bytes())
    return commit(session, ImportCommitIn(token=token, **opts))
