import { useQuery, useQueryClient } from '@tanstack/react-query'
import dayjs from 'dayjs'
import type { EChartsOption } from 'echarts'
import { Check, Clock, Target, X } from 'lucide-react'
import { useMemo, useState } from 'react'
import { api } from '../../api'
import { axisStyle, baseOption, ChartCard, EChart, useChartTokens } from '../../charts/EChart'
import { Loading, Modal, Stat } from '../../components/ui'
import { parseNum } from '../../finStore'
import { fmtDate, money, num, pct } from '../../format'
import { useToast } from '../../store'

interface IncomeMonth {
  start: string; label: string; work: number; trading: number; from_capital: number; total: number; expense: number
  capital_start: number; yield: number | null
}
interface Goal {
  goal: number; goal_date: string | null; capital: number; trading_capital: number
  month: IncomeMonth & {
    goal: number; share: number | null; remaining: number; work_expected: number
    capital_month_pct: number | null; capital_month_pct_trading: number | null
    capital_left: number; capital_left_pct: number | null; capital_left_pct_trading: number | null
    days_left: number; trading_days_left: number; per_day: number | null; per_day_pct_trading: number | null
  }
  months: IncomeMonth[]
  pace: { months_used: number; avg_total: number; share_of_goal: number | null; work: number; expense: number; saving: number
    yield: number; need_from_capital: number; capital_needed: number | null; months: number | null; date: string | null }
  scenarios: { yield: number; capital_needed: number; months: number | null; date: string | null }[]
  target: { date: string; months: number; yield: number | null; saving_needed: number | null } | null
  plan: Plan
}
interface PlanRow {
  start: string; label: string; kind: 'past' | 'current' | 'future'; status: 'done' | 'missed' | 'running' | 'planned' | 'impossible' | 'no_capital'
  capital_start: number; plan_pct: number | null; plan_rub: number | null; fact_rub: number | null; fact_pct: number | null
  remaining: number | null; diff: number | null
}
interface Plan { mode: 'date' | 'month'; rows: PlanRow[]; done: number; missed: number; first_pct: number | null; current_pct: number | null; rebuilt: boolean }
interface Split { capital_start: number; capital_end: number; delta: number; pct: number | null; savings: number; trading: number; moved: number; other: number }
interface Change {
  capital: number
  windows: (Split & { label: string; from: string; full: boolean })[]
  months: (Split & { start: string; label: string; running: boolean })[]
  series: { date: string; capital: number }[]
  drawdown: { max: number; at: string | null; from: string | null; peak: number; peak_at: string | null; current: number }
  best: (Split & { label: string }) | null; worst: (Split & { label: string }) | null
  avg_delta: number; avg_pct: number; avg_months: number; trading_share_year: number | null
}

const rub = (v: number | null | undefined, sign = false) => (v == null ? '—' : money(v, 'RUB', { int: true, sign }))
const yearly = (y: number) => Math.pow(1 + y, 12) - 1
const dur = (m: number) => {
  const y = Math.floor(m / 12), r = m % 12
  return [y ? `${y} г.` : '', r ? `${r} мес.` : ''].filter(Boolean).join(' ') || 'уже сейчас'
}
const cls = (v: number | null | undefined) => (v == null ? '' : v > 0 ? 'pos' : v < 0 ? 'neg' : '')
const short = (v: number) => (Math.abs(v) >= 1e6 ? `${num(v / 1e6, 1)} млн` : `${num(v / 1e3, 0)} тыс`)

