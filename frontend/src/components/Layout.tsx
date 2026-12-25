import { useQuery } from '@tanstack/react-query'
import {
  BookOpen,
  BriefcaseBusiness,
  Building2,
  CalendarRange,
  ChartCandlestick,
  ChartNoAxesColumn,
  ChartLine,
  ChartPie,
  FileChartColumn,
  FileSpreadsheet,
  FlaskConical,
  Goal,
  TrendingUp,
  Landmark,
  LayoutDashboard,
  List,
  ListChecks,
  NotebookPen,
  Palette,
  Plus,
  Receipt,
  Repeat,
  Search,
  Settings,
  ShieldAlert,
  SlidersHorizontal,
  Wallet,
  WalletCards,
  Gem,
} from 'lucide-react'
import { Fragment, useEffect, useRef, useState, type ReactNode } from 'react'
import OperationModal from './fin/OperationModal'
import { Mark } from './Mark'
import { plainStatus } from './ui'
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { api } from '../api'
import { useAccounts, useApp, useCurrentAccount } from '../store'
import { THEMES } from '../themes'
import type { Currency, LimitsStatus } from '../types'

type NavItem = { to: string; label: string; icon: ReactNode; end?: boolean }

type Section = 'money' | 'trade'

/** Два раздела меню: на экране пункты только одного, общие пункты - под ними. */
const NAV: Record<Section, { caption: string; items: NavItem[] }[]> = {
  money: [
    {
      caption: '',
      items: [
        { to: '/', label: 'Капитал', icon: <Landmark size={20} />, end: true },
        { to: '/fin/growth', label: 'Доход и капитал', icon: <TrendingUp size={20} /> },
        { to: '/fin/floors', label: 'Три этажа денег', icon: <Building2 size={20} /> },
      ],
    },
    {
      caption: 'Учёт',
      items: [
        { to: '/fin/operations', label: 'Операции', icon: <Receipt size={20} /> },
        { to: '/fin/wallets', label: 'Кошельки', icon: <WalletCards size={20} /> },
        { to: '/fin/budgets', label: 'Бюджеты', icon: <ChartPie size={20} /> },
        { to: '/fin/recurring', label: 'Регулярные платежи', icon: <Repeat size={20} /> },
        { to: '/fin/investments', label: 'Инвестиции', icon: <BriefcaseBusiness size={20} /> },
      ],
    },
    {
      caption: 'Цели',
      items: [
        { to: '/fin/periods', label: 'Периоды и цели', icon: <CalendarRange size={20} /> },
        { to: '/fin/wishes', label: 'Цели-покупки', icon: <Gem size={20} /> },
      ],
    },
  ],
  trade: [
    {
      caption: '',
      items: [
        { to: '/trading', label: 'Дашборд', icon: <LayoutDashboard size={20} /> },
        { to: '/trades', label: 'Журнал сделок', icon: <List size={20} /> },
        { to: '/limits', label: 'Лимиты', icon: <ShieldAlert size={20} /> },
        { to: '/portfolio', label: 'Торговые счета', icon: <Wallet size={20} /> },
      ],
    },
    {
      caption: 'Анализ',
      items: [
        { to: '/stats', label: 'Статистика', icon: <ChartNoAxesColumn size={20} /> },
        { to: '/charts', label: 'Графики', icon: <ChartLine size={20} /> },
        { to: '/reports', label: 'Отчёты', icon: <FileChartColumn size={20} /> },
        { to: '/backtests', label: 'Бэктесты', icon: <FlaskConical size={20} /> },
      ],
    },
    {
      caption: 'План и разбор',
      items: [
        { to: '/goals', label: 'Цели трейдинга', icon: <Goal size={20} /> },
        { to: '/cards', label: 'Карточки дня', icon: <NotebookPen size={20} /> },
        { to: '/notes', label: 'Заметки и разборы', icon: <BookOpen size={20} /> },
        { to: '/search', label: 'Поиск по журналу', icon: <Search size={20} /> },
      ],
    },
  ],
}
const COMMON: NavItem[] = [
  { to: '/planner', label: 'Привычки и задачи', icon: <ListChecks size={20} /> },
  { to: '/import', label: 'Импорт / экспорт', icon: <FileSpreadsheet size={20} /> },
]

