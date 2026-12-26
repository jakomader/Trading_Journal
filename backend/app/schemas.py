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
    take_profit: float | None = None
    volume: float | None = None
    leverage: float | None = Field(default=None, gt=0, le=1000)
    pnl: float = 0.0
    commission: float = 0.0
    plan_followed: bool | None = None
    checklist: dict[str, bool] | None = None  # чек-лист входа: правило → выполнено
    manage_checklist: dict[str, bool] | None = (
        None  # правила сопровождения, отмечаются при закрытии
    )
    checklist_reasons: dict[str, str] | None = None  # почему правило не выполнено
    best_price: float | None = None  # лучшая цена за время сделки (MFE), если записываете сами
    worst_price: float | None = None  # худшая цена (MAE)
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
    fin_goal_week: float | None = None
    fin_goal_month: float | None = None
    fin_goal_quarter: float | None = None
    fin_goal_year: float | None = None
    fin_budget_near: float | None = Field(default=None, gt=0, le=1)
    fin_floor1_months: int | None = Field(default=None, ge=1, le=600)
    fin_floor2_usd: float | None = Field(default=None, gt=0)
    common_rules: list[str] | None = None


class ProfileIn(BaseModel):
    """Меняются только переданные поля."""

    name: str = Field(default="", max_length=40)
    hero: Literal["fox", "bear", "bull", "owl"] = "fox"
    color: Literal["red", "ochre", "blue", "sky", "brown"] = "red"
    item: Literal["cap", "backpack", "glasses", "hat", "headphones", "scarf"] | None = None
    sections: Literal["both", "money", "trade"] = "both"
    tour_done: bool = False
    steps_hidden: bool = False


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
    in_capital: bool | None = None
    prop_max_loss: float | None = Field(default=None, gt=0, le=1)
    prop_max_loss_kind: Literal["static", "trailing", "trailing_lock"] | None = None
    prop_target: float | None = Field(default=None, gt=0, le=10)
    prop_min_days: int | None = Field(default=None, ge=1, le=365)
    prop_daily_loss: float | None = Field(default=None, gt=0, le=1)
    prop_tz: str | None = Field(default=None, max_length=48)
    prop_day_start: int | None = Field(default=None, ge=0, le=23)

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
    rules: list[str] | None = None  # сетап: правила чек-листа
    manage_rules: list[str] | None = None  # сетап: правила сопровождения позиции
    kind: Literal["mistake", "emotion"] | None = None  # тег: ошибка или эмоция


class ReconcileIn(BaseModel):
    balance: float
    at: datetime | None = None
    comment: str | None = None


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
    void_reason: str | None = None


class CashFlowIn(BaseModel):
    at: datetime
    amount: float = Field(gt=0)
    kind: Literal["deposit", "withdrawal", "payout", "correction"] = "deposit"
    comment: str | None = None


class TradeUpdateIn(BaseModel):
    at: datetime | None = None
    text: str = Field(min_length=1, max_length=5000)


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
    account_id: int | None = None  # None - создать новый счёт из параметров файла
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


# Личные финансы

WalletKind = Literal["card", "cash", "bank", "broker", "crypto", "other"]
FinOpKind = Literal["income", "expense", "transfer", "invest"]
PeriodKind = Literal["week", "month", "quarter", "year"]
RepeatUnit = Literal["day", "week", "month", "year"]
HoldingKind = Literal["stock", "bond", "fund", "crypto", "deposit", "other"]


