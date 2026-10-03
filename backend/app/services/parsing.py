"""Разбор значений из Excel/CSV: даты, числа, направления, валюты, Да/Нет, оценки."""
from __future__ import annotations

import hashlib
import re
from datetime import date, datetime, time

from ..schemas import GRADE_C_ERROR


class ParseError(ValueError):
    pass


def norm_header(h: object) -> str:
    """Нормализация заголовка: без регистра, пробелов, переносов и дефисов; ё → е."""
    s = str(h or "").lower().replace("ё", "е")
    return re.sub(r"[\s\-‐‑_]+", "", s)


def is_blank(v: object) -> bool:
    return v is None or (isinstance(v, str) and v.strip() == "")


def parse_number(v: object, field: str = "") -> float | None:
    if is_blank(v):
        return None
    if isinstance(v, bool):
        return float(v)
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().replace(" ", "").replace(" ", "")
    s = re.sub(r"[₽$€£]|руб\.?|rub|usd|usdt", "", s, flags=re.I)
    pct = s.endswith("%")
    s = s.rstrip("%")
    neg = s.startswith("(") and s.endswith(")")
    s = s.strip("()")
    if s.count(",") and s.count("."):
        # 1,234.56 или 1.234,56
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    else:
        s = s.replace(",", ".")
    s = s.replace("−", "-")
    try:
        x = float(s)
    except ValueError as exc:
        raise ParseError(f"«{v}» — не число{f' ({field})' if field else ''}") from exc
    if neg:
        x = -x
    return x / 100 if pct else x


def parse_percent(v: object, field: str = "") -> float | None:
    """Доля: 0.02, «2%», 2 → 0.02 (значения > 1 считаем процентами)."""
    if is_blank(v):
        return None
    x = parse_number(v, field)
    if x is None:
        return None
    if isinstance(v, str) and "%" in v:
        return x
    return x / 100 if abs(x) > 1 else x


_DATE_FORMATS = [
    "%d.%m.%Y %H:%M:%S", "%d.%m.%Y %H:%M", "%d.%m.%Y", "%d.%m.%y %H:%M", "%d.%m.%y",
    "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M", "%Y-%m-%d",
    "%d/%m/%Y %H:%M", "%d/%m/%Y",
    "%B %d, %Y %I:%M %p", "%B %d, %Y %H:%M", "%B %d, %Y", "%b %d, %Y %I:%M %p", "%b %d, %Y",
    "%m/%d/%Y %I:%M %p", "%m/%d/%Y %H:%M", "%m/%d/%Y",
]


def parse_datetime(v: object, field: str = "дата") -> datetime | None:
    if is_blank(v):
        return None
    if isinstance(v, datetime):
        return v.replace(tzinfo=None)
    if isinstance(v, date):
        return datetime.combine(v, time())
    if isinstance(v, (int, float)):
        # серийный номер даты Excel
        from openpyxl.utils.datetime import from_excel

        return from_excel(v)
    s = str(v).strip()
    # Notion: «November 5, 2025 → November 6, 2025» — берём начало диапазона
    s = s.split("→")[0].strip()
    s = re.sub(r"\s*\(?(GMT|UTC)[^)]*\)?$", "", s)
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(s).replace(tzinfo=None)
    except ValueError as exc:
        raise ParseError(f"«{v}» — не удалось распознать {field}") from exc


