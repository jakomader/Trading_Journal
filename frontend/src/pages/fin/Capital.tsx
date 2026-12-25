import { useQuery } from '@tanstack/react-query'
import { Play } from 'lucide-react'
import { Fragment, useMemo, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api } from '../../api'
import { axisStyle, baseOption, ChartCard, EChart, useChartTokens } from '../../charts/EChart'
import GoalPath from '../../components/fin/GoalPath'
import { Empty, Loading, Stat } from '../../components/ui'
import { PERIOD_RU, useRefreshFin, WALLET_KIND_RU } from '../../finStore'
import type { CapitalItem, CapitalPoint, Overview, PeriodKind, PeriodRow } from '../../finTypes'
import { fmtDate, money, num, pct } from '../../format'
import { useToast } from '../../store'

const GROUPS = [
  { key: 'wallets', label: 'Кошельки', color: 'var(--s1)' },
  { key: 'trading', label: 'Торговые счета', color: 'var(--s2)' },
  { key: 'investments', label: 'Инвестиции', color: 'var(--s3)' },
] as const

const compactRub = (v: number) =>
  Math.abs(v) >= 1e6
    ? `${num(v / 1e6, 1)} млн`
    : Math.abs(v) >= 1e3
      ? `${num(v / 1e3, 0)} тыс`
      : num(v, 0)

function Composition({ overview }: { overview: Overview }) {
  const parts = overview.parts
  const assets = GROUPS.reduce((a, g) => a + Math.max(parts.totals[g.key], 0), 0)
  const link = (g: string, it: CapitalItem) =>
    g === 'trading'
      ? '/portfolio'
      : g === 'investments'
        ? '/fin/investments'
        : `/fin/operations?wallet=${it.id}`
  return (
    <div className="card">
      <div className="card-head">
        <h3>Состав капитала</h3>
        <span className="hint">по курсу ЦБ на сегодня</span>
      </div>
      <div className="stackbar" role="img" aria-label="Доли групп активов">
        {GROUPS.filter((g) => parts.totals[g.key] > 0).map((g) => (
          <span
            key={g.key}
            style={{
              width: `${(parts.totals[g.key] / (assets || 1)) * 100}%`,
              background: g.color,
            }}
            title={`${g.label}: ${money(parts.totals[g.key])}`}
          />
        ))}
      </div>
      <div className="comp-groups">
        {GROUPS.map((g) => {
          const items = parts[g.key]
          if (!items.length) return null
          return (
            <div key={g.key}>
              <div className="row comp-head">
                <i className="acc-dot" style={{ background: g.color }} />
                <b>{g.label}</b>
                <span className="muted small">
                  {pct(parts.totals[g.key] / (overview.capital || 1), 0)}
                </span>
                <span className="grow" />
                <b className="num">{money(parts.totals[g.key], 'RUB', { int: true })}</b>
              </div>
              {items.map((it) => (
                <Link
                  key={it.id}
                  to={link(g.key, it)}
                  className="row comp-item"
                  title={it.kind ? WALLET_KIND_RU[it.kind] : undefined}
                >
                  <span>{it.name}</span>
                  <span className="grow" />
                  {it.currency !== 'RUB' && (
                    <span className="muted small num">
                      {money(it.balance, it.currency, { int: true })}
                    </span>
                  )}
                  <span className={`num ${it.rub < 0 ? 'neg' : ''}`}>
                    {money(it.rub, 'RUB', { int: true })}
                  </span>
                </Link>
              ))}
            </div>
          )
        })}
      </div>
      <div className="sep" />
      <div className="row wrap small muted">
        {Object.entries(parts.by_currency)
          .filter(([, v]) => Math.abs(v) > 0.005)
          .map(([c, v]) => (
            <span key={c} className="badge">
              {money(v, c as 'RUB')}
            </span>
          ))}
        <span>· USD/RUB {num(parts.usd_rate, 2)} · USDT = USD</span>
      </div>
    </div>
  )
}

