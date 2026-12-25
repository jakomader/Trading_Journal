import { useQuery } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../api'
import {
  axisStyle,
  baseOption,
  ChartCard,
  EChart,
  useChartTokens,
  type ChartTokens,
} from '../charts/EChart'
import FiltersBar from '../components/FiltersBar'
import { Empty, Loading } from '../components/ui'
import { DIRECTION_RU, fmtDate, money, num, pct, rMult, WEEKDAYS } from '../format'
import { EMPTY_FILTERS, useApp, useScopeParams } from '../store'
import type { Currency, GroupStats } from '../types'

interface Point {
  label: string
  start: string
  pnl: number
  return: number
  trades: number
  win_rate: number
  avg_r: number
}
interface ChartsData {
  currency: Currency
  combined: boolean
  start_balance: number
  equity: {
    seq: number
    trade_id: number
    at: string
    balance: number
    peak: number
    drawdown: number
    is_peak: boolean
    cum_r: number
  }[]
  daily: { date: string; pnl: number; return: number; trades: number }[]
  weekly: Point[]
  monthly: Point[]
  quarterly: Point[]
  r_hist: { from: number; to: number; count: number }[]
  rolling: { seq: number; date: string; win_rate: number; avg_r: number; full: boolean }[]
  window: number
  streaks: {
    type: 'win' | 'loss' | 'be'
    length: number
    start_seq: number
    end_seq: number
    start: string
    end: string
    pnl: number
  }[]
  by_grade: GroupStats[]
  by_setup: GroupStats[]
  by_instrument: GroupStats[]
  by_direction: GroupStats[]
  by_weekday: GroupStats[]
  by_hour: GroupStats[]
  by_plan: GroupStats[]
  by_timeframe: GroupStats[]
  by_style: GroupStats[]
  by_execution: GroupStats[]
  heatmap: { weekday: number; hour: number; trades: number; pnl: number; avg_r: number }[]
  limit_day: number
  goal_weeks: {
    label: string
    start: string
    return: number
    goal_return: number
    end_balance: number
    goal_balance: number
  }[]
  trades: {
    seq: number
    id: number
    date: string
    r: number
    pnl: number
    outcome: string
    plan: boolean | null
  }[]
}

type Opt = ReturnType<typeof baseOption>

const signColor = (tokens: ChartTokens, v: number) => (v >= 0 ? tokens.pos : tokens.neg)

function barItem(tokens: ChartTokens, v: number) {
  return { value: v, itemStyle: { color: signColor(tokens, v), borderRadius: 0 } }
}

function valueAxis(tokens: ChartTokens, fmt: (v: number) => string, extra: object = {}) {
  return {
    type: 'value' as const,
    ...axisStyle(tokens),
    axisLabel: { color: tokens.muted, fontSize: 11, formatter: fmt },
    ...extra,
  }
}

function catAxis(tokens: ChartTokens, data: (string | number)[], extra: object = {}) {
  return {
    type: 'category' as const,
    data,
    ...axisStyle(tokens),
    splitLine: { show: false },
    ...extra,
  }
}

const kfmt = (v: number) => (Math.abs(v) >= 1000 ? `${num(v / 1000, 0)}k` : num(v, 0))

