import dayjs from 'dayjs'
import { useMemo } from 'react'
import { useNavigate } from 'react-router-dom'
import { axisStyle, baseOption, EChart, useChartTokens } from '../charts/EChart'
import { num, pct, rMult } from '../format'
import type { RBar, RBucket, RDay, RDist } from '../types'

/** Сделка за сделкой: бар R каждой закрытой сделки, пунктир на −1R (стоп), линия - начало месяца. Клик открывает сделку. */
export function TradeBars({
  bars,
  height = 240,
  onPick,
}: {
  bars: RBar[]
  height?: number
  onPick?: (id: number) => void
}) {
  const tokens = useChartTokens()
  const nav = useNavigate()
  const option = useMemo(() => {
    const monthStarts = bars
      .map((b, i) =>
        i > 0 && dayjs(b.day).month() !== dayjs(bars[i - 1].day).month() ? i - 0.5 : null,
      )
      .filter((x) => x !== null)
    return {
      ...baseOption(tokens),
      grid: { left: 8, right: 34, top: 14, bottom: 8, containLabel: true },
      tooltip: {
        ...baseOption(tokens).tooltip,
        trigger: 'item' as const,
        formatter: (param: unknown) => {
          const b = bars[(param as { dataIndex: number }).dataIndex]
          return `${b.label}<br/><b>${rMult(b.r)}</b>`
        },
      },
      xAxis: {
        type: 'category' as const,
        data: bars.map((b) => dayjs(b.day).format('DD.MM')),
        ...axisStyle(tokens),
        splitLine: { show: false },
        axisLabel: { color: tokens.muted, fontSize: 10, hideOverlap: true },
      },
      yAxis: {
        type: 'value' as const,
        ...axisStyle(tokens),
        axisLabel: {
          color: tokens.muted,
          fontSize: 11,
          formatter: (v: number) => `${v > 0 ? '+' : ''}${v}`,
        },
      },
      series: [
        {
          type: 'bar' as const,
          barMaxWidth: 14,
          barCategoryGap: '30%',
          data: bars.map((b) => ({
            value: Math.abs(b.r) < 0.02 ? (b.r < 0 ? -0.03 : 0.03) : b.r,
            itemStyle: {
              color:
                b.outcome === 'win' ? tokens.pos : b.outcome === 'loss' ? tokens.neg : tokens.warn,
              borderRadius: 0,
            },
          })),
          markLine: {
            silent: true,
            symbol: 'none',
            label: { color: tokens.muted, fontSize: 10 },
            data: [
              {
                yAxis: -1,
                lineStyle: { color: tokens.neg, type: 'dashed' as const, opacity: 0.7 },
                label: { formatter: 'стоп' },
              },
              ...monthStarts.map((x) => ({
                xAxis: x as number,
                lineStyle: { color: tokens.axis, type: 'solid' as const },
                label: { show: false },
              })),
            ],
          },
        },
      ],
    }
  }, [bars, tokens])
  if (!bars.length) return <div className="muted small">Нет закрытых сделок</div>
  return (
    <EChart
      option={option}
      height={height}
      ariaLabel="Результат каждой сделки в R"
      onClick={(p) =>
        bars[p.dataIndex] &&
        (onPick ? onPick(bars[p.dataIndex].id) : nav(`/trades/${bars[p.dataIndex].id}`))
      }
    />
  )
}