def parse_time(v: object) -> time | None:
    if is_blank(v):
        return None
    if isinstance(v, time):
        return v
    if isinstance(v, datetime):
        return v.time()
    if isinstance(v, float) and 0 <= v < 1:
        secs = round(v * 86400)
        return time(secs // 3600, secs % 3600 // 60)
    m = re.match(r"^(\d{1,2})[:.](\d{2})", str(v).strip())
    if not m:
        raise ParseError(f"«{v}» — не удалось распознать время")
    return time(int(m.group(1)), int(m.group(2)))


def parse_direction(v: object) -> str:
    s = str(v or "").strip().lower()
    if s in {"лонг", "long", "buy", "покупка", "l", "лонг ↑", "длинная", "bull", "bullish"}:
        return "long"
    if s in {"шорт", "short", "sell", "продажа", "s", "шорт ↓", "короткая", "bear", "bearish"}:
        return "short"
    if s.startswith(("лонг", "long", "buy")):
        return "long"
    if s.startswith(("шорт", "short", "sell")):
        return "short"
    raise ParseError(f"«{v}» — направление должно быть Лонг/Шорт")


def parse_currency(v: object) -> str:
    s = str(v or "").strip().upper()
    if s in {"", "RUB", "RUR", "₽", "РУБ", "РУБ.", "Р"}:
        return "RUB"
    if s in {"USD", "$", "ДОЛЛ", "ДОЛЛАР"}:
        return "USD"
    if s in {"USDT", "₮", "TETHER"}:
        return "USDT"
    raise ParseError(f"«{v}» — валюта должна быть RUB или USD")


def parse_bool(v: object) -> bool | None:
    if is_blank(v):
        return None
    if isinstance(v, bool):
        return v
    s = str(v).strip().lower()
    if s in {"да", "yes", "y", "true", "1", "✓", "✅", "+", "checked", "x"}:
        return True
    if s in {"нет", "no", "n", "false", "0", "✗", "❌", "-", "unchecked"}:
        return False
    raise ParseError(f"«{v}» — ожидается Да/Нет")


def parse_grade(v: object) -> str | None:
    if is_blank(v):
        return None
    s = str(v).strip().upper().replace("А", "A").replace("В", "B").replace(" ", "")
    if s.startswith("C") or s.startswith("С"):
        raise ParseError(GRADE_C_ERROR)
    if s in {"A+", "A", "B+", "B"}:
        return s
    raise ParseError(f"«{v}» — оценка должна быть A+, A, B+ или B")


def parse_tags(v: object) -> list[str]:
    if is_blank(v):
        return []
    return [t.strip() for t in re.split(r"[,;#\n]", str(v)) if t.strip()]


def row_hash(data: dict, occurrence: int) -> str:
    """Отпечаток сделки для защиты от дублей при повторном импорте."""
    def num(x):
        return "" if x is None else f"{float(x):.8g}"

    parts = [
        data["entry_at"].isoformat(timespec="minutes"),
        (data.get("instrument") or "").upper(),
        data.get("direction") or "",
        num(data.get("entry_price")),
        num(data.get("exit_price")),
        num(data.get("pnl")),
        num(data.get("commission")),
        num(data.get("volume")),
        str(occurrence),
    ]
    if data.get("account_name"):  # одна и та же сделка на разных счетах (копии) — не дубль
        parts.append(data["account_name"].casefold())
    return hashlib.sha1("|".join(parts).encode()).hexdigest()


# ---------------------------------------------------------------------------
# Экспорт Notion: relation-ссылки, диапазоны дат, Result, RR/PnL
# ---------------------------------------------------------------------------

_NOTION_LINK = re.compile(r"\s*\((?:https?://)?(?:www\.)?notion\.so/[^)]*\)")


def clean_notion(v: object) -> str | None:
    """«FVG (https://www.notion.so/FVG-265…)» → «FVG». Пусто → None."""
    if is_blank(v):
        return None
    s = _NOTION_LINK.sub("", str(v)).strip()
    return s or None


def split_multi(v: object) -> list[str]:
    s = clean_notion(v)
    return [x.strip() for x in re.split(r",\s*|;\s*", s) if x.strip()] if s else []


def parse_date_range_end(v: object) -> datetime | None:
    """Конец диапазона «January 6, 2026 → January 8, 2026»."""
    if is_blank(v) or "→" not in str(v):
        return None
    return parse_datetime(str(v).split("→", 1)[1].strip(), "дату выхода")


RESULT_MAP = {
    "win": ("closed", None), "прибыль": ("closed", None), "profit": ("closed", None),
    "lose": ("closed", -1.0), "loss": ("closed", -1.0), "убыток": ("closed", -1.0),
    "be": ("closed", 0.0), "breakeven": ("closed", 0.0), "бу": ("closed", 0.0),
    "missed": ("missed", None), "пропущена": ("missed", None), "пропущено": ("missed", None),
    "in progress": ("open", None), "open": ("open", None), "открыта": ("open", None),
    "закрыта": ("closed", None), "closed": ("closed", None),
}


def parse_result(v: object) -> tuple[str, float | None] | None:
    """Статус Result из Notion → (статус сделки, R по умолчанию, если результат не указан)."""
    if is_blank(v):
        return None
    s = str(v).strip().lower()
    if s in {"not selected", "не выбрано"}:
        raise ParseError("Результат не выбран (Not Selected)")
    if s not in RESULT_MAP:
        raise ParseError(f"«{v}» — неизвестный результат (Win/Lose/BE/Missed/In Progress)")
    return RESULT_MAP[s]


def parse_rr_pnl(v: object) -> tuple[str, float] | None:
    """Поле RR/PnL из Notion: «3.46» — результат в R, «1000$» / «$-250» — в деньгах."""
    if is_blank(v):
        return None
    s = str(v).strip()
    is_money = bool(re.search(r"[$₽€£]|usd|rub|usdt", s, re.I))
    x = parse_number(s, "RR/PnL")
    return ("pnl", x) if is_money else ("r", x)
