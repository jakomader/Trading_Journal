import { useQuery } from '@tanstack/react-query'
import dayjs from 'dayjs'
import type { EChartsOption } from 'echarts'
import { useMemo } from 'react'
import { api } from '../api'
import { axisStyle, baseOption, EChart, useChartTokens } from '../charts/EChart'
import { fmtDuration, money, num, rMult } from '../format'
import type { RStatsResp, Trade } from '../types'

/** Ось R: полоса риска до стопа, бар результата, цель, лучшая и худшая цена, штрихи - остальные сделки счёта. */
function ResultAxis({ trade, others }: { trade: Trade; others: number[] }) {
  const tokens = useChartTokens()
  const r = trade.calc?.r ?? 0
  const dist =
    trade.entry_price != null && trade.stop_loss != null
      ? Math.abs(trade.entry_price - trade.stop_loss)
      : null
  const best = dist && trade.mfe != null ? trade.mfe / dist : null
  const worst = dist && trade.mae != null ? -trade.mae / dist : null
  const target = trade.planned_rr
  const lo = Math.min(-1.3, r, worst ?? 0, ...others) - 0.2
  const hi = Math.max(1, r, best ?? 0, target ?? 0, ...others) + 0.3
  const W = 900,
    X = (v: number) => 24 + ((v - lo) / (hi - lo)) * (W - 48)
  const ticks = []
  for (let v = Math.ceil(lo); v <= Math.floor(hi); v++) ticks.push(v)
  const rank = [...others, r].sort((a, b) => b - a).indexOf(r) + 1
  // подписи отметок - внизу в две строки, без наложений
  const marks: { x: number; text: string; color: string }[] = [
    { x: X(-1), text: 'стоп', color: tokens.neg },
  ]
  if (target != null) marks.push({ x: X(target), text: 'цель', color: tokens.accent })
  if (worst != null && worst < 0) marks.push({ x: X(worst), text: 'худшая', color: tokens.warn })
  if (best != null) marks.push({ x: X(best), text: 'лучшая', color: tokens.pos })
  const placed: { x: number; y: number; text: string; color: string }[] = []
  for (const m of marks) {
    const y = placed.some((p) => p.y === 110 && Math.abs(p.x - m.x) < 52) ? 128 : 110
    placed.push({ ...m, y })
  }
  return (
    <div>
      <div className="row small" style={{ justifyContent: 'space-between' }}>
        <b className="muted" style={{ letterSpacing: '.05em' }}>
          РЕЗУЛЬТАТ ПРОТИВ РИСКА
        </b>
        <span className="muted">
          {others.length ? `${rank}-я из ${others.length + 1} по R на счёте` : ''}
        </span>
      </div>
      <svg
        viewBox={`0 0 ${W} 136`}
        width="100%"
        className="passport-axis"
        role="img"
        aria-label={`Результат ${rMult(r)} против риска`}
      >
        <rect x={X(-1)} y={34} width={X(0) - X(-1)} height={36} fill={tokens.neg} opacity={0.12} />
        <line x1={X(-1)} x2={X(-1)} y1={30} y2={74} stroke={tokens.neg} strokeDasharray="4 3" />
        <line x1={X(0)} x2={X(0)} y1={30} y2={74} stroke={tokens.axis} />
        {others.map((v, i) => (
          <line
            key={i}
            x1={X(v)}
            x2={X(v)}
            y1={58}
            y2={72}
            stroke={v >= 0 ? tokens.pos : tokens.neg}
            opacity={0.45}
            strokeWidth={2}
          />
        ))}
        <rect
          x={Math.min(X(0), X(r))}
          y={38}
          width={Math.max(3, Math.abs(X(r) - X(0)))}
          height={16}
          rx={3}
          fill={r >= 0 ? tokens.pos : tokens.neg}
        />
        <text
          x={X(r)}
          y={22}
          textAnchor="middle"
          style={{ fill: r >= 0 ? tokens.pos : tokens.neg, fontSize: 18, fontWeight: 800 }}
        >
          {rMult(r)}
        </text>
        {ticks.map((v) => (
          <text key={v} x={X(v)} y={90} textAnchor="middle" style={{ fontSize: 13 }}>
            {v > 0 ? `+${v}` : v}
          </text>
        ))}
        {target != null && (
          <line
            x1={X(target)}
            x2={X(target)}
            y1={30}
            y2={74}
            stroke={tokens.accent}
            strokeDasharray="3 3"
            strokeWidth={2}
          />
        )}
        {best != null && (
          <line x1={X(best)} x2={X(best)} y1={34} y2={74} stroke={tokens.pos} strokeWidth={2} />
        )}
        {worst != null && worst < 0 && (
          <line x1={X(worst)} x2={X(worst)} y1={34} y2={74} stroke={tokens.warn} strokeWidth={2} />
        )}
        {placed.map((m) => (
          <text
            key={m.text}
            x={m.x}
            y={m.y}
            textAnchor="middle"
            style={{ fill: m.color, fontSize: 12 }}
          >
            {m.text}
          </text>
        ))}
      </svg>
      <div className="small muted">
        Красная полоса — риск, под который считался объём; штрихи — остальные закрытые сделки счёта.
        {best != null &&
          ` Лучшая цена ${rMult(best)}${r < best ? `, отдали ${num(best - r, 2)}R от лучшего` : ''}.`}
      </div>
    </div>
  )
}

