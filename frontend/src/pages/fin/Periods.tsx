import { useQuery } from '@tanstack/react-query'
import { Fragment, useEffect, useMemo, useState } from 'react'
import { api } from '../../api'
import { axisStyle, baseOption, ChartCard, EChart, useChartTokens } from '../../charts/EChart'
import { Empty, Loading, Stat } from '../../components/ui'
import { parseNum, PERIOD_RU, useRefreshFin } from '../../finStore'
import type { PeriodKind, PeriodRow, PeriodsResp } from '../../finTypes'
import { GOAL_RU, money, num, pct } from '../../format'
import { useToast } from '../../store'

function GoalInput({ row, onSave }: { row: PeriodRow; onSave: (v: number | null) => void }) {
  const [text, setText] = useState(row.goal === null ? '' : String(row.goal))
  useEffect(() => setText(row.goal === null ? '' : String(row.goal)), [row.goal])
  return (
    <input
      className="inline-num"
      style={{
        fontWeight: row.goal_custom ? 800 : 400,
        color: row.goal_custom ? 'var(--accent)' : undefined,
      }}
      inputMode="decimal"
      value={text}
      title={
        row.goal_custom
          ? 'Своя цель периода (пусто — вернуть по умолчанию)'
          : 'Цель по умолчанию — измените, чтобы задать свою'
      }
      onChange={(e) => setText(e.target.value)}
      onClick={(e) => e.stopPropagation()}
      onBlur={() => {
        const parsed = text.trim() === '' ? null : parseNum(text)
        if (parsed !== row.goal || (parsed === null && row.goal_custom)) onSave(parsed)
      }}
      onKeyDown={(e) => e.key === 'Enter' && (e.target as HTMLInputElement).blur()}
    />
  )
}

const statusBadge = (s?: PeriodRow['goal_status']) =>
  !s ? null : (
    <span
      className={`badge nowrap ${s === 'above' ? 'badge-pos' : s === 'near' ? 'badge-warn' : 'badge-neg'}`}
    >
      {s === 'above' ? '✓' : s === 'near' ? '≈' : '↓'} {GOAL_RU[s]}
    </span>
  )

