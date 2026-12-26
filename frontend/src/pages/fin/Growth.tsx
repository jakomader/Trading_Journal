import { useQuery, useQueryClient } from '@tanstack/react-query'
import dayjs from 'dayjs'
import type { EChartsOption } from 'echarts'
import { Check, Clock, PartyPopper, Target, X } from 'lucide-react'
import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../../api'
import { axisStyle, baseOption, ChartCard, EChart, useChartTokens } from '../../charts/EChart'
import Confetti from '../../components/Confetti'
import { Loading, Modal, Stat } from '../../components/ui'
import { parseNum } from '../../finStore'
import { fmtDate, money, num, pct } from '../../format'
import { useToast } from '../../store'

interface IncomeMonth {
  start: string
  label: string
  work: number
  trading: number
  from_capital: number
  total: number
  expense: number
  capital_start: number
  yield: number | null
}
interface Goal {
  goal: number
  goal_date: string | null
  count_work: boolean
  tax: number
  portfolio: number
  month: IncomeMonth
  months: IncomeMonth[]
  pace: {
    months_used: number
    avg_total: number
    share_of_goal: number | null
    work: number
    expense: number
    yield: number
    need: number
    need_net: number
    need_tax: number
    capital_needed: number | null
    months: number | null
    date: string | null
  }
  scenarios: { yield: number; capital_needed: number; months: number | null; date: string | null }[]
  target: {
    date: string
    months: number
    yield: number | null
    saving_needed: number | null
  } | null
  plan: Plan
}
interface PlanRow {
  start: string
  label: string
  kind: 'past' | 'current' | 'future'
  status: 'done' | 'missed' | 'running' | 'planned' | 'goal' | 'impossible' | 'no_capital'
  capital_start: number
  flows: number
  plan_pct: number | null
  plan_rub: number | null
  fact_rub: number | null
  fact_pct: number | null
  remaining: number | null
  diff: number | null
  finish: string | null
  plan_net: number | null
  fact_net: number | null
  tax_rub: number | null
}
interface Plan {
  mode: 'date' | 'month'
  rows: PlanRow[]
  start: string | null
  done: number
  missed: number
  base_pct: number | null
  current_pct: number | null
  finish: string | null
  months_left: number | null
  ahead: number | null
}
interface Split {
  capital_start: number
  capital_end: number
  delta: number
  pct: number | null
  savings: number
  trading: number
  moved: number
  other: number
}
interface Change {
  capital: number
  windows: (Split & { label: string; from: string; full: boolean })[]
  months: (Split & { start: string; label: string; running: boolean })[]
  series: { date: string; capital: number }[]
  drawdown: {
    max: number
    at: string | null
    from: string | null
    peak: number
    peak_at: string | null
    current: number
  }
  best: (Split & { label: string }) | null
  worst: (Split & { label: string }) | null
  avg_delta: number
  avg_pct: number
  avg_months: number
  trading_share_year: number | null
}

const rub = (v: number | null | undefined, sign = false) =>
  v == null ? '—' : money(v, 'RUB', { int: true, sign })
const yearly = (y: number) => Math.pow(1 + y, 12) - 1
const dur = (m: number) => {
  const y = Math.floor(m / 12),
    r = m % 12
  return [y ? `${y} г.` : '', r ? `${r} мес.` : ''].filter(Boolean).join(' ') || 'уже сейчас'
}
const cls = (v: number | null | undefined) => (v == null ? '' : v > 0 ? 'pos' : v < 0 ? 'neg' : '')
const short = (v: number) =>
  Math.abs(v) >= 1e6 ? `${num(v / 1e6, 1)} млн` : `${num(v / 1e3, 0)} тыс`

function GoalModal({ incomeGoal, onClose }: { incomeGoal: Goal; onClose: () => void }) {
  const queryClient = useQueryClient()
  const toast = useToast()
  const [goal, setGoal] = useState(String(incomeGoal.goal))
  const [date, setDate] = useState(incomeGoal.goal_date ?? '')
  const [work, setWork] = useState(incomeGoal.count_work)
  const [tax, setTax] = useState(String(+(incomeGoal.tax * 100).toFixed(2)))
  const [start, setStart] = useState(
    incomeGoal.plan.start ? incomeGoal.plan.start.slice(0, 7) : dayjs().format('YYYY-MM'),
  )
  const save = async () => {
    try {
      queryClient.setQueryData(
        ['fin', 'income-goal'],
        await api.put<Goal>('/api/fin/income-goal', {
          goal: parseNum(goal),
          goal_date: date || null,
          count_work: work,
          tax: parseNum(tax || '0') / 100,
          plan_start: start ? `${start}-01` : null,
        }),
      )
      onClose()
    } catch (err) {
      toast('error', (err as Error).message)
    }
  }
  return (
    <Modal title="Цель дохода в месяц" onClose={onClose}>
      <div className="form-grid" style={{ gridTemplateColumns: 'repeat(2, minmax(0, 1fr))' }}>
        <div className="field">
          <label>Доход в месяц на руки, ₽</label>
          <input
            autoFocus
            inputMode="decimal"
            value={goal}
            onChange={(e) => setGoal(e.target.value)}
          />
        </div>
        <div className="field">
          <label>Хочу выйти к дате</label>
          <input type="date" value={date} onChange={(e) => setDate(e.target.value)} />
        </div>
        <div className="field">
          <label>Налог с прибыли сделок, %</label>
          <input inputMode="decimal" value={tax} onChange={(e) => setTax(e.target.value)} />
          <span className="help">цель — на руки; сделки должны дать больше</span>
        </div>
        <div className="field">
          <label>План с месяца</label>
          <input type="month" value={start} onChange={(e) => setStart(e.target.value)} />
        </div>
      </div>
      <label className="check-item" style={{ marginTop: 14 }}>
        <input type="checkbox" checked={work} onChange={(e) => setWork(e.target.checked)} />
        Доход от работы покрывает часть цели — портфелю нужно приносить цель минус работа (сейчас ≈{' '}
        {rub(incomeGoal.pace.work)} в месяц)
      </label>
      <div className="small muted" style={{ marginTop: 10 }}>
        План считается только по торговому портфелю: процент от его стоимости, факт — результат
        сделок.
      </div>
      <div className="row" style={{ marginTop: 16, justifyContent: 'flex-end' }}>
        <button className="btn" onClick={onClose}>
          Отмена
        </button>
        <button className="btn btn-primary" onClick={save} disabled={!(parseNum(goal) > 0)}>
          Сохранить
        </button>
      </div>
    </Modal>
  )
}

