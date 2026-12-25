export type Currency = 'RUB' | 'USD' | 'USDT'
export type Grade = 'A+' | 'A' | 'B+' | 'B'
export type Direction = 'long' | 'short'
export type Outcome = 'win' | 'loss' | 'be'
export type LimitState = 'ok' | 'near' | 'stop'
export type GoalState = 'above' | 'near' | 'below'
export type MediaKind = 'entry' | 'exit' | 'htf' | 'other' | 'note'
export type NoteType = 'plan_day' | 'plan_week' | 'review_month' | 'review_quarter' | 'free'
export type TradeStatus = 'closed' | 'open' | 'missed'
export type AccountStatus = 'not_started' | 'demo' | 'ongoing' | 'live' | 'waiting_payment'
export type Bias = 'bullish' | 'bearish' | 'neutral' | 'day_off'

export interface Account {
  id: number
  name: string
  base_currency: Currency
  broker: string | null
  description: string | null
  color: string | null
  initial_deposit: number
  limit_day: number
  limit_week: number
  limit_quarter: number
  near_ratio: number
  grade_risk: Record<Grade, number>
  goal_week: number
  goal_year: number
  position: number
  archived: boolean
  status: AccountStatus
  in_capital: boolean
  prop_max_loss: number | null
  prop_max_loss_kind: 'static' | 'trailing' | 'trailing_lock' | null
  prop_target: number | null
  prop_min_days: number | null
  prop_daily_loss: number | null
  prop_tz: string | null
  prop_day_start: number | null
  prop: PropStatus | null
  corrections: number
  trades: number
  open_trades: number
  balance: number
  pnl: number
  return: number
  win_rate: number
  max_drawdown: number
  deposits: number
  withdrawals: number
  payouts: number
}

export interface CashFlow {
  id: number
  account_id: number
  at: string
  amount: number
  kind: 'deposit' | 'withdrawal' | 'payout' | 'correction'
  comment: string | null
  fin_operation_id: number | null
}

export interface AccountBrief {
  id: number
  name: string
  base_currency: Currency
  color: string | null
  status?: AccountStatus
}

export interface Instrument {
  id: number | null
  symbol: string
  exchange: string | null
  description: string | null
  type: string | null
  currency: string | null
  logo_id: string | null
  logo_url: string | null
  source?: string
  trades?: number
  favorite?: boolean
}

export interface Media {
  id: number
  trade_id: number | null
  note_id: number | null
  kind: MediaKind
  caption: string | null
  position: number
  url: string | null
  thumb_url: string | null
  width: number | null
  height: number | null
  source_url: string | null
  link_only: boolean
  warning?: string | null
}

export interface TradeCalc {
  seq: number
  deposit_before: number
  risk_base: number
  risk_ccy: number
  net_pnl: number
  net_base: number
  r: number
  ret: number
  deposit_after: number
  outcome: Outcome
  peak: number
  drawdown: number
  win_streak: number
  loss_streak: number
  day_pnl: number
  day_ret: number
  week_pnl: number
  week_ret: number
  quarter_pnl: number
  quarter_ret: number
  limits_after: string[]
  violation: boolean
  violation_periods: string[]
}

export interface Trade {
  id: number
  account: AccountBrief | null
  account_id: number
  entry_at: string
  exit_at: string | null
  instrument: Instrument | null
  direction: Direction
  setup: string | null
  grade: Grade | null
  currency: Currency
  fx_rate_manual: number | null
  usd_rub: number | null
  fx_rate: number
  fx_source: 'fixed' | 'manual' | 'cbr' | 'default'
  risk_pct: number
  expected_risk: number | null
  risk_mismatch: boolean
  entry_price: number | null
  exit_price: number | null
  stop_loss: number | null
  take_profit: number | null
  volume: number | null
  leverage: number | null
  pnl: number
  commission: number
  plan_followed: boolean | null
  checklist: Record<string, boolean> | null
  manage_checklist: Record<string, boolean> | null
  checklist_reasons: Record<string, string> | null
  setup_version: number | null
  setup_rules: string[]
  setup_manage_rules: string[]
  breakeven_at: string | null
  updates: { id: number; at: string; text: string }[]
  best_price: number | null
  worst_price: number | null
  planned_rr: number | null
  mae: number | null
  mfe: number | null
  comment: string | null
  source: string
  tags: string[]
  media: Media[]
  notes: { id: number; title: string; type: NoteType }[]
  calc: TradeCalc | null
  warnings?: string[]
  status: TradeStatus
  result_r: number | null
  timeframe: string | null
  style: string | null
  executions: string[]
  parent_id: number | null
  copies: { id: number; account_id: number }[]
  duration_min: number | null
  review_html: string | null
  has_review: boolean
  potential_r?: number | null
}

