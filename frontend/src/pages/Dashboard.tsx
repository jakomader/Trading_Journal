import { useQuery } from '@tanstack/react-query'
import PnlCalendar from '../components/PnlCalendar'
import PnlDots from '../components/PnlDots'
import dayjs from 'dayjs'
import { ExternalLink, Info } from 'lucide-react'
import { useMemo } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api } from '../api'
import { axisStyle, baseOption, EChart, useChartTokens } from '../charts/EChart'
import FiltersBar from '../components/FiltersBar'
import { useLimits } from '../components/Layout'
import LimitBanner from '../components/LimitBanner'
import { Empty, GradeBadge, Loading, Stat } from '../components/ui'
import { fmtDuration, money, num, pct, rMult } from '../format'
import { useAccounts, useCurrentAccount, useScopeParams } from '../store'
import type { PeriodRow, Summary } from '../types'

function Sparkline({ values }: { values: number[] }) {
  const t = useChartTokens()
  const option = useMemo(() => {
    const up = values.length < 2 || values[values.length - 1] >= values[0]
    const color = up ? t.accent : t.neg
    return {
      ...baseOption(t),
      grid: { left: 0, right: 0, top: 4, bottom: 0 },
      xAxis: { type: 'category' as const, show: false, data: values.map((_, i) => i) },
      yAxis: { type: 'value' as const, show: false, scale: true },
      tooltip: { show: false },
      series: [{
        type: 'line' as const, data: values, showSymbol: false, smooth: 0.3, lineStyle: { width: 2, color },
        areaStyle: { color: { type: 'linear' as const, x: 0, y: 0, x2: 0, y2: 1, colorStops: [{ offset: 0, color: color + '55' }, { offset: 1, color: color + '00' }] } },
      }],
    }
  }, [values, t])
  return <EChart option={option} height={70} ariaLabel="Динамика баланса" />
}

function EquityMini({ data, ccy }: { data: Summary; ccy: Summary['currency'] }) {
  const t = useChartTokens()
  const option = useMemo(() => ({
    ...baseOption(t),
    tooltip: { ...baseOption(t).tooltip, trigger: 'axis' as const, valueFormatter: (v: unknown) => money(Number(v), ccy) },
    xAxis: { type: 'category' as const, data: data.sparkline.map((_, i) => i + 1), ...axisStyle(t), splitLine: { show: false } },
    yAxis: { type: 'value' as const, scale: true, ...axisStyle(t), axisLabel: { color: t.muted, fontSize: 11, formatter: (v: number) => num(v / 1000, 0) + 'k' } },
    series: [{ type: 'line' as const, name: 'Баланс', data: data.sparkline, showSymbol: false, lineStyle: { width: 2, color: t.accent },
      areaStyle: { color: { type: 'linear' as const, x: 0, y: 0, x2: 0, y2: 1, colorStops: [{ offset: 0, color: t.accent + '40' }, { offset: 1, color: t.accent + '00' }] } } }],
  }), [data, t, ccy])
  return <EChart option={option} height={240} ariaLabel="Кривая баланса" />
}

/** ▲/▼ изменение за последние 7 дней — как в карточках бирж. */
function Delta({ v, text }: { v: number; text: string }) {
  if (!Number.isFinite(v)) return null
  return <span className={v > 0 ? 'pos' : v < 0 ? 'neg' : 'muted'}>{v > 0 ? '▲' : v < 0 ? '▼' : '•'} {text}</span>
}

function useWeekDeltas(params: Record<string, string | number | undefined>) {
  const q = useQuery({ queryKey: ['periods', 'day', params], queryFn: () => api.get<{ items: PeriodRow[] }>('/api/stats/periods/day', params) })
  const today = dayjs().startOf('day')
  const pick = (from: number, to: number) => (q.data?.items ?? []).filter((r) => {
    const d = today.diff(dayjs(r.start).startOf('day'), 'day')
    return d >= from && d <= to
  })
  const agg = (rs: PeriodRow[]) => {
    const trades = rs.reduce((a, r) => a + r.trades, 0)
    return { pnl: rs.reduce((a, r) => a + r.pnl, 0), trades, wins: rs.reduce((a, r) => a + r.wins, 0), wr: trades ? rs.reduce((a, r) => a + r.wins, 0) / trades : NaN }
  }
  return { last: agg(pick(0, 6)), prev: agg(pick(7, 13)) }
}