/** Доход по месяцам: работа, трейдинг, доходы от капитала - столбиками; цель - пунктиром. */
function IncomeChart({ goal }: { goal: Goal }) {
  const tokens = useChartTokens()
  const S = [
    { k: 'work', name: 'Работа и прочее', c: tokens.series[0] },
    { k: 'trading', name: 'Трейдинг', c: tokens.series[1] },
    { k: 'from_capital', name: 'Доходы от капитала', c: tokens.series[2] },
  ] as const
  const option = useMemo(
    () =>
      ({
        ...baseOption(tokens),
        grid: { left: 8, right: 56, top: 18, bottom: 4, containLabel: true },
        tooltip: {
          ...baseOption(tokens).tooltip,
          trigger: 'axis' as const,
          formatter: (params: unknown) => {
            const m = goal.months[(params as { dataIndex: number }[])[0].dataIndex]
            return (
              `<b>${m.label}</b><br/>доход <b>${rub(m.total)}</b> · ${pct(m.total / goal.goal, 0)} цели` +
              S.map((s) => `<br/>· ${s.name.toLowerCase()} ${rub(m[s.k], true)}`).join('') +
              `<br/>расходы ${rub(m.expense)}`
            )
          },
        },
        xAxis: {
          type: 'category' as const,
          data: goal.months.map((m) => dayjs(m.start).format('MMM YY')),
          ...axisStyle(tokens),
          splitLine: { show: false },
        },
        yAxis: {
          type: 'value' as const,
          ...axisStyle(tokens),
          axisLabel: { color: tokens.muted, fontSize: 11, formatter: short },
        },
        series: S.map((s, i) => ({
          name: s.name,
          type: 'bar' as const,
          stack: 'i',
          stackStrategy: 'samesign',
          barMaxWidth: 34,
          itemStyle: { color: s.c },
          data: goal.months.map((m) => Math.round(m[s.k])),
          ...(i === 0
            ? {
                markLine: {
                  silent: true,
                  symbol: 'none',
                  data: [{ yAxis: goal.goal }],
                  lineStyle: { color: tokens.pos, type: 'dashed' as const, width: 2 },
                  label: { formatter: 'цель', color: tokens.pos, position: 'end' as const },
                },
              }
            : {}),
        })),
      }) as unknown as EChartsOption,
    [goal, tokens],
  )
  return (
    <ChartCard
      title="Доход по месяцам"
      hint="пунктир — цель"
      legend={S.map((s) => ({ label: s.name, color: s.c }))}
      table={{
        columns: [
          'Месяц',
          'Доход, ₽',
          'Работа, ₽',
          'Трейдинг, ₽',
          'От капитала, ₽',
          'Расходы, ₽',
          '% цели',
        ],
        rows: goal.months.map((m) => [
          m.label,
          Math.round(m.total),
          Math.round(m.work),
          Math.round(m.trading),
          Math.round(m.from_capital),
          Math.round(m.expense),
          pct(m.total / goal.goal, 0),
        ]),
      }}
    >
      <EChart option={option} height={280} ariaLabel="Доход по месяцам и цель" />
    </ChartCard>
  )
}