function GoalModal({ g, onClose }: { g: Goal; onClose: () => void }) {
  const qc = useQueryClient()
  const toast = useToast()
  const [goal, setGoal] = useState(String(g.goal))
  const [date, setDate] = useState(g.goal_date ?? '')
  const save = async () => {
    try {
      qc.setQueryData(['fin', 'income-goal'], await api.put<Goal>('/api/fin/income-goal', { goal: parseNum(goal), goal_date: date || null }))
      onClose()
    } catch (e) {
      toast('error', (e as Error).message)
    }
  }
  return (
    <Modal title="Цель дохода в месяц" onClose={onClose}>
      <div className="form-grid" style={{ gridTemplateColumns: 'repeat(2, minmax(0, 1fr))' }}>
        <div className="field"><label>Доход в месяц, ₽</label><input autoFocus inputMode="decimal" value={goal} onChange={(e) => setGoal(e.target.value)} />
          <span className="help">весь доход: работа, трейдинг, доходы от капитала</span></div>
        <div className="field"><label>Хочу выйти к дате</label><input type="date" value={date} onChange={(e) => setDate(e.target.value)} />
          <span className="help">необязательно: посчитаю, что для этого нужно</span></div>
      </div>
      <div className="row" style={{ marginTop: 16, justifyContent: 'flex-end' }}>
        <button className="btn" onClick={onClose}>Отмена</button>
        <button className="btn btn-primary" onClick={save} disabled={!(parseNum(goal) > 0)}>Сохранить</button>
      </div>
    </Modal>
  )
}

/** Доход по месяцам: работа, трейдинг, доходы от капитала — столбиками; цель — пунктиром. */
function IncomeChart({ g }: { g: Goal }) {
  const t = useChartTokens()
  const S = [{ k: 'work', name: 'Работа и прочее', c: t.series[0] }, { k: 'trading', name: 'Трейдинг', c: t.series[1] },
    { k: 'from_capital', name: 'Доходы от капитала', c: t.series[2] }] as const
  const option = useMemo(() => ({
    ...baseOption(t),
    grid: { left: 8, right: 56, top: 18, bottom: 4, containLabel: true },
    tooltip: { ...baseOption(t).tooltip, trigger: 'axis' as const,
      formatter: (ps: unknown) => {
        const m = g.months[(ps as { dataIndex: number }[])[0].dataIndex]
        return `<b>${m.label}</b><br/>доход <b>${rub(m.total)}</b> · ${pct(m.total / g.goal, 0)} цели`
          + S.map((s) => `<br/>· ${s.name.toLowerCase()} ${rub(m[s.k], true)}`).join('') + `<br/>расходы ${rub(m.expense)}`
      } },
    xAxis: { type: 'category' as const, data: g.months.map((m) => dayjs(m.start).format('MMM YY')), ...axisStyle(t), splitLine: { show: false } },
    yAxis: { type: 'value' as const, ...axisStyle(t), axisLabel: { color: t.muted, fontSize: 11, formatter: short } },
    series: S.map((s, i) => ({
      name: s.name, type: 'bar' as const, stack: 'i', stackStrategy: 'samesign', barMaxWidth: 34, itemStyle: { color: s.c },
      data: g.months.map((m) => Math.round(m[s.k])),
      ...(i === 0 ? { markLine: { silent: true, symbol: 'none', data: [{ yAxis: g.goal }], lineStyle: { color: t.pos, type: 'dashed' as const, width: 2 },
        label: { formatter: 'цель', color: t.pos, position: 'end' as const } } } : {}),
    })),
  }) as unknown as EChartsOption, [g, t])
  return (
    <ChartCard title="Доход по месяцам" hint="пунктир — цель" legend={S.map((s) => ({ label: s.name, color: s.c }))}
      table={{ columns: ['Месяц', 'Доход, ₽', 'Работа, ₽', 'Трейдинг, ₽', 'От капитала, ₽', 'Расходы, ₽', '% цели'],
        rows: g.months.map((m) => [m.label, Math.round(m.total), Math.round(m.work), Math.round(m.trading), Math.round(m.from_capital),
          Math.round(m.expense), pct(m.total / g.goal, 0)]) }}>
      <EChart option={option} height={280} ariaLabel="Доход по месяцам и цель" />
    </ChartCard>
  )
}

