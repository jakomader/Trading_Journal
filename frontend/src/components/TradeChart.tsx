import { useQuery } from '@tanstack/react-query'
import {
  CandlestickSeries,
  ColorType,
  createChart,
  createSeriesMarkers,
  LineStyle,
  type IChartApi,
  type SeriesMarker,
  type Time,
  type UTCTimestamp,
} from 'lightweight-charts'
import { useEffect, useRef, useState } from 'react'
import { api } from '../api'
import { num } from '../format'
import { useApp } from '../store'
import type { Trade } from '../types'

interface CandlesResp {
  source: string | null
  interval?: string
  intervals?: string[]
  candles: { t: number; o: number; h: number; l: number; c: number }[]
  message?: string
  mae?: number | null
  mfe?: number | null
}

const IV_RU: Record<string, string> = {
  '1m': '1м',
  '5m': '5м',
  '10m': '10м',
  '15m': '15м',
  '1h': '1ч',
  '1d': 'Д',
}

/** Время на оси - локальное: библиотека показывает UTC, поэтому сдвигаем метки на смещение пояса. */
const local = (sec: number) => (sec - new Date(sec * 1000).getTimezoneOffset() * 60) as UTCTimestamp
const css = (name: string) =>
  getComputedStyle(document.documentElement).getPropertyValue(name).trim()

export default function TradeChart({ trade }: { trade: Trade }) {
  const box = useRef<HTMLDivElement>(null)
  const chartRef = useRef<IChartApi | null>(null)
  const { theme } = useApp()
  const [interval, setInterval] = useState<string | null>(null)
  const query = useQuery({
    queryKey: ['candles', trade.id, trade.entry_at, trade.exit_at, interval],
    queryFn: () =>
      api.get<CandlesResp>(
        `/api/market/trades/${trade.id}/candles`,
        interval ? { interval: interval } : undefined,
      ),
    staleTime: 60_000,
    retry: false,
  })
  const data = query.data

  useEffect(() => {
    const el = box.current
    if (!el || !data || !data.candles.length) return
    const pos = css('--pos'),
      neg = css('--neg'),
      accent = css('--accent'),
      text2 = css('--text-2')
    const chart = createChart(el, {
      height: 340,
      layout: {
        background: { type: ColorType.Solid, color: 'transparent' },
        textColor: css('--muted'),
        fontFamily: 'inherit',
        attributionLogo: false,
      },
      grid: { vertLines: { color: css('--grid') }, horzLines: { color: css('--grid') } },
      rightPriceScale: { borderColor: css('--border-strong') },
      timeScale: {
        borderColor: css('--border-strong'),
        timeVisible: data.interval !== '1d',
        secondsVisible: false,
      },
      crosshair: {
        horzLine: { labelBackgroundColor: css('--surface-3') },
        vertLine: { labelBackgroundColor: css('--surface-3') },
      },
      localization: { priceFormatter: (p: number) => num(p, p < 10 ? 4 : 2) },
    })
    chartRef.current = chart
    // уровни сделки тоже попадают в масштаб, иначе далёкий стоп или тейк окажутся за краем
    const levels = [trade.entry_price, trade.stop_loss, trade.take_profit, trade.exit_price].filter(
      (x): x is number => x !== null && x !== undefined,
    )
    const series = chart.addSeries(CandlestickSeries, {
      upColor: pos,
      downColor: neg,
      borderUpColor: pos,
      borderDownColor: neg,
      wickUpColor: pos,
      wickDownColor: neg,
      lastValueVisible: false,
      priceLineVisible: false,
      autoscaleInfoProvider: (
        orig: () => { priceRange: { minValue: number; maxValue: number } } | null,
      ) => {
        const res = orig()
        if (!res || !levels.length) return res
        return {
          ...res,
          priceRange: {
            minValue: Math.min(res.priceRange.minValue, ...levels),
            maxValue: Math.max(res.priceRange.maxValue, ...levels),
          },
        }
      },
    })
    series.setData(
      data.candles.map((c) => ({ time: local(c.t), open: c.o, high: c.h, low: c.l, close: c.c })),
    )

    const line = (price: number | null, color: string, title: string, style = LineStyle.Dashed) => {
      if (price !== null && price !== undefined)
        series.createPriceLine({
          price,
          color,
          lineWidth: 1,
          lineStyle: style,
          axisLabelVisible: true,
          title,
        })
    }
    line(trade.entry_price, accent, 'Вход', LineStyle.Solid)
    line(trade.stop_loss, neg, 'Стоп')
    line(trade.take_profit, pos, 'Тейк')
    if (trade.status === 'closed') line(trade.exit_price, text2, 'Выход', LineStyle.Dotted)

    // отметки ставятся на свечу, внутри которой было исполнение
    const at = (iso: string) => {
      const sec = Math.floor(new Date(iso).getTime() / 1000)
      const c = [...data.candles].reverse().find((x) => x.t <= sec) ?? data.candles[0]
      return local(c.t)
    }
    const long = trade.direction === 'long'
    const markers: SeriesMarker<Time>[] = [
      {
        time: at(trade.entry_at),
        position: long ? 'belowBar' : 'aboveBar',
        shape: long ? 'arrowUp' : 'arrowDown',
        color: accent,
        text: `${long ? 'Покупка' : 'Продажа'}${trade.entry_price !== null ? ' ' + num(trade.entry_price) : ''}`,
      },
    ]
    if (trade.exit_at && trade.status === 'closed') {
      markers.push({
        time: at(trade.exit_at),
        position: long ? 'aboveBar' : 'belowBar',
        shape: long ? 'arrowDown' : 'arrowUp',
        color: text2,
        text: `Выход${trade.exit_price !== null ? ' ' + num(trade.exit_price) : ''}`,
      })
    }
    markers.sort((a, b) => Number(a.time) - Number(b.time))
    createSeriesMarkers(series, markers)
    chart.timeScale().fitContent()
    const observer = new ResizeObserver(() => chart.applyOptions({ width: el.clientWidth }))
    observer.observe(el)
    return () => {
      observer.disconnect()
      chart.remove()
      chartRef.current = null
    }
  }, [data, trade, theme])

  return (
    <div className="card">
      <div className="card-head">
        <h3>График</h3>
        <span className="hint">
          {data?.source
            ? `${data.source}${data.interval ? ` · ${IV_RU[data.interval] ?? data.interval}` : ''}`
            : ''}
        </span>
        {data?.intervals && data.intervals.length > 1 && (
          <div className="right seg" style={{ padding: 1 }}>
            {data.intervals.map((x) => (
              <button
                type="button"
                key={x}
                className={(interval ?? data.interval) === x ? 'on' : ''}
                style={{ padding: '2px 8px', fontSize: 12 }}
                onClick={() => setInterval(x)}
              >
                {IV_RU[x] ?? x}
              </button>
            ))}
          </div>
        )}
      </div>
      {query.isLoading ? (
        <div className="muted small" style={{ height: 340, display: 'grid', placeItems: 'center' }}>
          Загружаю котировки…
        </div>
      ) : query.error ? (
        <div className="err-box">{(query.error as Error).message}</div>
      ) : data && !data.candles.length ? (
        <div className="muted small">{data.message ?? 'Нет свечей за время сделки.'}</div>
      ) : (
        <div ref={box} className="trade-chart" />
      )}
    </div>
  )
}
