"""Импорт CSV (в т.ч. экспорт баз Notion) с ручным сопоставлением столбцов."""

from __future__ import annotations

import csv
import io
import uuid
from collections import Counter
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import calc, config
from ..models import Account, CsvMapping, Setup, Trade
from . import fx
from . import media as media_svc
from . import settings as settings_svc
from . import trades as trades_svc
from .import_excel import FIELD_RU as _FIELD_RU
from .import_excel import HEADER_ALIASES, existing_hashes
from .parsing import (
    ParseError,
    clean_notion,
    is_blank,
    norm_header,
    parse_bool,
    parse_currency,
    parse_date_range_end,
    parse_datetime,
    parse_direction,
    parse_grade,
    parse_number,
    parse_percent,
    parse_result,
    parse_rr_pnl,
    parse_tags,
    parse_time,
    row_hash,
    split_multi,
)

FIELDS: dict[str, str] = {
    "entry_at": "Дата/время входа",
    "entry_time": "Время входа (отдельно)",
    "exit_at": "Дата/время выхода",
    "exit_time": "Время выхода (отдельно)",
    "instrument": "Инструмент",
    "direction": "Направление",
    "setup": "Сетап",
    "grade": "Оценка",
    "currency": "Валюта сделки",
    "fx_rate_manual": "Курс USD/RUB",
    "risk_pct": "Риск % от депозита",
    "entry_price": "Цена входа",
    "exit_price": "Цена выхода",
    "stop_loss": "Стоп-лосс",
    "volume": "Объём",
    "pnl": "Результат P&L",
    "commission": "Комиссия",
    "plan_followed": "Соблюдение плана",
    "comment": "Комментарий",
    "tags": "Теги",
    "screenshot_url": "Ссылка на скриншот",
    "result": "Итог / статус (Win, Lose, BE, Missed, In Progress)",
    "rr_pnl": "Результат в R или деньгах (RR/PnL)",
    "result_r": "Результат в R",
    "timeframe": "Таймфрейм входа",
    "style": "Стиль торговли",
    "executions": "Модели входа",
    "account": "Счёт (по названию)",
}
REQUIRED = ("entry_at", "instrument", "direction")

# Английские названия свойств из Notion-журналов
EXTRA_ALIASES: dict[str, list[str]] = {
    "entry_at": [
        "Date",
        "Entry Date",
        "Open Date",
        "Open Time",
        "Opened",
        "Trade Date",
        "Дата сделки",
    ],
    "exit_at": ["Close Date", "Exit Date", "Closed", "Close Time"],
    "entry_time": ["Time", "Entry Time"],
    "instrument": ["Pair", "Symbol", "Ticker", "Asset", "Instrument", "Market", "Пара"],
    "direction": ["Direction", "Side", "Position", "Long/Short", "Type", "Bias"],
    "setup": ["Setup", "Strategy", "Model", "Стратегия"],
    "grade": ["Grade", "Rating", "Setup Grade", "Quality"],
    "currency": ["Currency"],
    "risk_pct": ["Risk", "Risk %", "Risk (%)", "% Risk"],
    "entry_price": ["Entry", "Entry Price", "Open Price"],
    "exit_price": ["Exit", "Exit Price", "Close Price"],
    "stop_loss": ["SL", "Stop Loss", "Stop"],
    "volume": ["Size", "Lot", "Lots", "Quantity", "Qty", "Volume"],
    "pnl": [
        "PnL",
        "P&L",
        "P/L",
        "Profit",
        "Net PnL",
        "Net P&L",
        "Result $",
        "PnL ($)",
        "Profit ($)",
    ],
    "commission": ["Fees", "Fee", "Commission", "Commissions"],
    "plan_followed": ["Followed Plan", "Plan", "Rules Followed", "Followed Rules", "По плану"],
    "comment": ["Notes", "Note", "Comment", "Comments", "Review", "Lessons", "Заметки"],
    "tags": ["Tags", "Confluences", "Mistakes", "Labels"],
    "screenshot_url": ["Screenshot", "Chart", "TradingView", "Link", "Image", "Скрин"],
    "result": ["Result", "Outcome", "Status", "Итог", "Win/Loss"],
    "rr_pnl": ["RR/PnL", "RR / PnL", "RR", "R:R"],
    "result_r": ["R Multiple", "R-multiple", "R", "Результат R"],
    "timeframe": ["Entry TF", "TF", "Timeframe", "Таймфрейм"],
    "style": ["Trading Style", "Style", "Стиль"],
    "executions": ["Execution", "Executions", "Entry Model", "Модель входа"],
    "account": ["Account", "Счёт", "Счет", "Портфель"],
}
EXTRA_ALIASES["entry_at"] += ["Start - End Date", "Start-End Date", "Start/End Date"]