/** Изменение капитала по месяцам: из чего сложилось — сбережения, трейдинг, переоценка и прочее. */
function ChangeChart({ c }: { c: Change }) {
  const t = useChartTokens()
  const S = [{ k: 'savings', name: 'Сбережения', c: t.series[0] }, { k: 'trading', name: 'Трейдинг', c: t.series[1] },
    { k: 'moved', name: 'Ввод и вывод', c: t.series[4] }, { k: 'other', name: 'Переоценка и прочее', c: t.series[3] }] as const
  const option = useMemo(() => ({
    ...baseOption(t),
    grid: { left: 8, right: 16, top: 18, bottom: 4, containLabel: true },
    tooltip: { ...baseOption(t).tooltip, trigger: 'axis' as const,
      formatter: (ps: unknown) => {
        const m = c.months[(ps as { dataIndex: number }[])[0].dataIndex]
        return `<b>${m.label}${m.running ? ' (идёт)' : ''}</b><br/>капитал ${rub(m.delta, true)} · ${m.pct != null ? pct(m.pct, 2, true) : '—'}`
          + S.map((s) => `<br/>· ${s.name.toLowerCase()} ${rub(m[s.k], true)}`).join('') + `<br/>на конец ${rub(m.capital_end)}`
      } },
    xAxis: { type: 'category' as const, data: c.months.map((m) => dayjs(m.start).format('MMM YY')), ...axisStyle(t), splitLine: { show: false } },
    yAxis: { type: 'value' as const, ...axisStyle(t), axisLabel: { color: t.muted, fontSize: 11, formatter: short } },
    series: S.map((s) => ({ name: s.name, type: 'bar' as const, stack: 'c', stackStrategy: 'samesign', barMaxWidth: 34,
      itemStyle: { color: s.c }, data: c.months.map((m) => Math.round(m[s.k])) })),
  }) as unknown as EChartsOption, [c, t])
  return (
    <ChartCard title="Изменение капитала по месяцам" hint="из чего сложился прирост" legend={S.map((s) => ({ label: s.name, color: s.c }))}
      table={{ columns: ['Месяц', 'Изменение, ₽', '%', 'Сбережения, ₽', 'Трейдинг, ₽', 'Ввод и вывод, ₽', 'Прочее, ₽', 'На конец, ₽'],
        rows: c.months.map((m) => [m.label, Math.round(m.delta), m.pct != null ? pct(m.pct, 2) : '—', Math.round(m.savings),
          Math.round(m.trading), Math.round(m.moved), Math.round(m.other), Math.round(m.capital_end)]) }}>
      <EChart option={option} height={260} ariaLabel="Изменение капитала по месяцам" />
    </ChartCard>
  )
}

/** Рост капитала в % по месяцам: зелёный — вырос, красный — уменьшился. */
function PctChart({ c }: { c: Change }) {
  const t = useChartTokens()
  const ms = c.months.filter((m) => m.pct != null)
  const option = useMemo(() => ({
    ...baseOption(t),
    grid: { left: 8, right: 16, top: 18, bottom: 4, containLabel: true },
    tooltip: { ...baseOption(t).tooltip, trigger: 'axis' as const,
      formatter: (ps: unknown) => { const m = ms[(ps as { dataIndex: number }[])[0].dataIndex]; return `<b>${m.label}</b><br/>${pct(m.pct, 2, true)} · ${rub(m.delta, true)}` } },
    xAxis: { type: 'category' as const, data: ms.map((m) => dayjs(m.start).format('MMM YY')), ...axisStyle(t), splitLine: { show: false } },
    yAxis: { type: 'value' as const, ...axisStyle(t), axisLabel: { color: t.muted, fontSize: 11, formatter: (v: number) => `${num(v * 100, 0)}%` } },
    series: [{ type: 'bar' as const, barMaxWidth: 28, data: ms.map((m) => ({ value: m.pct,
      itemStyle: { color: (m.pct ?? 0) >= 0 ? t.pos : t.neg, borderRadius: (m.pct ?? 0) >= 0 ? [4, 4, 0, 0] : [0, 0, 4, 4] } })),
      markLine: { silent: true, symbol: 'none', label: { color: t.muted, fontSize: 10, formatter: 'в среднем' },
        data: [{ yAxis: c.avg_pct }], lineStyle: { color: t.text2, type: 'dashed' as const } } }],
  }) as unknown as EChartsOption, [ms, c.avg_pct, t])
  return (
    <ChartCard title="Рост капитала, % в месяц" hint={`пунктир — среднее за ${c.avg_months} мес.`}
      table={{ columns: ['Месяц', '%', 'Изменение, ₽'], rows: ms.map((m) => [m.label, pct(m.pct, 2), Math.round(m.delta)]) }}>
      <EChart option={option} height={220} ariaLabel="Рост капитала в процентах по месяцам" />
    </ChartCard>
  )
}

