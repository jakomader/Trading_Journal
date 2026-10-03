"""Импорт книги Excel «Торговый журнал»: только вводимые столбцы, сопоставление по заголовкам."""
from __future__ import annotations

import uuid
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

import openpyxl
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import calc, config
from ..models import Account, Setup, Trade
from . import fx, instruments as instruments_svc, media as media_svc, trades as trades_svc
from . import settings as settings_svc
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
    parse_tags,
    parse_time,
    row_hash,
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
}
FIELD_RU = {
    "entry_at": "Дата", "instrument": "Инструмент", "direction": "Направление", "risk_pct": "Риск %",
    "pnl": "Результат P&L",
}
REQUIRED = ("entry_at", "instrument", "direction", "pnl")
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


def _find_sheet(wb) -> openpyxl.worksheet.worksheet.Worksheet:
    if JOURNAL_SHEET in wb.sheetnames:
        return wb[JOURNAL_SHEET]
    for ws in wb.worksheets:
        heads = {norm_header(c.value) for c in ws[1]}
        if {"дата", "инструмент"} <= heads or {"датавхода", "инструмент"} <= heads:
            return ws
    raise ParseError(f"Не найден лист «{JOURNAL_SHEET}» или лист с заголовками «Дата» и «Инструмент» в строке 1")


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
    }
    out = {}
    for key, (sheet, label) in labels.items():
        if sheet not in wb.sheetnames:
            continue
        for a, b in wb[sheet].iter_rows(min_row=1, max_row=80, max_col=2, values_only=True):
            if isinstance(a, str) and a.strip().startswith(label) and isinstance(b, (int, float)):
                out[key] = float(b)
                break
    return out


def _images(wb, ws) -> dict[int, list[tuple[str, bytes]]]:
    """Картинки «поверх ячеек»: лист «Скрины» (G — вход, H — выход) и столбец скрина в журнале."""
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
        f = ALIAS_INDEX.get(norm_header(h))
        if f and f not in col_of:
            col_of[f] = idx
            columns[f] = str(h).replace("\n", " ")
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
        pr = ParsedRow(row=r_idx)
        d = pr.data

        def take(f, parser, *args):
            try:
                return parser(get(f), *args) if f in col_of else None
            except ParseError as exc:
                pr.errors.append(f"{columns.get(f, f)}: {exc}")
                return None

        d["entry_at"] = take("entry_at", parse_datetime, "дату входа")
        t = take("entry_time", parse_time)
        if d["entry_at"] and t:
            d["entry_at"] = datetime.combine(d["entry_at"].date(), t)
        d["exit_at"] = take("exit_at", parse_datetime, "дату выхода")
        t = take("exit_time", parse_time)
        if d["exit_at"] and t:
            d["exit_at"] = datetime.combine(d["exit_at"].date(), t)
        inst = get("instrument")
        d["instrument"] = str(inst).strip().upper() if not is_blank(inst) else None
        d["direction"] = take("direction", parse_direction)
        d["setup"] = str(get("setup")).strip() if not is_blank(get("setup")) else None
        d["grade"] = take("grade", parse_grade)
        d["currency"] = take("currency", parse_currency) or "RUB"
        d["fx_rate_manual"] = take("fx_rate_manual", parse_number)
        d["risk_pct"] = take("risk_pct", parse_percent)
        for f in ("entry_price", "exit_price", "stop_loss", "volume", "pnl", "commission"):
            d[f] = take(f, parse_number)
        d["plan_followed"] = take("plan_followed", parse_bool)
        d["comment"] = str(get("comment")).strip() if not is_blank(get("comment")) else None
        d["tags"] = parse_tags(get("tags"))
        url = get("screenshot_url")
        d["screenshot_url"] = str(url).strip() if not is_blank(url) and str(url).startswith("http") else None

        for f in REQUIRED:
            if d.get(f) in (None, "") and not any(e.startswith(columns.get(f, f)) for e in pr.errors):
                pr.errors.append(f"{FIELD_RU.get(f, f)}: пусто")
        if d.get("risk_pct") is None:
            d["risk_pct"] = 0.0
            pr.warnings.append("Риск % не указан — R будет 0")
        if d.get("commission") is None:
            d["commission"] = 0.0
        if d["currency"] in calc.USD_LIKE and not d["fx_rate_manual"] and default_rate:
            d["file_default_rate"] = default_rate
        if not pr.errors:
            base = row_hash(d, 0)
            pr.hash = row_hash(d, seen[base])  # одинаковые строки в файле различаем порядковым номером
            seen[base] += 1
        rows.append(pr)
    return ParsedBook(rows, columns, ignored, params, _images(wb, ws), ws.title)