export default function Charts() {
  const params = useScopeParams()
  const tokens = useChartTokens()
  const nav = useNavigate()
  const { filters, setFilters } = useApp()
  const [period, setPeriod] = useState<'weekly' | 'monthly' | 'quarterly'>('monthly')
  const [metric, setMetric] = useState<'pnl' | 'avg_r' | 'win_rate'>('pnl')
  const [win, setWin] = useState<number | null>(null)
  const query = useQuery({
    queryKey: ['charts', params, win],
    queryFn: () => api.get<ChartsData>('/api/charts', { ...params, window: win ?? undefined }),
  })
  const data = query.data
  const ccy = data?.currency ?? 'RUB'

  const opts = useMemo(
    () => (data ? buildOptions(data, tokens, ccy, period, metric) : null),
    [data, tokens, ccy, period, metric],
  )

  if (!data || !opts)
    return (
      <>
        <Head />
        <FiltersBar />
        <Loading />
      </>
    )
  if (!data.equity.length)
    return (
      <>
        <Head />
        <FiltersBar />
        <Empty>Нет сделок для графиков</Empty>
      </>
    )

  const openTrade = (seq: number) => {
    const trade = data.trades.find((x) => x.seq === seq)
    if (trade) nav(`/trades/${trade.id}`)
  }
  const metricLabel = { pnl: `P&L, ${ccy}`, avg_r: 'Средний R', win_rate: 'Win rate' }[metric]
  const groupTable = (rows: GroupStats[], label: (k: GroupStats['key']) => string) => ({
    columns: ['', 'Сделок', 'Win rate', 'Средний R', 'P&L'],
    rows: rows.map((g) => [
      label(g.key),
      g.trades,
      pct(g.win_rate, 1),
      rMult(g.avg_r),
      money(g.pnl, ccy),
    ]),
  })
  const metricSeg = (
    <div className="seg">
      {(['pnl', 'avg_r', 'win_rate'] as const).map((m) => (
        <button key={m} className={metric === m ? 'on' : ''} onClick={() => setMetric(m)}>
          {m === 'pnl' ? 'P&L' : m === 'avg_r' ? 'Ср. R' : 'WR'}
        </button>
      ))}
    </div>
  )

  return (
    <div className={query.isFetching ? 'loading-fade' : ''}>
      <Head />
      <FiltersBar />
      <div className="stack">
        <ChartCard
          title="Кривая баланса"
          hint={`${ccy} · ● — новый пик · клик по точке открывает сделку`}
          legend={[
            { label: 'Баланс', color: tokens.accent },
            { label: 'Пик', color: tokens.muted },
          ]}
          table={{
            columns: ['№', 'Дата', 'Баланс', 'Пик', 'Просадка'],
            rows: data.equity.map((p) => [
              p.seq,
              fmtDate(p.at),
              money(p.balance, ccy),
              money(p.peak, ccy),
              pct(p.drawdown),
            ]),
          }}
        >
          <EChart
            option={opts.equity}
            height={320}
            onClick={(p) =>
              openTrade(
                Number(
                  (p.data as { seq?: number })?.seq ?? (p as unknown as { name: string }).name,
                ),
              )
            }
            ariaLabel="Кривая баланса"
          />
        </ChartCard>
        <ChartCard
          title="Просадка от пика (underwater)"
          hint="%"
          table={{
            columns: ['№', 'Дата', 'Просадка'],
            rows: data.equity.map((p) => [p.seq, fmtDate(p.at), pct(p.drawdown)]),
          }}
        >
          <EChart option={opts.underwater} height={180} ariaLabel="Просадка" />
        </ChartCard>

        <ChartCard
          title="P&L по дням"
          hint="календарь, клик — сделки дня"
          table={{
            columns: ['Дата', 'Сделок', 'P&L', '%'],
            rows: data.daily.map((x) => [
              fmtDate(x.date),
              x.trades,
              money(x.pnl, ccy),
              pct(x.return),
            ]),
          }}
        >
          <EChart
            option={opts.calendar}
            height={opts.calendarHeight}
            ariaLabel="Календарь P&L"
            onClick={(p) => {
              const day = (p.value as [string])[0]
              setFilters({ ...EMPTY_FILTERS, ...filters, date_from: day, date_to: day })
              nav('/trades')
            }}
          />
        </ChartCard>

        <div className="grid grid-2">
          <ChartCard
            title="P&L по периодам"
            right={
              <div className="seg">
                {(['weekly', 'monthly', 'quarterly'] as const).map((p) => (
                  <button key={p} className={period === p ? 'on' : ''} onClick={() => setPeriod(p)}>
                    {p === 'weekly' ? 'Недели' : p === 'monthly' ? 'Месяцы' : 'Кварталы'}
                  </button>
                ))}
              </div>
            }
            table={{
              columns: ['Период', 'Сделок', 'P&L', 'Доходность'],
              rows: data[period].map((x) => [x.label, x.trades, money(x.pnl, ccy), pct(x.return)]),
            }}
          >
            <EChart option={opts.periods} height={260} ariaLabel="P&L по периодам" />
          </ChartCard>
          <ChartCard
            title="Дневной результат, %"
            hint={`линия — лимит −${pct(data.limit_day, 1)}`}
            table={{
              columns: ['Дата', 'Результат'],
              rows: data.daily.map((x) => [fmtDate(x.date), pct(x.return)]),
            }}
          >
            <EChart option={opts.dailyPct} height={260} ariaLabel="Дневной результат" />
          </ChartCard>
        </div>

        <div className="grid grid-2">
          <ChartCard
            title="Распределение R"
            hint="сделок в интервале 0,5R"
            table={{
              columns: ['Интервал', 'Сделок'],
              rows: data.r_hist.map((b) => [`${num(b.from, 1)}…${num(b.to, 1)}R`, b.count]),
            }}
          >
            <EChart option={opts.rHist} height={260} ariaLabel="Распределение R" />
          </ChartCard>
          <ChartCard
            title="Кумулятивный R"
            hint="сумма R по сделкам"
            table={{
              columns: ['№', 'R', 'Сумма R'],
              rows: data.equity.map((p, i) => [p.seq, rMult(data.trades[i]?.r), rMult(p.cum_r)]),
            }}
          >
            <EChart option={opts.cumR} height={260} ariaLabel="Кумулятивный R" />
          </ChartCard>
        </div>

        <div className="grid grid-2" id="grades">
          <ChartCard
            title="По оценкам сетапа"
            right={metricSeg}
            hint={metricLabel}
            table={groupTable(data.by_grade, (k) => (k === '—' ? 'Без оценки' : String(k)))}
          >
            <EChart option={opts.byGrade} height={240} ariaLabel="По оценкам" />
          </ChartCard>
          <ChartCard
            title="По сетапам"
            hint={metricLabel}
            table={groupTable(data.by_setup, String)}
          >
            <EChart
              option={opts.bySetup}
              height={Math.max(240, data.by_setup.length * 32)}
              ariaLabel="По сетапам"
            />
          </ChartCard>
          <ChartCard
            title="По инструментам"
            hint={metricLabel}
            table={groupTable(data.by_instrument, String)}
          >
            <EChart
              option={opts.byInstrument}
              height={Math.max(240, data.by_instrument.length * 32)}
              ariaLabel="По инструментам"
            />
          </ChartCard>
          <ChartCard
            title="По направлениям"
            hint={metricLabel}
            table={groupTable(data.by_direction, (k) => DIRECTION_RU[k as 'long'] ?? String(k))}
          >
            <EChart option={opts.byDirection} height={240} ariaLabel="По направлениям" />
          </ChartCard>
          <ChartCard
            title="По таймфреймам входа"
            hint={metricLabel}
            table={groupTable(data.by_timeframe, String)}
          >
            <EChart option={opts.byTimeframe} height={240} ariaLabel="По таймфреймам" />
          </ChartCard>
          <ChartCard
            title="По моделям входа"
            hint={metricLabel}
            table={groupTable(data.by_execution, String)}
          >
            <EChart
              option={opts.byExecution}
              height={Math.max(240, data.by_execution.length * 32)}
              ariaLabel="По моделям входа"
            />
          </ChartCard>
          <ChartCard
            title="По стилям торговли"
            hint={metricLabel}
            table={groupTable(data.by_style, String)}
          >
            <EChart option={opts.byStyle} height={240} ariaLabel="По стилям" />
          </ChartCard>
          <ChartCard
            title="По дням недели"
            hint={metricLabel}
            table={groupTable(data.by_weekday, (k) => WEEKDAYS[Number(k)])}
          >
            <EChart option={opts.byWeekday} height={240} ariaLabel="По дням недели" />
          </ChartCard>
          <ChartCard
            title="День недели × час входа"
            hint="цвет — P&L, число — сделок"
            table={{
              columns: ['День', 'Час', 'Сделок', 'P&L', 'Ср. R'],
              rows: data.heatmap.map((c) => [
                WEEKDAYS[c.weekday],
                `${c.hour}:00`,
                c.trades,
                money(c.pnl, ccy),
                rMult(c.avg_r),
              ]),
            }}
          >
            <EChart option={opts.heatmap} height={260} ariaLabel="Теплокарта день × час" />
          </ChartCard>
        </div>

        <div className="grid grid-2">
          <ChartCard
            title="Win rate, скользящее окно"
            hint={`${data.window} сделок`}
            right={
              <select
                value={win ?? data.window}
                onChange={(e) => setWin(Number(e.target.value))}
                style={{ width: 90, minHeight: 30, padding: '2px 26px 2px 8px' }}
                aria-label="Окно"
              >
                {[10, 20, 30, 50, 100].map((w) => (
                  <option key={w} value={w}>
                    {w}
                  </option>
                ))}
              </select>
            }
            table={{
              columns: ['№', 'Дата', 'Win rate', 'Средний R'],
              rows: data.rolling.map((x) => [
                x.seq,
                fmtDate(x.date),
                pct(x.win_rate, 1),
                rMult(x.avg_r),
              ]),
            }}
          >
            <EChart option={opts.rollWr} height={220} ariaLabel="Скользящий win rate" />
          </ChartCard>
          <ChartCard
            title="Средний R, скользящее окно"
            hint={`${data.window} сделок`}
            table={{
              columns: ['№', 'Средний R'],
              rows: data.rolling.map((x) => [x.seq, rMult(x.avg_r)]),
            }}
          >
            <EChart option={opts.rollR} height={220} ariaLabel="Скользящий средний R" />
          </ChartCard>
        </div>

        <div className="grid grid-2">
          <ChartCard
            title="Серии побед и поражений"
            hint="длина серии: вверх — победы, вниз — поражения"
            table={{
              columns: ['Сделки', 'Тип', 'Длина', 'P&L'],
              rows: data.streaks.map((s) => [
                `${s.start_seq}–${s.end_seq}`,
                s.type === 'win' ? 'Победы' : s.type === 'loss' ? 'Поражения' : 'БУ',
                s.length,
                money(s.pnl, ccy),
              ]),
            }}
          >
            <EChart option={opts.streaks} height={240} ariaLabel="Серии" />
          </ChartCard>
          <ChartCard
            title="Факт vs цель по неделям"
            hint="доходность недели, %"
            legend={[
              { label: 'Факт', color: tokens.series[0] },
              { label: 'Цель', color: tokens.series[1] },
            ]}
            table={{
              columns: ['Неделя', 'Факт', 'Цель'],
              rows: data.goal_weeks.map((w) => [w.label, pct(w.return), pct(w.goal_return)]),
            }}
          >
            <EChart option={opts.goals} height={240} ariaLabel="Факт против цели" />
          </ChartCard>
        </div>

        <ChartCard title="Соблюдение плана и результат" table={groupTable(data.by_plan, String)}>
          <div className="grid grid-3">
            <EChart option={opts.planR} height={200} ariaLabel="Средний R по соблюдению плана" />
            <EChart option={opts.planWr} height={200} ariaLabel="Win rate по соблюдению плана" />
            <EChart option={opts.planPnl} height={200} ariaLabel="P&L по соблюдению плана" />
          </div>
        </ChartCard>
      </div>
    </div>
  )
}

