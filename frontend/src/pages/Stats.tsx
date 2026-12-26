import { useQuery } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { api } from '../api'
import DisciplineStats from '../components/DisciplineStats'
import PnlCalendar from '../components/PnlCalendar'
import RStats from '../components/RStats'
import FiltersBar from '../components/FiltersBar'
import { Empty, GradeBadge, LimitBadge, Loading } from '../components/ui'
import {
  DIRECTION_RU,
  fmtDuration,
  GOAL_RU,
  money,
  num,
  pct,
  rMult,
  WEEKDAYS_FULL,
} from '../format'
import { EMPTY_FILTERS, useApp, useScopeParams } from '../store'
import type { Currency, GroupStats, PeriodRow } from '../types'

const PERIOD_TABS = [
  { k: 'day', l: 'День' },
  { k: 'week', l: 'Неделя' },
  { k: 'month', l: 'Месяц' },
  { k: 'quarter', l: 'Квартал' },
  { k: 'year', l: 'Год' },
]
const BREAKDOWN_TABS = [
  { k: 'grade', l: 'Оценки' },
  { k: 'setup', l: 'Сетапы' },
  { k: 'instrument', l: 'Инструменты' },
  { k: 'direction', l: 'Направления' },
  { k: 'weekday', l: 'Дни недели' },
  { k: 'hour', l: 'Часы входа' },
  { k: 'currency', l: 'Валюты' },
  { k: 'plan', l: 'Соблюдение плана' },
  { k: 'tag', l: 'Теги' },
  { k: 'timeframe', l: 'Таймфреймы' },
  { k: 'style', l: 'Стили' },
  { k: 'execution', l: 'Модели входа' },
  { k: 'account', l: 'Счета' },
]