# ---------------------------------------------------------------------------
# Предпросмотр и запись
# ---------------------------------------------------------------------------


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
    q = select(Trade.import_hash).where(Trade.import_hash.is_not(None))
    if account_id:
        q = q.where(Trade.account_id == account_id)
    return set(session.scalars(q))


def _jsonable(d: dict) -> dict:
    return {k: (v.isoformat() if isinstance(v, (date, datetime)) else v) for k, v in d.items()}


def preview(session: Session, token: str, account_id: int | None = None) -> dict:
    book = parse_workbook(tmp_path(token))
    hashes = existing_hashes(session, account_id)
    for r in book.rows:
        r.duplicate = bool(r.hash and r.hash in hashes)
    ok = [r for r in book.rows if not r.errors]
    return {
        "token": token,
        "sheet": book.sheet,
        "columns": book.columns,
        "ignored_columns": book.ignored,
        "params": book.params,
        "total": len(book.rows),
        "valid": len(ok),
        "duplicates": sum(1 for r in book.rows if r.duplicate),
        "errors": sum(1 for r in book.rows if r.errors),
        "images": sum(len(v) for v in book.images.values()),
        "rows": [
            {"row": r.row, "data": _jsonable(r.data), "errors": r.errors, "warnings": r.warnings,
             "duplicate": r.duplicate}
            for r in book.rows
        ],
    }