def _aliases() -> dict[str, str]:
    idx = {}
    for f, aliases in list(HEADER_ALIASES.items()) + list(EXTRA_ALIASES.items()):
        for a in aliases:
            idx.setdefault(norm_header(a), f)
    return idx


ALIASES = _aliases()


def decode(data: bytes) -> str:
    for enc in ("utf-8-sig", "cp1251"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")


def read_csv(data: bytes) -> tuple[list[str], list[list[str]], str]:
    text = decode(data)
    sample = text[:20000]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
        delim = dialect.delimiter
    except csv.Error:
        delim = ";" if sample.count(";") > sample.count(",") else ","
    rows = list(csv.reader(io.StringIO(text), delimiter=delim))
    rows = [r for r in rows if any(c.strip() for c in r)]
    if not rows:
        raise ParseError("Файл пуст")
    headers = [h.strip() for h in rows[0]]
    return headers, rows[1:], delim


def suggest_mapping(headers: list[str]) -> dict[str, str | None]:
    mapping: dict[str, str | None] = {f: None for f in FIELDS}
    for h in headers:
        field_name = ALIASES.get(norm_header(h))
        if field_name and mapping.get(field_name) is None:
            mapping[field_name] = h
    return mapping


def tmp_path(token: str):
    if not token.isalnum():
        raise ParseError("Некорректный токен импорта")
    return config.TMP_DIR / f"{token}.csv"


def save_upload(data: bytes) -> str:
    config.TMP_DIR.mkdir(parents=True, exist_ok=True)
    token = uuid.uuid4().hex
    tmp_path(token).write_bytes(data)
    return token


def preview(session: Session, token: str) -> dict:
    headers, rows, delim = read_csv(tmp_path(token).read_bytes())
    mappings = [
        {"id": m.id, "name": m.name, "mapping": m.mapping}
        for m in session.scalars(select(CsvMapping).order_by(CsvMapping.name))
    ]
    # Если есть сохранённый шаблон, у которого все столбцы есть в файле - предлагаем его
    best = None
    for mapping in mappings:
        cols = [c for c in mapping["mapping"].get("columns", mapping["mapping"]).values() if c]
        if cols and all(c in headers for c in cols):
            best = mapping
            break
    return {
        "token": token,
        "headers": headers,
        "delimiter": delim,
        "total": len(rows),
        "sample": rows[:15],
        "fields": FIELDS,
        "required": list(REQUIRED),
        "suggested": suggest_mapping(headers),
        "mappings": mappings,
        "matched_mapping": best,
    }


def parse_rows(
    headers: list[str], rows: list[list[str]], mapping: dict[str, str | None], options: dict
):
    col = {f: headers.index(h) for f, h in mapping.items() if h and h in headers}
    missing = [FIELDS[f] for f in REQUIRED if f not in col]
    if missing:
        raise ParseError("Не сопоставлены обязательные поля: " + ", ".join(missing))
    default_ccy = options.get("default_currency", "RUB")
    default_risk = options.get("default_risk")
    out, seen = [], Counter()
    for i, values in enumerate(rows, start=2):
        get = lambda f: values[col[f]] if f in col and col[f] < len(values) else None  # noqa: E731
        errors, d = [], {}

        def take(f, parser, *args):
            try:
                return parser(get(f), *args) if f in col else None
            except ParseError as exc:
                errors.append(f"{FIELDS[f]}: {exc}")
                return None

        d["entry_at"] = take("entry_at", parse_datetime, "дату входа")
        range_end = take("entry_at", parse_date_range_end) if "exit_at" not in col else None
        time_value = take("entry_time", parse_time)
        if d["entry_at"] and time_value:
            d["entry_at"] = datetime.combine(d["entry_at"].date(), time_value)
        d["exit_at"] = take("exit_at", parse_datetime, "дату выхода") or range_end
        time_value = take("exit_time", parse_time)
        if d["exit_at"] and time_value:
            d["exit_at"] = datetime.combine(d["exit_at"].date(), time_value)
        inst = clean_notion(get("instrument"))
        d["instrument"] = inst.upper() if inst else None
        d["direction"] = take("direction", lambda v: parse_direction(clean_notion(v)))
        d["setup"] = clean_notion(get("setup"))
        d["timeframe"] = clean_notion(get("timeframe"))
        d["style"] = clean_notion(get("style"))
        d["executions"] = split_multi(get("executions"))
        d["account_name"] = clean_notion(get("account"))
        d["grade"] = take("grade", parse_grade)
        d["currency"] = (
            take("currency", parse_currency)
            if "currency" in col and not is_blank(get("currency"))
            else default_ccy
        )
        d["fx_rate_manual"] = take("fx_rate_manual", parse_number)
        d["risk_pct"] = take("risk_pct", parse_percent)
        if d["risk_pct"] is None and default_risk is not None:
            d["risk_pct"] = float(default_risk)
        for field_name in ("entry_price", "exit_price", "stop_loss", "volume", "pnl", "commission"):
            d[field_name] = take(field_name, parse_number)
        d["result_r"] = take("result_r", parse_number)
        rr = take("rr_pnl", parse_rr_pnl)
        if rr and rr[0] == "r" and d["result_r"] is None:
            d["result_r"] = rr[1]
        elif rr and rr[0] == "pnl" and d["pnl"] is None:
            d["pnl"] = rr[1]
        res = take("result", parse_result)
        d["status"] = res[0] if res else "closed"
        if res and d["pnl"] is None and d["result_r"] is None and res[1] is not None:
            d["result_r"] = res[1]  # Lose без суммы = −1R, BE = 0R, как в Notion
        if d["status"] == "closed" and d["pnl"] is None and d["result_r"] is None:
            errors.append("Результат: укажите P&L, R или итог")
        d["plan_followed"] = take("plan_followed", parse_bool)
        d["comment"] = str(get("comment")).strip() if not is_blank(get("comment")) else None
        d["tags"] = parse_tags(get("tags"))
        url = get("screenshot_url")
        # Notion экспортирует ссылки как «текст (https://...)»
        if url and "http" in url:
            url = url[url.find("http") :].rstrip(") ").split()[0]
        d["screenshot_url"] = url if url and url.startswith("http") else None
        for field_name in REQUIRED:
            if d.get(field_name) in (None, "") and not any(
                e.startswith(FIELDS[field_name]) for e in errors
            ):
                errors.append(f"{_FIELD_RU.get(field_name, FIELDS[field_name])}: пусто")
        d["risk_pct"] = d["risk_pct"] or 0.0
        d["commission"] = d["commission"] or 0.0
        d["pnl"] = d["pnl"] or 0.0
        h = None
        if not errors:
            base = row_hash(d, 0)
            h = row_hash(d, seen[base])
            seen[base] += 1
        out.append({"row": i, "data": d, "errors": errors, "hash": h})
    return out


def dry_run(session: Session, token: str, mapping: dict, options: dict, account_id: int) -> dict:
    headers, rows, _ = read_csv(tmp_path(token).read_bytes())
    parsed = parse_rows(headers, rows, mapping, options)
    names = {a.name.casefold() for a in session.scalars(select(Account))}
    for row in parsed:
        name = row["data"].get("account_name")
        if name and name.casefold() not in names:
            row["errors"].append(f"Счёт «{name}» не найден — создайте его в «Счета и портфель»")
    hashes = existing_hashes(session, None)
    return {
        "total": len(parsed),
        "valid": sum(1 for r in parsed if not r["errors"]),
        "duplicates": sum(1 for r in parsed if r["hash"] in hashes and not r["errors"]),
        "errors": [{"row": r["row"], "errors": r["errors"]} for r in parsed if r["errors"]][:200],
        "rows": [
            {
                "row": r["row"],
                "errors": r["errors"],
                "duplicate": r["hash"] in hashes,
                "data": {
                    k: (v.isoformat() if hasattr(v, "isoformat") else v)
                    for k, v in r["data"].items()
                },
            }
            for r in parsed[:50]
        ],
    }


def commit(session: Session, opts) -> dict:
    """opts: schemas.CsvCommitIn."""
    account = trades_svc.get_account(session, opts.account_id)
    accounts_by_name = {a.name.casefold(): a for a in session.scalars(select(Account))}
    path = tmp_path(opts.token)
    headers, rows, _ = read_csv(path.read_bytes())
    parsed = parse_rows(headers, rows, opts.mapping, opts.options)
    for row in parsed:
        name = row["data"].get("account_name")
        acc = accounts_by_name.get(name.casefold()) if name else account
        if acc is None:
            row["errors"].append(f"Счёт «{name}» не найден — создайте его в «Счета и портфель»")
        row["account"] = acc
    hashes = existing_hashes(session, None)
    skip = opts.options.get("skip_duplicates", True)
    valid = [r for r in parsed if not r["errors"]]
    todo = [r for r in valid if not (skip and r["hash"] in hashes)]
    default_rate = float(settings_svc.get_all(session)["default_usd_rate"])
    need = [
        r["data"]["entry_at"].date()
        for r in todo
        if calc.needs_usd_rub(r["data"]["currency"], r["account"].base_currency)
        and not r["data"]["fx_rate_manual"]
    ]
    warnings = []
    if need:
        try:
            fx.sync_range(session, min(need), max(need))
        except Exception as exc:
            warnings.append(
                f"Курсы ЦБ не загружены ({type(exc).__name__}) — использован курс по умолчанию"
            )
    for row in todo:
        d = row["data"]
        acc = row["account"]
        trade = Trade(
            account=acc,
            entry_at=d["entry_at"],
            exit_at=d.get("exit_at"),
            instrument=trades_svc.get_or_create_instrument(
                session, d["instrument"], source="import"
            ),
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
            commission=d["commission"],
            plan_followed=d.get("plan_followed"),
            comment=d.get("comment"),
            source="csv",
            import_hash=row["hash"],
            status=d["status"],
            result_r=d.get("result_r"),
            timeframe=trades_svc.get_attr(session, "timeframe", d["timeframe"])
            if d.get("timeframe")
            else None,
            style=trades_svc.get_attr(session, "style", d["style"]) if d.get("style") else None,
        )
        trade.executions = [
            trades_svc.get_attr(session, "execution", x) for x in d.get("executions") or []
        ]
        trade.tags = trades_svc.tags_by_names(session, d.get("tags") or [])
        trades_svc.resolve_fx(session, trade, acc, default_rate)
        session.add(trade)
        session.flush()
        if d.get("screenshot_url"):
            media_svc.add_link_only(session, d["screenshot_url"], trade_id=trade.id, kind="entry")
    if opts.save_as:
        name = opts.save_as.strip()
        mapping = session.scalar(select(CsvMapping).where(CsvMapping.name == name)) or CsvMapping(
            name=name
        )
        mapping.mapping = {"columns": opts.mapping, "options": opts.options}
        session.add(mapping)
    session.commit()
    path.unlink(missing_ok=True)
    return {
        "account_id": account.id,
        "imported": len(todo),
        "duplicates_skipped": len(valid) - len(todo),
        "errors": [{"row": r["row"], "errors": r["errors"]} for r in parsed if r["errors"]],
        "warnings": warnings,
    }