function CapitalChart() {
  const tokens = useChartTokens()
  const [kind, setKind] = useState<PeriodKind>('week')
  const query = useQuery({
    queryKey: ['fin', 'capital', kind],
    queryFn: () => api.get<CapitalPoint[]>('/api/fin/capital', { kind }),
  })
  const data = query.data ?? []
  const option = useMemo(
    () => ({
      ...baseOption(tokens),
      tooltip: {
        ...baseOption(tokens).tooltip,
        trigger: 'axis' as const,
        valueFormatter: (v: unknown) => money(Number(v)),
      },
      xAxis: { type: 'category' as const, data: data.map((p) => p.label), ...axisStyle(tokens) },
      yAxis: {
        type: 'value' as const,
        scale: true,
        ...axisStyle(tokens),
        axisLabel: { color: tokens.muted, fontSize: 11, formatter: compactRub },
      },
      series: [
        {
          type: 'line' as const,
          name: 'Капитал',
          data: data.map((p) => Math.round(p.capital)),
          showSymbol: false,
          lineStyle: { width: 2, color: tokens.accent },
        },
      ],
    }),
    [data, tokens],
  )
  return (
    <ChartCard
      title="Капитал во времени"
      hint="на конец периода, с учётом трейдинга"
      right={
        <div className="seg">
          {(['week', 'month', 'quarter'] as PeriodKind[]).map((k) => (
            <button key={k} className={kind === k ? 'on' : ''} onClick={() => setKind(k)}>
              {PERIOD_RU[k]}
            </button>
          ))}
        </div>
      }
      table={{ columns: ['Период', 'Капитал'], rows: data.map((p) => [p.label, money(p.capital)]) }}
    >
      {query.isLoading ? (
        <Loading />
      ) : (
        <EChart option={option} height={260} ariaLabel="Капитал во времени" />
      )}
    </ChartCard>
  )
}

function MonthsChart({ months }: { months: PeriodRow[] }) {
  const tokens = useChartTokens()
  const legend = [
    { label: 'Доходы', color: tokens.series[0] },
    { label: 'Расходы', color: tokens.series[1] },
    { label: 'Трейдинг', color: tokens.series[2] },
  ]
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
        data: months.map((m) => m.label.replace(/ \d{4}$/, (y) => ` ’${y.slice(3)}`)),
        ...axisStyle(tokens),
        splitLine: { show: false },
      },
      yAxis: {
        type: 'value' as const,
        ...axisStyle(tokens),
        axisLabel: { color: tokens.muted, fontSize: 11, formatter: compactRub },
      },
      series: [
        {
          type: 'bar' as const,
          name: 'Доходы',
          data: months.map((m) => Math.round(m.income_total)),
          itemStyle: { color: tokens.series[0], borderRadius: 0 },
          barGap: '10%',
        },
        {
          type: 'bar' as const,
          name: 'Расходы',
          data: months.map((m) => Math.round(m.expense_total)),
          itemStyle: { color: tokens.series[1], borderRadius: 0 },
        },
        {
          type: 'bar' as const,
          name: 'Трейдинг',
          data: months.map((m) => Math.round(m.trading)),
          itemStyle: { color: tokens.series[2], borderRadius: 0 },
        },
      ],
    }),
    [months, tokens],
  )
  return (
    <ChartCard
      title="Доходы, расходы и трейдинг по месяцам"
      hint="последние 12 месяцев"
      legend={legend}
      table={{
        columns: ['Месяц', 'Доходы', 'Расходы', 'Трейдинг', 'Итог', 'Норма сбережений'],
        rows: months.map((m) => [
          m.label,
          money(m.income_total),
          money(m.expense_total),
          money(m.trading),
          money(m.result),
          pct(m.savings_rate, 0),
        ]),
      }}
    >
      <EChart option={option} height={260} ariaLabel="Доходы и расходы по месяцам" />
    </ChartCard>
  )
}