/** Капитал по неделям и его пик: расстояние между линиями — просадка от максимума. */
function PeakChart({ c }: { c: Change }) {
  const t = useChartTokens()
  const option = useMemo(() => {
    let peak = -Infinity
    const peaks = c.series.map((p) => (peak = Math.max(peak, p.capital)))
    return {
      ...baseOption(t),
      grid: { left: 8, right: 16, top: 18, bottom: 4, containLabel: true },
      tooltip: { ...baseOption(t).tooltip, trigger: 'axis' as const,
        formatter: (ps: unknown) => {
          const i = (ps as { dataIndex: number }[])[0].dataIndex
          const dd = peaks[i] > 0 ? c.series[i].capital / peaks[i] - 1 : 0
          return `${fmtDate(c.series[i].date)}<br/>капитал <b>${rub(c.series[i].capital)}</b><br/>пик ${rub(peaks[i])}${dd < 0 ? ` · ${pct(dd, 1)}` : ''}`
        } },
      xAxis: { type: 'category' as const, data: c.series.map((p) => dayjs(p.date).format('DD.MM.YY')), ...axisStyle(t), splitLine: { show: false },
        axisLabel: { color: t.muted, fontSize: 10, hideOverlap: true } },
      yAxis: { type: 'value' as const, scale: true, ...axisStyle(t), axisLabel: { color: t.muted, fontSize: 11, formatter: short } },
      series: [
        { name: 'Пик', type: 'line' as const, step: 'end' as const, data: peaks.map(Math.round), showSymbol: false, lineStyle: { color: t.text2, width: 1, type: 'dashed' as const } },
        { name: 'Капитал', type: 'line' as const, data: c.series.map((p) => Math.round(p.capital)), showSymbol: false, lineStyle: { color: t.accent, width: 2 },
          areaStyle: { color: { type: 'linear' as const, x: 0, y: 0, x2: 0, y2: 1, colorStops: [{ offset: 0, color: t.accent + '33' }, { offset: 1, color: t.accent + '00' }] } } },
      ],
    } as unknown as EChartsOption
  }, [c, t])
  return (
    <ChartCard title="Капитал и его пик" hint="по неделям; разрыв между линиями — просадка от максимума"
      legend={[{ label: 'Капитал', color: t.accent }, { label: 'Пик', color: t.text2 }]}>
      <EChart option={option} height={240} ariaLabel="Капитал по неделям и его максимум" />
    </ChartCard>
  )
}

const STATUS: Record<PlanRow['status'], { icon: React.ReactNode; text: string; cls: string }> = {
  done: { icon: <Check size={15} />, text: 'выполнено', cls: 'st-done' },
  missed: { icon: <X size={15} />, text: 'не выполнено', cls: 'st-missed' },
  running: { icon: <Clock size={14} />, text: 'идёт', cls: 'st-running' },
  planned: { icon: null, text: 'план', cls: 'st-planned' },
  impossible: { icon: <X size={15} />, text: 'недостижимо', cls: 'st-missed' },
  no_capital: { icon: null, text: 'нет капитала', cls: 'st-planned' },
}