/** Раздел «Финансы» - главная «Капитал» и страницы /fin/*; остальное - трейдинг. */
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
    <button
      className={`limit-pill ${data.status}`}
      onClick={() => nav('/limits')}
      title="Статус лимитов на сегодня"
      style={{ cursor: 'pointer' }}
    >
      {plainStatus(data.message)}
    </button>
  )
}

function AccountSwitch() {
  const { accountId, setAccountId, currency, setCurrency } = useApp()
  const { data: accounts } = useAccounts()
  const acc = useCurrentAccount()
  const active = (accounts ?? []).filter((a) => !a.archived)
  useEffect(() => {
    // выбранный счёт удалён - переключаемся на «Все счета»
    if (accounts && accountId !== null && !accounts.some((a) => a.id === accountId))
      setAccountId(null)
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
          <option key={a.id} value={a.id}>
            {a.name} · {a.base_currency}
          </option>
        ))}
      </select>
      <div className="seg" aria-label="Валюта отображения">
        {(['RUB', 'USD', 'USDT'] as Currency[]).map((c) => {
          const on = (currency ?? base ?? 'RUB') === c
          return (
            <button
              key={c}
              className={on ? 'on' : ''}
              onClick={() => setCurrency(c === base ? null : c)}
              title={c === base ? 'Валюта счёта' : 'Пересчёт по курсу на дату сделки'}
            >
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
    const handler = (e: MouseEvent) => {
      if (!ref.current?.contains(e.target as Node)) setOpen(false)
    }
    const onKeyDown = (e: KeyboardEvent) => e.key === 'Escape' && setOpen(false)
    document.addEventListener('mousedown', handler)
    document.addEventListener('keydown', onKeyDown)
    return () => {
      document.removeEventListener('mousedown', handler)
      document.removeEventListener('keydown', onKeyDown)
    }
  }, [open])
  return (
    <div className="theme-picker" ref={ref}>
      <button
        className={`nav-link ${open ? 'active' : ''}`}
        style={{
          borderWidth: '0 0 0 3px',
          background: open ? undefined : 'transparent',
          cursor: 'pointer',
        }}
        onClick={() => setOpen((o) => !o)}
        aria-label="Тема"
        aria-expanded={open}
      >
        <Palette size={19} />
        <span className="tip">Тема</span>
      </button>
      {open && (
        <div className="theme-pop" role="listbox" aria-label="Цветовая тема">
          {THEMES.map((t) => (
            <button
              key={t.id}
              role="option"
              aria-selected={theme === t.id}
              className={`theme-opt ${theme === t.id ? 'on' : ''}`}
              onClick={() => {
                setTheme(t.id)
                setOpen(false)
              }}
            >
              <span className="theme-sw" style={{ background: t.swatch[0] }}>
                <i style={{ background: t.swatch[1] }} />
                <i style={{ background: t.swatch[2] }} />
                <i style={{ background: t.swatch[3] }} />
              </span>
              {t.name}
            </button>
          ))}
        </div>
      )}
    </div>
  )
}

function Item({ item }: { item: NavItem }) {
  return (
    <NavLink
      to={item.to}
      end={item.end}
      className={({ isActive }) => `nav-link${isActive ? ' active' : ''}`}
      aria-label={item.label}
    >
      {item.icon}
      <span className="tip">{item.label}</span>
    </NavLink>
  )
}

export default function Layout() {
  const nav = useNavigate()
  const loc = useLocation()
  const [addOp, setAddOp] = useState(false)
  // Общие страницы (привычки, импорт, настройки) не переключают раздел - остаётся тот, откуда пришли
  const common = [...COMMON.map((n) => n.to), '/settings'].some((x) => loc.pathname.startsWith(x))
  const [lastSection, setLastSection] = useState<Section>(() =>
    isFinancePath(loc.pathname) || common ? 'money' : 'trade',
  )
  const section: Section = common ? lastSection : isFinancePath(loc.pathname) ? 'money' : 'trade'
  useEffect(() => setLastSection(section), [section])
  const finance = section === 'money'

  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement
      const typing =
        ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName) || target.isContentEditable
      if (typing || e.metaKey || e.ctrlKey || e.altKey) return
      if (e.key === 'n' || e.key === 'т') {
        e.preventDefault()
        nav('/trades/new')
      }
      if (e.key === 'o' || e.key === 'щ') {
        e.preventDefault()
        setAddOp(true)
      }
      if (e.key === '/') {
        e.preventDefault()
        nav('/notes?search=1')
      }
      if (e.key === 'g' || e.key === 'п') {
        const next = (ev: KeyboardEvent) => {
          const map: Record<string, string> = {
            k: '/',
            o: '/fin/operations',
            w: '/fin/wallets',
            b: '/fin/budgets',
            p: '/fin/periods',
            d: '/trading',
            t: '/trades',
            s: '/stats',
            c: '/charts',
            l: '/limits',
            n: '/notes',
          }
          if (map[ev.key]) nav(map[ev.key])
          window.removeEventListener('keydown', next)
        }
        window.addEventListener('keydown', next)
        setTimeout(() => window.removeEventListener('keydown', next), 1200)
      }
    }
    window.addEventListener('keydown', handler)
    return () => window.removeEventListener('keydown', handler)
  }, [nav])

  return (
    <div className="app">
      <aside className="sidebar">
        <div className="logo">
          <Mark size={30} ink="var(--side-on)" paper="var(--side-bg)" />
          <span>Торговый журнал</span>
        </div>
        <div className="sections" role="tablist" aria-label="Раздел">
          {(
            [
              ['money', 'Деньги', '/', <Landmark key="m" size={17} />],
              ['trade', 'Трейдинг', '/trading', <ChartCandlestick key="t" size={17} />],
            ] as const
          ).map(([k, label, to, icon]) => (
            <button
              key={k}
              role="tab"
              aria-selected={section === k}
              className={section === k ? 'on' : ''}
              title={label}
              onClick={() => nav(to)}
            >
              {icon}
              <span>{label}</span>
            </button>
          ))}
        </div>
        <div className="nav-scroll">
          {NAV[section].map((g) => (
            <Fragment key={g.caption}>
              {g.caption && <div className="nav-group">{g.caption}</div>}
              {g.items.map((n) => (
                <Item key={n.to} item={n} />
              ))}
            </Fragment>
          ))}
          <div className="nav-group">Общее</div>
          {COMMON.map((n) => (
            <Item key={n.to} item={n} />
          ))}
        </div>
        <div className="spacer" />
        <ThemePicker />
        <NavLink
          to="/fin/settings"
          className={({ isActive }) => `nav-link${isActive ? ' active' : ''}`}
          aria-label="Настройки финансов"
        >
          <SlidersHorizontal size={19} />
          <span className="tip">Настройки финансов</span>
        </NavLink>
        <NavLink
          to="/settings"
          className={({ isActive }) => `nav-link${isActive ? ' active' : ''}`}
          aria-label="Настройки"
        >
          <Settings size={20} />
          <span className="tip">Настройки</span>
        </NavLink>
      </aside>
      <div className="main">
        <header className="topbar">
          {finance ? (
            <b className="topbar-title">Личные финансы</b>
          ) : (
            <>
              <AccountSwitch />
              <LimitPill />
            </>
          )}
          <div className="grow" />
          <button
            className="btn btn-ghost btn-sm"
            onClick={() => nav('/notes?search=1')}
            title="Поиск по заметкам и комментариям (/)"
          >
            <Search size={15} /> Поиск <kbd>/</kbd>
          </button>
          <button
            className={`btn ${finance ? 'btn-primary' : ''}`}
            onClick={() => setAddOp(true)}
            title="Новая операция (O)"
          >
            <Plus size={16} /> Операция <kbd>O</kbd>
          </button>
          {loc.pathname !== '/trades/new' && (
            <button
              className={`btn ${finance ? '' : 'btn-primary'}`}
              onClick={() => nav('/trades/new')}
              title="Новая сделка (N)"
            >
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