function Head() {
  return (
    <div className="page-head">
      <h1>Графики</h1>
      <span className="sub">все графики учитывают фильтры</span>
    </div>
  )
}

function buildOptions(
  charts: ChartsData,
  tokens: ChartTokens,
  ccy: Currency,
  period: 'weekly' | 'monthly' | 'quarterly',
  metric: 'pnl' | 'avg_r' | 'win_rate',
) {
  const base = baseOption(tokens)
  const tipAxis = (fmt: (v: unknown) => string) => ({
    ...base.tooltip,
    trigger: 'axis' as const,
    valueFormatter: fmt,
  })
  const seqs = charts.equity.map((p) => p.seq)

  const equity: Opt = {
    ...base,
    tooltip: {
      ...base.tooltip,
      trigger: 'axis',
      formatter: (params: unknown) => {
        const p = charts.equity[(params as { dataIndex: number }[])[0].dataIndex]
        return `№${p.seq} · ${fmtDate(p.at)}<br/>Баланс: <b>${money(p.balance, ccy)}</b><br/>Пик: ${money(p.peak, ccy)}<br/>Просадка: ${pct(p.drawdown)}`
      },
    },
    xAxis: catAxis(tokens, seqs, { axisLabel: { color: tokens.muted, fontSize: 11 } }),
    yAxis: valueAxis(tokens, kfmt, { scale: true }),
    dataZoom: [{ type: 'inside' }],
    series: [
      {
        type: 'line',
        name: 'Баланс',
        showSymbol: false,
        lineStyle: { width: 2, color: tokens.accent },
        itemStyle: { color: tokens.accent },
        data: charts.equity.map((p) => ({ value: p.balance, seq: p.seq })),
        markPoint: {
          symbol: 'circle',
          symbolSize: 9,
          label: { show: false },
          itemStyle: { color: tokens.accent, borderColor: tokens.surface, borderWidth: 2 },
          // отмечаем пики, после которых началась просадка (а не каждую новую вершину)
          data: charts.equity
            .filter(
              (p, i) =>
                p.is_peak &&
                i + 1 < charts.equity.length &&
                charts.equity[i + 1].balance < p.balance,
            )
            .map((p) => ({
              name: `№${p.seq}`,
              coord: [String(p.seq), p.balance],
              value: p.balance,
            })),
        },
      },
      {
        type: 'line',
        name: 'Пик',
        showSymbol: false,
        lineStyle: { width: 1, color: tokens.muted },
        data: charts.equity.map((p) => p.peak),
        silent: true,
      },
    ],
  }

  const underwater: Opt = {
    ...base,
    tooltip: tipAxis((v) => pct(Number(v))),
    xAxis: catAxis(tokens, seqs),
    yAxis: valueAxis(tokens, (v) => pct(v, 0), { max: 0 }),
    series: [
      {
        type: 'line',
        name: 'Просадка',
        showSymbol: false,
        step: 'end',
        lineStyle: { width: 1.5, color: tokens.neg },
        areaStyle: { color: tokens.neg + '40' },
        data: charts.equity.map((p) => p.drawdown),
      },
    ],
  }

  // Календарь: по году на строку
  const years = [...new Set(charts.daily.map((x) => dayjs(x.date).year()))].sort()
  const maxAbs = Math.max(...charts.daily.map((x) => Math.abs(x.pnl)), 1)
  const calendar: Opt = {
    ...base,
    tooltip: {
      ...base.tooltip,
      formatter: (param: unknown) => {
        const v = (param as { value: [string, number, number] }).value
        return `${fmtDate(v[0])}<br/>P&L: <b>${money(v[1], ccy)}</b><br/>Сделок: ${v[2]}`
      },
    },
    visualMap: {
      type: 'continuous',
      min: -maxAbs,
      max: maxAbs,
      calculable: false,
      orient: 'horizontal',
      left: 'center',
      bottom: 0,
      inRange: { color: [tokens.neg, tokens.surface2, tokens.pos] },
      textStyle: { color: tokens.muted },
      itemHeight: 160,
      text: ['прибыль', 'убыток'],
      dimension: 1,
    },
    calendar: years.map((y, i) => ({
      range: String(y),
      top: 30 + i * 150,
      left: 40,
      right: 16,
      cellSize: ['auto', 14],
      itemStyle: { color: 'transparent', borderColor: tokens.surface, borderWidth: 2 },
      splitLine: { show: false },
      yearLabel: { color: tokens.muted, margin: 28 },
      dayLabel: {
        color: tokens.muted,
        firstDay: 1,
        nameMap: ['Вс', 'Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб'],
        fontSize: 10,
      },
      monthLabel: {
        color: tokens.muted,
        nameMap: [
          'Янв',
          'Фев',
          'Мар',
          'Апр',
          'Май',
          'Июн',
          'Июл',
          'Авг',
          'Сен',
          'Окт',
          'Ноя',
          'Дек',
        ],
      },
    })),
    series: years.map((y, i) => ({
      type: 'heatmap',
      coordinateSystem: 'calendar',
      calendarIndex: i,
      data: charts.daily
        .filter((x) => dayjs(x.date).year() === y)
        .map((x) => [x.date, x.pnl, x.trades]),
      itemStyle: { borderRadius: 2 },
    })),
  }
  const calendarHeight = 60 + years.length * 150

  const pts = charts[period]
  const periods: Opt = {
    ...base,
    tooltip: {
      ...base.tooltip,
      trigger: 'axis',
      formatter: (points: unknown) => {
        const x = pts[(points as { dataIndex: number }[])[0].dataIndex]
        return `${x.label}<br/>P&L: <b>${money(x.pnl, ccy)}</b> (${pct(x.return, 2, true)})<br/>Сделок: ${x.trades} · WR ${pct(x.win_rate, 0)}`
      },
    },
    xAxis: catAxis(
      tokens,
      pts.map((x) => x.label),
      { axisLabel: { color: tokens.muted, fontSize: 10, rotate: period === 'weekly' ? 45 : 0 } },
    ),
    yAxis: valueAxis(tokens, kfmt),
    series: [{ type: 'bar', barMaxWidth: 28, data: pts.map((x) => barItem(tokens, x.pnl)) }],
  }

  const dailyPct: Opt = {
    ...base,
    tooltip: tipAxis((v) => pct(Number(v), 2, true)),
    xAxis: catAxis(
      tokens,
      charts.daily.map((x) => dayjs(x.date).format('DD.MM.YY')),
    ),
    yAxis: valueAxis(tokens, (v) => pct(v, 1)),
    dataZoom: [{ type: 'inside' }],
    series: [
      {
        type: 'bar',
        barMaxWidth: 14,
        data: charts.daily.map((x) => barItem(tokens, x.return)),
        markLine: {
          silent: true,
          symbol: 'none',
          lineStyle: { color: tokens.warn, width: 1.5, type: 'solid' },
          label: {
            color: tokens.warn,
            formatter: `лимит −${pct(charts.limit_day, 1)}`,
            position: 'insideStartTop',
          },
          data: [{ yAxis: -charts.limit_day }],
        },
      },
    ],
  }

  const rHist: Opt = {
    ...base,
    tooltip: tipAxis((v) => `${v} сделок`),
    xAxis: catAxis(
      tokens,
      charts.r_hist.map((b) => num(b.from, 1)),
    ),
    yAxis: valueAxis(tokens, (v) => num(v, 0), { minInterval: 1 }),
    series: [
      {
        type: 'bar',
        barCategoryGap: '8%',
        data: charts.r_hist.map((b) => ({
          value: b.count,
          itemStyle: { color: b.from >= 0 ? tokens.pos : tokens.neg, borderRadius: 0 },
        })),
      },
    ],
  }

  const cumR: Opt = {
    ...base,
    tooltip: tipAxis((v) => rMult(Number(v))),
    xAxis: catAxis(tokens, seqs),
    yAxis: valueAxis(tokens, (v) => `${num(v, 0)}R`),
    series: [
      {
        type: 'line',
        showSymbol: false,
        lineStyle: { width: 2, color: tokens.series[6] },
        data: charts.equity.map((p) => p.cum_r),
      },
    ],
  }

  const groupVal = (g: GroupStats) =>
    metric === 'pnl' ? g.pnl : metric === 'avg_r' ? g.avg_r : g.win_rate
  const groupFmt = (v: number) =>
    metric === 'pnl' ? kfmt(v) : metric === 'avg_r' ? `${num(v, 1)}R` : pct(v, 0)
  const groupTip = (v: unknown) =>
    metric === 'pnl'
      ? money(Number(v), ccy)
      : metric === 'avg_r'
        ? rMult(Number(v))
        : pct(Number(v), 1)
  const groupBar = (
    rows: GroupStats[],
    label: (k: GroupStats['key']) => string,
    horizontal = false,
  ): Opt => {
    const data = rows.map((g) =>
      metric === 'win_rate'
        ? { value: g.win_rate, itemStyle: { color: tokens.series[0], borderRadius: 0 } }
        : barItem(tokens, groupVal(g)),
    )
    const cats = rows.map((g) => label(g.key))
    const tooltip = {
      ...base.tooltip,
      trigger: 'axis' as const,
      formatter: (params: unknown) => {
        const g = rows[(params as { dataIndex: number }[])[0].dataIndex]
        return `${label(g.key)}<br/>${groupTip(groupVal(g))}<br/>Сделок: ${g.trades} · WR ${pct(g.win_rate, 0)} · ${rMult(g.avg_r)}`
      },
    }
    if (horizontal) {
      return {
        ...base,
        tooltip,
        grid: { ...base.grid, left: 8 },
        yAxis: catAxis(tokens, cats, { inverse: true }),
        xAxis: valueAxis(tokens, groupFmt),
        series: [
          {
            type: 'bar',
            barMaxWidth: 18,
            data: data.map((x) => ({ ...x, itemStyle: { ...x.itemStyle, borderRadius: 0 } })),
          },
        ],
      }
    }
    return {
      ...base,
      tooltip,
      xAxis: catAxis(tokens, cats),
      yAxis: valueAxis(tokens, groupFmt),
      series: [{ type: 'bar', barMaxWidth: 36, data }],
    }
  }

  const hm = charts.heatmap
  const hours = [...new Set(hm.map((c) => c.hour))].sort((a, b) => a - b)
  const hmMax = Math.max(...hm.map((c) => Math.abs(c.pnl)), 1)
  const heatmap: Opt = {
    ...base,
    tooltip: {
      ...base.tooltip,
      formatter: (point: unknown) => {
        const v = (point as { value: [number, number, number, number] }).value
        const c = hm.find((x) => x.hour === hours[v[0]] && x.weekday === v[1])!
        return `${WEEKDAYS[c.weekday]}, ${c.hour}:00<br/>Сделок: ${c.trades}<br/>P&L: <b>${money(c.pnl, ccy)}</b><br/>Ср. R: ${rMult(c.avg_r)}`
      },
    },
    grid: { ...base.grid, bottom: 40 },
    xAxis: catAxis(
      tokens,
      hours.map((h) => `${h}:00`),
    ),
    yAxis: catAxis(tokens, WEEKDAYS, { inverse: true }),
    visualMap: {
      show: true,
      min: -hmMax,
      max: hmMax,
      dimension: 3,
      orient: 'horizontal',
      left: 'center',
      bottom: 0,
      itemHeight: 140,
      inRange: { color: [tokens.neg, tokens.surface2, tokens.pos] },
      textStyle: { color: tokens.muted },
      text: ['прибыль', 'убыток'],
    },
    series: [
      {
        type: 'heatmap',
        data: hm.map((c) => [hours.indexOf(c.hour), c.weekday, c.trades, c.pnl]),
        label: {
          show: true,
          color: tokens.text,
          fontSize: 11,
          formatter: (param: unknown) => String((param as { value: number[] }).value[2]),
        },
        itemStyle: { borderColor: tokens.surface, borderWidth: 2, borderRadius: 2 },
      },
    ],
  }

  const rollX = charts.rolling.map((x) => x.seq)
  const rollWr: Opt = {
    ...base,
    tooltip: tipAxis((v) => pct(Number(v), 1)),
    xAxis: catAxis(tokens, rollX),
    yAxis: valueAxis(tokens, (v) => pct(v, 0), { min: 0, max: 1 }),
    series: [
      {
        type: 'line',
        showSymbol: false,
        lineStyle: { width: 2, color: tokens.series[0] },
        data: charts.rolling.map((x) => (x.full ? x.win_rate : null)),
        markLine: {
          silent: true,
          symbol: 'none',
          lineStyle: { color: tokens.muted, type: 'solid', width: 1 },
          label: { show: false },
          data: [{ yAxis: 0.5 }],
        },
      },
    ],
  }
  const rollR: Opt = {
    ...base,
    tooltip: tipAxis((v) => rMult(Number(v))),
    xAxis: catAxis(tokens, rollX),
    yAxis: valueAxis(tokens, (v) => `${num(v, 1)}R`),
    series: [
      {
        type: 'line',
        showSymbol: false,
        lineStyle: { width: 2, color: tokens.series[6] },
        data: charts.rolling.map((x) => (x.full ? x.avg_r : null)),
        markLine: {
          silent: true,
          symbol: 'none',
          lineStyle: { color: tokens.muted, type: 'solid', width: 1 },
          label: { show: false },
          data: [{ yAxis: 0 }],
        },
      },
    ],
  }

  const runs = charts.streaks.filter((s) => s.type !== 'be')
  const streaks: Opt = {
    ...base,
    tooltip: {
      ...base.tooltip,
      trigger: 'axis',
      formatter: (params: unknown) => {
        const s = runs[(params as { dataIndex: number }[])[0].dataIndex]
        return `${s.type === 'win' ? 'Победы' : 'Поражения'}: ${s.length} подряд<br/>Сделки №${s.start_seq}–${s.end_seq}<br/>${fmtDate(s.start)} – ${fmtDate(s.end)}<br/>P&L: ${money(s.pnl, ccy)}`
      },
    },
    xAxis: catAxis(
      tokens,
      runs.map((s) => s.start_seq),
      { axisLabel: { show: false } },
    ),
    yAxis: valueAxis(tokens, (v) => num(Math.abs(v), 0), { minInterval: 1 }),
    series: [
      {
        type: 'bar',
        barCategoryGap: '20%',
        data: runs.map((s) => barItem(tokens, s.type === 'win' ? s.length : -s.length)),
      },
    ],
  }

  const goals: Opt = {
    ...base,
    tooltip: tipAxis((v) => pct(Number(v), 2)),
    xAxis: catAxis(
      tokens,
      charts.goal_weeks.map((w) => dayjs(w.start).format('DD.MM')),
    ),
    yAxis: valueAxis(tokens, (v) => pct(v, 0)),
    dataZoom: [{ type: 'inside' }],
    series: [
      {
        type: 'bar',
        name: 'Факт',
        barMaxWidth: 16,
        data: charts.goal_weeks.map((w) => ({
          value: w.return,
          itemStyle: { color: tokens.series[0], borderRadius: 0 },
        })),
      },
      {
        type: 'line',
        name: 'Цель',
        showSymbol: false,
        step: 'middle',
        lineStyle: { width: 2, color: tokens.series[1] },
        data: charts.goal_weeks.map((w) => w.goal_return),
      },
    ],
  }

  const planLabels = charts.by_plan.map((g) =>
    g.key === 'Да' ? 'План соблюдён' : g.key === 'Нет' ? 'План нарушен' : 'Не отмечено',
  )
  const planChart = (
    title: string,
    vals: number[],
    fmt: (v: number) => string,
    signed: boolean,
  ): Opt => ({
    ...base,
    title: {
      text: title,
      textStyle: { color: tokens.text2, fontSize: 12, fontWeight: 600 },
      left: 0,
      top: 0,
    },
    grid: { ...base.grid, top: 30 },
    tooltip: tipAxis((v) => fmt(Number(v))),
    xAxis: catAxis(tokens, planLabels),
    yAxis: valueAxis(tokens, fmt),
    series: [
      {
        type: 'bar',
        barMaxWidth: 40,
        label: {
          show: true,
          position: 'top',
          color: tokens.text2,
          formatter: (param: unknown) => fmt(Number((param as { value: number }).value)),
        },
        data: vals.map((v) =>
          signed
            ? barItem(tokens, v)
            : { value: v, itemStyle: { color: tokens.series[0], borderRadius: 0 } },
        ),
      },
    ],
  })

  return {
    equity,
    underwater,
    calendar,
    calendarHeight,
    periods,
    dailyPct,
    rHist,
    cumR,
    heatmap,
    rollWr,
    rollR,
    streaks,
    goals,
    byGrade: groupBar(charts.by_grade, (k) => (k === '—' ? 'Без оценки' : String(k))),
    bySetup: groupBar(charts.by_setup, String, true),
    byInstrument: groupBar(charts.by_instrument, String, true),
    byDirection: groupBar(charts.by_direction, (k) => DIRECTION_RU[k as 'long'] ?? String(k)),
    byWeekday: groupBar(charts.by_weekday, (k) => WEEKDAYS[Number(k)]),
    byTimeframe: groupBar(charts.by_timeframe, (k) => (k === '—' ? 'Не указан' : String(k))),
    byStyle: groupBar(charts.by_style, (k) => (k === '—' ? 'Не указан' : String(k))),
    byExecution: groupBar(charts.by_execution, (k) => (k === '—' ? 'Не указана' : String(k)), true),
    planR: planChart(
      'Средний R',
      charts.by_plan.map((g) => g.avg_r),
      (v) => rMult(v),
      true,
    ),
    planWr: planChart(
      'Win rate',
      charts.by_plan.map((g) => g.win_rate),
      (v) => pct(v, 0),
      false,
    ),
    planPnl: planChart(
      `P&L, ${ccy}`,
      charts.by_plan.map((g) => g.pnl),
      kfmt,
      true,
    ),
  }
}