/** Распределение R: каждая сделка - точка на оси R, одинаковые складываются столбиком; под осью - корзины. */
export function RDistribution({ dist, onPick }: { dist: RDist; onPick?: (id: number) => void }) {
  const tokens = useChartTokens()
  const nav = useNavigate()
  const { pts, max, lo, hi } = useMemo(() => {
    const stacks = new Map<number, number>()
    const pts = [...dist.points]
      .sort((a, b) => a.r - b.r)
      .map((p) => {
        const k = Math.round(p.r * 10) / 10
        const y = (stacks.get(k) ?? 0) + 1
        stacks.set(k, y)
        return { ...p, x: k, y }
      })
    const max = Math.max(3, ...pts.map((p) => p.y))
    const lo = Math.min(-1.5, ...pts.map((p) => p.x)) - 0.2
    const hi = Math.max(1, ...pts.map((p) => p.x)) + 0.3
    return { pts, max, lo, hi }
  }, [dist])
  const option = useMemo(
    () => ({
      ...baseOption(tokens),
      grid: { left: 8, right: 12, top: 10, bottom: 4, containLabel: true },
      tooltip: {
        ...baseOption(tokens).tooltip,
        trigger: 'item' as const,
        formatter: (param: unknown) => {
          const x = pts[(param as { dataIndex: number }).dataIndex]
          return `${x.label}<br/><b>${rMult(x.r)}</b>`
        },
      },
      xAxis: {
        type: 'value' as const,
        min: Math.floor(lo * 2) / 2,
        max: Math.ceil(hi * 2) / 2,
        interval: 1,
        ...axisStyle(tokens),
        axisLabel: {
          color: tokens.muted,
          fontSize: 11,
          formatter: (v: number) => `${v > 0 ? '+' : ''}${v}`,
        },
      },
      yAxis: { type: 'value' as const, show: false, min: 0, max: max + 1 },
      series: [
        {
          type: 'scatter' as const,
          symbolSize: 8,
          data: pts.map((p) => ({
            value: [p.x, p.y],
            itemStyle: {
              color:
                p.outcome === 'win' ? tokens.pos : p.outcome === 'loss' ? tokens.neg : tokens.warn,
              borderColor: tokens.surface,
              borderWidth: 1,
            },
          })),
          markLine: {
            silent: true,
            symbol: 'none',
            label: { color: tokens.muted, fontSize: 10 },
            data: [
              {
                xAxis: -1,
                lineStyle: { color: tokens.neg, type: 'dashed' as const },
                label: { formatter: 'стоп' },
              },
              {
                xAxis: -dist.stop_edge,
                lineStyle: { color: tokens.neg, type: 'dotted' as const, opacity: 0.6 },
                label: { formatter: 'за стопом' },
              },
            ],
          },
        },
      ],
    }),
    [pts, max, lo, hi, tokens, dist.stop_edge],
  )
  const table = (
    title: string,
    items: RBucket[],
    total: { count: number; sum_r: number },
    color: string,
  ) => (
    <div className="rd-table">
      <div className="rd-head">
        <b>{title}</b>
        <span className="muted">
          {total.count} · {rMult(total.sum_r)}
        </span>
      </div>
      {items.map((b) => (
        <div key={b.name} className="rd-row">
          <i className="dot" style={{ background: color, opacity: b.count ? 1 : 0.3 }} />
          <span className="grow">{b.name}</span>
          <span className="num">{b.count}</span>
          <span className="num muted">{pct(b.share, 0)}</span>
          <span className={`num ${b.sum_r > 0 ? 'pos' : b.sum_r < 0 ? 'neg' : 'muted'}`}>
            {b.count ? num(b.sum_r, 1) : '—'}
          </span>
        </div>
      ))}
    </div>
  )
  if (!dist.points.length) return <div className="muted small">Нет закрытых сделок</div>
  return (
    <>
      <EChart
        option={option}
        height={Math.min(80 + max * 11, 230)}
        ariaLabel="Распределение сделок по R"
        onClick={(p) =>
          pts[p.dataIndex] &&
          (onPick ? onPick(pts[p.dataIndex].id) : nav(`/trades/${pts[p.dataIndex].id}`))
        }
      />
      <div className="grid grid-2" style={{ marginTop: 8 }}>
        {table('Убытки', dist.losses, dist.losses_total, tokens.neg)}
        {table('Прибыль', dist.wins, dist.wins_total, tokens.pos)}
      </div>
      {dist.be.count > 0 && (
        <div className="small muted" style={{ marginTop: 6 }}>
          Безубыток: {dist.be.count}, {rMult(dist.be.sum_r)} — жёлтые точки у нуля.
        </div>
      )}
    </>
  )
}

