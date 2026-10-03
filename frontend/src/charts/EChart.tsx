import * as echarts from 'echarts'
import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { useApp } from '../store'

export interface ChartTokens {
  text: string
  text2: string
  muted: string
  grid: string
  axis: string
  surface: string
  surface2: string
  pos: string
  neg: string
  warn: string
  accent: string
  series: string[]
}

function css(name: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim()
}

/** Цвета графиков из CSS-токенов текущей темы. */
export function useChartTokens(): ChartTokens {
  const { theme } = useApp()
  return useMemo(
    () => ({
      text: css('--text'),
      text2: css('--text-2'),
      muted: css('--muted'),
      grid: css('--grid'),
      axis: css('--axis'),
      surface: css('--surface'),
      surface2: css('--surface-3'),
      pos: css('--good') || css('--pos'),
      neg: css('--critical') || css('--neg'),
      warn: css('--warn'),
      accent: css('--accent'),
      series: ['--s1', '--s2', '--s3', '--s4', '--s5', '--s6', '--s7', '--s8'].map(css),
    }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [theme],
  )
}

/** Общие настройки осей/сетки/подсказок — тонкие линии, приглушённые подписи. */
export function baseOption(t: ChartTokens): echarts.EChartsOption {
  return {
    backgroundColor: 'transparent',
    textStyle: { fontFamily: "'Nunito Sans Variable', system-ui, sans-serif", color: t.text2 },
    grid: { left: 8, right: 16, top: 24, bottom: 8, containLabel: true },
    tooltip: {
      backgroundColor: t.surface2,
      borderColor: t.grid,
      textStyle: { color: t.text, fontSize: 12 },
      extraCssText: 'border-radius:10px;box-shadow:0 8px 24px rgba(0,0,0,.35);',
    },
    animationDuration: 300,
  }
}

export function axisStyle(t: ChartTokens) {
  return {
    axisLine: { lineStyle: { color: t.axis } },
    axisTick: { show: false },
    axisLabel: { color: t.muted, fontSize: 11 },
    splitLine: { lineStyle: { color: t.grid, type: 'solid' as const } },
  }
}

interface Props {
  option: echarts.EChartsOption
  height?: number
  onClick?: (params: echarts.ECElementEvent) => void
  ariaLabel?: string
}

export function EChart({ option, height = 280, onClick, ariaLabel }: Props) {
  const el = useRef<HTMLDivElement>(null)
  const chart = useRef<echarts.ECharts | null>(null)
  const clickRef = useRef(onClick)
  clickRef.current = onClick

  useEffect(() => {
    if (!el.current) return
    const c = echarts.init(el.current, undefined, { renderer: 'canvas' })
    chart.current = c
    c.on('click', (p) => clickRef.current?.(p as echarts.ECElementEvent))
    const ro = new ResizeObserver(() => c.resize())
    ro.observe(el.current)
    return () => {
      ro.disconnect()
      c.dispose()
      chart.current = null
    }
  }, [])

  useEffect(() => {
    chart.current?.setOption(option, { notMerge: true })
  }, [option])

  return <div ref={el} className="chart" style={{ height }} role="img" aria-label={ariaLabel} />
}

export interface TableSpec {
  columns: string[]
  rows: (string | number)[][]
}

/** Карточка графика: заголовок, легенда, переключатель «График / Таблица». */
export function ChartCard({
  title,
  hint,
  children,
  table,
  right,
  legend,
}: {
  title: string
  hint?: string
  children: ReactNode
  table?: TableSpec
  right?: ReactNode
  legend?: { label: string; color: string }[]
}) {
  const [asTable, setAsTable] = useState(false)
  return (
    <div className="card">
      <div className="card-head">
        <h3>{title}</h3>
        {hint && <span className="hint">{hint}</span>}
        <div className="right">
          {right}
          {table && (
            <div className="seg" role="tablist" aria-label="Вид">
              <button className={!asTable ? 'on' : ''} onClick={() => setAsTable(false)}>График</button>
              <button className={asTable ? 'on' : ''} onClick={() => setAsTable(true)}>Таблица</button>
            </div>
          )}
        </div>
      </div>
      {legend && legend.length > 1 && !asTable && (
        <div className="legend" style={{ marginBottom: 8 }}>
          {legend.map((l) => (
            <span key={l.label}>
              <i className="dot" style={{ background: l.color }} />
              {l.label}
            </span>
          ))}
        </div>
      )}
      {asTable && table ? (
        <div className="chart-table">
          <table className="table">
            <thead>
              <tr>{table.columns.map((c) => <th key={c}>{c}</th>)}</tr>
            </thead>
            <tbody>
              {table.rows.map((r, i) => (
                <tr key={i}>{r.map((v, j) => <td key={j} className={j ? 'num' : ''}>{v}</td>)}</tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        children
      )}
    </div>
  )
}
