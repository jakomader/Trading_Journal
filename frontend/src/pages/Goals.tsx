import { useQuery } from '@tanstack/react-query'
import { useMemo } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api'
import { axisStyle, baseOption, ChartCard, EChart, useChartTokens } from '../charts/EChart'
import { Loading, Stat } from '../components/ui'
import { fmtShort, GOAL_RU, money, pct } from '../format'
import { useApp, useCurrentAccount } from '../store'
import type { Currency, GoalState } from '../types'

interface Goals {
  currency: Currency
  combined: boolean
  goal_week: number
  goal_year: number
  implied_year_from_week: number
  implied_week_from_year: number
  year: { year: number; start_balance: number; target_balance: number; actual_balance: number; remaining: number; return: number;
    progress_balance: number; progress_return: number; status: GoalState; trades: number }
  week: { label: string; start_balance: number; pnl: number; return: number; goal_return: number; progress_return: number; status: GoalState; trades: number }
  last_journal_week: { label: string; return: number; goal_progress: number; goal_status: GoalState } | null
  weeks_above_goal_pct: number
  weeks_above_weekly_target_pct: number
  avg_week_return: number
  weeks: { label: string; start: string; return: number; goal_return: number; end_balance: number; goal_balance: number; goal_status: GoalState }[]
}

const goalCls = (s: GoalState) => (s === 'above' ? 'badge-pos' : s === 'near' ? 'badge-warn' : 'badge-neg')