/** Изменение капитала по месяцам: из чего сложилось - сбережения, трейдинг, переоценка и прочее. */
function ChangeChart({ change }: { change: Change }) {
  const tokens = useChartTokens()
  const S = [
    { k: 'savings', name: 'Сбережения', c: tokens.series[0] },
    { k: 'trading', name: 'Трейдинг', c: tokens.series[1] },
    { k: 'moved', name: 'Ввод и вывод', c: tokens.series[4] },
    { k: 'other', name: 'Переоценка и прочее', c: tokens.series[3] },
  ] as const
  const option = useMemo(
    () =>
      ({
        ...baseOption(tokens),
        grid: { left: 8, right: 16, top: 18, bottom: 4, containLabel: true },
        tooltip: {
          ...baseOption(tokens).tooltip,
          trigger: 'axis' as const,
          formatter: (params: unknown) => {
            const m = change.months[(params as { dataIndex: number }[])[0].dataIndex]
            return (
              `<b>${m.label}${m.running ? ' (идёт)' : ''}</b><br/>капитал ${rub(m.delta, true)} · ${m.pct != null ? pct(m.pct, 2, true) : '—'}` +
              S.map((s) => `<br/>· ${s.name.toLowerCase()} ${rub(m[s.k], true)}`).join('') +
              `<br/>на конец ${rub(m.capital_end)}`
            )
          },
        },
        xAxis: {
          type: 'category' as const,
          data: change.months.map((m) => dayjs(m.start).format('MMM YY')),
          ...axisStyle(tokens),
          splitLine: { show: false },
        },
        yAxis: {
          type: 'value' as const,
          ...axisStyle(tokens),
          axisLabel: { color: tokens.muted, fontSize: 11, formatter: short },
        },
        series: S.map((s) => ({
          name: s.name,
          type: 'bar' as const,
          stack: 'c',
          stackStrategy: 'samesign',
          barMaxWidth: 34,
          itemStyle: { color: s.c },
          data: change.months.map((m) => Math.round(m[s.k])),
        })),
      }) as unknown as EChartsOption,
    [change, tokens],
  )
  return (
    <ChartCard
      title="Изменение капитала по месяцам"
      hint="из чего сложился прирост"
      legend={S.map((s) => ({ label: s.name, color: s.c }))}
      table={{
        columns: [
          'Месяц',
          'Изменение, ₽',
          '%',
          'Сбережения, ₽',
          'Трейдинг, ₽',
          'Ввод и вывод, ₽',
          'Прочее, ₽',
          'На конец, ₽',
        ],
        rows: change.months.map((m) => [
          m.label,
          Math.round(m.delta),
          m.pct != null ? pct(m.pct, 2) : '—',
          Math.round(m.savings),
          Math.round(m.trading),
          Math.round(m.moved),
          Math.round(m.other),
          Math.round(m.capital_end),
        ]),
      }}
    >
      <EChart option={option} height={260} ariaLabel="Изменение капитала по месяцам" />
    </ChartCard>
  )
}

/** Рост капитала в % по месяцам: зелёный - вырос, красный - уменьшился. */
function PctChart({ change }: { change: Change }) {
  const tokens = useChartTokens()
  const months = change.months.filter((m) => m.pct != null)
  const option = useMemo(
    () =>
      ({
        ...baseOption(tokens),
        grid: { left: 8, right: 16, top: 18, bottom: 4, containLabel: true },
        tooltip: {
          ...baseOption(tokens).tooltip,
          trigger: 'axis' as const,
          formatter: (params: unknown) => {
            const m = months[(params as { dataIndex: number }[])[0].dataIndex]
            return `<b>${m.label}</b><br/>${pct(m.pct, 2, true)} · ${rub(m.delta, true)}`
          },
        },
        xAxis: {
          type: 'category' as const,
          data: months.map((m) => dayjs(m.start).format('MMM YY')),
          ...axisStyle(tokens),
          splitLine: { show: false },
        },
        yAxis: {
          type: 'value' as const,
          ...axisStyle(tokens),
          axisLabel: {
            color: tokens.muted,
            fontSize: 11,
            formatter: (v: number) => `${num(v * 100, 0)}%`,
          },
        },
        series: [
          {
            type: 'bar' as const,
            barMaxWidth: 28,
            data: months.map((m) => ({
              value: m.pct,
              itemStyle: { color: (m.pct ?? 0) >= 0 ? tokens.pos : tokens.neg, borderRadius: 0 },
            })),
            markLine: {
              silent: true,
              symbol: 'none',
              label: { color: tokens.muted, fontSize: 10, formatter: 'в среднем' },
              data: [{ yAxis: change.avg_pct }],
              lineStyle: { color: tokens.text2, type: 'dashed' as const },
            },
          },
        ],
      }) as unknown as EChartsOption,
    [months, change.avg_pct, tokens],
  )
  return (
    <ChartCard
      title="Рост капитала, % в месяц"
      hint={`пунктир — среднее за ${change.avg_months} мес.`}
      table={{
        columns: ['Месяц', '%', 'Изменение, ₽'],
        rows: months.map((m) => [m.label, pct(m.pct, 2), Math.round(m.delta)]),
      }}
    >
      <EChart option={option} height={220} ariaLabel="Рост капитала в процентах по месяцам" />
    </ChartCard>
  )
}

