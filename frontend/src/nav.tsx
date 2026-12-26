import {
  ArrowLeftRight,
  ChartNoAxesColumn,
  House,
  ListChecks,
  NotebookPen,
  Rows3,
  ShieldHalf,
  Target,
  Wallet,
} from 'lucide-react'
import type { ReactNode } from 'react'

export type Section = 'money' | 'trade'

export interface NavGroup {
  label: string
  icon: ReactNode
  /** Страницы пункта: первая открывается из меню, все вместе - вкладки над страницей */
  pages: { to: string; label: string }[]
}

export const HOME: Record<Section, string> = { money: '/', trade: '/trading' }

export const NAV: Record<Section, NavGroup[]> = {
  money: [
    { label: 'Обзор', icon: <House />, pages: [{ to: '/', label: 'Обзор' }] },
    {
      label: 'Операции',
      icon: <ArrowLeftRight />,
      pages: [
        { to: '/fin/operations', label: 'Все операции' },
        { to: '/fin/budgets', label: 'Бюджеты' },
        { to: '/fin/recurring', label: 'Регулярные' },
      ],
    },
    {
      label: 'Счета',
      icon: <Wallet />,
      pages: [
        { to: '/fin/wallets', label: 'Кошельки' },
        { to: '/fin/investments', label: 'Инвестиции' },
      ],
    },
    {
      label: 'Цели',
      icon: <Target />,
      pages: [
        { to: '/fin/wishes', label: 'Покупки' },
        { to: '/fin/growth', label: 'Доход и капитал' },
        { to: '/fin/periods', label: 'Периоды' },
        { to: '/fin/floors', label: 'Три этажа' },
      ],
    },
  ],
  trade: [
    { label: 'Обзор', icon: <House />, pages: [{ to: '/trading', label: 'Обзор' }] },
    { label: 'Сделки', icon: <Rows3 />, pages: [{ to: '/trades', label: 'Сделки' }] },
    {
      label: 'Анализ',
      icon: <ChartNoAxesColumn />,
      pages: [
        { to: '/stats', label: 'Статистика' },
        { to: '/charts', label: 'Графики' },
        { to: '/reports', label: 'Отчёты' },
        { to: '/backtests', label: 'Бэктесты' },
      ],
    },
    {
      label: 'Риск',
      icon: <ShieldHalf />,
      pages: [
        { to: '/limits', label: 'Лимиты' },
        { to: '/goals', label: 'Цели' },
        { to: '/portfolio', label: 'Торговые счета' },
      ],
    },
    {
      label: 'Записи',
      icon: <NotebookPen />,
      pages: [
        { to: '/notes', label: 'Заметки' },
        { to: '/cards', label: 'Карточки дня' },
      ],
    },
  ],
}

/** Есть в обоих разделах. */
export const PLANNER: NavGroup = {
  label: 'Привычки',
  icon: <ListChecks />,
  pages: [{ to: '/planner', label: 'Привычки' }],
}

/** Открывается по персонажу внизу меню. */
export const ACCOUNT: NavGroup = {
  label: 'Профиль',
  icon: null,
  pages: [
    { to: '/profile', label: 'Профиль' },
    { to: '/settings', label: 'Настройки' },
    { to: '/fin/settings', label: 'Настройки финансов' },
    { to: '/import', label: 'Импорт и экспорт' },
  ],
}

const inside = (path: string, to: string) =>
  to === '/' ? path === '/' : path === to || path.startsWith(`${to}/`)

/** Раздел и пункт меню открытой страницы. Общие страницы раздела не имеют. */
export function locate(path: string): { section: Section | null; group: NavGroup | null } {
  for (const section of ['money', 'trade'] as const)
    for (const group of NAV[section])
      if (group.pages.some((p) => inside(path, p.to))) return { section, group }
  for (const group of [PLANNER, ACCOUNT])
    if (group.pages.some((p) => inside(path, p.to))) return { section: null, group }
  return { section: null, group: null }
}