export default function Periods() {
  const [kind, setKind] = useState<PeriodKind>('month')
  const [open, setOpen] = useState<string | null>(null)
  const query = useQuery({
    queryKey: ['fin', 'periods', kind],
    queryFn: () => api.get<PeriodsResp>(`/api/fin/periods/${kind}`),
  })
  const refresh = useRefreshFin()
  const toast = useToast()
  const tokens = useChartTokens()
  const data = query.data
  const rows = data?.items ?? []
  const chronological = useMemo(
    () => [...rows].reverse().slice(-(kind === 'week' ? 26 : 24)),
    [rows, kind],
  )
  const option = useMemo(
    () => ({
      ...baseOption(tokens),
      tooltip: {
        ...baseOption(tokens).tooltip,
        trigger: 'axis' as const,
        valueFormatter: (v: unknown) => money(Number(v)),
      },
      xAxis: {
        type: 'category' as const,
        data: chronological.map((r) => r.label),
        ...axisStyle(tokens),
        splitLine: { show: false },
      },
      yAxis: {
        type: 'value' as const,
        ...axisStyle(tokens),
        axisLabel: {
          color: tokens.muted,
          fontSize: 11,
          formatter: (v: number) => num(v / 1000, 0) + 'k',
        },
      },
      series: [
        {
          type: 'bar' as const,
          name: 'Итог периода',
          data: chronological.map((r) => ({
            value: Math.round(r.result),
            itemStyle: {
              color: r.result >= 0 ? tokens.series[0] : tokens.series[1],
              borderRadius: 0,
            },
          })),
        },
        {
          type: 'line' as const,
          name: 'Целевые сбережения',
          data: chronological.map((r) => r.goal),
          step: 'middle' as const,
          showSymbol: false,
          lineStyle: { width: 2, color: tokens.text2, type: 'dashed' as const },
        },
      ],
    }),
    [chronological, tokens],
  )
  const saveGoal = async (row: PeriodRow, target: number | null) => {
    try {
      await api.put('/api/fin/goals', { kind, start: row.start, target })
      refresh()
    } catch (err) {
      toast('error', (err as Error).message)
    }
  }
  const cur = rows[0]
  return (
    <>
      <div className="page-head">
        <h1>Периоды и цели</h1>
        <span className="sub">
          как листы «Неделя / Квартал / Год» книги: доходы − расходы + трейдинг = итог
        </span>
      </div>
      <div className="tabs">
        {(Object.keys(PERIOD_RU) as PeriodKind[]).map((k) => (
          <button key={k} className={kind === k ? 'on' : ''} onClick={() => setKind(k)}>
            {PERIOD_RU[k]}
          </button>
        ))}
      </div>
      {!data ? (
        <Loading />
      ) : rows.length === 0 ? (
        <Empty>Нет данных — добавьте кошелёк и операции.</Empty>
      ) : (
        <div className="stack">
          <div className="stats-grid">
            <Stat
              big
              label={`Текущий период · ${cur.label}`}
              value={money(cur.result, 'RUB', { sign: true })}
              cls={cur.result >= 0 ? 'pos' : 'neg'}
              foot={`цель ${money(cur.goal)} · ${cur.goal ? pct(cur.result / cur.goal, 0) : '—'}`}
            />
            <Stat
              big
              label="Цель по умолчанию"
              value={money(data.goal_default)}
              foot="меняется в «Настройках финансов»"
            />
            <Stat
              big
              label="Периодов с выполненной целью"
              value={`${data.goals_done} из ${data.goals_total}`}
              foot={data.goals_total ? pct(data.goals_done / data.goals_total, 0) : undefined}
            />
            <Stat
              big
              label="Средний итог"
              value={money(rows.reduce((a, r) => a + r.result, 0) / rows.length)}
            />
          </div>
          <ChartCard
            title="Итог периода и цель"
            hint={`последние ${chronological.length}`}
            legend={[
              { label: 'Итог периода', color: tokens.series[0] },
              { label: 'Целевые сбережения', color: tokens.text2 },
            ]}
          >
            <EChart option={option} height={240} ariaLabel="Итог периода и цель" />
          </ChartCard>
          <div className="card" style={{ padding: 0 }}>
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>{PERIOD_RU[kind]}</th>
                    <th className="r">Доходы</th>
                    <th className="r">Расходы</th>
                    <th className="r">Трейдинг</th>
                    <th className="r">Итог</th>
                    <th className="r">Капитал на начало</th>
                    <th className="r">Капитал на конец</th>
                    <th className="r">Доходность</th>
                    <th className="r">Норма сбер.</th>
                    <th className="r">Цель, ₽</th>
                    <th className="r">Выполнение</th>
                    <th>Статус</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r) => (
                    <Fragment key={r.start}>
                      <tr
                        className="clickable"
                        onClick={() => setOpen(open === r.start ? null : r.start)}
                      >
                        <td className="nowrap">
                          <b>{r.label}</b>
                        </td>
                        <td className="r num pos">
                          {r.income_total ? money(r.income_total, 'RUB', { int: true }) : '—'}
                        </td>
                        <td className="r num">
                          {r.expense_total ? money(r.expense_total, 'RUB', { int: true }) : '—'}
                        </td>
                        <td className={`r num ${r.trading >= 0 ? 'pos' : 'neg'}`}>
                          {r.trading ? money(r.trading, 'RUB', { sign: true, int: true }) : '—'}
                        </td>
                        <td className={`r num ${r.result >= 0 ? 'pos' : 'neg'}`}>
                          <b>{money(r.result, 'RUB', { sign: true, int: true })}</b>
                        </td>
                        <td className="r num">
                          {money(r.start_capital, 'RUB', { int: true })}
                          {Math.abs(r.opening) >= 1 && (
                            <div
                              className="small muted"
                              title="Начальные остатки кошельков и счетов, заведённых в этом периоде: это не сбережения периода"
                            >
                              вкл. новые {money(r.opening, 'RUB', { sign: true, int: true })}
                            </div>
                          )}
                        </td>
                        <td className="r num">
                          {money(r.end_capital, 'RUB', { int: true })}
                          {Math.abs(r.other_change) >= 1 && (
                            <div
                              className="small muted"
                              title="Курсовая переоценка, переоценка инвестиций и прочие изменения, не вошедшие в доходы и расходы"
                            >
                              прочее {money(r.other_change, 'RUB', { sign: true, int: true })}
                            </div>
                          )}
                        </td>
                        <td className={`r num ${r.return >= 0 ? 'pos' : 'neg'}`}>
                          {pct(r.return, 2, true)}
                        </td>
                        <td className="r num">{r.income_total ? pct(r.savings_rate, 0) : '—'}</td>
                        <td className="r">
                          <GoalInput row={r} onSave={(v) => saveGoal(r, v)} />
                        </td>
                        <td
                          className={`r num ${(r.goal_progress ?? 0) < 0 ? 'neg' : ''}`}
                          title={`Отложено ${money(r.result, 'RUB', { int: true })} из ${money(r.goal, 'RUB', { int: true })}`}
                        >
                          {pct(r.goal_progress, 1)}
                        </td>
                        <td>{statusBadge(r.goal_status)}</td>
                      </tr>
                      {open === r.start && (
                        <tr>
                          <td colSpan={12} style={{ background: 'var(--surface-2)' }}>
                            <div className="grid grid-3">
                              <div>
                                <b className="small">Доходы</b>
                                <div className="kv" style={{ marginTop: 6 }}>
                                  {Object.entries(r.income).map(([k, v]) => (
                                    <Fragment key={k}>
                                      <span>{k}</span>
                                      <span className="pos">{money(v)}</span>
                                    </Fragment>
                                  ))}
                                </div>
                                {!Object.keys(r.income).length && (
                                  <div className="small muted">нет</div>
                                )}
                              </div>
                              <div>
                                <b className="small">Расходы</b>
                                <div className="kv" style={{ marginTop: 6 }}>
                                  {Object.entries(r.expense)
                                    .sort((a, b) => b[1] - a[1])
                                    .map(([k, v]) => (
                                      <Fragment key={k}>
                                        <span>{k}</span>
                                        <span>{money(v)}</span>
                                      </Fragment>
                                    ))}
                                </div>
                                {!Object.keys(r.expense).length && (
                                  <div className="small muted">нет</div>
                                )}
                              </div>
                              <div>
                                <b className="small">Трейдинг по счетам</b>
                                <div className="kv" style={{ marginTop: 6 }}>
                                  {Object.entries(r.trading_by).map(([k, v]) => (
                                    <Fragment key={k}>
                                      <span>{k}</span>
                                      <span className={v >= 0 ? 'pos' : 'neg'}>
                                        {money(v, 'RUB', { sign: true })}
                                      </span>
                                    </Fragment>
                                  ))}
                                </div>
                                {!Object.keys(r.trading_by).length && (
                                  <div className="small muted">сделок нет</div>
                                )}
                              </div>
                            </div>
                          </td>
                        </tr>
                      )}
                    </Fragment>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
          <p className="small muted">
            Цель периода — сколько отложить за период. Выделенная цель — своя для этого периода,
            остальные — по умолчанию. Выполнение = итог периода (доходы − расходы + трейдинг) /
            цель: ничего не отложили — 0%, отложили больше цели — больше 100%. «Около цели» — от
            90%. Новые кошельки, курсовая переоценка и прочие изменения капитала на выполнение не
            влияют.
          </p>
        </div>
      )}
    </>
  )
}