def commit(session: Session, opts) -> dict:
    """opts: schemas.ImportCommitIn."""
    path = tmp_path(opts.token)
    book = parse_workbook(path)
    p = book.params
    created_account = False
    if opts.account_id:
        account = trades_svc.get_account(session, opts.account_id)
        if opts.apply_settings:
            for k in ("initial_deposit", "limit_day", "limit_week", "limit_quarter", "goal_week", "goal_year"):
                if k in p:
                    setattr(account, k, p[k])
    else:
        name = (opts.account_name or "").strip() or f"Excel-журнал {date.today():%d.%m.%Y}"
        if session.scalar(select(Account).where(Account.name == name)):
            name = f"{name} ({uuid.uuid4().hex[:4]})"
        defaults = settings_svc.ACCOUNT_DEFAULTS
        account = Account(
            name=name,
            base_currency="RUB",
            initial_deposit=p.get("initial_deposit", defaults["initial_deposit"]),
            limit_day=p.get("limit_day", defaults["limit_day"]),
            limit_week=p.get("limit_week", defaults["limit_week"]),
            limit_quarter=p.get("limit_quarter", defaults["limit_quarter"]),
            goal_week=p.get("goal_week", defaults["goal_week"]),
            goal_year=p.get("goal_year", defaults["goal_year"]),
            grade_risk=dict(defaults["grade_risk"]),
            near_ratio=defaults["near_ratio"],
        )
        session.add(account)
        session.flush()
        created_account = True
    if opts.apply_settings and "default_usd_rate" in p:
        settings_svc.update(session, {"default_usd_rate": p["default_usd_rate"]})

    hashes = existing_hashes(session, account.id)
    valid = [r for r in book.rows if not r.errors]
    to_import = [r for r in valid if not (opts.skip_duplicates and r.hash in hashes)]
    default_rate = float(settings_svc.get_all(session)["default_usd_rate"])

    # Курсы ЦБ одним запросом на весь диапазон
    fx_warning = None
    need_cbr = [r for r in to_import if calc.needs_usd_rub(r.data["currency"], account.base_currency)
                and not r.data.get("fx_rate_manual") and not (opts.blank_rate == "default" and r.data.get("file_default_rate"))]
    if need_cbr:
        days = [r.data["entry_at"].date() for r in need_cbr]
        try:
            fx.sync_range(session, min(days), max(days))
        except Exception as exc:
            fx_warning = f"Курсы ЦБ не загружены ({type(exc).__name__}) — для USD-сделок без курса взят курс по умолчанию"

    # Инструменты: дополняем данными TradingView (биржа, тип, логотип), если есть сеть
    symbols = sorted({r.data["instrument"] for r in to_import})
    inst_cache = {}
    for sym in symbols:
        inst = trades_svc.get_or_create_instrument(session, sym, source="import")
        if not inst.logo_id:
            try:
                found = [x for x in instruments_svc.tv_search(sym, timeout=3.0) if x["symbol"] == sym]
                if found:
                    meta = found[0]
                    for k in ("description", "type", "currency", "logo_id", "country"):
                        if meta.get(k) and not getattr(inst, k):
                            setattr(inst, k, meta[k])
            except Exception:
                pass
        inst_cache[sym] = inst

    errors = [{"row": r.row, "errors": r.errors} for r in book.rows if r.errors]
    imported, warnings, media_count = 0, [], 0
    for r in to_import:
        d = r.data
        t = Trade(
            account=account,
            entry_at=d["entry_at"],
            exit_at=d.get("exit_at"),
            instrument=inst_cache[d["instrument"]],
            direction=d["direction"],
            setup=trades_svc.get_or_create(session, Setup, d["setup"]) if d.get("setup") else None,
            grade=d.get("grade"),
            currency=d["currency"],
            fx_rate_manual=d.get("fx_rate_manual"),
            risk_pct=d["risk_pct"],
            entry_price=d.get("entry_price"),
            exit_price=d.get("exit_price"),
            stop_loss=d.get("stop_loss"),
            volume=d.get("volume"),
            pnl=d["pnl"],
            commission=d.get("commission") or 0.0,
            plan_followed=d.get("plan_followed"),
            comment=d.get("comment"),
            source="excel",
            import_hash=r.hash,
        )
        t.tags = trades_svc.tags_by_names(session, d.get("tags") or [])
        from_default = False
        if opts.blank_rate == "default" and d.get("file_default_rate") and not d.get("fx_rate_manual"):
            t.fx_rate_manual = d["file_default_rate"]
            from_default = True
        w = trades_svc.resolve_fx(session, t, account, default_rate)
        if from_default:
            t.fx_source = "default"
        if w and not fx_warning:
            warnings.extend(f"Строка {r.row}: {x}" for x in w)
        session.add(t)
        session.flush()
        if d.get("screenshot_url"):
            if opts.fetch_previews:
                media_svc.add_link(session, d["screenshot_url"], trade_id=t.id, kind="entry")
            else:
                media_svc.add_link_only(session, d["screenshot_url"], trade_id=t.id, kind="entry")
            media_count += 1
        for kind, data in book.images.get(r.row, []):
            try:
                media_svc.add_image(session, data, trade_id=t.id, kind=kind)
                media_count += 1
            except media_svc.MediaError as exc:
                warnings.append(f"Строка {r.row}: картинка не сохранена ({exc})")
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
    }


def import_file(session: Session, path: Path, **opts) -> dict:
    """Импорт без предпросмотра (сид демо-данных)."""
    from ..schemas import ImportCommitIn

    token = save_upload(Path(path).read_bytes())
    return commit(session, ImportCommitIn(token=token, **opts))

