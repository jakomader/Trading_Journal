import { useQuery } from '@tanstack/react-query'
import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from 'react'
import { api } from './api'
import Buddy from './components/Buddy'
import { emit, EVENTS } from './profile'
import { themeById } from './themes'
import type { Account, Attrs, Currency, Settings } from './types'

export interface Filters {
  date_from: string
  date_to: string
  instruments: string[]
  setups: string[]
  grades: string[]
  currencies: string[]
  directions: string[]
  tags: string[]
  outcome: string
  plan: string
  timeframes: string[]
  styles: string[]
  executions: string[]
  copies: string
  last: string
}

export const EMPTY_FILTERS: Filters = {
  date_from: '',
  date_to: '',
  instruments: [],
  setups: [],
  grades: [],
  currencies: [],
  directions: [],
  tags: [],
  outcome: '',
  plan: '',
  timeframes: [],
  styles: [],
  executions: [],
  copies: '',
  last: '',
}

interface AppState {
  accountId: number | null
  setAccountId: (id: number | null) => void
  /** Валюта отображения; null - базовая валюта счёта (для «Все счета» - из настроек) */
  currency: Currency | null
  setCurrency: (c: Currency | null) => void
  filters: Filters
  setFilters: (f: Filters) => void
  theme: string
  setTheme: (id: string) => void
}

const Ctx = createContext<AppState | null>(null)

function load<T>(key: string, fallback: T): T {
  try {
    const saved = localStorage.getItem(key)
    return saved === null ? fallback : (JSON.parse(saved) as T)
  } catch {
    return fallback
  }
}

function save(key: string, v: unknown) {
  try {
    localStorage.setItem(key, JSON.stringify(v))
  } catch {
    /* приватный режим - не критично */
  }
}

export function AppProvider({ children }: { children: ReactNode }) {
  const [accountId, setAccountIdState] = useState<number | null>(() => load('tj.account', null))
  const [currency, setCurrencyState] = useState<Currency | null>(() => load('tj.currency', null))
  const [filters, setFilters] = useState<Filters>(EMPTY_FILTERS)
  const [theme, setThemeState] = useState<string>(
    () => themeById(document.documentElement.dataset.theme || 'light').id,
  )

  const setAccountId = useCallback((id: number | null) => {
    setAccountIdState(id)
    save('tj.account', id)
  }, [])
  const setCurrency = useCallback((currency: Currency | null) => {
    setCurrencyState(currency)
    save('tj.currency', currency)
  }, [])
  const setTheme = useCallback((id: string) => {
    const next = themeById(id).id
    document.documentElement.dataset.theme = next
    setThemeState(next)
    try {
      localStorage.setItem('tj.theme', next) // строкой: читается скриптом в index.html до загрузки приложения
    } catch {
      /* приватный режим - не критично */
    }
  }, [])

  const value = useMemo(
    () => ({
      accountId,
      setAccountId,
      currency,
      setCurrency,
      filters,
      setFilters,
      theme,
      setTheme,
    }),
    [accountId, setAccountId, currency, setCurrency, filters, theme, setTheme],
  )
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}

export function useApp(): AppState {
  const ctx = useContext(Ctx)
  if (!ctx) throw new Error('AppProvider отсутствует')
  return ctx
}

export function useAccounts() {
  return useQuery({ queryKey: ['accounts'], queryFn: () => api.get<Account[]>('/api/accounts') })
}

export function useAttrs() {
  return useQuery({ queryKey: ['attrs'], queryFn: () => api.get<Attrs>('/api/attrs') })
}

export function useSettings() {
  return useQuery({ queryKey: ['settings'], queryFn: () => api.get<Settings>('/api/settings') })
}

/** Текущий счёт (или null для «Все счета») с учётом удалённых/архивных. */
export function useCurrentAccount(): Account | null {
  const { accountId } = useApp()
  const { data } = useAccounts()
  return data?.find((a) => a.id === accountId) ?? null
}

/** Параметры запроса: счёт, валюта и фильтры. */
export function useScopeParams(withFilters = true): Record<string, string | number | undefined> {
  const { currency, filters } = useApp()
  const acc = useCurrentAccount()
  const p: Record<string, string | number | undefined> = {
    account_id: acc ? acc.id : undefined,
    currency: currency ?? undefined,
  }
  if (withFilters) {
    p.date_from = filters.date_from || undefined
    p.date_to = filters.date_to || undefined
    for (const k of [
      'instruments',
      'setups',
      'grades',
      'currencies',
      'directions',
      'tags',
      'timeframes',
      'styles',
      'executions',
    ] as const) {
      if (filters[k].length) p[k] = filters[k].join(',')
    }
    p.outcome = filters.outcome || undefined
    p.plan = filters.plan || undefined
    p.copies = filters.copies || undefined
    p.last = filters.last || undefined
  }
  return p
}

export function filtersActive(filters: Filters): boolean {
  return Object.entries(filters).some(([, v]) => (Array.isArray(v) ? v.length > 0 : Boolean(v)))
}

// Уведомления

export interface Toast {
  id: number
  kind: 'ok' | 'warn' | 'error'
  text: string
}

const ToastCtx = createContext<(kind: Toast['kind'], text: string) => void>(() => {})

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<Toast[]>([])
  const push = useCallback((kind: Toast['kind'], text: string) => {
    const id = Date.now() + Math.random()
    if (kind === 'ok') emit(EVENTS.cheer)
    setItems((x) => [...x, { id, kind, text }])
    setTimeout(() => setItems((x) => x.filter((t) => t.id !== id)), kind === 'error' ? 9000 : 5000)
  }, [])
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="toasts" role="status" aria-live="polite">
        {items.map((t) => (
          <div
            key={t.id}
            className={`toast toast-${t.kind}`}
            onClick={() => setItems((x) => x.filter((i) => i.id !== t.id))}
          >
            {t.kind === 'ok' && <Buddy face size={30} mood="happy" />}
            <span>{t.text}</span>
          </div>
        ))}
      </div>
    </ToastCtx.Provider>
  )
}

export const useToast = () => useContext(ToastCtx)
