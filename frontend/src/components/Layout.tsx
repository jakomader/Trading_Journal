import { useQuery, useQueryClient } from '@tanstack/react-query'
import {
  BookOpen, BriefcaseBusiness, CalendarRange, ChartCandlestick, ChartLine, ChartPie, FileSpreadsheet, Goal, HandCoins,
  Landmark, LayoutDashboard, List, Palette, Plus, Receipt, Repeat, Search, Settings, ShieldAlert, SlidersHorizontal,
  Wallet, WalletCards,
} from 'lucide-react'
import { Fragment, useEffect, useRef, useState, type ReactNode } from 'react'
import OperationModal from './fin/OperationModal'
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { api } from '../api'
import { useAccounts, useApp, useCurrentAccount, useToast } from '../store'
import { THEMES } from '../themes'
import type { Currency, LimitsStatus } from '../types'

type NavItem = { to: string; label: string; icon: ReactNode; end?: boolean }

const NAV: { caption: string; items: NavItem[] }[] = [
  { caption: '', items: [{ to: '/', label: 'Капитал', icon: <Landmark size={20} />, end: true }] },
  {
    caption: 'Деньги',
    items: [
      { to: '/fin/operations', label: 'Операции', icon: <Receipt size={20} /> },
      { to: '/fin/wallets', label: 'Кошельки', icon: <WalletCards size={20} /> },
      { to: '/fin/budgets', label: 'Бюджеты', icon: <ChartPie size={20} /> },
      { to: '/fin/recurring', label: 'Регулярные платежи', icon: <Repeat size={20} /> },
      { to: '/fin/debts', label: 'Долги и кредиты', icon: <HandCoins size={20} /> },
      { to: '/fin/investments', label: 'Инвестиции', icon: <BriefcaseBusiness size={20} /> },
      { to: '/fin/periods', label: 'Периоды и цели', icon: <CalendarRange size={20} /> },
    ],
  },
  {
    caption: 'Трейд',
    items: [
      { to: '/trading', label: 'Дашборд трейдинга', icon: <LayoutDashboard size={20} /> },
      { to: '/trades', label: 'Журнал сделок', icon: <List size={20} /> },
      { to: '/stats', label: 'Статистика по периодам', icon: <ChartCandlestick size={20} /> },
      { to: '/charts', label: 'Графики', icon: <ChartLine size={20} /> },
      { to: '/limits', label: 'Лимиты', icon: <ShieldAlert size={20} /> },
      { to: '/goals', label: 'Цели трейдинга', icon: <Goal size={20} /> },
      { to: '/notes', label: 'Заметки и разборы', icon: <BookOpen size={20} /> },
      { to: '/portfolio', label: 'Торговые счета', icon: <Wallet size={20} /> },
    ],
  },
  { caption: '', items: [{ to: '/import', label: 'Импорт / экспорт', icon: <FileSpreadsheet size={20} /> }] },
]

/** Раздел «Финансы» — главная «Капитал» и страницы /fin/*; остальное — трейдинг. */
export const isFinancePath = (path: string) => path === '/' || path.startsWith('/fin')

export function useLimits() {
  const { accountId } = useApp()
  const acc = useCurrentAccount()
  return useQuery({
    queryKey: ['limits', acc?.id ?? null],
    queryFn: () => api.get<LimitsStatus>('/api/limits/status', { account_id: acc?.id }),
    refetchInterval: 60_000,
    enabled: accountId === null || acc !== null,
  })
}

function LimitPill() {
  const { data } = useLimits()
  const nav = useNavigate()
  if (!data || data.accounts.length === 0) return null
  return (
    <button className={`limit-pill ${data.status}`} onClick={() => nav('/limits')} title="Статус лимитов на сегодня" style={{ cursor: 'pointer' }}>
      {data.message}
    </button>
  )
}