/** Капитал по неделям и его пик: расстояние между линиями - просадка от максимума. */
function PeakChart({ change }: { change: Change }) {
  const tokens = useChartTokens()
  const option = useMemo(() => {
    let peak = -Infinity
    const peaks = change.series.map((p) => (peak = Math.max(peak, p.capital)))
    return {
      ...baseOption(tokens),
      grid: { left: 8, right: 16, top: 18, bottom: 4, containLabel: true },
      tooltip: {
        ...baseOption(tokens).tooltip,
        trigger: 'axis' as const,
        formatter: (params: unknown) => {
          const index = (params as { dataIndex: number }[])[0].dataIndex
          const drawdown = peaks[index] > 0 ? change.series[index].capital / peaks[index] - 1 : 0
          return `${fmtDate(change.series[index].date)}<br/>капитал <b>${rub(change.series[index].capital)}</b><br/>пик ${rub(peaks[index])}${drawdown < 0 ? ` · ${pct(drawdown, 1)}` : ''}`
        },
      },
      xAxis: {
        type: 'category' as const,
        data: change.series.map((p) => dayjs(p.date).format('DD.MM.YY')),
        ...axisStyle(tokens),
        axisLabel: { color: tokens.muted, fontSize: 10, hideOverlap: true },
      },
      yAxis: {
        type: 'value' as const,
        scale: true,
        ...axisStyle(tokens),
        axisLabel: { color: tokens.muted, fontSize: 11, formatter: short },
      },
      series: [
        {
          name: 'Пик',
          type: 'line' as const,
          step: 'end' as const,
          data: peaks.map(Math.round),
          showSymbol: false,
          lineStyle: { color: tokens.text2, width: 1, type: 'dashed' as const },
        },
        {
          name: 'Капитал',
          type: 'line' as const,
          data: change.series.map((p) => Math.round(p.capital)),
          showSymbol: false,
          lineStyle: { color: tokens.accent, width: 2 },
        },
      ],
    } as unknown as EChartsOption
  }, [change, tokens])
  return (
    <ChartCard
      title="Капитал и его пик"
      hint="по неделям; разрыв между линиями — просадка от максимума"
      legend={[
        { label: 'Капитал', color: tokens.accent },
        { label: 'Пик', color: tokens.text2 },
      ]}
    >
      <EChart option={option} height={240} ariaLabel="Капитал по неделям и его максимум" />
    </ChartCard>
  )
}

const STATUS: Record<PlanRow['status'], { icon: React.ReactNode; text: string; cls: string }> = {
  done: { icon: <Check size={15} />, text: 'выполнено', cls: 'st-done' },
  missed: { icon: <X size={15} />, text: 'не выполнено', cls: 'st-missed' },
  running: { icon: <Clock size={14} />, text: 'идёт', cls: 'st-running' },
  planned: { icon: null, text: 'план', cls: 'st-planned' },
  goal: { icon: <Target size={13} />, text: 'цель достигнута', cls: 'st-done' },
  impossible: { icon: <X size={15} />, text: 'недостижимо', cls: 'st-missed' },
  no_capital: { icon: null, text: 'нет капитала', cls: 'st-planned' },
}

/** План портфеля по месяцам: % от стоимости на начало месяца, факт - только сделки, ✓/✗.
 *  Отстали - % растёт, чтобы успеть к дате; перевыполнили - % прежний, а цель ближе. */
