"""Pydantic v2-схемы API."""
from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Grade = Literal["A+", "A", "B+", "B"]
Direction = Literal["long", "short"]
Currency = Literal["RUB", "USD", "USDT"]
MediaKind = Literal["entry", "exit", "htf", "other", "note"]
NoteType = Literal["plan_day", "plan_week", "review_month", "review_quarter", "free"]
TradeStatus = Literal["closed", "open", "missed"]
AccountStatus = Literal["not_started", "demo", "ongoing", "live", "waiting_payment"]
Bias = Literal["bullish", "bearish", "neutral", "day_off"]

GRADE_C_ERROR = "Оценка C запрещена: в низковероятностные сетапы не входим"


def check_grade(v):
    if isinstance(v, str):
        v = v.strip().upper().replace("А", "A").replace("В", "B")  # кириллица → латиница
        if v == "":
            return None
        if v.startswith("C") or v.startswith("С"):
            raise ValueError(GRADE_C_ERROR)
    return v


class TradeIn(BaseModel):
    account_id: int
    entry_at: datetime
    exit_at: datetime | None = None
    instrument_id: int | None = None
    instrument: str | None = Field(default=None, max_length=64)  # тикер, если инструмента ещё нет
    direction: Direction
    setup: str | None = None
    grade: Grade | None = None
    currency: Currency = "RUB"
    fx_rate_manual: float | None = Field(default=None, gt=0)
    risk_pct: float = Field(ge=0, le=1)
    entry_price: float | None = None
    exit_price: float | None = None
    stop_loss: float | None = None
    volume: float | None = None
    leverage: float | None = Field(default=None, gt=0, le=1000)
    pnl: float = 0.0
    commission: float = 0.0
    plan_followed: bool | None = None
    comment: str | None = None
    tags: list[str] = []
    note_ids: list[int] = []
    status: TradeStatus = "closed"
    result_r: float | None = None  # результат в R вместо денег (как RR/PnL в Notion)
    timeframe: str | None = None
    style: str | None = None
    executions: list[str] = []
    review_html: str | None = None

    _grade = field_validator("grade", mode="before")(check_grade)

    @field_validator("instrument")
    @classmethod
    def _instr(cls, v: str | None) -> str | None:
        return v.strip().upper() or None if v else None

    @field_validator("setup")
    @classmethod
    def _setup(cls, v: str | None) -> str | None:
        return v.strip() or None if v else None


class MediaOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    trade_id: int | None
    note_id: int | None
    kind: str
    caption: str | None
    position: int
    url: str | None = None
    thumb_url: str | None = None
    width: int | None
    height: int | None
    source_url: str | None
    link_only: bool


class MediaUpdate(BaseModel):
    kind: MediaKind | None = None
    caption: str | None = None
    position: int | None = None


class MediaLinkIn(BaseModel):
    url: str
    trade_id: int | None = None
    note_id: int | None = None
    kind: MediaKind = "other"
    caption: str | None = None


class ReorderIn(BaseModel):
    ids: list[int]


class NoteRef(BaseModel):
    id: int
    title: str
    type: str


class SettingsIn(BaseModel):
    default_usd_rate: float | None = Field(default=None, gt=0)
    rolling_window: int | None = Field(default=None, ge=3, le=500)
    display_currency: Currency | None = None


class AccountIn(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    base_currency: Currency = "RUB"
    broker: str | None = None
    description: str | None = None
    color: str | None = None
    initial_deposit: float = Field(ge=0)
    limit_day: float | None = Field(default=None, gt=0, le=1)
    limit_week: float | None = Field(default=None, gt=0, le=1)
    limit_quarter: float | None = Field(default=None, gt=0, le=1)
    near_ratio: float | None = Field(default=None, gt=0, le=1)
    grade_risk: dict[Grade, float] | None = None
    goal_week: float | None = None
    goal_year: float | None = None
    position: int | None = None
    archived: bool | None = None
    status: AccountStatus | None = None

    @field_validator("grade_risk", mode="before")
    @classmethod
    def _gr(cls, v):
        if isinstance(v, dict):
            for k in v:
                check_grade(k)
        return v


class InstrumentIn(BaseModel):
    symbol: str = Field(min_length=1, max_length=64)
    exchange: str | None = None
    description: str | None = None
    type: str | None = None
    currency: str | None = None
    logo_id: str | None = None
    country: str | None = None
    source: Literal["tradingview", "manual", "import"] = "manual"


class DictItemIn(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    description: str | None = None
    color: str | None = None


class NoteIn(BaseModel):
    type: NoteType
    title: str = Field(min_length=1, max_length=255)
    period_start: date | None = None
    period_end: date | None = None
    content_html: str = ""
    tags: list[str] = []
    trade_ids: list[int] = []
    bias: Bias | None = None
    instrument_id: int | None = None
    archived: bool = False


class CashFlowIn(BaseModel):
    at: datetime
    amount: float = Field(gt=0)
    kind: Literal["deposit", "withdrawal", "payout"] = "deposit"
    comment: str | None = None


class CopyIn(BaseModel):
    account_ids: list[int] = Field(min_length=1)
    same_r: bool = True  # пересчитать P&L по R исходной сделки и риску счёта-получателя


class TradeAttrIn(BaseModel):
    name: str = Field(min_length=1, max_length=64)


class TemplateIn(BaseModel):
    content_html: str


class CsvMappingIn(BaseModel):
    name: str
    mapping: dict


class ImportCommitIn(BaseModel):
    token: str
    account_id: int | None = None  # None — создать новый счёт из параметров файла
    account_name: str | None = None
    blank_rate: Literal["default", "cbr"] = "default"
    apply_settings: bool = False
    skip_duplicates: bool = True
    fetch_previews: bool = False


class CsvCommitIn(BaseModel):
    token: str
    account_id: int
    mapping: dict[str, str | None]
    options: dict = {}
    save_as: str | None = None
