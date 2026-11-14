import { useQuery, useQueryClient } from '@tanstack/react-query'
import dayjs from 'dayjs'
import type { EChartsOption } from 'echarts'
import { Target } from 'lucide-react'
import { useMemo, useState } from 'react'
import { api } from '../../api'
import { axisStyle, baseOption, ChartCard, EChart, useChartTokens } from '../../charts/EChart'
import { Loading, Modal, Stat } from '../../components/ui'
import { parseNum } from '../../finStore'
import { money, num, pct } from '../../format'
import { useToast } from '../../store'

interface Month {
  start: string; label: string; trading: number; from_capital: number; passive: number; active: number; expense: number
  capital_start: number; yield: number | null
}
interface Scenario { yield: number; capital_needed: number; months: number | null; date: string | null }
interface Passive {
  goal: number; goal_date: string | null; capital: number; trading_capital: number; categories: string[]; income_categories: string[]
  month: Month & {
    goal: number; share: number | null; remaining: number; need_pct: number | null; need_pct_trading: number | null
    remaining_pct: number | null; remaining_pct_trading: number | null; days_left: number; trading_days_left: number
    per_day: number | null; per_day_pct: number | null
  }
  months: Month[]
  pace: { months_used: number; yield: number; saving: number; avg_passive: number; avg_expense: number; share_of_goal: number | null
    independence: number | null; capital_needed: number | null; months: number | null; date: string | null }
  scenarios: Scenario[]
  target: { date: string; months: number; yield: number | null; capital_needed: number | null; saving_needed: number | null } | null
}

const rub = (v: number | null | undefined, sign = false) => (v == null ? '—' : money(v, 'RUB', { int: true, sign }))
const yearly = (y: number) => Math.pow(1 + y, 12) - 1
const dur = (m: number) => {
  const y = Math.floor(m / 12), r = m % 12
  return [y ? `${y} г.` : '', r ? `${r} мес.` : ''].filter(Boolean).join(' ') || 'уже сейчас'
}
const cls = (v: number | null | undefined) => (v == null ? '' : v > 0 ? 'pos' : v < 0 ? 'neg' : '')

function GoalModal({ p, onClose }: { p: Passive; onClose: () => void }) {
  const qc = useQueryClient()
  const toast = useToast()
  const [goal, setGoal] = useState(String(p.goal))
  const [date, setDate] = useState(p.goal_date ?? '')
  const [cats, setCats] = useState<string[]>(p.categories)
  const save = async () => {
    try {
      qc.setQueryData(['fin', 'passive'], await api.put<Passive>('/api/fin/passive', { goal: parseNum(goal), goal_date: date || null, categories: cats }))
      onClose()
    } catch (e) {
      toast('error', (e as Error).message)
    }
  }
  return (
    <Modal title="Цель пассивного дохода" onClose={onClose}>
      <div className="form-grid" style={{ gridTemplateColumns: 'repeat(2, minmax(0, 1fr))' }}>
        <div className="field"><label>В месяц, ₽</label><input autoFocus inputMode="decimal" value={goal} onChange={(e) => setGoal(e.target.value)} /></div>
        <div className="field"><label>Хочу выйти к дате</label><input type="date" value={date} onChange={(e) => setDate(e.target.value)} />
          <span className="help">необязательно: посчитаю нужную доходность</span></div>
      </div>
      <div className="field" style={{ marginTop: 14 }}><label>Что считать пассивным доходом</label>
        <div className="small muted" style={{ marginBottom: 6 }}>Результат торговых счетов, входящих в капитал, — всегда. Плюс доходы этих категорий
          (и любые доходы, привязанные к инвест-позиции):</div>
        <div className="cat-checks">
          {p.income_categories.map((c) => (
            <label key={c} className="check"><input type="checkbox" checked={cats.includes(c)}
              onChange={(e) => setCats(e.target.checked ? [...cats, c] : cats.filter((x) => x !== c))} /> {c}</label>
          ))}
        </div>
      </div>
      <div className="row" style={{ marginTop: 16, justifyContent: 'flex-end' }}>
        <button className="btn" onClick={onClose}>Отмена</button>
        <button className="btn btn-primary" onClick={save} disabled={!(parseNum(goal) > 0)}>Сохранить</button>
      </div>
    </Modal>
  )
}