/** План по месяцам: сколько % капитала нужно заработать в каждом месяце, факт и ✓/✗. Провал — план следующих месяцев выше. */
function PlanTable({ g, onGoal }: { g: Goal; onGoal: () => void }) {
  const [all, setAll] = useState(false)
  const p = g.plan
  const past = p.rows.filter((r) => r.kind !== 'future')
  const future = p.rows.filter((r) => r.kind === 'future')
  const shown = [...past, ...(all ? future : future.slice(0, 6))]
  return (
    <div className="card" style={{ overflowX: 'auto' }}>
      <div className="card-head"><h3>План по месяцам</h3>
        <span className="hint">{p.mode === 'date' ? `сколько % капитала нужно заработать каждый месяц, чтобы выйти на ${rub(g.goal)} к ${dayjs(g.goal_date).format('D MMMM YYYY')}`
          : `сколько % капитала нужно заработать, чтобы доход месяца был ${rub(g.goal)}`}</span>
        <div className="right small"><span className="st-done">✓ {p.done}</span> · <span className="st-missed">✗ {p.missed}</span></div></div>
      {p.rebuilt && p.first_pct != null && p.current_pct != null && (
        <div className={`${p.current_pct > p.first_pct ? 'warn-box' : 'ok-box'} small`} style={{ marginBottom: 10 }}>
          План перестроен: был {pct(p.first_pct, 2)} в месяц, сейчас {pct(p.current_pct, 2)} —
          {p.current_pct > p.first_pct ? ' невыполненные месяцы нужно догонять.' : ' перевыполнение снизило нагрузку.'}</div>
      )}
      {p.mode === 'month' && <div className="small muted" style={{ marginBottom: 8 }}>
        <button className="link-btn" onClick={onGoal}>Задайте дату цели</button> — план выстроится по месяцам до неё и будет перестраиваться после невыполненных месяцев.</div>}
      {!shown.length ? <div className="muted small">Нет данных — добавьте операции и сделки.</div> : (
        <table className="table plan-table">
          <thead><tr><th>Месяц</th><th className="r">Капитал на начало</th><th className="r">План, %</th><th className="r">План, ₽</th>
            <th className="r">Факт, ₽</th><th className="r">Факт, %</th><th className="r">Осталось</th><th>Статус</th></tr></thead>
          <tbody>{shown.map((r) => {
            const st = STATUS[r.status]
            return (
              <tr key={r.start} className={`plan-${r.kind}`}>
                <td className="nowrap"><b>{r.label}</b></td>
                <td className="r num">{rub(r.capital_start)}{r.kind === 'future' && <span className="muted small"> прогноз</span>}</td>
                <td className="r num"><b>{r.plan_pct != null ? pct(r.plan_pct, 2) : '—'}</b></td>
                <td className="r num">{rub(r.plan_rub)}</td>
                <td className={`r num ${cls(r.fact_rub)}`}>{r.fact_rub != null ? rub(r.fact_rub, true) : ''}</td>
                <td className={`r num ${cls(r.fact_pct)}`}>{r.fact_pct != null ? pct(r.fact_pct, 2, true) : ''}</td>
                <td className="r num">{r.kind === 'current' ? (r.remaining ? <b>{rub(r.remaining)}</b> : '—')
                  : r.kind === 'past' && r.diff != null ? <span className={cls(r.diff)}>{rub(r.diff, true)}</span> : ''}</td>
                <td className="nowrap"><span className={`plan-st ${st.cls}`}>{st.icon}{st.text}</span></td>
              </tr>
            )
          })}</tbody>
        </table>
      )}
      {future.length > 6 && <button className="link-btn small" style={{ marginTop: 8 }} onClick={() => setAll(!all)}>
        {all ? 'Свернуть' : `Показать все ${future.length} мес. до цели`}</button>}
      <div className="small muted" style={{ marginTop: 8 }}>Факт — трейдинг и доходы от капитала (работа в план не входит: она уже учтена в цели).
        «Осталось» у прошлых месяцев — перевыполнение (+) или недобор (−). План каждого месяца считается на его начало.</div>
    </div>
  )
}

