import { useQuery } from '@tanstack/react-query'
import {
  BookOpen, ChartCandlestick, ChartLine, FileSpreadsheet, Goal, House, List, Moon, Plus, Search, Settings,
  ShieldAlert, Sun, Wallet,
} from 'lucide-react'
import { useEffect, type ReactNode } from 'react'
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { api } from '../api'
import { useAccounts, useApp, useCurrentAccount } from '../store'
import type { Currency, LimitsStatus } from '../types'

const NAV: { to: string; label: string; icon: ReactNode; end?: boolean }[] = [
  { to: '/', label: 'Дашборд', icon: <House size={20} />, end: true },
  { to: '/trades', label: 'Журнал сделок', icon: <List size={20} /> },
  { to: '/stats', label: 'Статистика по периодам', icon: <ChartCandlestick size={20} /> },
  { to: '/charts', label: 'Графики', icon: <ChartLine size={20} /> },
  { to: '/limits', label: 'Лимиты', icon: <ShieldAlert size={20} /> },
  { to: '/goals', label: 'Цели', icon: <Goal size={20} /> },
  { to: '/notes', label: 'Заметки и разборы', icon: <BookOpen size={20} /> },
  { to: '/portfolio', label: 'Счета и портфель', icon: <Wallet size={20} /> },
  { to: '/import', label: 'Импорт / экспорт', icon: <FileSpreadsheet size={20} /> },
]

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

export default function Layout() {
  const nav = useNavigate()
  const loc = useLocation()
  const { theme, toggleTheme } = useApp()

  useEffect(() => {
    const h = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement
      const typing = ['INPUT', 'TEXTAREA', 'SELECT'].includes(t.tagName) || t.isContentEditable
      if (typing || e.metaKey || e.ctrlKey || e.altKey) return
      if (e.key === 'n' || e.key === 'т') { e.preventDefault(); nav('/trades/new') }
      if (e.key === '/') { e.preventDefault(); nav('/notes?search=1') }
      if (e.key === 'g' || e.key === 'п') {
        const next = (ev: KeyboardEvent) => {
          const map: Record<string, string> = { d: '/', t: '/trades', s: '/stats', c: '/charts', l: '/limits', n: '/notes' }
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
        {NAV.map((n) => (
          <NavLink key={n.to} to={n.to} end={n.end} className={({ isActive }) => `nav-link${isActive ? ' active' : ''}`} aria-label={n.label}>
            {n.icon}
            <span className="tip">{n.label}</span>
          </NavLink>
        ))}
        <div className="spacer" />
        <button className="nav-link" style={{ border: 0, background: 'transparent', cursor: 'pointer' }} onClick={toggleTheme} aria-label="Тема">
          {theme === 'dark' ? <Sun size={19} /> : <Moon size={19} />}
          <span className="tip">{theme === 'dark' ? 'Светлая тема' : 'Тёмная тема'}</span>
        </button>
        <NavLink to="/settings" className={({ isActive }) => `nav-link${isActive ? ' active' : ''}`} aria-label="Настройки">
          <Settings size={20} />
          <span className="tip">Настройки</span>
        </NavLink>
      </aside>
      <div className="main">
        <header className="topbar">
          <AccountSwitch />
          <LimitPill />
          <div className="grow" />
          <button className="btn btn-ghost btn-sm" onClick={() => nav('/notes?search=1')} title="Поиск по заметкам и комментариям (/)">
            <Search size={15} /> Поиск <kbd>/</kbd>
          </button>
          {loc.pathname !== '/trades/new' && (
            <button className="btn btn-primary" onClick={() => nav('/trades/new')} title="Новая сделка (N)">
              <Plus size={16} /> Сделка <kbd style={{ color: '#dbe5ff', borderColor: 'rgba(255,255,255,.35)' }}>N</kbd>
            </button>
          )}
        </header>
        <main className="content">
          <Outlet />
        </main>
      </div>
    </div>
  )
}
