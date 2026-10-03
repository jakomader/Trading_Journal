/** Типы API личных финансов (/api/fin). */
import type { Currency, GoalState } from './types'

export type WalletKind = 'card' | 'cash' | 'bank' | 'broker' | 'crypto' | 'other'
export type OpKind = 'income' | 'expense' | 'transfer' | 'debt' | 'invest'
export type PeriodKind = 'week' | 'month' | 'quarter' | 'year'
export type RepeatUnit = 'day' | 'week' | 'month' | 'year'
export type HoldingKind = 'stock' | 'bond' | 'fund' | 'crypto' | 'deposit' | 'other'

export interface Brief { id: number; name: string }

export interface Wallet {
  id: number
  name: string
  kind: WalletKind
  currency: Currency
  initial_balance: number
  opened_at: string
  in_capital: boolean
  color: string | null
  position: number
  archived: boolean
  comment: string | null
  balance: number
  balance_rub: number
  operations: number
  last_at: string | null
}

export interface FinCategory {
  id: number
  kind: 'income' | 'expense'
  name: string
  color: string | null
  position: number
  archived: boolean
  operations: number
}

export interface Operation {
  id: number
  at: string
  kind: OpKind
  amount: number
  currency: Currency
  flow: 'in' | 'out' | null
  wallet: (Brief & { currency: Currency }) | null
  to_wallet: (Brief & { currency: Currency }) | null
  to_amount: number | null
  to_currency: Currency | null
  category: (Brief & { kind: string }) | null
  description: string | null
  comment: string | null
  trading_account: (Brief & { base_currency: Currency }) | null
  cash_flow_id: number | null
  debt: (Brief & { direction: string }) | null
  holding: (Brief & { kind: string }) | null
  quantity: number | null
  recurring_id: number | null
  amount_rub: number | null
}

export interface OperationsResp { total: number; items: Operation[] }

export interface BudgetRow {
  category: string
  category_id: number | null
  budget: number | null
  spent: number
  remaining: number | null
  used: number | null
  status: 'ok' | 'near' | 'over' | null
  custom?: boolean
  prev?: number
  avg3?: number
}

export interface BudgetsResp {
  month: string
  label: string
  items: BudgetRow[]
  budget_total: number
  spent_total: number
  near: number
}

export interface Recurring {
  id: number
  name: string
  kind: 'income' | 'expense' | 'transfer'
  amount: number
  currency: Currency
  wallet: Brief | null
  to_wallet: Brief | null
  category: Brief | null
  wallet_id: number | null
  to_wallet_id: number | null
  category_id: number | null
  every: number
  unit: RepeatUnit
  next_date: string
  end_date: string | null
  auto_create: boolean
  active: boolean
  comment: string | null
  overdue: boolean
  days_left: number
  monthly: number
}

export interface Debt {
  id: number
  name: string
  direction: 'borrowed' | 'lent'
  currency: Currency
  initial_balance: number
  opened_at: string
  due_date: string | null
  interest_rate: number | null
  monthly_payment: number | null
  closed: boolean
  comment: string | null
  balance: number
  balance_rub: number
  principal: number
  repaid: number
  progress: number | null
  operations: number
  months_left: number | null
}

export interface Holding {
  id: number
  name: string
  kind: HoldingKind
  currency: Currency
  price: number | null
  price_at: string | null
  archived: boolean
  comment: string | null
  instrument_id: number | null
  instrument: { symbol: string; exchange: string | null; logo_url: string | null; description: string | null } | null
  quantity: number
  avg_price: number | null
  cost: number
  value: number
  value_rub: number
  unrealized: number
  unrealized_pct: number | null
  realized: number
  income: number
  invested: number
  withdrawn: number
  total_result: number
  share: number | null
}

export interface PeriodRow {
  kind: PeriodKind
  start: string
  end: string
  label: string
  income: Record<string, number>
  income_total: number
  expense: Record<string, number>
  expense_total: number
  trading: number
  trading_by: Record<string, number>
  result: number
  start_capital: number
  opening: number
  end_capital: number
  other_change: number
  return: number
  savings_rate: number
  goal: number | null
  goal_custom: boolean
  goal_capital?: number
  goal_progress?: number
  goal_status?: GoalState
}

export interface PeriodsResp {
  kind: PeriodKind
  items: PeriodRow[]
  goal_default: number
  income_categories: string[]
  expense_categories: string[]
  goals_done: number
  goals_total: number
}

export interface CapitalItem { id: number; name: string; currency: Currency; balance: number; rub: number; kind?: WalletKind }

export interface Overview {
  capital: number
  initial_capital: number
  income_total: number
  expense_total: number
  trading: number
  trading_by: Record<string, number>
  net_savings: number
  savings_rate: number
  income: Record<string, number>
  expense: Record<string, number>
  parts: {
    wallets: CapitalItem[]
    trading: CapitalItem[]
    investments: CapitalItem[]
    receivables: CapitalItem[]
    liabilities: CapitalItem[]
    totals: Record<'wallets' | 'trading' | 'investments' | 'receivables' | 'liabilities', number>
    by_currency: Record<string, number>
    total_rub: number
    total_usd: number | null
    usd_rate: number
  }
  month: { start: string; label: string; income: number; expense: number; trading: number; result: number }
  months: PeriodRow[]
  budget: BudgetRow[]
  upcoming: Recurring[]
  current: Record<PeriodKind, PeriodRow>
  start: string
}

export interface CapitalPoint { start: string; label: string; capital: number; by_currency: Record<string, number> }

export interface FinMeta {
  wallet_kinds: Record<WalletKind, string>
  op_kinds: Record<OpKind, string>
  holding_kinds: Record<HoldingKind, string>
  units: Record<RepeatUnit, string>
  periods: Record<PeriodKind, string>
  goal_defaults: Record<PeriodKind, number>
}

export interface Milestone { id: number; name: string; target: number; reached: boolean; reached_at: string | null }
export interface Milestones { capital: number; start: string; items: Milestone[]; done: number; total: number }
