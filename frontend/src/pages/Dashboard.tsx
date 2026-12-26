import { useQuery } from '@tanstack/react-query'
import PnlCalendar from '../components/PnlCalendar'
import { useMemo } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api } from '../api'
import { axisStyle, baseOption, EChart, useChartTokens } from '../charts/EChart'
import Buddy from '../components/Buddy'
import FiltersBar from '../components/FiltersBar'
import FirstSteps from '../components/FirstSteps'
import Greeting from '../components/Greeting'
import Landscape from '../components/Landscape'
import { CountUp, Fold } from '../components/motion'
import { useLimits } from '../components/Layout'
import LimitBanner from '../components/LimitBanner'
import { Empty, GradeBadge, Loading, Stat } from '../components/ui'
import { fmtDuration, money, num, pct, rMult } from '../format'
import { useAccounts, useApp, useCurrentAccount, useScopeParams } from '../store'
import type { LimitsStatus, Summary } from '../types'

function EquityMini({ data, ccy }: { data: Summary; ccy: Summary['currency'] }) {
  const tokens = useChartTokens()
  const option = useMemo(
    () => ({
      ...baseOption(tokens),
      tooltip: {
        ...baseOption(tokens).tooltip,
        trigger: 'axis' as const,
        valueFormatter: (v: unknown) => money(Number(v), ccy),
      },
      xAxis: {
        type: 'category' as const,
        data: data.sparkline.map((_, i) => i + 1),
        ...axisStyle(tokens),
      },
      yAxis: {
        type: 'value' as const,
        scale: true,
        ...axisStyle(tokens),
        axisLabel: {
          color: tokens.muted,
          fontSize: 11,
          formatter: (v: number) => num(v / 1000, 0) + 'k',
        },
      },
      series: [
        {
          type: 'line' as const,
          name: 'Баланс',
          data: data.sparkline,
          showSymbol: false,
          lineStyle: { width: 2, color: tokens.accent },
        },
      ],
    }),
    [data, tokens, ccy],
  )
  return <EChart option={option} height={240} ariaLabel="Кривая баланса" />
}

function TradeHero({ summary, limits }: { summary: Summary; limits: LimitsStatus | undefined }) {
  const acc = useCurrentAccount()
  const ccy = summary.currency
  const points = useMemo(
    () => summary.sparkline.map((value, i) => ({ label: `Сделка ${i + 1}`, value })),
    [summary.sparkline],
  )
  const status = limits?.accounts.length ? limits.status : 'ok'
  const format = (v: number) => money(v, ccy, { int: true })
  return (
    <Landscape
      id="trade"
      points={points}
      format={format}
      mood={status === 'stop' ? 'sleep' : status === 'near' ? 'worried' : 'calm'}
    >
      <Greeting />
      <h1 className="land-value">
        <CountUp value={summary.current_balance} format={format} />
      </h1>
      <p className="land-label">{acc ? `баланс счёта «${acc.name}»` : 'баланс всех счетов'}</p>
      <p className="land-note">
        {status === 'stop'
          ? 'Лимит убытка выбран. Новые сделки лучше отложить.'
          : status === 'near'
            ? 'Лимит убытка близко. Следующий вход лучше пропустить или уменьшить.'
            : 'Лимиты в норме, торговать можно.'}
      </p>
    </Landscape>
  )
}