function PlanTable({ goal, onGoal }: { goal: Goal; onGoal: () => void }) {
  const [all, setAll] = useState(false)
  const plan = goal.plan
  const past = plan.rows.filter((r) => r.kind !== 'future')
  const future = plan.rows.filter((r) => r.kind === 'future')
  const shown = [...past, ...(all ? future : future.slice(0, 6))]
  const raised =
    plan.base_pct != null && plan.current_pct != null && plan.current_pct > plan.base_pct + 1e-5
  return (
    <div className="card" style={{ overflowX: 'auto' }}>
      <div className="card-head">
        <h3>План портфеля по месяцам</h3>
        <span className="hint">
          {plan.mode === 'date'
            ? `% торгового портфеля, который нужно заработать сделками, чтобы к ${dayjs(goal.goal_date).format('D MMMM YYYY')} получать ${rub(goal.pace.need_net)} в месяц на руки${goal.tax ? ` (${rub(goal.pace.need)} до налога ${pct(goal.tax, 0)})` : ''}`
            : `% портфеля, чтобы сделки дали ${rub(goal.pace.need_net)} на руки в этом месяце`}
        </span>
        <div className="right small">
          <span className="st-done">✓ {plan.done}</span> ·{' '}
          <span className="st-missed">✗ {plan.missed}</span>
        </div>
      </div>
      {plan.mode === 'date' && plan.base_pct != null && (
        <div className="plan-summary">
          <div>
            <span className="muted small">Базовый план</span>
            <b>{pct(plan.base_pct, 2)}</b>
            <span className="muted small">в месяц</span>
          </div>
          <div>
            <span className="muted small">Сейчас нужно</span>
            <b className={raised ? 'neg' : ''}>
              {plan.current_pct != null ? pct(plan.current_pct, 2) : '—'}
            </b>
            <span className="muted small">{raised ? 'догоняем отставание' : 'по плану'}</span>
          </div>
          <div>
            <span className="muted small">Цель будет достигнута</span>
            <b>{plan.finish ? dayjs(plan.finish).format('MMMM YYYY') : '—'}</b>
            <span className={`small ${plan.ahead && plan.ahead > 0 ? 'pos' : 'muted'}`}>
              {plan.ahead && plan.ahead > 0
                ? `на ${dur(plan.ahead)} раньше срока`
                : plan.months_left != null
                  ? `через ${dur(plan.months_left)}`
                  : ''}
            </span>
          </div>
        </div>
      )}
      {plan.mode === 'month' && (
        <div className="small muted" style={{ marginBottom: 8 }}>
          <button className="link-btn" onClick={onGoal}>
            Задайте дату цели
          </button>{' '}
          — план выстроится по месяцам до неё.
        </div>
      )}
      {goal.portfolio <= 0 ? (
        <div className="warn-box small">
          Торговый портфель пуст — план считается только по торговым счетам журнала и результату
          сделок. Кошельки в финансах (даже если кошелёк называется «Торговый счёт») в портфель не
          входят. <Link to="/portfolio">Создайте торговый счёт</Link> с начальным депозитом и
          вносите сделки в журнал — план выстроится сам.
        </div>
      ) : !shown.length ? (
        <div className="muted small">Нет данных за месяцы плана.</div>
      ) : (
        <table className="table plan-table">
          <thead>
            <tr>
              <th>Месяц</th>
              <th className="r">Портфель на начало</th>
              <th className="r">Пополнения</th>
              <th className="r">План, %</th>
              <th className="r">План, ₽</th>
              <th className="r">Сделки, ₽</th>
              <th className="r">Сделки, %</th>
              <th className="r">Осталось</th>
              <th>Статус</th>
            </tr>
          </thead>
          <tbody>
            {shown.map((r) => {
              const status = STATUS[r.status]
              return (
                <tr key={r.start} className={`plan-${r.kind}`}>
                  <td className="nowrap">
                    <b>{r.label}</b>
                  </td>
                  <td className="r num">
                    {rub(r.capital_start)}
                    {r.kind === 'future' && <span className="muted small"> прогноз</span>}
                  </td>
                  <td className={`r num ${r.kind === 'future' ? 'muted' : cls(r.flows)}`}>
                    {Math.abs(r.flows) >= 1 ? rub(r.flows, true) : '—'}
                  </td>
                  <td className="r num">
                    <b>{r.plan_pct != null ? pct(r.plan_pct, 2) : '—'}</b>
                  </td>
                  <td
                    className="r num"
                    title={
                      r.plan_pct != null
                        ? `${pct(r.plan_pct, 2)} от ${rub(r.capital_start)} — портфеля на начало месяца`
                        : undefined
                    }
                  >
                    {rub(r.plan_rub)}
                    {goal.tax > 0 && r.plan_net != null && (
                      <div className="small muted">на руки {rub(r.plan_net)}</div>
                    )}
                  </td>
                  <td className={`r num ${cls(r.fact_rub)}`}>
                    {r.fact_rub != null ? rub(r.fact_rub, true) : ''}
                    {goal.tax > 0 && r.fact_rub != null && r.fact_rub > 0 && r.fact_net != null && (
                      <div className="small muted">на руки {rub(r.fact_net)}</div>
                    )}
                  </td>
                  <td className={`r num ${cls(r.fact_pct)}`}>
                    {r.fact_pct != null ? pct(r.fact_pct, 2, true) : ''}
                  </td>
                  <td className="r num">
                    {r.kind === 'current' ? (
                      r.remaining ? (
                        <b>{rub(r.remaining)}</b>
                      ) : (
                        '—'
                      )
                    ) : r.kind === 'past' && r.diff != null ? (
                      <span className={cls(r.diff)}>{rub(r.diff, true)}</span>
                    ) : (
                      ''
                    )}
                  </td>
                  <td className="nowrap">
                    <span className={`plan-st ${status.cls}`}>
                      {status.icon}
                      {status.text}
                    </span>
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      )}
      {future.length > 6 && (
        <button className="link-btn small" style={{ marginTop: 8 }} onClick={() => setAll(!all)}>
          {all ? 'Свернуть' : `Показать все ${future.length} мес. до цели`}
        </button>
      )}
      <div className="small muted" style={{ marginTop: 8 }}>
        План в ₽ — процент от стоимости портфеля на начало месяца; засчитывается только результат
        сделок. План и факт — до налога, ниже — сколько остаётся на руки (налог с прибыли).
        Пополнение не меняет план текущего месяца — со следующего месяца портфель больше, и
        пересчитываются нужный процент и срок. Отстали — процент растёт, чтобы успеть к дате;
        перевыполнили или пополнили — цель приближается. «Осталось» у прошлых месяцев —
        перевыполнение (+) или недобор (−).
      </div>
    </div>
  )
}

/** Доход и капитал: цель дохода в месяц (сколько % капитала добрать, когда выйду на цель) и как меняется капитал. */
const CELEBRATED = 'growth-celebrated-months'
const readCelebrated = (): string[] => {
  try {
    return JSON.parse(localStorage.getItem(CELEBRATED) ?? '[]')
  } catch {
    return []
  }
}

/** Месяц плана выполнен и ещё не отпразднован - салют при первом открытии страницы (один раз на месяц). */
function useCelebration(goal: Goal | undefined) {
  const [party, setParty] = useState<string | null>(null)
  useEffect(() => {
    if (!goal) return
    const done = goal.plan.rows
      .filter((r) => r.kind !== 'future' && r.status === 'done')
      .map((r) => r.start)
    if (!done.length) return
    const seen = readCelebrated()
    const fresh = done.filter((d) => !seen.includes(d))
    if (!fresh.length) return
    try {
      localStorage.setItem(CELEBRATED, JSON.stringify([...seen, ...fresh].slice(-120)))
    } catch {
      /* без хранилища - салют при каждом открытии */
    }
    setParty(fresh[fresh.length - 1])
  }, [goal])
  return [party, useCallback(() => setParty(null), []), setParty] as const
}

export default function Growth() {
  const goalQuery = useQuery({
    queryKey: ['fin', 'income-goal'],
    queryFn: () => api.get<Goal>('/api/fin/income-goal'),
  })
  const changeQuery = useQuery({
    queryKey: ['fin', 'capital-change'],
    queryFn: () => api.get<Change>('/api/fin/capital/change'),
  })
  const [edit, setEdit] = useState(false)
  const incomeGoal = goalQuery.data,
    change = changeQuery.data
  const [party, endParty, setParty] = useCelebration(incomeGoal)
  const [banner, setBanner] = useState<string | null>(null)
  useEffect(() => {
    if (!party) return
    setBanner(party)
    const timer = window.setTimeout(() => setBanner(null), 6000)
    return () => clearTimeout(timer)
  }, [party])
  if (!incomeGoal || !change) return <Loading />
  const month = incomeGoal.month,
    pace = incomeGoal.pace
  const [wWeek, wMonth, , wYear, wAll] = change.windows
  const cur = incomeGoal.plan.rows.find((r) => r.kind === 'current')
  return (
    <>
      <div className="page-head">
        <h1>Доход и капитал</h1>
        <span className="sub">
          цель {rub(incomeGoal.goal)} в месяц · рост капитала и из чего он складывается
        </span>
        <div className="actions">
          {/* посмотреть салют в любой момент */}
          <button
            className="icon-btn quiet"
            onClick={() => setParty('preview')}
            title="Проверить салют"
            aria-label="Проверить салют"
          >
            <PartyPopper size={17} />
          </button>
          <button className="btn btn-primary" onClick={() => setEdit(true)}>
            <Target size={15} /> Цель дохода
          </button>
        </div>
      </div>
      <div className="stack">
        <div className="stats-grid">
          <Stat
            big
            label="Капитал"
            value={rub(change.capital)}
            foot={
              <>
                за месяц <span className={cls(wMonth.delta)}>{rub(wMonth.delta, true)}</span> ·{' '}
                {wMonth.pct != null ? pct(wMonth.pct, 1, true) : '—'}
              </>
            }
          />
          <Stat
            big
            label={wYear.full ? 'Рост за год' : `Рост с ${fmtDate(wYear.from)}`}
            value={wYear.pct != null ? pct(wYear.pct, 1, true) : '—'}
            cls={cls(wYear.delta)}
            foot={`${rub(wYear.delta, true)}${change.trading_share_year != null ? ` · трейдинг ${pct(change.trading_share_year, 0)} прироста` : ''}`}
          />
          <Stat
            big
            label="Средний прирост в месяц"
            value={rub(change.avg_delta, true)}
            cls={cls(change.avg_delta)}
            foot={`${pct(change.avg_pct, 2, true)} в месяц · ≈ ${pct(yearly(change.avg_pct), 0, true)} годовых · ${change.avg_months} мес.`}
          />
          <Stat
            big
            label="Просадка от пика"
            value={change.drawdown.current < 0 ? pct(change.drawdown.current, 1) : 'на пике'}
            cls={change.drawdown.current < 0 ? 'neg' : 'pos'}
            foot={`худшая ${change.drawdown.max < 0 ? `${pct(change.drawdown.max, 1)}${change.drawdown.at ? ` (${fmtDate(change.drawdown.at)})` : ''}` : 'не было'} · пик ${rub(change.drawdown.peak)}`}
          />
        </div>

        <div className="grid grid-2">
          <div className="card">
            <div className="card-head">
              <h3>{month.label}: доход</h3>
              <span className="hint">цель {rub(incomeGoal.goal)}</span>
            </div>
            <div className="row" style={{ alignItems: 'baseline', gap: 10 }}>
              <span className={`big-num ${cls(month.total)}`}>{rub(month.total)}</span>
              <span className="muted">из {rub(incomeGoal.goal)}</span>
              <span className="grow" />
              <b className="num">{pct(Math.max(month.total / incomeGoal.goal, 0), 0)}</b>
            </div>
            <div className="progress" style={{ height: 10, margin: '10px 0 16px' }}>
              <span
                style={{
                  width: `${Math.min(Math.max(month.total / incomeGoal.goal, 0), 1) * 100}%`,
                  background: 'var(--pos)',
                }}
              />
            </div>
            <div className="kv">
              <span>Работа и прочее</span>
              <span>{rub(month.work, true)}</span>
              <span>Трейдинг</span>
              <span className={cls(month.trading)}>{rub(month.trading, true)}</span>
              <span>Доходы от капитала</span>
              <span className={cls(month.from_capital)}>{rub(month.from_capital, true)}</span>
              <span>Расходы</span>
              <span>{rub(month.expense)}</span>
            </div>
            {cur && cur.plan_pct != null && (
              <div className="need-box">
                <div className="small muted">План портфеля на месяц — только сделками</div>
                <div className="need-row">
                  <span>План</span>
                  <b>{pct(cur.plan_pct, 2)}</b>
                  <span className="muted">
                    = {rub(cur.plan_rub)}
                    {incomeGoal.tax > 0 && cur.plan_net != null
                      ? ` · на руки ${rub(cur.plan_net)}, налог ${rub((cur.plan_rub ?? 0) - cur.plan_net)}`
                      : ''}
                  </span>
                </div>
                <div className="need-row">
                  <span>Сделки</span>
                  <b className={cls(cur.fact_rub)}>{rub(cur.fact_rub, true)}</b>
                  <span className="muted">
                    {cur.fact_pct != null ? pct(cur.fact_pct, 2, true) : ''}
                    {incomeGoal.tax > 0 && (cur.fact_rub ?? 0) > 0 && cur.fact_net != null
                      ? ` · на руки ${rub(cur.fact_net)}`
                      : ''}
                  </span>
                </div>
                <div className="need-row">
                  <span>Осталось</span>
                  <b>{cur.remaining ? rub(cur.remaining) : '—'}</b>
                  {cur.remaining && cur.capital_start > 0 ? (
                    <span className="muted">
                      {pct(cur.remaining / cur.capital_start, 2)} портфеля
                    </span>
                  ) : null}
                  <span className={`plan-st ${STATUS[cur.status].cls}`}>
                    {STATUS[cur.status].icon}
                    {STATUS[cur.status].text}
                  </span>
                </div>
              </div>
            )}
          </div>

          <div className="card">
            <div className="card-head">
              <h3>Когда выйду на {rub(incomeGoal.goal)} в месяц</h3>
            </div>
            <div className="kv" style={{ marginBottom: 12 }}>
              <span>Средний доход сейчас</span>
              <span>
                <b>{rub(pace.avg_total)}</b> ·{' '}
                {pace.share_of_goal != null ? pct(pace.share_of_goal, 0) : '—'} цели
              </span>
              {incomeGoal.count_work && (
                <>
                  <span>Работа и прочее</span>
                  <span>{rub(pace.work)} в месяц</span>
                </>
              )}
              <span>Портфелю нужно приносить</span>
              <span>
                <b>{rub(pace.need_net)}</b> на руки
                {incomeGoal.tax > 0 ? (
                  <span className="muted">
                    {' '}
                    = {rub(pace.need)} до налога {pct(incomeGoal.tax, 0)} ({rub(pace.need_tax)}{' '}
                    налог)
                  </span>
                ) : null}
              </span>
              <span>Торговый портфель</span>
              <span>{rub(incomeGoal.portfolio)}</span>
              <span>Доходность сделок</span>
              <span className={cls(pace.yield)}>
                {pct(pace.yield, 2)} в месяц · ≈ {pct(yearly(pace.yield), 0)} годовых
              </span>
            </div>
            <p style={{ margin: '0 0 10px' }}>
              {pace.need === 0 ? (
                <>Работа уже даёт цель — всё, что приносит портфель, сверху.</>
              ) : pace.yield <= 0 ? (
                <>
                  Сделки пока не в плюсе — по текущему темпу цель не достигается. Ниже — сценарии
                  доходности.
                </>
              ) : pace.months === 0 ? (
                <>По текущему темпу цель уже достигнута.</>
              ) : pace.months != null ? (
                <>
                  При текущем темпе — через <b>{dur(pace.months)}</b>, к{' '}
                  <b>{dayjs(pace.date).format('MMMM YYYY')}</b>: портфель должен вырасти до{' '}
                  <b>{rub(pace.capital_needed)}</b>.
                </>
              ) : (
                <>При текущем темпе цель не достигается за 50 лет.</>
              )}
            </p>
            {incomeGoal.target && (
              <div className="target-box">
                <b>Чтобы выйти к {dayjs(incomeGoal.target.date).format('D MMMM YYYY')}</b>{' '}
                <span className="muted">({dur(incomeGoal.target.months)})</span>
                <div>
                  · сделки должны давать{' '}
                  <b>
                    {incomeGoal.target.yield != null
                      ? pct(incomeGoal.target.yield, 2)
                      : 'больше 100%'}
                  </b>{' '}
                  портфеля в месяц
                  {incomeGoal.target.yield != null && (
                    <span className="muted">
                      {' '}
                      (≈ {pct(yearly(incomeGoal.target.yield), 0)} годовых)
                    </span>
                  )}
                </div>
                {incomeGoal.target.saving_needed != null && (
                  <div>
                    · или пополнять портфель на <b>{rub(incomeGoal.target.saving_needed)}</b> в
                    месяц при текущей доходности
                  </div>
                )}
              </div>
            )}
            {incomeGoal.portfolio <= 0 && (
              <div className="warn-box small" style={{ marginBottom: 8 }}>
                Торговых счетов нет — срок не считается: портфель 0 ₽.{' '}
                <Link to="/portfolio">Создать торговый счёт →</Link>
              </div>
            )}
            {incomeGoal.scenarios.length > 0 && (
              <table className="table compact" style={{ marginTop: 12 }}>
                <thead>
                  <tr>
                    <th>Сделки дают в месяц</th>
                    <th className="r">≈ в год</th>
                    <th className="r">Нужен портфель</th>
                    <th className="r">Срок</th>
                    <th className="r">Дата</th>
                  </tr>
                </thead>
                <tbody>
                  {incomeGoal.scenarios.map((sc) => {
                    const mine = pace.yield > 0 && Math.abs(sc.yield - pace.yield) < 5e-5
                    return (
                      <tr key={sc.yield} className={mine ? 'selected' : ''}>
                        <td>
                          {pct(sc.yield, 2)}
                          {mine && (
                            <span className="badge" style={{ marginLeft: 6 }}>
                              ваш темп
                            </span>
                          )}
                        </td>
                        <td className="r num muted">{pct(yearly(sc.yield), 0)}</td>
                        <td className="r num">{rub(sc.capital_needed)}</td>
                        <td className="r num">{sc.months != null ? dur(sc.months) : '> 50 лет'}</td>
                        <td className="r num">
                          {sc.date ? dayjs(sc.date).format('MMM YYYY') : '—'}
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            )}
            <div className="small muted" style={{ marginTop: 6 }}>
              Темп — по {pace.months_used} последним месяцам. Результат сделок остаётся в портфеле;
              будущие пополнения в прогноз не закладываются.
            </div>
          </div>
        </div>

        <PlanTable goal={incomeGoal} onGoal={() => setEdit(true)} />
        <IncomeChart goal={incomeGoal} />

        <div className="card" style={{ overflowX: 'auto' }}>
          <div className="card-head">
            <h3>Изменение капитала</h3>
            <span className="hint">
              ввод и вывод — деньги на торговые счета не переводом из кошелька; прочее — переоценка
              инвестиций и курсы валют
            </span>
          </div>
          <table className="table">
            <thead>
              <tr>
                <th>Период</th>
                <th className="r">Было</th>
                <th className="r">Стало</th>
                <th className="r">Изменение</th>
                <th className="r">%</th>
                <th className="r">Сбережения</th>
                <th className="r">Трейдинг</th>
                <th className="r">Ввод и вывод</th>
                <th className="r">Прочее</th>
              </tr>
            </thead>
            <tbody>
              {change.windows.map((w) => (
                <tr key={w.label}>
                  <td className="nowrap">
                    <b>{w.label}</b>
                    {!w.full && <span className="small muted"> · с {fmtDate(w.from)}</span>}
                  </td>
                  <td className="r num muted">{rub(w.capital_start)}</td>
                  <td className="r num">{rub(w.capital_end)}</td>
                  <td className={`r num ${cls(w.delta)}`}>
                    <b>{rub(w.delta, true)}</b>
                  </td>
                  <td className={`r num ${cls(w.delta)}`}>
                    {w.pct != null ? pct(w.pct, 2, true) : '—'}
                  </td>
                  <td className={`r num ${cls(w.savings)}`}>{rub(w.savings, true)}</td>
                  <td className={`r num ${cls(w.trading)}`}>{rub(w.trading, true)}</td>
                  <td className={`r num ${cls(w.moved)}`}>{rub(w.moved, true)}</td>
                  <td className={`r num ${cls(w.other)}`}>{rub(w.other, true)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="row wrap small muted" style={{ marginTop: 8, gap: 16 }}>
            {change.best && (
              <span>
                Лучший месяц:{' '}
                <b className="pos">
                  {change.best.label} {pct(change.best.pct, 1, true)}
                </b>{' '}
                ({rub(change.best.delta, true)})
              </span>
            )}
            {change.worst && (
              <span>
                Худший:{' '}
                <b className={cls(change.worst.delta)}>
                  {change.worst.label} {pct(change.worst.pct, 1, true)}
                </b>{' '}
                ({rub(change.worst.delta, true)})
              </span>
            )}
            <span>
              За неделю: <b className={cls(wWeek.delta)}>{rub(wWeek.delta, true)}</b>
            </span>
            <span>
              С начала учёта: <b className={cls(wAll.delta)}>{rub(wAll.delta, true)}</b>
            </span>
          </div>
        </div>

        <ChangeChart change={change} />
        <div className="grid grid-2">
          <PctChart change={change} />
          <PeakChart change={change} />
        </div>
      </div>
      {edit && <GoalModal incomeGoal={incomeGoal} onClose={() => setEdit(false)} />}
      {party && <Confetti onDone={endParty} />}
      {banner &&
        (() => {
          if (banner === 'preview')
            return (
              <div className="celebrate" role="status" onClick={() => setBanner(null)}>
                <div className="celebrate-big">Цель месяца выполнена!</div>
                <div>Так будет, когда сделки закроют план месяца</div>
              </div>
            )
          const row = incomeGoal.plan.rows.find((x) => x.start === banner)
          return row ? (
            <div className="celebrate" role="status" onClick={() => setBanner(null)}>
              <div className="celebrate-big">Цель месяца выполнена!</div>
              <div>
                {row.label}: сделки дали <b>{rub(row.fact_rub, true)}</b> при плане{' '}
                {rub(row.plan_rub)}
                {row.fact_pct != null ? ` — ${pct(row.fact_pct, 2, true)} портфеля` : ''}
              </div>
            </div>
          ) : null
        })()}
    </>
  )
}