function PeriodTable({ kind }: { kind: string }) {
  const params = useScopeParams()
  const { setFilters, filters } = useApp()
  const nav = useNavigate()
  const query = useQuery({
    queryKey: ['periods', kind, params],
    queryFn: () =>
      api.get<{ currency: Currency; items: PeriodRow[] }>(`/api/stats/periods/${kind}`, params),
  })
  if (!query.data) return <Loading />
  const ccy = query.data.currency
  const rows = query.data.items
  if (!rows.length) return <Empty>Нет данных за выбранный период</Empty>
  const hasLimit = rows.some((r) => r.limit_status !== undefined)
  const hasGoal = rows.some((r) => r.goal_balance !== undefined)
  const open = (row: PeriodRow) => {
    setFilters({ ...EMPTY_FILTERS, ...filters, date_from: row.start, date_to: row.end })
    nav('/trades')
  }
  return (
    <div
      className={`table-wrap ${query.isFetching ? 'loading-fade' : ''}`}
      style={{ maxHeight: 'calc(100vh - 260px)' }}
    >
      <table className="table">
        <thead>
          <tr>
            <th>Период</th>
            {kind === 'day' && <th>День</th>}
            <th className="r">Сделок</th>
            <th className="r">Приб.</th>
            <th className="r">Убыт.</th>
            <th className="r">Win rate</th>
            <th className="r">Баланс на начало</th>
            <th className="r">Баланс на конец</th>
            <th className="r">P&L</th>
            <th className="r">Доходность</th>
            <th className="r">Средний R</th>
            <th className="r">Лучшая</th>
            <th className="r">Худшая</th>
            {kind !== 'day' && <th className="r">PF</th>}
            <th className="r">Просадка</th>
            <th className="r">План</th>
            {hasLimit && (
              <>
                <th className="r">Лимит</th>
                <th>Статус лимита</th>
              </>
            )}
            {hasGoal && (
              <>
                <th className="r">Целевой баланс</th>
                <th className="r">Выполнение</th>
                <th>Цель</th>
              </>
            )}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr
              key={r.start}
              className={`clickable ${r.limit_status === 'stop' ? 'violation' : ''}`}
              onClick={() => open(r)}
              style={{ opacity: r.trades ? 1 : 0.55 }}
            >
              <td className="nowrap">
                <b>{r.label}</b>
              </td>
              {kind === 'day' && <td className="muted">{r.weekday}</td>}
              <td className="r num">{r.trades}</td>
              <td className="r num">{r.wins}</td>
              <td className="r num">{r.losses}</td>
              <td className="r num">{r.trades ? pct(r.win_rate, 1) : '—'}</td>
              <td className="r num">{money(r.start_balance, ccy)}</td>
              <td className="r num">{money(r.end_balance, ccy)}</td>
              <td className={`r num ${r.pnl > 0 ? 'pos' : r.pnl < 0 ? 'neg' : ''}`}>
                {money(r.pnl, ccy, { sign: true })}
              </td>
              <td className={`r num ${r.return > 0 ? 'pos' : r.return < 0 ? 'neg' : ''}`}>
                {pct(r.return, 2, true)}
              </td>
              <td className="r num">{r.trades ? rMult(r.avg_r) : '—'}</td>
              <td className={`r num ${(r.best_trade ?? 0) >= 0 ? 'pos' : 'neg'}`}>
                {r.best_trade === null ? '—' : money(r.best_trade, ccy)}
              </td>
              <td className={`r num ${(r.worst_trade ?? 0) >= 0 ? 'pos' : 'neg'}`}>
                {r.worst_trade === null ? '—' : money(r.worst_trade, ccy)}
              </td>
              {kind !== 'day' && (
                <td className="r num">
                  {r.profit_factor === null ? '—' : num(r.profit_factor, 2)}
                </td>
              )}
              <td className="r num">{r.max_drawdown === null ? '—' : pct(r.max_drawdown)}</td>
              <td className="r num">{r.trades ? pct(r.plan_followed_pct, 0) : '—'}</td>
              {hasLimit && (
                <>
                  <td className="r num">{r.limit !== undefined ? pct(r.limit, 1) : ''}</td>
                  <td>
                    <LimitBadge state={r.limit_status} />
                  </td>
                </>
              )}
              {hasGoal && (
                <>
                  <td className="r num">{money(r.goal_balance, ccy)}</td>
                  <td className="r num">{pct(r.goal_progress, 1)}</td>
                  <td>
                    {r.goal_status && (
                      <span
                        className={`badge ${r.goal_status === 'above' ? 'badge-pos' : r.goal_status === 'near' ? 'badge-warn' : 'badge-neg'}`}
                      >
                        {GOAL_RU[r.goal_status]}
                      </span>
                    )}
                  </td>
                </>
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function keyLabel(field: string, key: GroupStats['key']): ReactNode {
  if (field === 'grade')
    return key === '—' ? (
      <span className="muted">Без оценки</span>
    ) : (
      <GradeBadge grade={key as never} />
    )
  if (field === 'direction') return DIRECTION_RU[key as 'long'] ?? key
  if (field === 'weekday') return WEEKDAYS_FULL[Number(key)]
  if (field === 'hour') return `${String(key).padStart(2, '0')}:00`
  if (field === 'tag') return key === '—' ? <span className="muted">Без тегов</span> : `#${key}`
  if (key === '—') return <span className="muted">Не указано</span>
  return String(key)
}

function BreakdownTable({ field }: { field: string }) {
  const params = useScopeParams()
  const query = useQuery({
    queryKey: ['breakdown', field, params],
    queryFn: () =>
      api.get<{ currency: Currency; items: GroupStats[] }>(`/api/stats/breakdown/${field}`, params),
  })
  if (!query.data) return <Loading />
  const ccy = query.data.currency
  if (!query.data.items.length) return <Empty>Нет данных</Empty>
  const maxAbs = Math.max(...query.data.items.map((g) => Math.abs(g.pnl)), 1)
  return (
    <div className="table-wrap">
      <table className="table">
        <thead>
          <tr>
            <th>{BREAKDOWN_TABS.find((t) => t.k === field)?.l}</th>
            <th className="r">Сделок</th>
            <th className="r">Приб.</th>
            <th className="r">Убыт.</th>
            <th className="r">Win rate</th>
            <th className="r">Средний R</th>
            <th className="r">Сумма R</th>
            <th className="r">P&L</th>
            <th style={{ width: 160 }} />
            <th className="r">Средний P&L</th>
            <th className="r">PF</th>
            <th className="r">Ср. время</th>
            <th className="r">План</th>
          </tr>
        </thead>
        <tbody>
          {query.data.items.map((g) => (
            <tr key={String(g.key)}>
              <td>
                <b>{keyLabel(field, g.key)}</b>
              </td>
              <td className="r num">{g.trades}</td>
              <td className="r num">{g.wins}</td>
              <td className="r num">{g.losses}</td>
              <td className="r num">{pct(g.win_rate, 1)}</td>
              <td className={`r num ${g.avg_r >= 0 ? 'pos' : 'neg'}`}>{rMult(g.avg_r)}</td>
              <td className="r num">{rMult(g.total_r)}</td>
              <td className={`r num ${g.pnl >= 0 ? 'pos' : 'neg'}`}>
                {money(g.pnl, ccy, { sign: true })}
              </td>
              <td>
                <div className="meter" style={{ background: 'transparent' }}>
                  <span
                    style={{
                      width: `${(Math.abs(g.pnl) / maxAbs) * 100}%`,
                      background: g.pnl >= 0 ? 'var(--good)' : 'var(--critical)',
                    }}
                  />
                </div>
              </td>
              <td className="r num">{money(g.avg_pnl, ccy)}</td>
              <td className="r num">{g.profit_factor === null ? '—' : num(g.profit_factor, 2)}</td>
              <td className="r num">{fmtDuration(g.avg_duration_min)}</td>
              <td className="r num">{pct(g.plan_followed_pct, 0)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export default function Stats() {
  const [searchParams, setSearchParams] = useSearchParams()
  const tab = searchParams.get('tab') ?? 'day'
  const isPeriod = PERIOD_TABS.some((t) => t.k === tab)
  return (
    <>
      <div className="page-head">
        <h1>Статистика</h1>
        <span className="sub">нажмите на период, чтобы увидеть его сделки</span>
      </div>
      <FiltersBar />
      <div className="tabs">
        {PERIOD_TABS.map((t) => (
          <button
            key={t.k}
            className={tab === t.k ? 'on' : ''}
            onClick={() => setSearchParams({ tab: t.k })}
          >
            {t.l}
          </button>
        ))}
        <span style={{ width: 16 }} />
        <button className={tab === 'r' ? 'on' : ''} onClick={() => setSearchParams({ tab: 'r' })}>
          Статистика R
        </button>
        <button
          className={tab === 'calendar' ? 'on' : ''}
          onClick={() => setSearchParams({ tab: 'calendar' })}
        >
          Календарь
        </button>
        <button
          className={tab === 'discipline' ? 'on' : ''}
          onClick={() => setSearchParams({ tab: 'discipline' })}
        >
          Дисциплина
        </button>
        <span style={{ width: 16 }} />
        {BREAKDOWN_TABS.map((t) => (
          <button
            key={t.k}
            className={tab === t.k ? 'on' : ''}
            onClick={() => setSearchParams({ tab: t.k })}
          >
            {t.l}
          </button>
        ))}
      </div>
      {tab === 'r' ? (
        <RStats />
      ) : tab === 'calendar' ? (
        <PnlCalendar />
      ) : tab === 'discipline' ? (
        <DisciplineStats />
      ) : (
        <div className="card" style={{ padding: 0 }}>
          {isPeriod ? <PeriodTable kind={tab} /> : <BreakdownTable field={tab} />}
        </div>
      )}
    </>
  )
}