function AccountSwitch() {
  const { accountId, setAccountId, currency, setCurrency } = useApp()
  const { data: accounts } = useAccounts()
  const acc = useCurrentAccount()
  const active = (accounts ?? []).filter((a) => !a.archived)
  useEffect(() => {
    // выбранный счёт удалён — переключаемся на «Все счета»
    if (accounts && accountId !== null && !accounts.some((a) => a.id === accountId)) setAccountId(null)
  }, [accounts, accountId, setAccountId])
  const base: Currency | null = acc ? acc.base_currency : null
  return (
    <>
      <select
        value={accountId ?? ''}
        onChange={(e) => setAccountId(e.target.value ? Number(e.target.value) : null)}
        style={{ width: 230, fontWeight: 700 }}
        aria-label="Счёт"
      >
        <option value="">Все счета</option>
        {active.map((a) => (
          <option key={a.id} value={a.id}>{a.name} · {a.base_currency}</option>
        ))}
      </select>
      <div className="seg" aria-label="Валюта отображения">
        {(['RUB', 'USD', 'USDT'] as Currency[]).map((c) => {
          const on = (currency ?? base ?? 'RUB') === c
          return (
            <button key={c} className={on ? 'on' : ''} onClick={() => setCurrency(c === base ? null : c)}
              title={c === base ? 'Валюта счёта' : 'Пересчёт по курсу на дату сделки'}>
              {c === 'RUB' ? '₽' : c === 'USD' ? '$' : '₮'}
            </button>
          )
        })}
      </div>
    </>
  )
}

/** Выбор цветовой темы: всплывающий список с образцами цветов. */
function ThemePicker() {
  const { theme, setTheme } = useApp()
  const [open, setOpen] = useState(false)
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!open) return
    const h = (e: MouseEvent) => { if (!ref.current?.contains(e.target as Node)) setOpen(false) }
    const k = (e: KeyboardEvent) => e.key === 'Escape' && setOpen(false)
    document.addEventListener('mousedown', h)
    document.addEventListener('keydown', k)
    return () => { document.removeEventListener('mousedown', h); document.removeEventListener('keydown', k) }
  }, [open])
  return (
    <div className="theme-picker" ref={ref}>
      <button className={`nav-link ${open ? 'active' : ''}`} style={{ border: 0, background: open ? undefined : 'transparent', cursor: 'pointer' }}
        onClick={() => setOpen((o) => !o)} aria-label="Тема" aria-expanded={open}>
        <Palette size={19} />
        {!open && <span className="tip">Тема</span>}
      </button>
      {open && (
        <div className="theme-pop" role="listbox" aria-label="Цветовая тема">
          {THEMES.map((t) => (
            <button key={t.id} role="option" aria-selected={theme === t.id} className={`theme-opt ${theme === t.id ? 'on' : ''}`}
              onClick={() => { setTheme(t.id); setOpen(false) }}>
              <span className="theme-sw" style={{ background: t.swatch[0] }}>
                <i style={{ background: t.swatch[1] }} /><i style={{ background: t.swatch[2] }} /><i style={{ background: t.swatch[3] }} />
              </span>
              {t.name}
            </button>
          ))}
        </div>
      )}
    </div>
  )
}

/** Автоимпорт из T-Invest при открытии разделов трейдинга (сервер синхронизирует счёт не чаще раза в 5 минут). */
function useAutoSync(active: boolean, path: string) {
  const qc = useQueryClient()
  const toast = useToast()
  const last = useRef(0)
  useEffect(() => {
    if (!active || Date.now() - last.current < 60_000) return
    last.current = Date.now()
    api.post<{ changed: boolean; results: { name: string; ok: boolean; trades_new?: number; error?: string }[] }>('/api/tinvest/sync', { auto: true })
      .then((r) => {
        if (r.changed) {
          qc.invalidateQueries()
          const n = r.results.reduce((a, x) => a + (x.trades_new ?? 0), 0)
          if (n) toast('ok', `T-Invest: новых сделок ${n}`)
        }
        r.results.filter((x) => !x.ok).forEach((x) => toast('warn', `T-Invest, ${x.name}: ${x.error}`))
      })
      .catch(() => {})
  }, [active, path, qc, toast])
}