/** Доход и капитал: цель дохода в месяц (сколько % капитала добрать, когда выйду на цель) и как меняется капитал. */
export default function Growth() {
  const gq = useQuery({ queryKey: ['fin', 'income-goal'], queryFn: () => api.get<Goal>('/api/fin/income-goal') })
  const cq = useQuery({ queryKey: ['fin', 'capital-change'], queryFn: () => api.get<Change>('/api/fin/capital/change') })
  const [edit, setEdit] = useState(false)
  const g = gq.data, c = cq.data
  if (!g || !c) return <Loading />
  const m = g.month, pace = g.pace
  const [wWeek, wMonth, , wYear, wAll] = c.windows
  const hasTrading = g.trading_capital > 0
  return (
    <>
      <div className="page-head">
        <h1>Доход и капитал</h1>
        <span className="sub">цель {rub(g.goal)} в месяц · рост капитала и из чего он складывается</span>
        <div className="actions"><button className="btn btn-primary" onClick={() => setEdit(true)}><Target size={15} /> Цель дохода</button></div>
      </div>
      <div className="stack">
        <div className="stats-grid">
          <Stat big label="Капитал" value={rub(c.capital)} foot={<>за месяц <span className={cls(wMonth.delta)}>{rub(wMonth.delta, true)}</span> · {wMonth.pct != null ? pct(wMonth.pct, 1, true) : '—'}</>} />
          <Stat big label={wYear.full ? 'Рост за год' : `Рост с ${fmtDate(wYear.from)}`} value={wYear.pct != null ? pct(wYear.pct, 1, true) : '—'} cls={cls(wYear.delta)}
            foot={`${rub(wYear.delta, true)}${c.trading_share_year != null ? ` · трейдинг ${pct(c.trading_share_year, 0)} прироста` : ''}`} />
          <Stat big label="Средний прирост в месяц" value={rub(c.avg_delta, true)} cls={cls(c.avg_delta)}
            foot={`${pct(c.avg_pct, 2, true)} в месяц · ≈ ${pct(yearly(c.avg_pct), 0, true)} годовых · ${c.avg_months} мес.`} />
          <Stat big label="Просадка от пика" value={c.drawdown.current < 0 ? pct(c.drawdown.current, 1) : 'на пике'} cls={c.drawdown.current < 0 ? 'neg' : 'pos'}
            foot={`худшая ${c.drawdown.max < 0 ? `${pct(c.drawdown.max, 1)}${c.drawdown.at ? ` (${fmtDate(c.drawdown.at)})` : ''}` : 'не было'} · пик ${rub(c.drawdown.peak)}`} />
        </div>

        <div className="grid grid-2" style={{ alignItems: 'start' }}>
          <div className="card">
            <div className="card-head"><h3>{m.label}: цель {rub(g.goal)}</h3><span className="hint">{m.trading_days_left} торг. дн. до конца месяца</span></div>
            <div className="row" style={{ alignItems: 'baseline', gap: 10 }}>
              <span className={`big-num ${cls(m.total)}`}>{rub(m.total)}</span><span className="muted">заработано</span>
              <span className="grow" /><b className="num">{m.share != null ? pct(Math.max(m.share, 0), 0) : '—'}</b>
            </div>
            <div className="progress" style={{ height: 10, margin: '10px 0 16px' }}><span style={{ width: `${Math.min(Math.max(m.share ?? 0, 0), 1) * 100}%`, background: 'var(--pos)' }} /></div>
            <div className="kv">
              <span>Осталось до цели</span><span><b>{rub(m.remaining)}</b></span>
              <span>Работа и прочее</span><span>{rub(m.work, true)}{m.work < m.work_expected ? <span className="muted"> · ждём ≈ {rub(m.work_expected)}</span> : null}</span>
              <span>Трейдинг</span><span className={cls(m.trading)}>{rub(m.trading, true)}</span>
              <span>Доходы от капитала</span><span className={cls(m.from_capital)}>{rub(m.from_capital, true)}</span>
            </div>
            <div className="need-box">
              <div className="small muted">Сколько должен заработать капитал в этом месяце, если работа принесёт ≈ {rub(m.work_expected)}</div>
              <div className="need-row"><span>За месяц</span>
                <b>{m.capital_month_pct != null ? pct(m.capital_month_pct, 2) : '—'}</b><span className="muted">капитала</span>
                {hasTrading && m.capital_month_pct_trading != null && <><b>{pct(m.capital_month_pct_trading, 2)}</b><span className="muted">торгового</span></>}</div>
              <div className="need-row"><span>Ещё осталось</span>
                <b>{rub(m.capital_left)}</b>
                {m.capital_left > 0 && hasTrading && m.capital_left_pct_trading != null && <><b>{pct(m.capital_left_pct_trading, 2)}</b><span className="muted">торгового</span></>}</div>
              {m.capital_left > 0 && m.per_day != null && <div className="need-row"><span>В торговый день</span>
                <b>{rub(m.per_day)}</b>{hasTrading && m.per_day_pct_trading != null && <><b>{pct(m.per_day_pct_trading, 2)}</b><span className="muted">торгового</span></>}</div>}
              {m.capital_left === 0 && <div className="pos small" style={{ marginTop: 4 }}>Капитал свою часть цели этого месяца уже сделал.</div>}
            </div>
          </div>

          <div className="card">
            <div className="card-head"><h3>Когда выйду на {rub(g.goal)} в месяц</h3></div>
            <div className="kv" style={{ marginBottom: 12 }}>
              <span>Средний доход сейчас</span><span><b>{rub(pace.avg_total)}</b> · {pace.share_of_goal != null ? pct(pace.share_of_goal, 0) : '—'} цели</span>
              <span>Работа и прочее</span><span>{rub(pace.work)} в месяц</span>
              <span>Капиталу нужно давать</span><span><b>{rub(pace.need_from_capital)}</b> в месяц</span>
              <span>Доходность капитала</span><span className={cls(pace.yield)}>{pct(pace.yield, 2)} в месяц · ≈ {pct(yearly(pace.yield), 0)} годовых</span>
              <span>Сбережения от работы</span><span className={cls(pace.saving)}>{rub(pace.saving, true)} в месяц</span>
            </div>
            <p style={{ margin: '0 0 10px' }}>
              {pace.need_from_capital === 0 ? <>Работа уже даёт цель — дальше всё, что приносит капитал, сверху.</>
                : pace.yield <= 0 ? <>Капитал пока не приносит дохода — по текущему темпу цель не достигается. Ниже — сценарии доходности.</>
                  : pace.months === 0 ? <>По текущему темпу цель уже достигнута.</>
                    : pace.months != null ? <>При текущем темпе — через <b>{dur(pace.months)}</b>, к <b>{dayjs(pace.date).format('MMMM YYYY')}</b>.
                      Для этого капитал должен вырасти до <b>{rub(pace.capital_needed)}</b> (сейчас {rub(g.capital)}).</>
                      : <>При текущем темпе цель не достигается за 50 лет.</>}
            </p>
            {pace.saving < 0 && <div className="warn-box small">Расходы больше дохода от работы на {rub(-pace.saving)} в месяц — капитал проедается.</div>}
            {g.target && (
              <div className="target-box">
                <b>Чтобы выйти к {dayjs(g.target.date).format('D MMMM YYYY')}</b> <span className="muted">({dur(g.target.months)})</span>
                <div>· капитал должен приносить <b>{g.target.yield != null ? pct(g.target.yield, 2) : 'больше 100%'}</b> в месяц
                  {g.target.yield != null && <span className="muted"> (≈ {pct(yearly(g.target.yield), 0)} годовых)</span>}</div>
                {g.target.saving_needed != null && <div>· или откладывать <b>{rub(g.target.saving_needed)}</b> в месяц при текущей доходности</div>}
              </div>
            )}
            {g.scenarios.length > 0 && <table className="table compact" style={{ marginTop: 12 }}>
              <thead><tr><th>Капитал приносит в месяц</th><th className="r">≈ в год</th><th className="r">Нужен капитал</th><th className="r">Срок</th><th className="r">Дата</th></tr></thead>
              <tbody>{g.scenarios.map((s) => {
                const mine = pace.yield > 0 && Math.abs(s.yield - pace.yield) < 5e-5
                return (
                  <tr key={s.yield} className={mine ? 'selected' : ''}>
                    <td>{pct(s.yield, 2)}{mine && <span className="badge" style={{ marginLeft: 6 }}>ваш темп</span>}</td>
                    <td className="r num muted">{pct(yearly(s.yield), 0)}</td>
                    <td className="r num">{rub(s.capital_needed)}</td>
                    <td className="r num">{s.months != null ? dur(s.months) : '> 50 лет'}</td>
                    <td className="r num">{s.date ? dayjs(s.date).format('MMM YYYY') : '—'}</td>
                  </tr>
                )
              })}</tbody>
            </table>}
            <div className="small muted" style={{ marginTop: 6 }}>Темп — по {pace.months_used} последним месяцам. Доход капитала остаётся в капитале, сбережения от работы добавляются.</div>
          </div>
        </div>

        <PlanTable g={g} onGoal={() => setEdit(true)} />
        <IncomeChart g={g} />

        <div className="card" style={{ overflowX: 'auto' }}>
          <div className="card-head"><h3>Изменение капитала</h3><span className="hint">ввод и вывод — деньги на торговые счета не переводом из кошелька; прочее — переоценка инвестиций и курсы валют</span></div>
          <table className="table">
            <thead><tr><th>Период</th><th className="r">Было</th><th className="r">Стало</th><th className="r">Изменение</th><th className="r">%</th>
              <th className="r">Сбережения</th><th className="r">Трейдинг</th><th className="r">Ввод и вывод</th><th className="r">Прочее</th></tr></thead>
            <tbody>{c.windows.map((w) => (
              <tr key={w.label}>
                <td className="nowrap"><b>{w.label}</b>{!w.full && <span className="small muted"> · с {fmtDate(w.from)}</span>}</td>
                <td className="r num muted">{rub(w.capital_start)}</td><td className="r num">{rub(w.capital_end)}</td>
                <td className={`r num ${cls(w.delta)}`}><b>{rub(w.delta, true)}</b></td>
                <td className={`r num ${cls(w.delta)}`}>{w.pct != null ? pct(w.pct, 2, true) : '—'}</td>
                <td className={`r num ${cls(w.savings)}`}>{rub(w.savings, true)}</td>
                <td className={`r num ${cls(w.trading)}`}>{rub(w.trading, true)}</td>
                <td className={`r num ${cls(w.moved)}`}>{rub(w.moved, true)}</td>
                <td className={`r num ${cls(w.other)}`}>{rub(w.other, true)}</td>
              </tr>
            ))}</tbody>
          </table>
          <div className="row wrap small muted" style={{ marginTop: 8, gap: 16 }}>
            {c.best && <span>Лучший месяц: <b className="pos">{c.best.label} {pct(c.best.pct, 1, true)}</b> ({rub(c.best.delta, true)})</span>}
            {c.worst && <span>Худший: <b className={cls(c.worst.delta)}>{c.worst.label} {pct(c.worst.pct, 1, true)}</b> ({rub(c.worst.delta, true)})</span>}
            <span>За неделю: <b className={cls(wWeek.delta)}>{rub(wWeek.delta, true)}</b></span>
            <span>С начала учёта: <b className={cls(wAll.delta)}>{rub(wAll.delta, true)}</b></span>
          </div>
        </div>

        <ChangeChart c={c} />
        <div className="grid grid-2">
          <PctChart c={c} />
          <PeakChart c={c} />
        </div>
      </div>
      {edit && <GoalModal g={g} onClose={() => setEdit(false)} />}
    </>
  )
}