export interface GroupStats {
  key: string | number
  trades: number
  wins: number
  losses: number
  win_rate: number
  pnl: number
  avg_pnl: number
  avg_r: number
  total_r: number
  profit_factor: number | null
  plan_followed_pct: number
  avg_duration_min?: number | null
}

export interface CurrencyBreakdown {
  currency: Currency
  trades: number
  pnl_trade_ccy: number
  pnl_base: number
  avg_rate: number
}

export interface Summary {
  currency: Currency
  filtered: boolean
  initial_deposit: number
  current_balance: number
  start_balance: number
  end_balance: number
  total_pnl: number
  total_return: number
  trades: number
  wins: number
  losses: number
  breakeven: number
  win_rate: number
  profit_factor: number | null
  avg_r: number
  avg_r_win: number
  avg_r_loss: number
  total_r: number
  expectancy: number
  avg_win: number
  avg_loss: number
  avg_win_pct: number
  avg_loss_pct: number
  best_trade: number
  worst_trade: number
  max_drawdown: number
  max_win_streak: number
  max_loss_streak: number
  plan_followed_pct: number
  avg_risk: number
  days_limit_exceeded: number
  weeks_limit_exceeded: number
  quarters_limit_exceeded: number
  violations: number
  currencies: CurrencyBreakdown[]
  by_grade: GroupStats[]
  by_tag: GroupStats[]
  sparkline: number[]
  deposits: number
  withdrawals: number
  avg_duration_min: number | null
  avg_monthly_pnl: number
  months_traded: number
  open_trades: number
  open_risk: number
  missed_trades: number
  missed_r: number
  missed_wins: number
}

export interface PeriodRow {
  kind: string
  start: string
  end: string
  label: string
  weekday?: string
  trades: number
  wins: number
  losses: number
  win_rate: number
  start_balance: number
  end_balance: number
  pnl: number
  return: number
  avg_r: number
  total_r: number
  best_trade: number | null
  worst_trade: number | null
  profit_factor: number | null
  max_drawdown: number | null
  plan_followed_pct: number
  violations: number
  trade_ids: number[]
  flows?: number
  avg_duration_min?: number | null
  limit?: number
  limit_rub?: number
  limit_status?: LimitState | null
  week_no?: number
  goal_return?: number
  goal_balance?: number
  goal_progress?: number
  goal_status?: GoalState
}

export interface LimitPeriod {
  kind: 'day' | 'week' | 'quarter'
  name: string
  start: string
  end: string
  start_balance: number
  pnl: number
  result: number
  limit: number
  limit_rub: number
  remaining: number
  used: number
  status: LimitState
}

export interface AccountLimits {
  account: AccountBrief
  currency: Currency
  date: string
  periods: LimitPeriod[]
  status: LimitState
  exceeded: string[]
  blocked_until: string | null
  message: string
}

export interface LimitsStatus {
  date: string
  status: LimitState
  message: string
  accounts: AccountLimits[]
}