export default function Dashboard() {
  const params = useScopeParams()
  const { accountId } = useApp()
  const accounts = useAccounts()
  const limits = useLimits()
  const nav = useNavigate()
  const query = useQuery({
    queryKey: ['summary', params],
    queryFn: () => api.get<Summary>('/api/stats/summary', params),
    // счёт ещё не загружен - иначе на миг показались бы цифры всех счетов
    enabled: accountId === null || accounts.data !== undefined,
  })

  if (accounts.data && accounts.data.length === 0) {
    return (
      <div className="empty empty-page">
        <Buddy size={170} wave />
        <h1>Начнём со счёта</h1>
        <p>Создайте торговый счёт или загрузите журнал из Excel: тогда счёт появится сам.</p>
        <div className="row" style={{ justifyContent: 'center', marginTop: 16 }}>
          <button className="btn btn-primary" onClick={() => nav('/portfolio?new=1')}>
            Создать счёт
          </button>
          <button className="btn" onClick={() => nav('/import')}>
            Импорт из Excel
          </button>
        </div>
      </div>
    )
  }
  const summary = query.data
  const ccy = summary?.currency ?? 'RUB'
  return (
    <>
      {summary && summary.trades > 0 && <TradeHero summary={summary} limits={limits.data} />}
      {limits.data && limits.data.accounts.length > 0 && (
        <div style={{ marginBottom: 16 }}>
          <LimitBanner data={limits.data} quiet />
        </div>
      )}
      <FirstSteps />
      <FiltersBar />
      {!summary ? (
        <Loading />
      ) : summary.trades === 0 && !summary.filtered ? (
        <Empty>
          <p>Сделок пока нет. Запишите первую: хватит инструмента, оценки сетапа и результата.</p>
          <button className="btn btn-primary" onClick={() => nav('/trades/new')}>
            Записать сделку
          </button>
        </Empty>
      ) : (
        <div className={`split ${query.isFetching ? 'loading-fade' : ''}`}>
          <div className="stack">
            <div className="stats-grid">
              <Stat
                big
                label={summary.filtered ? 'P&L по фильтру' : 'Общий P&L'}
                value={money(summary.total_pnl, ccy, { sign: true })}
                cls={summary.total_pnl >= 0 ? 'pos' : 'neg'}
                foot={`доходность ${pct(summary.total_return, 2, true)}`}
              />
              <Stat
                big
                label="Средняя сделка"
                value={rMult(summary.avg_r)}
                cls={summary.avg_r >= 0 ? 'pos' : 'neg'}
                foot={money(summary.expectancy, ccy)}
              />
              <Stat
                big
                label="Win rate"
                value={pct(summary.win_rate, 1)}
                foot={`${summary.wins} приб. · ${summary.losses} убыт. · ${summary.breakeven} БУ`}
              />
              <Stat
                big
                label="Профит-фактор"
                value={summary.profit_factor === null ? '—' : num(summary.profit_factor, 2)}
                foot={`${summary.trades} сделок`}
              />
            </div>
            <PnlCalendar />
            <Fold id="trading" title="Все показатели">
              <div className="card">
                <div className="card-head">
                  <h3>Кривая баланса</h3>
                  <span className="hint">по сделкам{summary.filtered ? ' (фильтр)' : ''}</span>
                  <div className="right">
                    <Link to="/charts" className="small">
                      Все графики →
                    </Link>
                  </div>
                </div>
                <EquityMini data={summary} ccy={ccy} />
              </div>
              <div className="grid grid-3">
                <div className="card">
                  <div className="card-head">
                    <h3>R и матожидание</h3>
                  </div>
                  <div className="kv">
                    <span>Средний R (все)</span>
                    <span className={summary.avg_r >= 0 ? 'pos' : 'neg'}>
                      {rMult(summary.avg_r)}
                    </span>
                    <span>Средний R прибыльных</span>
                    <span>{rMult(summary.avg_r_win)}</span>
                    <span>Средний R убыточных</span>
                    <span>{rMult(summary.avg_r_loss)}</span>
                    <span>Сумма R</span>
                    <span>{rMult(summary.total_r)}</span>
                    <span>Матожидание на сделку</span>
                    <span className={summary.expectancy >= 0 ? 'pos' : 'neg'}>
                      {money(summary.expectancy, ccy)}
                    </span>
                    <span>Средняя прибыль</span>
                    <span className="pos">{money(summary.avg_win, ccy)}</span>
                    <span>Средний убыток</span>
                    <span className="neg">{money(summary.avg_loss, ccy)}</span>
                    <span>Лучшая сделка</span>
                    <span className="pos">{money(summary.best_trade, ccy)}</span>
                    <span>Худшая сделка</span>
                    <span className="neg">{money(summary.worst_trade, ccy)}</span>
                    <span>Средний P&L в месяц</span>
                    <span className={summary.avg_monthly_pnl >= 0 ? 'pos' : 'neg'}>
                      {money(summary.avg_monthly_pnl, ccy)}
                    </span>
                    <span>Среднее время в позиции</span>
                    <span>{fmtDuration(summary.avg_duration_min)}</span>
                  </div>
                </div>
                <div className="card">
                  <div className="card-head">
                    <h3>Риск и дисциплина</h3>
                  </div>
                  <div className="kv">
                    <span>Макс. просадка от пика</span>
                    <span className="neg">{pct(summary.max_drawdown)}</span>
                    <span>Макс. серия побед</span>
                    <span>{summary.max_win_streak}</span>
                    <span>Макс. серия поражений</span>
                    <span>{summary.max_loss_streak}</span>
                    <span>Соблюдение плана</span>
                    <span>{pct(summary.plan_followed_pct, 1)}</span>
                    <span>Средний риск на сделку</span>
                    <span>{pct(summary.avg_risk)}</span>
                    <span>Дней с превышением лимита</span>
                    <span className={summary.days_limit_exceeded ? 'neg' : ''}>
                      {summary.days_limit_exceeded}
                    </span>
                    <span>Недель с превышением</span>
                    <span className={summary.weeks_limit_exceeded ? 'neg' : ''}>
                      {summary.weeks_limit_exceeded}
                    </span>
                    <span>Кварталов с превышением</span>
                    <span className={summary.quarters_limit_exceeded ? 'neg' : ''}>
                      {summary.quarters_limit_exceeded}
                    </span>
                    <span>Сделок при превышенном лимите</span>
                    <span className={summary.violations ? 'neg' : ''}>{summary.violations}</span>
                    <span>Открытых позиций</span>
                    <span>
                      {summary.open_trades}
                      {summary.open_trades ? ` · риск ${money(summary.open_risk, ccy)}` : ''}
                    </span>
                    <span>Пропущенных сетапов</span>
                    <span>
                      {summary.missed_trades}
                      {summary.missed_trades ? ` · ${rMult(summary.missed_r)}` : ''}
                    </span>
                    {(summary.deposits > 0 || summary.withdrawals > 0) && (
                      <>
                        <span>Пополнения / выводы</span>
                        <span>
                          {money(summary.deposits, ccy)} / {money(summary.withdrawals, ccy)}
                        </span>
                      </>
                    )}
                  </div>
                </div>
                <div className="card">
                  <div className="card-head">
                    <h3>Разбивка по валютам</h3>
                  </div>
                  {summary.currencies.map((c) => (
                    <div key={c.currency} style={{ marginBottom: 10 }}>
                      <div className="row">
                        <b>{c.currency}-сделки</b>
                        <span className="muted small">{c.trades} шт.</span>
                      </div>
                      <div className="kv" style={{ marginTop: 4 }}>
                        <span>P&L в {c.currency}</span>
                        <span className={c.pnl_trade_ccy >= 0 ? 'pos' : 'neg'}>
                          {money(c.pnl_trade_ccy, c.currency)}
                        </span>
                        {c.currency !== ccy && (
                          <>
                            <span>P&L в {ccy}</span>
                            <span className={c.pnl_base >= 0 ? 'pos' : 'neg'}>
                              {money(c.pnl_base, ccy)}
                            </span>
                          </>
                        )}
                        {c.currency !== ccy && (
                          <>
                            <span>Средний курс</span>
                            <span>{num(c.avg_rate, 4)}</span>
                          </>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
              <div className="card">
                <div className="card-head">
                  <h3>Результаты по оценкам сетапа</h3>
                  <div className="right">
                    <Link to="/charts#grades" className="small">
                      Графики →
                    </Link>
                  </div>
                </div>
                <div className="table-wrap">
                  <table className="table">
                    <thead>
                      <tr>
                        <th>Оценка</th>
                        <th className="r">Сделок</th>
                        <th className="r">Win rate</th>
                        <th className="r">Средний R</th>
                        <th className="r">Сумма R</th>
                        <th className="r">P&L</th>
                        <th className="r">PF</th>
                      </tr>
                    </thead>
                    <tbody>
                      {summary.by_grade.map((g) => (
                        <tr key={String(g.key)}>
                          <td>
                            {g.key === '—' ? (
                              <span className="muted">Без оценки</span>
                            ) : (
                              <GradeBadge grade={g.key as never} />
                            )}
                          </td>
                          <td className="r num">{g.trades}</td>
                          <td className="r num">{pct(g.win_rate, 1)}</td>
                          <td className={`r num ${g.avg_r >= 0 ? 'pos' : 'neg'}`}>
                            {rMult(g.avg_r)}
                          </td>
                          <td className="r num">{rMult(g.total_r)}</td>
                          <td className={`r num ${g.pnl >= 0 ? 'pos' : 'neg'}`}>
                            {money(g.pnl, ccy)}
                          </td>
                          <td className="r num">
                            {g.profit_factor === null ? '—' : num(g.profit_factor, 2)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </Fold>
          </div>
          <SidePanel summary={summary} />
        </div>
      )}
    </>
  )
}

function SidePanel({ summary }: { summary: Summary }) {
  const ccy = summary.currency
  const total = summary.wins + summary.losses + summary.breakeven || 1
  const maxAbs = Math.max(Math.abs(summary.avg_win), Math.abs(summary.avg_loss)) || 1
  const tags = [...summary.by_tag]
    .filter((t) => t.key !== '—')
    .sort((a, b) => b.trades - a.trades)
    .slice(0, 8)
  return (
    <div className="stack">
      <div className="card">
        <div className="card-head">
          <h3>Прибыль против убытка</h3>
        </div>
        <div className="stack" style={{ gap: 8, marginTop: 10 }}>
          <div>
            <div className="row small">
              <span className="badge badge-pos">+ {pct(summary.avg_win_pct)}</span>
              <span className="pos num" style={{ marginLeft: 'auto' }}>
                {money(summary.avg_win, ccy)}
              </span>
            </div>
            <div className="meter" style={{ marginTop: 6 }}>
              <span
                style={{
                  width: `${(Math.abs(summary.avg_win) / maxAbs) * 100}%`,
                  background: 'var(--good)',
                }}
              />
            </div>
          </div>
          <div>
            <div className="row small">
              <span className="badge badge-neg">− {pct(Math.abs(summary.avg_loss_pct))}</span>
              <span className="neg num" style={{ marginLeft: 'auto' }}>
                {money(summary.avg_loss, ccy)}
              </span>
            </div>
            <div className="meter" style={{ marginTop: 6 }}>
              <span
                style={{
                  width: `${(Math.abs(summary.avg_loss) / maxAbs) * 100}%`,
                  background: 'var(--critical)',
                }}
              />
            </div>
          </div>
        </div>
      </div>
      <div className="card">
        <div className="card-head">
          <h3>Чем закончились сделки</h3>
        </div>
        <div
          className="row"
          style={{ gap: 2, marginTop: 8, height: 8 }}
          role="img"
          aria-label="Доля прибыльных, убыточных и БУ"
        >
          <span
            style={{
              flex: summary.wins / total,
              background: 'var(--good)',
              height: '100%',
              borderRadius: 2,
            }}
          />
          <span
            style={{ flex: summary.breakeven / total, background: 'var(--warn)', height: '100%' }}
          />
          <span
            style={{
              flex: summary.losses / total,
              background: 'var(--critical)',
              height: '100%',
              borderRadius: 2,
            }}
          />
        </div>
        <div className="legend" style={{ marginTop: 8 }}>
          <span>
            <i className="dot" style={{ background: 'var(--good)' }} />
            Прибыль {summary.wins}
          </span>
          <span>
            <i className="dot" style={{ background: 'var(--critical)' }} />
            Убыток {summary.losses}
          </span>
          <span>
            <i className="dot" style={{ background: 'var(--warn)' }} />
            БУ {summary.breakeven}
          </span>
        </div>
      </div>
      <div className="card">
        <div className="card-head">
          <h3>Теги</h3>
          <Link to="/stats?tab=tag" className="small muted" style={{ marginLeft: 'auto' }}>
            Все →
          </Link>
        </div>
        {tags.length === 0 && <div className="muted small">Тегов пока нет</div>}
        {tags.map((t) => (
          <div key={String(t.key)} className={`tag-bar ${t.pnl < 0 ? 'neg' : ''}`}>
            <div>
              <div className="t">
                {t.key} <span className="muted small">{t.trades}</span>
              </div>
              <div className="s">
                WR {pct(t.win_rate, 0)} · {rMult(t.avg_r)}
              </div>
            </div>
            <div className="num small" style={{ textAlign: 'right' }}>
              <div>
                <b>{money(t.pnl, ccy)}</b>
              </div>
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}