export default function Layout() {
  const nav = useNavigate()
  const loc = useLocation()
  const [addOp, setAddOp] = useState(false)
  const finance = isFinancePath(loc.pathname)
  useAutoSync(!finance && !loc.pathname.startsWith('/settings'), loc.pathname)

  useEffect(() => {
    const h = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement
      const typing = ['INPUT', 'TEXTAREA', 'SELECT'].includes(t.tagName) || t.isContentEditable
      if (typing || e.metaKey || e.ctrlKey || e.altKey) return
      if (e.key === 'n' || e.key === 'т') { e.preventDefault(); nav('/trades/new') }
      if (e.key === 'o' || e.key === 'щ') { e.preventDefault(); setAddOp(true) }
      if (e.key === '/') { e.preventDefault(); nav('/notes?search=1') }
      if (e.key === 'g' || e.key === 'п') {
        const next = (ev: KeyboardEvent) => {
          const map: Record<string, string> = { k: '/', o: '/fin/operations', w: '/fin/wallets', b: '/fin/budgets', p: '/fin/periods',
            d: '/trading', t: '/trades', s: '/stats', c: '/charts', l: '/limits', n: '/notes' }
          if (map[ev.key]) nav(map[ev.key])
          window.removeEventListener('keydown', next)
        }
        window.addEventListener('keydown', next)
        setTimeout(() => window.removeEventListener('keydown', next), 1200)
      }
    }
    window.addEventListener('keydown', h)
    return () => window.removeEventListener('keydown', h)
  }, [nav])

  return (
    <div className="app">
      <aside className="sidebar">
        <div className="logo">TJ</div>
        <div className="nav-scroll">
          {NAV.map((g, gi) => (
            <Fragment key={gi}>
              {gi > 0 && <div className="nav-group" title={g.caption} />}
              {g.items.map((n) => (
                <NavLink key={n.to} to={n.to} end={n.end} className={({ isActive }) => `nav-link${isActive ? ' active' : ''}`} aria-label={n.label}>
                  {n.icon}
                  <span className="tip">{n.label}</span>
                </NavLink>
              ))}
            </Fragment>
          ))}
        </div>
        <div className="spacer" />
        <ThemePicker />
        <NavLink to="/fin/settings" className={({ isActive }) => `nav-link${isActive ? ' active' : ''}`} aria-label="Настройки финансов">
          <SlidersHorizontal size={19} />
          <span className="tip">Настройки финансов</span>
        </NavLink>
        <NavLink to="/settings" className={({ isActive }) => `nav-link${isActive ? ' active' : ''}`} aria-label="Настройки">
          <Settings size={20} />
          <span className="tip">Настройки</span>
        </NavLink>
      </aside>
      <div className="main">
        <header className="topbar">
          {finance ? <b className="topbar-title">Личные финансы</b> : <><AccountSwitch /><LimitPill /></>}
          <div className="grow" />
          <button className="btn btn-ghost btn-sm" onClick={() => nav('/notes?search=1')} title="Поиск по заметкам и комментариям (/)">
            <Search size={15} /> Поиск <kbd>/</kbd>
          </button>
          <button className={`btn ${finance ? 'btn-primary' : ''}`} onClick={() => setAddOp(true)} title="Новая операция (O)">
            <Plus size={16} /> Операция <kbd>O</kbd>
          </button>
          {loc.pathname !== '/trades/new' && (
            <button className={`btn ${finance ? '' : 'btn-primary'}`} onClick={() => nav('/trades/new')} title="Новая сделка (N)">
              <Plus size={16} /> Сделка <kbd>N</kbd>
            </button>
          )}
        </header>
        <main className="content">
          <Outlet />
        </main>
        {addOp && <OperationModal onClose={() => setAddOp(false)} />}
      </div>
    </div>
  )
}
