import { useQuery } from '@tanstack/react-query'
import { Check, ChevronDown, Plus, Search } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { api } from '../api'
import { ACCOUNT, HOME, NAV, PLANNER, locate, type NavGroup, type Section } from '../nav'
import { EVENTS, useProfile } from '../profile'
import { useAccounts, useApp, useCurrentAccount, useToast } from '../store'
import type { Currency, LimitsStatus } from '../types'
import Buddy from './Buddy'
import OperationModal from './fin/OperationModal'
import { Mark } from './Mark'
import { Glider } from './motion'
import Tour from './Tour'
import { plainStatus, useClickAway } from './ui'
import Welcome from './Welcome'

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

/** Предупреждение о лимитах. Пока всё в норме, места не занимает. */
function LimitPill() {
  const { data } = useLimits()
  if (!data || data.accounts.length === 0 || data.status === 'ok') return null
  return (
    <Link to="/limits" className={`limit-pill ${data.status}`}>
      {plainStatus(data.message)}
    </Link>
  )
}

const CURRENCY_SIGN: Record<Currency, string> = { RUB: '₽', USD: '$', USDT: '₮' }

/** Счёт и валюта, в которых показан трейдинг. */
function AccountSwitch() {
  const { accountId, setAccountId, currency, setCurrency } = useApp()
  const { data: accounts } = useAccounts()
  const acc = useCurrentAccount()
  const [open, setOpen] = useState(false)
  const ref = useRef<HTMLDivElement>(null)
  const close = useCallback(() => setOpen(false), [])
  useClickAway(ref, open, close)
  const active = (accounts ?? []).filter((a) => !a.archived)
  useEffect(() => {
    // выбранный счёт удалён - переключаемся на «Все счета»
    if (accounts && accountId !== null && !accounts.some((a) => a.id === accountId))
      setAccountId(null)
  }, [accounts, accountId, setAccountId])
  if (!active.length) return null
  const base: Currency | null = acc ? acc.base_currency : null
  const shown = currency ?? base ?? 'RUB'
  const pick = (id: number | null) => {
    setAccountId(id)
    setOpen(false)
  }
  return (
    <div className="acc-switch" ref={ref}>
      <button className="btn" onClick={() => setOpen(!open)} aria-expanded={open} aria-label="Счёт">
        <span className="acc-name">{acc ? acc.name : 'Все счета'}</span>
        <span className="muted">{CURRENCY_SIGN[shown]}</span>
        <ChevronDown size={15} />
      </button>
      {open && (
        <div className="acc-pop pop">
          {[{ id: null, name: 'Все счета', base_currency: '' }, ...active].map((a) => (
            <button key={a.id ?? 'all'} className="pop-item" onClick={() => pick(a.id)}>
              <span className="clip-text">{a.name}</span>
              <span className="muted small">{a.base_currency}</span>
              {accountId === a.id && <Check size={16} />}
            </button>
          ))}
          <div className="pop-foot">
            <span className="small muted">Показывать в</span>
            <div className="seg">
              {(['RUB', 'USD', 'USDT'] as Currency[]).map((c) => (
                <button
                  key={c}
                  className={shown === c ? 'on' : ''}
                  onClick={() => setCurrency(c === base ? null : c)}
                  title={c === base ? 'Валюта счёта' : 'По курсу на дату сделки'}
                >
                  {CURRENCY_SIGN[c]}
                </button>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

function Item({ group, active }: { group: NavGroup; active: boolean }) {
  return (
    <Link
      to={group.pages[0].to}
      className={`nav-link${active ? ' active' : ''}`}
      aria-label={group.label}
      aria-current={active ? 'page' : undefined}
    >
      {group.icon}
      <span className="tip">{group.label}</span>
    </Link>
  )
}

/** Вкладки: страницы открытого пункта меню. */
function SubNav({ group, path }: { group: NavGroup; path: string }) {
  return (
    <nav className="subnav" aria-label={group.label} data-tour="tabs">
      <Glider selector=".active" dep={path} />
      {group.pages.map((p) => (
        <NavLink key={p.to} to={p.to} end={p.to === '/fin/settings'}>
          {p.label}
        </NavLink>
      ))}
    </nav>
  )
}

const HOTKEYS: Record<string, string> = {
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

export default function Layout() {
  const nav = useNavigate()
  const { pathname } = useLocation()
  const { data: profile } = useProfile()
  const [addOp, setAddOp] = useState(false)
  const contentRef = useRef<HTMLElement>(null)
  const sections = profile?.sections ?? 'both'

  // Общие страницы не переключают раздел - остаётся тот, откуда пришли
  const here = locate(pathname)
  const [lastSection, setLastSection] = useState<Section>(here.section ?? 'money')
  const section = here.section ?? (sections === 'both' ? lastSection : sections)
  useEffect(() => setLastSection(section), [section])
  const finance = section === 'money'

  // Открылась новая вещь для персонажа - говорим об этом один раз
  const toast = useToast()
  const opened = useRef<Set<string> | null>(null)
  useEffect(() => {
    if (!profile) return
    const now = profile.items.filter((i) => i.open)
    const before = opened.current
    opened.current = new Set([...(before ?? []), ...now.map((i) => i.id)])
    const fresh = before ? now.filter((i) => !before.has(i.id)) : []
    if (fresh.length && before)
      toast('ok', `Новая вещь в профиле: ${fresh.map((i) => i.name.toLowerCase()).join(', ')}`)
  }, [profile, toast])

  // Ведут только трейдинг - журнал открывается сразу на нём
  const started = useRef(false)
  useEffect(() => {
    if (!profile || started.current) return
    started.current = true
    if (profile.sections === 'trade' && pathname === '/') nav('/trading', { replace: true })
  }, [profile, pathname, nav])

  useEffect(() => {
    window.scrollTo(0, 0)
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return
    contentRef.current?.animate(
      [
        { opacity: 0, transform: 'translateY(10px)' },
        { opacity: 1, transform: 'none' },
      ],
      { duration: 260, easing: 'cubic-bezier(.2,.8,.3,1)' },
    )
  }, [pathname])

  useEffect(() => {
    const open = () => setAddOp(true)
    window.addEventListener(EVENTS.addOperation, open)
    return () => window.removeEventListener(EVENTS.addOperation, open)
  }, [])

  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement
      const typing =
        ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName) || target.isContentEditable
      if (typing || e.metaKey || e.ctrlKey || e.altKey) return
      if (document.querySelector('[aria-modal="true"]')) return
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
        nav('/search')
      }
      if (e.key === 'g' || e.key === 'п') {
        const next = (ev: KeyboardEvent) => {
          if (HOTKEYS[ev.key]) nav(HOTKEYS[ev.key])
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
        <Link to={HOME[section]} className="logo" aria-label="Торговый журнал">
          <Mark size={32} />
          <span>Торговый журнал</span>
        </Link>
        {sections === 'both' && (
          <div className="sections" role="tablist" aria-label="Раздел" data-tour="sections">
            <Glider selector=".on" dep={section} />
            {(['money', 'trade'] as const).map((k) => (
              <button
                key={k}
                role="tab"
                aria-selected={section === k}
                className={section === k ? 'on' : ''}
                onClick={() => nav(HOME[k])}
              >
                {k === 'money' ? 'Деньги' : 'Трейдинг'}
              </button>
            ))}
          </div>
        )}
        <div className="nav-scroll" data-tour="menu">
          <Glider selector=".active" dep={`${pathname} ${section}`} />
          {NAV[section].map((g) => (
            <Item key={g.label} group={g} active={here.group === g} />
          ))}
          <Item group={PLANNER} active={here.group === PLANNER} />
        </div>
        <div className="spacer" />
        <Link
          to="/profile"
          className={`me ${here.group === ACCOUNT ? 'active' : ''}`}
          data-tour="me"
          aria-label="Профиль и настройки"
        >
          <span className="me-face">
            <Buddy face size={36} />
          </span>
          <span className="me-name">
            <b>{profile?.name || 'Профиль'}</b>
            <small>профиль и настройки</small>
          </span>
        </Link>
      </aside>
      <div className="main">
        <header className="topbar">
          {here.group && here.group.pages.length > 1 && (
            <SubNav key={here.group.label} group={here.group} path={pathname} />
          )}
          <div className="grow" />
          {!finance && here.section && (
            <>
              <LimitPill />
              <AccountSwitch />
            </>
          )}
          <button
            className="icon-btn quiet"
            onClick={() => nav('/search')}
            title="Поиск по журналу ( / )"
            aria-label="Поиск по журналу"
          >
            <Search size={19} />
          </button>
          {finance ? (
            <button
              className="btn btn-primary"
              onClick={() => setAddOp(true)}
              title="Клавиша O"
              data-tour="add"
            >
              <Plus size={18} /> Операция
            </button>
          ) : (
            pathname !== '/trades/new' && (
              <button
                className="btn btn-primary"
                onClick={() => nav('/trades/new')}
                title="Клавиша N"
                data-tour="add"
              >
                <Plus size={18} /> Сделка
              </button>
            )
          )}
        </header>
        <main className="content" ref={contentRef}>
          <Outlet />
        </main>
        {addOp && <OperationModal onClose={() => setAddOp(false)} />}
        {profile && !profile.created && <Welcome />}
        {profile?.created && <Tour />}
      </div>
    </div>
  )
}
