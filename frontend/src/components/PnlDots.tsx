import { useQuery } from '@tanstack/react-query'
import type { CustomSeriesRenderItemAPI, CustomSeriesRenderItemParams, CustomSeriesRenderItemReturn } from 'echarts'
import { useMemo, useState } from 'react'
import { api } from '../api'
import { axisStyle, baseOption, EChart, useChartTokens } from '../charts/EChart'
import { money, num, pct } from '../format'
import { useScopeParams } from '../store'
import type { Currency, PeriodRow } from '../types'

const KINDS = [
  { k: 'day', l: 'День', n: 30 },
  { k: 'week', l: 'Неделя', n: 26 },
  { k: 'month', l: 'Месяц', n: 12 },
] as const
type Kind = (typeof KINDS)[number]['k']

const STEP = 6 // шаг точек, px
const DOT = 1.6 // радиус точки, px

/** График P&L: доходность периода столбцами из точек (растут от нуля, ярче к вершине). */
export default function PnlDots() {
  const params = useScopeParams()
  const t = useChartTokens()
  const [kind, setKind] = useState<Kind>('week')
  const q = useQuery({
    queryKey: ['periods', kind, params],
    queryFn: () => api.get<{ currency: Currency; items: PeriodRow[] }>(`/api/stats/periods/${kind}`, params),
  })
  const ccy = q.data?.currency ?? 'RUB'
  const rows = useMemo(() => {
    const n = KINDS.find((x) => x.k === kind)!.n
    return [...(q.data?.items ?? [])].reverse().slice(-n)
  }, [q.data, kind])

  const option = useMemo(() => {
    const renderItem = (_p: CustomSeriesRenderItemParams, a: CustomSeriesRenderItemAPI): CustomSeriesRenderItemReturn => {
      const i = a.value(0) as number
      const v = a.value(1) as number
      const [x, y0] = a.coord([i, 0])
      const y1 = a.coord([i, v])[1]
      const width = (a.size?.([1, 0]) as number[])[0] * 0.56
      const cols = Math.max(1, Math.floor(width / STEP))
      const h = Math.abs(y1 - y0)
      const rowsN = Math.max(v === 0 ? 0 : 1, Math.floor(h / STEP))
      const dir = v >= 0 ? -1 : 1
      const color = v >= 0 ? t.pos : t.neg
      const left = x - ((cols - 1) * STEP) / 2
      const children = []
      for (let r = 0; r < rowsN; r++) {
        const y = y0 + dir * (STEP / 2 + r * STEP)
        const fade = rowsN > 1 ? 0.28 + 0.72 * (r / (rowsN - 1)) : 1 // у нуля бледнее, к вершине ярче
        for (let c = 0; c < cols; c++) {
          children.push({ type: 'circle' as const, shape: { cx: left + c * STEP, cy: y, r: DOT }, style: { fill: color, opacity: fade } })
        }
      }
      return { type: 'group', children }
    }
    return {
      ...baseOption(t),
      grid: { left: 8, right: 12, top: 16, bottom: 4, containLabel: true },
      tooltip: {
        ...baseOption(t).tooltip, trigger: 'axis' as const, axisPointer: { type: 'shadow' as const, shadowStyle: { color: 'rgba(127,127,127,.08)' } },
        formatter: (ps: unknown) => {
          const p = (ps as { dataIndex: number }[])[0]
          const r = rows[p.dataIndex]
          return r ? `<b>${r.label}</b><br/>${pct(r.return, 2, true)} · ${money(r.pnl, ccy, { sign: true })}<br/>${r.trades} сделок · win rate ${pct(r.win_rate, 0)}` : ''
        },
      },
      xAxis: { type: 'category' as const, data: rows.map((r) => r.label), ...axisStyle(t), splitLine: { show: false },
        axisLabel: { color: t.muted, fontSize: 11, hideOverlap: true } },
      yAxis: { type: 'value' as const, ...axisStyle(t), axisLabel: { color: t.muted, fontSize: 11, formatter: (v: number) => `${v > 0 ? '+' : ''}${num(v, 0)}%` } },
      series: [{ type: 'custom' as const, renderItem, encode: { x: 0, y: 1 }, clip: true,
        data: rows.map((r, i) => [i, +(r.return * 100).toFixed(3)]) }],
    }
  }, [rows, t, ccy])

  const total = rows.reduce((a, r) => a + r.pnl, 0)
  return (
    <div className={`card ${q.isFetching ? 'loading-fade' : ''}`}>
      <div className="card-head">
        <h3>График P&L</h3>
        <span className="hint">доходность за {kind === 'day' ? 'день' : kind === 'week' ? 'неделю' : 'месяц'} · последние {rows.length} · итого{' '}
          <b className={total >= 0 ? 'pos' : 'neg'}>{money(total, ccy, { sign: true, int: true })}</b></span>
        <div className="right seg">
          {KINDS.map((x) => <button key={x.k} className={kind === x.k ? 'on' : ''} onClick={() => setKind(x.k)}>{x.l}</button>)}
        </div>
      </div>
      {rows.length ? <EChart option={option} height={280} ariaLabel="Доходность по периодам" /> : <div className="muted small">Нет закрытых сделок</div>}
    </div>
  )
}