/** Пассивный доход по месяцам: трейдинг + доходы от капитала столбиками, цель — линией. */
function MonthsChart({ p }: { p: Passive }) {
  const t = useChartTokens()
  const option = useMemo(() => ({
    ...baseOption(t),
    grid: { left: 8, right: 70, top: 18, bottom: 4, containLabel: true },
    tooltip: { ...baseOption(t).tooltip, trigger: 'axis' as const,
      formatter: (ps: unknown) => {
        const m = p.months[(ps as { dataIndex: number }[])[0].dataIndex]
        return `<b>${m.label}</b><br/>пассивный ${rub(m.passive, true)}<br/>· трейдинг ${rub(m.trading, true)}<br/>· от капитала ${rub(m.from_capital, true)}`
          + `<br/>доходность ${m.yield != null ? pct(m.yield, 2, true) : '—'}<br/>цель ${rub(p.goal)}`
      } },
    xAxis: { type: 'category' as const, data: p.months.map((m) => dayjs(m.start).format('MMM YY')), ...axisStyle(t), splitLine: { show: false } },
    yAxis: { type: 'value' as const, ...axisStyle(t), axisLabel: { color: t.muted, fontSize: 11, formatter: (v: number) => (Math.abs(v) >= 1e6 ? `${num(v / 1e6, 1)} млн` : `${num(v / 1e3, 0)} тыс`) } },
    series: [
      { name: 'Трейдинг', type: 'bar' as const, stack: 'p', stackStrategy: 'samesign', barMaxWidth: 34, itemStyle: { color: t.series[0] },
        data: p.months.map((m) => Math.round(m.trading)) },
      { name: 'Доходы от капитала', type: 'bar' as const, stack: 'p', stackStrategy: 'samesign', barMaxWidth: 34, itemStyle: { color: t.series[2], borderRadius: [4, 4, 0, 0] },
        data: p.months.map((m) => Math.round(m.from_capital)),
        markLine: { silent: true, symbol: 'none', data: [{ yAxis: p.goal }], lineStyle: { color: t.pos, type: 'dashed' as const, width: 2 },
          label: { formatter: 'цель', color: t.pos, position: 'end' as const } } },
    ],
  }) as unknown as EChartsOption, [p, t])
  return (
    <ChartCard title="Пассивный доход по месяцам" hint="пунктир — цель" legend={[{ label: 'Трейдинг', color: t.series[0] }, { label: 'Доходы от капитала', color: t.series[2] }]}
      table={{ columns: ['Месяц', 'Пассивный, ₽', 'Трейдинг, ₽', 'От капитала, ₽', 'Доходность', 'Покрытие расходов'],
        rows: p.months.map((m) => [m.label, Math.round(m.passive), Math.round(m.trading), Math.round(m.from_capital),
          m.yield != null ? pct(m.yield, 2) : '—', m.expense ? pct(m.passive / m.expense, 0) : '—']) }}>
      <EChart option={option} height={280} ariaLabel="Пассивный доход по месяцам и цель" />
    </ChartCard>
  )
}