function GoalsCard({ cur }: { cur: Overview['current'] }) {
  return (
    <div className="card">
      <div className="card-head">
        <h3>Цели сбережений</h3>
        <div className="right">
          <Link to="/fin/periods" className="small">
            Периоды →
          </Link>
        </div>
      </div>
      <div className="stack">
        {(['week', 'month', 'quarter', 'year'] as PeriodKind[]).map((k) => {
          const r = cur[k]
          const goal = r.goal ?? 0
          const share = goal > 0 ? Math.max(0, Math.min(r.result / goal, 1)) : 0
          return (
            <div key={k}>
              <div className="row small" title={r.label}>
                <b>{PERIOD_RU[k]}</b>
                <span className="grow" />
                <span className={`num ${r.result >= 0 ? 'pos' : 'neg'}`}>
                  {money(r.result, 'RUB', { sign: true, int: true })}
                </span>
                <span className="muted num">из {money(goal, 'RUB', { int: true })}</span>
              </div>
              <div className="progress" style={{ marginTop: 6 }}>
                <span
                  style={{
                    width: `${share * 100}%`,
                    background: r.result >= goal ? 'var(--pos)' : undefined,
                  }}
                />
              </div>
            </div>
          )
        })}
      </div>
    </div>
  )
}

function BudgetCard({ items }: { items: Overview['budget'] }) {
  const rows = items.filter((b) => b.budget !== null).slice(0, 7)
  return (
    <div className="card">
      <div className="card-head">
        <h3>Бюджеты месяца</h3>
        <div className="right">
          <Link to="/fin/budgets" className="small">
            Все →
          </Link>
        </div>
      </div>
      {rows.length === 0 ? (
        <div className="muted small">
          Бюджеты не заданы. <Link to="/fin/budgets">Задать</Link>
        </div>
      ) : (
        <div className="stack">
          {rows.map((b) => (
            <div key={b.category}>
              <div className="row small">
                <span>{b.category}</span>
                <span className="grow" />
                <span className="num">
                  {money(b.spent, 'RUB', { int: true })}{' '}
                  <span className="muted">из {money(b.budget, 'RUB', { int: true })}</span>
                </span>
              </div>
              <div className="progress" style={{ marginTop: 5, height: 7 }}>
                <span
                  style={{
                    width: `${Math.min((b.used ?? 0) * 100, 100)}%`,
                    background:
                      b.status === 'over'
                        ? 'var(--neg)'
                        : b.status === 'near'
                          ? 'var(--warn)'
                          : undefined,
                  }}
                />
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

function UpcomingCard({ items }: { items: Overview['upcoming'] }) {
  const refresh = useRefreshFin()
  const toast = useToast()
  const run = async (id: number) => {
    try {
      await api.post(`/api/fin/recurring/${id}/run`)
      refresh()
      toast('ok', 'Платёж проведён')
    } catch (err) {
      toast('error', (err as Error).message)
    }
  }
  return (
    <div className="card">
      <div className="card-head">
        <h3>Ближайшие платежи</h3>
        <span className="hint">30 дней</span>
        <div className="right">
          <Link to="/fin/recurring" className="small">
            Все →
          </Link>
        </div>
      </div>
      {items.length === 0 ? (
        <div className="muted small">Нет запланированных платежей</div>
      ) : (
        <div className="stack" style={{ gap: 8 }}>
          {items.map((r) => (
            <div key={r.id} className="row small">
              <span
                className={`badge ${r.overdue ? 'badge-neg' : r.days_left <= 3 ? 'badge-warn' : ''}`}
              >
                {r.overdue ? 'просрочен' : r.days_left === 0 ? 'сегодня' : fmtDate(r.next_date)}
              </span>
              <span className="clip-text">{r.name}</span>
              <span className="grow" />
              <span className={`num nowrap ${r.kind === 'income' ? 'pos' : ''}`}>
                {r.kind === 'income' ? '+' : r.kind === 'expense' ? '−' : ''}
                {money(r.amount, r.currency, { int: true })}
              </span>
              {!r.auto_create && (
                <button className="icon-btn" title="Провести" onClick={() => run(r.id)}>
                  <Play size={13} />
                </button>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

export default function Capital() {
  const query = useQuery({
    queryKey: ['fin', 'overview'],
    queryFn: () => api.get<Overview>('/api/fin/overview'),
  })
  const nav = useNavigate()
  const overview = query.data
  if (!overview) return <Loading />
  const empty =
    overview.parts.wallets.length === 0 &&
    overview.parts.trading.length === 0 &&
    overview.parts.investments.length === 0
  const month = overview.month
  return (
    <>
      <div className="page-head">
        <h1>Капитал</h1>
        <span className="sub">кошельки, торговые счета и инвестиции · в рублях по курсу ЦБ</span>
      </div>
      {empty ? (
        <Empty>
          <p>
            Капитал пока пуст. Создайте кошелёк (карта, наличные, счёт) или импортируйте книгу
            «Личные финансы».
          </p>
          <div className="row" style={{ justifyContent: 'center', marginTop: 12 }}>
            <button className="btn btn-primary" onClick={() => nav('/fin/wallets?new=1')}>
              Создать кошелёк
            </button>
            <button className="btn" onClick={() => nav('/import')}>
              Импорт из Excel
            </button>
          </div>
        </Empty>
      ) : (
        <div className={`split ${query.isFetching ? 'loading-fade' : ''}`}>
          <div className="stack">
            <div className="stats-grid">
              <Stat
                big
                label="Капитал"
                value={money(overview.capital, 'RUB', { int: true })}
                foot={
                  overview.parts.total_usd !== null
                    ? `≈ ${money(overview.parts.total_usd, 'USD', { int: true })}`
                    : undefined
                }
              />
              <Stat
                big
                label={`Итог за ${month.label.toLowerCase()}`}
                value={money(month.result, 'RUB', { sign: true, int: true })}
                cls={month.result >= 0 ? 'pos' : 'neg'}
                foot={`доходы ${money(month.income, 'RUB', { int: true })} · расходы ${money(month.expense, 'RUB', { int: true })}`}
              />
              <Stat
                big
                label="Трейдинг за месяц"
                value={money(month.trading, 'RUB', { sign: true, int: true })}
                cls={month.trading >= 0 ? 'pos' : 'neg'}
                foot={<Link to="/trading">дашборд трейдинга →</Link>}
              />
              <Stat
                big
                label="Норма сбережений"
                value={pct(overview.savings_rate, 1)}
                foot={`накоплено ${money(overview.net_savings)} с ${fmtDate(overview.start)}`}
              />
            </div>
            <GoalPath />
            <CapitalChart />
            <MonthsChart months={overview.months} />
            <div className="grid grid-2">
              <div className="card">
                <div className="card-head">
                  <h3>За всё время</h3>
                </div>
                <div className="kv">
                  <span>Капитал на старте учёта</span>
                  <span>{money(overview.initial_capital)}</span>
                  <span>Доходы</span>
                  <span className="pos">{money(overview.income_total)}</span>
                  <span>Расходы</span>
                  <span className="neg">{money(overview.expense_total)}</span>
                  <span>Результат трейдинга</span>
                  <span className={overview.trading >= 0 ? 'pos' : 'neg'}>
                    {money(overview.trading, 'RUB', { sign: true })}
                  </span>
                  {Object.entries(overview.trading_by).map(([k, v]) => (
                    <Fragment key={k}>
                      <span>&nbsp;&nbsp;· {k}</span>
                      <span className={v >= 0 ? 'pos' : 'neg'}>
                        {money(v, 'RUB', { sign: true })}
                      </span>
                    </Fragment>
                  ))}
                  <span>Чистые накопления</span>
                  <span>{money(overview.net_savings)}</span>
                </div>
              </div>
              <div className="card">
                <div className="card-head">
                  <h3>Расходы по категориям</h3>
                  <span className="hint">всё время</span>
                </div>
                <div className="stack" style={{ gap: 7 }}>
                  {Object.entries(overview.expense)
                    .sort((a, b) => b[1] - a[1])
                    .slice(0, 8)
                    .map(([k, v]) => (
                      <div key={k}>
                        <div className="row small">
                          <span>{k}</span>
                          <span className="grow" />
                          <span className="num">{money(v)}</span>
                        </div>
                        <div className="progress" style={{ height: 6, marginTop: 4 }}>
                          <span
                            style={{
                              width: `${(v / (overview.expense_total || 1)) * 100}%`,
                              background: 'var(--s2)',
                            }}
                          />
                        </div>
                      </div>
                    ))}
                  {overview.expense_total === 0 && (
                    <span className="muted small">Расходов нет</span>
                  )}
                </div>
              </div>
            </div>
          </div>
          <div className="stack">
            <Composition overview={overview} />
            <GoalsCard cur={overview.current} />
            <BudgetCard items={overview.budget} />
            <UpcomingCard items={overview.upcoming} />
          </div>
        </div>
      )}
    </>
  )
}