/** Путь R: накопленный R сделка за сделкой - мини-график для строки таблицы. */
export function RPath({
  values,
  width = 150,
  height = 28,
}: {
  values: number[]
  width?: number
  height?: number
}) {
  if (values.length < 1) return <span className="muted">—</span>
  const vs = [0, ...values]
  const min = Math.min(0, ...vs),
    max = Math.max(0, ...vs)
  const span = max - min || 1
  const x = (i: number) => (i / (vs.length - 1 || 1)) * (width - 6) + 3
  const y = (v: number) => height - 3 - ((v - min) / span) * (height - 6)
  const d = vs.map((v, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(' ')
  const up = vs[vs.length - 1] >= 0
  return (
    <svg
      width={width}
      height={height}
      className="rpath"
      aria-label={`Путь R: ${num(vs[vs.length - 1], 2)}R`}
    >
      <line x1={3} x2={width - 3} y1={y(0)} y2={y(0)} className="rpath-zero" />
      <path d={d} className={up ? 'rpath-up' : 'rpath-down'} />
      <circle
        cx={x(vs.length - 1)}
        cy={y(vs[vs.length - 1])}
        r={2.4}
        className={up ? 'rpath-dot-up' : 'rpath-dot-down'}
      />
    </svg>
  )
}

/** Год по дням: квадрат на день, цвет - знак и величина R дня. */
export function YearHeat({
  year,
  days,
  onPick,
}: {
  year: number
  days: RDay[]
  onPick?: (date: string) => void
}) {
  const byDate = new Map(days.map((d) => [d.date.slice(0, 10), d]))
  const first = dayjs(`${year}-01-01`)
  const offset = (first.day() + 6) % 7
  const total = first.add(1, 'year').diff(first, 'day')
  const maxR = Math.max(1, ...days.map((d) => Math.abs(d.r)))
  const cells = Array.from({ length: total }, (_, i) => first.add(i, 'day'))
  const S = 13,
    G = 3
  const weeks = Math.ceil((total + offset) / 7)
  return (
    <div className="yh-wrap">
      <svg width={weeks * (S + G) + 30} height={7 * (S + G) + 18} className="yh">
        {Array.from({ length: 12 }, (_, m) => {
          const d = dayjs(`${year}-${String(m + 1).padStart(2, '0')}-01`)
          const col = Math.floor((d.diff(first, 'day') + offset) / 7)
          return (
            <text key={m} x={30 + col * (S + G)} y={10} className="yh-m">
              {d.format('MMM')}
            </text>
          )
        })}
        {['Пн', 'Ср', 'Пт'].map((w, i) => (
          <text key={w} x={0} y={18 + i * 2 * (S + G) + S - 3} className="yh-m">
            {w}
          </text>
        ))}
        {cells.map((d) => {
          const i = d.diff(first, 'day') + offset
          const key = d.format('YYYY-MM-DD')
          const v = byDate.get(key)
          const a = v ? 0.35 + 0.65 * Math.min(1, Math.abs(v.r) / maxR) : 1
          return (
            <rect
              key={key}
              x={30 + Math.floor(i / 7) * (S + G)}
              y={16 + (i % 7) * (S + G)}
              width={S}
              height={S}
              rx={3}
              className={`yh-c ${v ? (v.r > 0.05 ? 'win' : v.r < -0.05 ? 'loss' : 'be') : d.isAfter(dayjs()) ? 'future' : ''}`}
              style={v ? { opacity: a, cursor: onPick ? 'pointer' : undefined } : undefined}
              onClick={() => v && onPick?.(key)}
            >
              <title>{`${d.format('D MMMM')}${v ? `: ${rMult(v.r)} · ${v.trades} сд.` : ''}`}</title>
            </rect>
          )
        })}
      </svg>
    </div>
  )
}

/** День за днём в изометрии: месяц - доска 7 × недели, столбик на дне - высота по |R|, цвет по знаку. */
export function IsoMonth({
  month,
  days,
  onPick,
}: {
  month: string
  days: RDay[]
  onPick?: (date: string) => void
}) {
  const m = dayjs(month).startOf('month')
  const byDate = new Map(days.map((d) => [d.date.slice(0, 10), d]))
  const maxR = Math.max(1, ...days.map((d) => Math.abs(d.r)))
  const W = 30,
    H = 15,
    K = 34 // полуширина ромба, полувысота, высота столбика на max |R|
  const offset = (m.day() + 6) % 7
  const cells = Array.from({ length: m.daysInMonth() }, (_, i) => {
    const idx = i + offset
    return { d: m.add(i, 'day'), col: idx % 7, row: Math.floor(idx / 7) }
  })
  const rows = Math.max(...cells.map((c) => c.row)) + 1
  const ox = rows * W + 10,
    oy = K + 24
  const pos = (col: number, row: number) => [ox + (col - row) * W, oy + (col + row) * H]
  const width = ox + 7 * W + 16,
    height = oy + (7 + rows) * H + 10
  const sorted = [...cells].sort((a, b) => a.col + a.row - (b.col + b.row))
  return (
    <div className="iso">
      <div className="iso-title">{m.format('MMMM YYYY')}</div>
      <svg width="100%" viewBox={`0 0 ${width} ${height}`} className="iso-svg">
        {['П', 'В', 'С', 'Ч', 'П', 'С', 'В'].map((w, i) => {
          const [x, y] = pos(i, -1)
          return (
            <text key={i} x={x + 6} y={y + H + 4} className="iso-w">
              {w}
            </text>
          )
        })}
        {sorted.map(({ d, col, row }) => {
          const [x, y] = pos(col, row)
          const v = byDate.get(d.format('YYYY-MM-DD'))
          const top = `${x},${y} ${x + W},${y + H} ${x},${y + 2 * H} ${x - W},${y + H}`
          if (!v) return <polygon key={d.date()} points={top} className="iso-empty" />
          const h = 4 + (Math.abs(v.r) / maxR) * K
          const cls = v.r > 0.05 ? 'win' : v.r < -0.05 ? 'loss' : 'be'
          const t = `${x},${y - h} ${x + W},${y + H - h} ${x},${y + 2 * H - h} ${x - W},${y + H - h}`
          const left = `${x - W},${y + H - h} ${x},${y + 2 * H - h} ${x},${y + 2 * H} ${x - W},${y + H}`
          const right = `${x + W},${y + H - h} ${x},${y + 2 * H - h} ${x},${y + 2 * H} ${x + W},${y + H}`
          return (
            <g
              key={d.date()}
              className={`iso-box ${cls}`}
              onClick={() => onPick?.(d.format('YYYY-MM-DD'))}
              style={{ cursor: onPick ? 'pointer' : undefined }}
            >
              <title>{`${d.format('D MMMM')}: ${rMult(v.r)} · ${v.trades} сд.`}</title>
              <polygon points={left} className="iso-l" />
              <polygon points={right} className="iso-r" />
              <polygon points={t} className="iso-t" />
              <text x={x} y={y + H - h + 4} className="iso-n">
                {d.date()}
              </text>
            </g>
          )
        })}
      </svg>
    </div>
  )
}