/** Время в рынке: вход → стоп в безубыток → выход, и сколько из этого позиция была под риском. */
function TimeInMarket({ trade }: { trade: Trade }) {
  const entry = dayjs(trade.entry_at)
  const exit = trade.exit_at ? dayjs(trade.exit_at) : dayjs()
  const breakeven = trade.breakeven_at ? dayjs(trade.breakeven_at) : null
  const total = Math.max(exit.diff(entry, 'minute'), 1)
  const atRisk =
    breakeven && breakeven.isBefore(exit) ? Math.max(breakeven.diff(entry, 'minute'), 0) : total
  const pos = (d: dayjs.Dayjs) =>
    `${Math.min(100, Math.max(0, (d.diff(entry, 'minute') / total) * 100))}%`
  return (
    <div>
      <div className="row small">
        <b className="muted" style={{ letterSpacing: '.05em' }}>
          ВРЕМЯ В РЫНКЕ
        </b>
        <span className="muted">
          {fmtDuration(total)} в рынке{breakeven ? `, под риском ${fmtDuration(atRisk)}` : ''}
          {trade.exit_at ? '' : ' · позиция открыта'}
        </span>
      </div>
      <div className="timeline">
        <div
          className="tl-line"
          style={{
            background: breakeven
              ? `linear-gradient(90deg, var(--neg) 0 ${pos(breakeven)}, var(--warn) ${pos(breakeven)} 100%)`
              : 'var(--neg)',
            opacity: 0.6,
          }}
        />
        <span className="tl-lb" style={{ left: '0%', transform: 'none' }}>
          вход
        </span>
        <span className="tl-pt" style={{ left: '0%' }} />
        <span className="tl-dt" style={{ left: '0%', transform: 'none' }}>
          {entry.format('DD.MM HH:mm')}
        </span>
        {breakeven && breakeven.isBefore(exit) && (
          <>
            <span className="tl-lb" style={{ left: pos(breakeven) }}>
              стоп в безубытке
            </span>
            <span className="tl-pt" style={{ left: pos(breakeven), borderColor: 'var(--warn)' }} />
            <span className="tl-dt" style={{ left: pos(breakeven) }}>
              {breakeven.format('DD.MM HH:mm')}
            </span>
          </>
        )}
        <span className="tl-lb" style={{ left: '100%', transform: 'translateX(-100%)' }}>
          {trade.exit_at ? 'выход' : 'сейчас'}
        </span>
        <span
          className="tl-pt"
          style={{ left: '100%', borderColor: trade.exit_at ? 'var(--pos)' : 'var(--accent)' }}
        />
        <span className="tl-dt" style={{ left: '100%', transform: 'translateX(-100%)' }}>
          {exit.format('DD.MM HH:mm')}
        </span>
      </div>
    </div>
  )
}