export default function GoalsPage() {
  const acc = useCurrentAccount()
  const { currency } = useApp()
  const t = useChartTokens()
  const q = useQuery({ queryKey: ['goals', acc?.id ?? null, currency], queryFn: () => api.get<Goals>('/api/goals', { account_id: acc?.id, currency: currency ?? undefined }) })
  const g = q.data
  const ccy = g?.currency ?? 'RUB'

  const balanceOpt = useMemo(() => {
    if (!g) return null
    const base = baseOption(t)
    return {
      ...base,
      tooltip: { ...base.tooltip, trigger: 'axis' as const, valueFormatter: (v: unknown) => money(Number(v), ccy) },
      xAxis: { type: 'category' as const, data: g.weeks.map((w) => fmtShort(w.start)), ...axisStyle(t), splitLine: { show: false } },
      yAxis: { type: 'value' as const, scale: true, ...axisStyle(t), axisLabel: { color: t.muted, fontSize: 11, formatter: (v: number) => `${Math.round(v / 1000)}k` } },
      series: [
        { type: 'line' as const, name: 'Факт', showSymbol: false, lineStyle: { width: 2, color: t.series[0] }, data: g.weeks.map((w) => w.end_balance) },
        { type: 'line' as const, name: 'Цель', showSymbol: false, lineStyle: { width: 2, color: t.series[1] }, data: g.weeks.map((w) => w.goal_balance) },
      ],
    }
  }, [g, t, ccy])

  if (!g) return <Loading />
  return (
    <>
      <div className="page-head">
        <h1>Цели</h1>
        <span className="sub">{acc ? acc.name : 'Все счета'} · цели задаются в настройках счёта</span>
        {acc && <div className="actions"><Link className="btn" to="/portfolio">Изменить цели</Link></div>}
      </div>
      {g.combined && <div className="warn-box" style={{ marginBottom: 16 }}>Сводный режим: цели взяты по умолчанию. Для точных целей выберите счёт.</div>}
      <div className="grid grid-2">
        <div className="card">
          <div className="card-head"><h3>Годовая цель — {g.year.year}</h3><span className={`badge ${goalCls(g.year.status)}`} style={{ marginLeft: 'auto' }}>{GOAL_RU[g.year.status]}</span></div>
          <div className="row" style={{ alignItems: 'baseline', gap: 12 }}>
            <div style={{ fontSize: 30, fontWeight: 800 }} className={g.year.return >= 0 ? 'pos' : 'neg'}>{pct(g.year.return, 2, true)}</div>
            <div className="muted">из {pct(g.goal_year, 0)} цели</div>
          </div>
          <div className="progress" style={{ margin: '12px 0' }}><span style={{ width: `${Math.max(0, Math.min(1, g.year.progress_return)) * 100}%` }} /></div>
          <div className="kv">
            <span>Прогресс по доходности</span><span>{pct(g.year.progress_return, 1)}</span>
            <span>Выполнение (как в Excel: баланс / целевой баланс)</span><span>{pct(g.year.progress_balance, 1)}</span>
            <span>Баланс на начало года</span><span>{money(g.year.start_balance, ccy)}</span>
            <span>Целевой баланс на конец года</span><span>{money(g.year.target_balance, ccy)}</span>
            <span>Факт. баланс сейчас</span><span>{money(g.year.actual_balance, ccy)}</span>
            <span>Осталось до цели</span><span>{money(g.year.remaining, ccy)}</span>
            <span>→ подразумевает недельную</span><span>{pct(g.implied_week_from_year, 3)}</span>
          </div>
        </div>
        <div className="card">
          <div className="card-head"><h3>Недельная цель — {g.week.label}</h3><span className={`badge ${goalCls(g.week.status)}`} style={{ marginLeft: 'auto' }}>{GOAL_RU[g.week.status]}</span></div>
          <div className="row" style={{ alignItems: 'baseline', gap: 12 }}>
            <div style={{ fontSize: 30, fontWeight: 800 }} className={g.week.return >= 0 ? 'pos' : 'neg'}>{pct(g.week.return, 2, true)}</div>
            <div className="muted">из {pct(g.goal_week, 1)} цели · {g.week.trades} сделок</div>
          </div>
          <div className="progress" style={{ margin: '12px 0' }}><span style={{ width: `${Math.max(0, Math.min(1, g.week.progress_return)) * 100}%` }} /></div>
          <div className="kv">
            <span>Прогресс</span><span>{pct(g.week.progress_return, 1)}</span>
            <span>P&L недели</span><span className={g.week.pnl >= 0 ? 'pos' : 'neg'}>{money(g.week.pnl, ccy, { sign: true })}</span>
            <span>Баланс на начало недели</span><span>{money(g.week.start_balance, ccy)}</span>
            <span>→ подразумевает годовую</span><span>{pct(g.implied_year_from_week, 1)}</span>
            {g.last_journal_week && <><span>Последняя неделя журнала ({g.last_journal_week.label})</span><span>{pct(g.last_journal_week.return, 2, true)}</span></>}
          </div>
        </div>
      </div>
      <div className="stats-grid" style={{ margin: '16px 0' }}>
        <Stat label="Недель выше траектории цели" value={pct(g.weeks_above_goal_pct, 0)} foot="баланс ≥ целевого баланса (Excel)" />
        <Stat label="Недель с доходностью ≥ цели" value={pct(g.weeks_above_weekly_target_pct, 0)} />
        <Stat label="Средняя доходность в неделю" value={pct(g.avg_week_return, 2, true)} cls={g.avg_week_return >= 0 ? 'pos' : 'neg'} />
        <Stat label="Недель в журнале" value={g.weeks.length} />
      </div>
      {balanceOpt && g.weeks.length > 0 && (
        <ChartCard title="Баланс: факт vs траектория цели" hint={ccy} legend={[{ label: 'Факт', color: t.series[0] }, { label: 'Цель', color: t.series[1] }]}
          table={{ columns: ['Неделя', 'Факт', 'Цель', 'Статус'], rows: g.weeks.map((w) => [w.label, money(w.end_balance, ccy), money(w.goal_balance, ccy), GOAL_RU[w.goal_status]]) }}>
          <EChart option={balanceOpt} height={300} ariaLabel="Факт против цели" />
        </ChartCard>
      )}
    </>
  )
}