export interface Note {
  id: number
  type: NoteType
  type_name: string
  title: string
  period_start: string | null
  period_end: string | null
  tags: string[]
  trade_ids: number[]
  created_at: string
  updated_at: string
  excerpt: string
  content_html?: string
  bias: Bias | null
  instrument: Instrument | null
  archived: boolean
  popularity: number
  last_used: string | null
  void_reason?: string | null
  plan?: {
    trades: {
      id: number
      label: string
      direction: Direction
      status: TradeStatus
      r: number | null
      side: 'with' | 'against' | null
    }[]
    closed: { trades: number; sum_r: number; wins: number }
    with: { trades: number; sum_r: number; wins: number }
    against: { trades: number; sum_r: number; wins: number }
  } | null
}

export interface Settings {
  default_usd_rate: number
  rolling_window: number
  display_currency: Currency
  note_types: Record<NoteType, string>
  template_types: Record<string, string>
  account_defaults: Partial<Account>
  account_statuses: Record<AccountStatus, string>
  attr_kinds: Record<'timeframe' | 'style' | 'execution', string>
  note_bias: Record<Bias, string>
  common_rules?: string[]
}

export type Attrs = Record<'timeframe' | 'style' | 'execution', { id: number; name: string }[]>

export interface DictItem {
  id: number
  name: string
  description: string | null
  color: string | null
  rules?: string[]
  manage_rules?: string[]
  version?: number | null
  history?: { version: number; rules: string[]; manage_rules: string[]; until: string }[]
  kind?: 'mistake' | 'emotion' | null
  usage: number
}

export interface LiveItem {
  trade_id: number
  account_id: number
  source: string | null
  price: number | null
  time?: string
  unrealized?: number
  unrealized_base?: number
  r?: number | null
}

export interface LiveResp {
  items: LiveItem[]
  ttl: number
  error: string | null
}

export interface RHeadline {
  trades: number
  wins: number
  losses: number
  be: number
  sum_r: number
  pnl: number
  ev: number
  win_rate: number
  breakeven_win_rate: number | null
  payoff: number | null
  avg_win_r: number
  avg_loss_r: number
  profit_factor: number | null
  drawdown: { r: number; from: string | null; to: string | null; recovered: boolean }
  loss_streak: number
  mistakes: number
  broke_rule: number
  broke_rule_r: number
  overrun: number
  overrun_r: number
  best: { id: number; r: number; label: string } | null
  worst: { id: number; r: number; label: string } | null
}
export interface RBar {
  id: number
  r: number
  outcome: string
  day: string
  label: string
}
export interface RBucket {
  name: string
  count: number
  share: number
  sum_r: number
}
export interface RDist {
  points: { id: number; r: number; outcome: string; label: string }[]
  losses: RBucket[]
  wins: RBucket[]
  losses_total: { count: number; sum_r: number }
  wins_total: { count: number; sum_r: number }
  be: { count: number; sum_r: number }
  stop_edge: number
}
export interface RDay {
  date: string
  r: number
  pnl: number
  trades: number
}
export interface RStatsResp {
  currency: Currency
  headline: RHeadline
  distribution: RDist
  bars: RBar[]
  weekday: { day: string; trades: number; ev: number; sum_r: number; win_rate: number }[]
  breakeven: Record<
    'moved' | 'kept',
    { trades: number; ev: number; sum_r: number; win_rate: number; be_share: number }
  >
}
export interface ShelfPeriod {
  kind: 'month' | 'quarter'
  start: string
  end: string
  label: string
  running: boolean
  trades: number
  wins: number
  losses: number
  be: number
  open: number
  win_rate: number
  sum_r: number
  ev: number
  pnl: number
  path: number[]
  trading_days: number
  cards: number
  has_conclusions: boolean
  months?: ShelfPeriod[]
}
export interface PropStatus {
  balance: number
  start: number
  open_risk: number
  daily?: {
    limit: number
    realized: number
    used: number
    left: number
    share: number | null
    state: string
    tz: string
    day_start: number
  }
  max_loss?: {
    kind: string
    amount: number
    floor: number
    high: number
    room: number
    room_at_stops: number
    share: number | null
    state: string
  }
  target?: { amount: number; made: number; share: number | null; state: string }
  days?: { min: number; done: number; state: string }
}