/** Сделка на кривой счёта: баланс по сделкам, отметки входа и выхода. */
function OnAccount({ trade }: { trade: Trade }) {
  const tokens = useChartTokens()
  const query = useQuery({
    queryKey: ['charts', 'account', trade.account_id],
    queryFn: () =>
      api.get<{
        equity: { trade_id: number; at: string; balance: number }[]
        start_balance: number
        currency: string
      }>('/api/charts', { account_id: trade.account_id }),
  })
  const equity = query.data?.equity ?? []
  const option = useMemo(() => {
    const index = equity.findIndex((p) => p.trade_id === trade.id)
    const data = equity.map((p) => [p.at, p.balance])
    return {
      ...baseOption(tokens),
      grid: { left: 8, right: 16, top: 18, bottom: 4, containLabel: true },
      tooltip: {
        ...baseOption(tokens).tooltip,
        trigger: 'axis' as const,
        valueFormatter: (v: unknown) => money(Number(v), trade.account?.base_currency ?? 'RUB'),
      },
      xAxis: {
        type: 'time' as const,
        ...axisStyle(tokens),
        splitLine: { show: false },
        axisLabel: {
          color: tokens.muted,
          fontSize: 10,
          hideOverlap: true,
          formatter: (v: number) => dayjs(v).format('MMM'),
        },
      },
      yAxis: {
        type: 'value' as const,
        scale: true,
        ...axisStyle(tokens),
        axisLabel: {
          color: tokens.muted,
          fontSize: 10,
          formatter: (v: number) => num(v / 1000, 0) + 'k',
        },
      },
      series: [
        {
          type: 'line' as const,
          data,
          showSymbol: false,
          lineStyle: { width: 2, color: tokens.accent },
          markLine:
            index < 0
              ? undefined
              : {
                  silent: true,
                  symbol: 'none',
                  label: { color: tokens.muted, fontSize: 10 },
                  data:
                    !trade.exit_at ||
                    dayjs(trade.exit_at).diff(trade.entry_at, 'day') <
                      Math.max(
                        2,
                        dayjs(equity[equity.length - 1].at).diff(equity[0].at, 'day') / 40,
                      )
                      ? [
                          {
                            xAxis: trade.entry_at,
                            label: { formatter: trade.exit_at ? 'сделка' : 'вход' },
                            lineStyle: { color: tokens.text2, type: 'dashed' as const },
                          },
                        ]
                      : [
                          {
                            xAxis: trade.entry_at,
                            label: { formatter: 'вход' },
                            lineStyle: { color: tokens.text2, type: 'dashed' as const },
                          },
                          {
                            xAxis: trade.exit_at,
                            label: { formatter: 'выход' },
                            lineStyle: { color: tokens.pos, type: 'dashed' as const },
                          },
                        ],
                },
          markPoint:
            index < 0
              ? undefined
              : {
                  symbol: 'circle',
                  symbolSize: 9,
                  itemStyle: { color: (trade.calc?.r ?? 0) >= 0 ? tokens.pos : tokens.neg },
                  label: { show: false },
                  data: [{ coord: data[index] }],
                },
        },
      ],
    } as unknown as EChartsOption
  }, [equity, trade, tokens])
  if (equity.length < 2) return null
  return (
    <div>
      <div className="row small">
        <b className="muted" style={{ letterSpacing: '.05em' }}>
          НА СЧЁТЕ
        </b>
        {trade.calc && (
          <span className="muted">
            баланс {money(trade.calc.deposit_before, trade.account?.base_currency ?? 'RUB')} при
            входе
          </span>
        )}
      </div>
      <EChart option={option} height={190} ariaLabel="Сделка на кривой баланса счёта" />
    </div>
  )
}

/** Паспорт сделки: результат против риска, время в рынке, место на кривой счёта. */
export default function TradePassport({ trade }: { trade: Trade }) {
  const others = useQuery({
    queryKey: ['stats-r', 'account', trade.account_id],
    queryFn: () => api.get<RStatsResp>('/api/stats/r', { account_id: trade.account_id }),
    enabled: trade.status === 'closed',
  })
  const pts = (others.data?.distribution.points ?? [])
    .filter((p) => p.id !== trade.id)
    .map((p) => p.r)
  return (
    <div className="card">
      <div className="card-head">
        <h3>Паспорт сделки</h3>
      </div>
      <div className="stack" style={{ gap: 18 }}>
        {trade.status === 'closed' && trade.calc && <ResultAxis trade={trade} others={pts} />}
        <div className="grid grid-2" style={{ gap: 22, alignItems: 'start' }}>
          <TimeInMarket trade={trade} />
          <OnAccount trade={trade} />
        </div>
      </div>
    </div>
  )
}