export default function Dashboard() {
  const params = useScopeParams()
  const acc = useCurrentAccount()
  const accounts = useAccounts()
  const limits = useLimits()
  const nav = useNavigate()
  const q = useQuery({ queryKey: ['summary', params], queryFn: () => api.get<Summary>('/api/stats/summary', params) })
  const wk = useWeekDeltas(params)

  if (accounts.data && accounts.data.length === 0) {
    return (
      <div className="card" style={{ maxWidth: 640, margin: '40px auto', textAlign: 'center', padding: 32 }}>
        <h1>Добро пожаловать в торговый журнал</h1>
        <p className="muted">Создайте первый счёт или импортируйте ваш Excel-журнал — счёт создастся автоматически.</p>
        <div className="row" style={{ justifyContent: 'center', marginTop: 16 }}>
          <button className="btn btn-primary" onClick={() => nav('/portfolio?new=1')}>Создать счёт</button>
          <button className="btn" onClick={() => nav('/import')}>Импорт из Excel</button>
        </div>
      </div>
    )
  }
  const s = q.data
  const ccy = s?.currency ?? 'RUB'
  return (
    <>
      <div className="page-head">
        <h1>{acc ? acc.name : 'Все счета'}</h1>
        <span className="sub">{acc ? `${acc.broker ?? ''} · базовая валюта ${acc.base_currency}` : 'сводно по активным счетам'} · отображение в {ccy}</span>
      </div>
      {limits.data && <div style={{ marginBottom: 16 }}><LimitBanner data={limits.data} /></div>}
      <FiltersBar />
      {!s ? <Loading /> : s.trades === 0 && !s.filtered ? (
        <Empty>Сделок пока нет. Нажмите <kbd>N</kbd>, чтобы добавить первую.</Empty>
      ) : (
        <div className={`split ${q.isFetching ? 'loading-fade' : ''}`}>
          <div className="stack">
            <div className="stats-grid">
              <Stat big label="Текущий баланс" value={money(s.current_balance, ccy)} foot={`старт ${money(s.initial_deposit, ccy)}`} />
              <Stat big label={s.filtered ? 'P&L по фильтру' : 'Общий P&L'} value={money(s.total_pnl, ccy, { sign: true })} cls={s.total_pnl >= 0 ? 'pos' : 'neg'}
                foot={<>доходность {pct(s.total_return, 2, true)} · <Delta v={wk.last.pnl} text={`${money(wk.last.pnl, ccy, { sign: true, int: true })} за 7 дней`} /></>} />
              <Stat big label="Win rate" value={pct(s.win_rate, 1)} foot={<>{s.wins} приб. · {s.losses} убыт. ·{' '}
                {Number.isFinite(wk.last.wr) && Number.isFinite(wk.prev.wr)
                  ? <Delta v={wk.last.wr - wk.prev.wr} text={`${num(Math.abs(wk.last.wr - wk.prev.wr) * 100, 0)} п.п. за 7 дней`} />
                  : `${s.breakeven} БУ`}</>} />
              <Stat big label="Профит-фактор" value={s.profit_factor === null ? '—' : num(s.profit_factor, 2)}
                foot={<>{s.trades} сделок · <Delta v={wk.last.trades - wk.prev.trades} text={`${wk.last.trades} за 7 дней`} /></>} />
            </div>
            <div className="card">
              <div className="card-head"><h3>Кривая баланса</h3><span className="hint">по сделкам{s.filtered ? ' (фильтр)' : ''}</span>
                <div className="right"><Link to="/charts" className="small">Все графики →</Link></div></div>
              <EquityMini data={s} ccy={ccy} />
            </div>
            <PnlDots />
            <PnlCalendar />
            <div className="grid grid-3">
              <div className="card">
                <div className="card-head"><h3>R и матожидание</h3></div>
                <div className="kv">
                  <span>Средний R (все)</span><span className={s.avg_r >= 0 ? 'pos' : 'neg'}>{rMult(s.avg_r)}</span>
                  <span>Средний R прибыльных</span><span>{rMult(s.avg_r_win)}</span>
                  <span>Средний R убыточных</span><span>{rMult(s.avg_r_loss)}</span>
                  <span>Сумма R</span><span>{rMult(s.total_r)}</span>
                  <span>Матожидание на сделку</span><span className={s.expectancy >= 0 ? 'pos' : 'neg'}>{money(s.expectancy, ccy)}</span>
                  <span>Средняя прибыль</span><span className="pos">{money(s.avg_win, ccy)}</span>
                  <span>Средний убыток</span><span className="neg">{money(s.avg_loss, ccy)}</span>
                  <span>Лучшая сделка</span><span className="pos">{money(s.best_trade, ccy)}</span>
                  <span>Худшая сделка</span><span className="neg">{money(s.worst_trade, ccy)}</span>
                  <span>Средний P&L в месяц</span><span className={s.avg_monthly_pnl >= 0 ? 'pos' : 'neg'}>{money(s.avg_monthly_pnl, ccy)}</span>
                  <span>Среднее время в позиции</span><span>{fmtDuration(s.avg_duration_min)}</span>
                </div>
              </div>
              <div className="card">
                <div className="card-head"><h3>Риск и дисциплина</h3></div>
                <div className="kv">
                  <span>Макс. просадка от пика</span><span className="neg">{pct(s.max_drawdown)}</span>
                  <span>Макс. серия побед</span><span>{s.max_win_streak}</span>
                  <span>Макс. серия поражений</span><span>{s.max_loss_streak}</span>
                  <span>Соблюдение плана</span><span>{pct(s.plan_followed_pct, 1)}</span>
                  <span>Средний риск на сделку</span><span>{pct(s.avg_risk)}</span>
                  <span>Дней с превышением лимита</span><span className={s.days_limit_exceeded ? 'neg' : ''}>{s.days_limit_exceeded}</span>
                  <span>Недель с превышением</span><span className={s.weeks_limit_exceeded ? 'neg' : ''}>{s.weeks_limit_exceeded}</span>
                  <span>Кварталов с превышением</span><span className={s.quarters_limit_exceeded ? 'neg' : ''}>{s.quarters_limit_exceeded}</span>
                  <span>Сделок при превышенном лимите</span><span className={s.violations ? 'neg' : ''}>{s.violations}</span>
                  <span>Открытых позиций</span><span>{s.open_trades}{s.open_trades ? ` · риск ${money(s.open_risk, ccy)}` : ''}</span>
                  <span>Пропущенных сетапов</span><span>{s.missed_trades}{s.missed_trades ? ` · ${rMult(s.missed_r)}` : ''}</span>
                  {(s.deposits > 0 || s.withdrawals > 0) && <><span>Пополнения / выводы</span><span>{money(s.deposits, ccy)} / {money(s.withdrawals, ccy)}</span></>}
                </div>
              </div>
              <div className="card">
                <div className="card-head"><h3>Разбивка по валютам</h3></div>
                {s.currencies.map((c) => (
                  <div key={c.currency} style={{ marginBottom: 10 }}>
                    <div className="row"><b>{c.currency}-сделки</b><span className="muted small">{c.trades} шт.</span></div>
                    <div className="kv" style={{ marginTop: 4 }}>
                      <span>P&L в {c.currency}</span><span className={c.pnl_trade_ccy >= 0 ? 'pos' : 'neg'}>{money(c.pnl_trade_ccy, c.currency)}</span>
                      {c.currency !== ccy && <><span>P&L в {ccy}</span><span className={c.pnl_base >= 0 ? 'pos' : 'neg'}>{money(c.pnl_base, ccy)}</span></>}
                      {c.currency !== ccy && <><span>Средний курс</span><span>{num(c.avg_rate, 4)}</span></>}
                    </div>
                  </div>
                ))}
              </div>
            </div>
            <div className="card">
              <div className="card-head"><h3>Результаты по оценкам сетапа</h3><div className="right"><Link to="/charts#grades" className="small">Графики →</Link></div></div>
              <div className="table-wrap">
                <table className="table">
                  <thead><tr><th>Оценка</th><th className="r">Сделок</th><th className="r">Win rate</th><th className="r">Средний R</th><th className="r">Сумма R</th><th className="r">P&L</th><th className="r">PF</th></tr></thead>
                  <tbody>
                    {s.by_grade.map((g) => (
                      <tr key={String(g.key)}>
                        <td>{g.key === '—' ? <span className="muted">Без оценки</span> : <GradeBadge g={g.key as never} />}</td>
                        <td className="r num">{g.trades}</td>
                        <td className="r num">{pct(g.win_rate, 1)}</td>
                        <td className={`r num ${g.avg_r >= 0 ? 'pos' : 'neg'}`}>{rMult(g.avg_r)}</td>
                        <td className="r num">{rMult(g.total_r)}</td>
                        <td className={`r num ${g.pnl >= 0 ? 'pos' : 'neg'}`}>{money(g.pnl, ccy)}</td>
                        <td className="r num">{g.profit_factor === null ? '—' : num(g.profit_factor, 2)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
          <SidePanel s={s} />
        </div>
      )}
    </>
  )
}

export function SidePanel({ s }: { s: Summary }) {
  const ccy = s.currency
  const total = s.wins + s.losses + s.breakeven || 1
  const maxAbs = Math.max(Math.abs(s.avg_win), Math.abs(s.avg_loss)) || 1
  const tags = [...s.by_tag].filter((t) => t.key !== '—').sort((a, b) => b.trades - a.trades).slice(0, 8)
  return (
    <div className="stack">
      <div className="card">
        <div className="row">
          <div>
            <div className="small muted">Общий P&L</div>
            <div style={{ fontSize: 22, fontWeight: 800 }} className={s.total_pnl >= 0 ? 'pos' : 'neg'}>{money(s.total_pnl, ccy, { sign: true })}</div>
          </div>
          <div style={{ marginLeft: 'auto', textAlign: 'right' }}>
            <div className="small muted">Сделок</div>
            <div style={{ fontSize: 22, fontWeight: 800 }}>{s.trades}</div>
          </div>
        </div>
        <Sparkline values={s.sparkline} />
      </div>
      <div className="card">
        <div className="small muted row">Средняя прибыль и убыток <Info size={13} /></div>
        <div className="stack" style={{ gap: 8, marginTop: 10 }}>
          <div>
            <div className="row small"><span className="badge badge-pos">+ {pct(s.avg_win_pct)}</span><span className="pos num" style={{ marginLeft: 'auto' }}>{money(s.avg_win, ccy)}</span></div>
            <div className="meter" style={{ marginTop: 6 }}><span style={{ width: `${(Math.abs(s.avg_win) / maxAbs) * 100}%`, background: 'var(--good)' }} /></div>
          </div>
          <div>
            <div className="row small"><span className="badge badge-neg">− {pct(Math.abs(s.avg_loss_pct))}</span><span className="neg num" style={{ marginLeft: 'auto' }}>{money(s.avg_loss, ccy)}</span></div>
            <div className="meter" style={{ marginTop: 6 }}><span style={{ width: `${(Math.abs(s.avg_loss) / maxAbs) * 100}%`, background: 'var(--critical)' }} /></div>
          </div>
        </div>
      </div>
      <div className="card">
        <div className="small muted">Win rate</div>
        <div style={{ fontSize: 26, fontWeight: 800 }}>{pct(s.win_rate)}</div>
        <div className="row" style={{ gap: 2, marginTop: 8, height: 8 }} role="img" aria-label="Доля прибыльных, убыточных и БУ">
          <span style={{ flex: s.wins / total, background: 'var(--good)', height: '100%', borderRadius: '4px 0 0 4px' }} />
          <span style={{ flex: s.breakeven / total, background: 'var(--warn)', height: '100%' }} />
          <span style={{ flex: s.losses / total, background: 'var(--critical)', height: '100%', borderRadius: '0 4px 4px 0' }} />
        </div>
        <div className="legend" style={{ marginTop: 8 }}>
          <span><i className="dot" style={{ background: 'var(--good)' }} />Прибыль {s.wins}</span>
          <span><i className="dot" style={{ background: 'var(--critical)' }} />Убыток {s.losses}</span>
          <span><i className="dot" style={{ background: 'var(--warn)' }} />БУ {s.breakeven}</span>
        </div>
      </div>
      <div>
        <div className="row" style={{ marginBottom: 10 }}>
          <h3>Обзор тегов</h3>
          <Link to="/stats?tab=tag" className="small muted" style={{ marginLeft: 'auto' }}>Полный анализ <ExternalLink size={12} /></Link>
        </div>
        {tags.length === 0 && <div className="muted small">Тегов пока нет</div>}
        {tags.map((t) => (
          <div key={String(t.key)} className={`tag-bar ${t.pnl < 0 ? 'neg' : ''}`}>
            <div>
              <div className="t">{t.key} <span className="muted small">{t.trades}</span></div>
              <div className="s">WR {pct(t.win_rate, 0)} · {rMult(t.avg_r)}</div>
            </div>
            <div className="num small" style={{ textAlign: 'right' }}>
              <div><b>{money(t.pnl, ccy)}</b></div>
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}