/** Цель пассивного дохода: этот месяц (сколько % нужно), темп, когда выйду на цель, сценарии доходности. */
export default function PassivePage() {
  const q = useQuery({ queryKey: ['fin', 'passive'], queryFn: () => api.get<Passive>('/api/fin/passive') })
  const [edit, setEdit] = useState(false)
  const p = q.data
  if (!p) return <Loading />
  const m = p.month, pace = p.pace
  const capShare = pace.capital_needed ? Math.min(p.capital / pace.capital_needed, 1) : null
  const tradingOnly = p.trading_capital > 0 && Math.abs(p.trading_capital - p.capital) > 1
  return (
    <>
      <div className="page-head">
        <h1>Пассивный доход</h1>
        <span className="sub">трейдинг и доходы от капитала против цели {rub(p.goal)} в месяц</span>
        <div className="actions"><button className="btn btn-primary" onClick={() => setEdit(true)}><Target size={15} /> Цель</button></div>
      </div>
      <div className="stack">
        <div className="stats-grid">
          <Stat big label="Цель в месяц" value={rub(p.goal)} foot={p.goal_date ? `к ${dayjs(p.goal_date).format('D MMMM YYYY')}` : 'без срока — нажмите «Цель»'} />
          <Stat big label="Средний пассивный доход" value={rub(pace.avg_passive)} cls={cls(pace.avg_passive)}
            foot={`${pace.share_of_goal != null ? pct(pace.share_of_goal, 1) : '—'} цели · за ${pace.months_used} мес.`} />
          <Stat big label="Доходность капитала" value={pct(pace.yield, 2)} cls={cls(pace.yield)}
            title="Медиана месячной доходности: пассивный доход месяца / капитал на его начало"
            foot={`в месяц · ≈ ${pct(yearly(pace.yield), 0)} годовых`} />
          <Stat big label="Покрытие расходов" value={pace.independence != null ? pct(pace.independence, 0) : '—'}
            title="Финансовая независимость: какую часть средних расходов покрывает пассивный доход"
            foot={`расходы ≈ ${rub(pace.avg_expense)} в месяц`} />
        </div>

        <div className="grid grid-2" style={{ alignItems: 'start' }}>
          <div className="card">
            <div className="card-head"><h3>{m.label}: план на месяц</h3><span className="hint">{m.trading_days_left} торг. дн. до конца месяца</span></div>
            <div className="row" style={{ alignItems: 'baseline', gap: 10 }}>
              <span className={`big-num ${cls(m.passive)}`}>{rub(m.passive, true)}</span><span className="muted">из {rub(p.goal)}</span>
              <span className="grow" /><b className="num">{m.share != null ? pct(Math.max(m.share, 0), 0) : '—'}</b>
            </div>
            <div className="progress" style={{ height: 10, margin: '10px 0 16px' }}><span style={{ width: `${Math.min(Math.max(m.share ?? 0, 0), 1) * 100}%`, background: 'var(--pos)' }} /></div>
            <div className="kv">
              <span>Нужно заработать за месяц</span>
              <span><b>{m.need_pct != null ? pct(m.need_pct, 2) : '—'}</b> капитала{tradingOnly && m.need_pct_trading != null ? <span className="muted"> · {pct(m.need_pct_trading, 2)} торгового</span> : null}</span>
              <span>Осталось</span>
              <span><b>{rub(m.remaining)}</b>{m.remaining > 0 && m.remaining_pct != null ? <> = <b>{pct(m.remaining_pct, 2)}</b> капитала</> : null}
                {m.remaining > 0 && tradingOnly && m.remaining_pct_trading != null ? <span className="muted"> · {pct(m.remaining_pct_trading, 2)} торгового</span> : null}</span>
              {m.remaining > 0 && m.per_day != null && <>
                <span>В торговый день</span><span><b>{rub(m.per_day)}</b> · {m.per_day_pct != null ? pct(m.per_day_pct, 2) : '—'} капитала</span></>}
              <span>Уже: трейдинг</span><span className={cls(m.trading)}>{rub(m.trading, true)}</span>
              <span>Уже: доходы от капитала</span><span className={cls(m.from_capital)}>{rub(m.from_capital, true)}</span>
            </div>
            <div className="small muted" style={{ marginTop: 10 }}>Процент — от капитала на начало месяца ({rub(m.capital_start)}).
              {tradingOnly ? ` «Торгового» — если цель делать только торговыми счетами (${rub(p.trading_capital)}).` : ''}</div>
          </div>

          <div className="card">
            <div className="card-head"><h3>Когда выйду на цель</h3><span className="hint">доход реинвестируется, сбережения добавляются</span></div>
            <p style={{ marginTop: 0 }}>
              {pace.yield <= 0 ? <>Пока пассивный доход не положительный — по текущему темпу цель не достигается. Ниже — сценарии: какая доходность сколько займёт.</>
                : pace.months === 0 ? <>По текущему темпу цель уже достигнута: капитал × доходность ≥ {rub(p.goal)}.</>
                  : pace.months != null ? <>При текущем темпе — <b>{pct(pace.yield, 2)}</b> в месяц и <b>{rub(pace.saving)}</b> сбережений в месяц —
                    цель будет достигнута через <b>{dur(pace.months)}</b>, к <b>{dayjs(pace.date).format('MMMM YYYY')}</b>.</>
                    : <>При текущем темпе цель не достигается за 50 лет — нужна выше доходность или больше сбережений.</>}
            </p>
            {pace.capital_needed != null && <>
              <div className="row small"><span>Нужный капитал при {pct(pace.yield, 2)}/мес</span><span className="grow" /><b className="num">{rub(pace.capital_needed)}</b></div>
              <div className="progress" style={{ height: 8, margin: '6px 0 4px' }}><span style={{ width: `${(capShare ?? 0) * 100}%`, background: 'var(--accent)' }} /></div>
              <div className="small muted">сейчас {rub(p.capital)} · {capShare != null ? pct(capShare, 0) : '—'} пути</div>
            </>}
            {pace.saving < 0 && <div className="warn-box small" style={{ marginTop: 10 }}>Расходы больше активного дохода на {rub(-pace.saving)} в месяц — это проедает капитал и отодвигает цель.</div>}
            {p.target && (
              <div className="target-box">
                <b>Чтобы выйти к {dayjs(p.target.date).format('D MMMM YYYY')}</b> <span className="muted">({dur(p.target.months)})</span>
                <div>· нужна доходность <b>{p.target.yield != null ? pct(p.target.yield, 2) : 'больше 100%'}</b> в месяц
                  {p.target.yield != null && <span className="muted"> (≈ {pct(yearly(p.target.yield), 0)} годовых) при текущих сбережениях</span>}</div>
                {p.target.saving_needed != null && <div>· или откладывать <b>{rub(p.target.saving_needed)}</b> в месяц при текущей доходности</div>}
              </div>
            )}
            <table className="table compact" style={{ marginTop: 14 }}>
              <thead><tr><th>Доходность в месяц</th><th className="r">≈ в год</th><th className="r">Нужен капитал</th><th className="r">Срок</th><th className="r">Дата</th></tr></thead>
              <tbody>{p.scenarios.map((s) => {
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
            </table>
            <div className="small muted" style={{ marginTop: 6 }}>Сбережения в расчёте — {rub(pace.saving)} в месяц (активный доход минус расходы, среднее за {pace.months_used} мес.).</div>
          </div>
        </div>

        <MonthsChart p={p} />
      </div>
      {edit && <GoalModal p={p} onClose={() => setEdit(false)} />}
    </>
  )
}