class WalletIn(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    kind: WalletKind = "card"
    currency: Currency = "RUB"
    initial_balance: float = 0.0
    opened_at: date
    in_capital: bool = True
    color: str | None = None
    position: int = 0
    archived: bool = False
    comment: str | None = None


class FinCategoryIn(BaseModel):
    kind: Literal["income", "expense"]
    name: str = Field(min_length=1, max_length=128)
    color: str | None = None
    position: int = 0
    archived: bool = False


class FinOperationIn(BaseModel):
    at: datetime
    kind: FinOpKind
    amount: float = Field(gt=0)
    wallet_id: int | None = None
    flow: Literal["in", "out"] | None = None
    category_id: int | None = None
    description: str | None = Field(default=None, max_length=255)
    comment: str | None = None
    to_wallet_id: int | None = None
    to_amount: float | None = Field(default=None, gt=0)
    trading_account_id: int | None = None
    holding_id: int | None = None
    quantity: float | None = Field(default=None, ge=0)


class FinBudgetIn(BaseModel):
    category_id: int
    month: date | None = None  # пусто - бюджет на каждый месяц
    amount: float | None = Field(default=None, ge=0)  # пусто - удалить


class FinRecurringIn(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    kind: Literal["income", "expense", "transfer"] = "expense"
    amount: float = Field(gt=0)
    wallet_id: int | None = None
    to_wallet_id: int | None = None
    category_id: int | None = None
    every: int = Field(default=1, ge=1, le=366)
    unit: RepeatUnit = "month"
    next_date: date
    end_date: date | None = None
    auto_create: bool = False
    active: bool = True
    comment: str | None = None


class FinHoldingIn(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    instrument_id: int | None = None
    kind: HoldingKind = "stock"
    currency: Currency = "RUB"
    price: float | None = Field(default=None, ge=0)
    archived: bool = False
    comment: str | None = None


class FinGoalIn(BaseModel):
    kind: PeriodKind
    start: date
    target: float | None = None  # пусто - вернуть цель по умолчанию


class FinWishIn(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    price: float = Field(gt=0)
    currency: Currency = "RUB"
    wallet_id: int | None = None
    saved: float = Field(default=0.0, ge=0)
    target_date: date | None = None
    url: str | None = Field(default=None, max_length=2000)
    comment: str | None = None
    photo_crop: list[float] | None = Field(default=None, min_length=4, max_length=4)
    position: int = 0
    done_at: date | None = None

    @field_validator("photo_crop")
    @classmethod
    def _crop(cls, v: list[float] | None) -> list[float] | None:
        if v is None:
            return v
        x, y, w, h = v
        if not (0 <= x and 0 <= y and 0 < w and 0 < h and x + w <= 1.001 and y + h <= 1.001):
            raise ValueError("Рамка фото выходит за его края")
        return [round(a, 5) for a in v]


class HabitIn(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    emoji: str | None = Field(default=None, max_length=16)
    color: str | None = Field(default=None, max_length=16)
    time: str | None = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    weekdays: list[int] = Field(default_factory=lambda: [0, 1, 2, 3, 4, 5, 6], min_length=1)
    target: int = Field(default=1, ge=1, le=100)
    start_date: date | None = None
    position: int = 0
    archived: bool = False

    @field_validator("weekdays")
    @classmethod
    def _days(cls, v: list[int]) -> list[int]:
        if any(d < 0 or d > 6 for d in v):
            raise ValueError("дни недели — от 0 (пн) до 6 (вс)")
        return sorted(set(v))


class HabitLogIn(BaseModel):
    day: date
    value: int = Field(ge=0, le=100)


class TaskIn(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    notes: str | None = None
    due: date | None = None
    priority: int = Field(default=0, ge=0, le=3)
    list_name: str | None = Field(default=None, max_length=64)
    position: int = 0
    done: bool = False


class BacktestIn(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    setup_id: int | None = None
    instrument: str | None = Field(default=None, max_length=64)
    timeframe: str | None = Field(default=None, max_length=16)
    period_from: date | None = None
    period_to: date | None = None
    fee_r: float = Field(default=0.0, ge=0, le=5)
    rules: str | None = None
    conclusions: str | None = None
    position: int = 0


class BacktestTradeIn(BaseModel):
    """Результат - либо R напрямую, либо цены входа, стопа и выхода (R посчитается)."""

    at: datetime
    direction: Direction = "long"
    entry: float | None = Field(default=None, gt=0)
    stop: float | None = Field(default=None, gt=0)
    take: float | None = Field(default=None, gt=0)
    exit: float | None = Field(default=None, gt=0)
    r: float | None = Field(default=None, ge=-100, le=1000)
    tags: list[str] = Field(default_factory=list)
    comment: str | None = None


class FinIncomeGoalIn(BaseModel):
    goal: float = Field(gt=0)
    goal_date: date | None = None
    count_work: bool = True
    tax: float = Field(default=0.13, ge=0, lt=1)  # налог с прибыли сделок, доля
    plan_start: date | None = None  # месяц начала плана; пусто - текущий при изменении цели


class FinMilestoneIn(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    target: float = Field(gt=0)


class FinMilestonesIn(BaseModel):
    items: list[FinMilestoneIn]
