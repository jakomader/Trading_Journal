import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../api'
import LimitBanner from '../components/LimitBanner'
import { Empty, InstrumentLabel, Loading, PnlBadge, RBadge } from '../components/ui'
import { fmtDate, fmtDateTime, money, pct } from '../format'
import { EMPTY_FILTERS, useApp, useCurrentAccount } from '../store'
import type { AccountBrief, Currency, LimitsStatus, Trade } from '../types'

interface HistPeriod {
  kind: string
  start: string
  end: string
  label: string
  trades: number
  pnl: number
  return: number
  limit: number
  limit_rub: number
  start_balance: number
  violations: number
}
interface History {
  accounts: {
    account: AccountBrief
    currency: Currency
    days: HistPeriod[]
    weeks: HistPeriod[]
    quarters: HistPeriod[]
    violating_trades: Trade[]
  }[]
}

export default function Limits() {
  const acc = useCurrentAccount()
  const nav = useNavigate()
  const { setFilters } = useApp()
  const [checkDate, setCheckDate] = useState('')
  const status = useQuery({
    queryKey: ['limits', acc?.id ?? null, checkDate],
    queryFn: () =>
      api.get<LimitsStatus>('/api/limits/status', {
        account_id: acc?.id,
        on: checkDate || undefined,
      }),
  })
  const hist = useQuery({
    queryKey: ['limits-history', acc?.id ?? null],
    queryFn: () => api.get<History>('/api/limits/history', { account_id: acc?.id }),
  })

  const openPeriod = (period: HistPeriod) => {
    setFilters({ ...EMPTY_FILTERS, date_from: period.start, date_to: period.end })
    nav('/trades')
  }

  return (
    <>
      <div className="page-head">
        <h1>Лимиты убытков</h1>
        <span className="sub">
          убыток периода = чистый P&L периода / баланс на начало периода · неделя пн–вс · квартал
          календарный
        </span>
        <div className="actions row">
          <label className="small muted">Дата контроля</label>
          <input
            type="date"
            value={checkDate}
            onChange={(e) => setCheckDate(e.target.value)}
            style={{ width: 160 }}
          />
          {checkDate && (
            <button className="btn btn-sm" onClick={() => setCheckDate('')}>
              Сегодня
            </button>
          )}
        </div>
      </div>
      {!status.data ? (
        <Loading />
      ) : status.data.accounts.length === 0 ? (
        <Empty>Нет счетов</Empty>
      ) : (
        <LimitBanner data={status.data} />
      )}
      <h2 style={{ margin: '28px 0 12px' }}>История нарушений</h2>
      {!hist.data ? (
        <Loading />
      ) : (
        hist.data.accounts.map((a) => (
          <div key={a.account.id} className="stack" style={{ marginBottom: 24 }}>
            {hist.data!.accounts.length > 1 && <h3>{a.account.name}</h3>}
            <div className="stats-grid">
              <div className="stat">
                <div className="label">Дней с превышением</div>
                <div className={`value ${a.days.length ? 'neg' : ''}`}>{a.days.length}</div>
              </div>
              <div className="stat">
                <div className="label">Недель с превышением</div>
                <div className={`value ${a.weeks.length ? 'neg' : ''}`}>{a.weeks.length}</div>
              </div>
              <div className="stat">
                <div className="label">Кварталов с превышением</div>
                <div className={`value ${a.quarters.length ? 'neg' : ''}`}>{a.quarters.length}</div>
              </div>
              <div className="stat">
                <div className="label">Сделок при превышенном лимите</div>
                <div className={`value ${a.violating_trades.length ? 'neg' : ''}`}>
                  {a.violating_trades.length}
                </div>
              </div>
            </div>
            <div className="grid grid-2">
              <div className="card" style={{ padding: 0 }}>
                <div className="card-head" style={{ padding: '14px 16px 0' }}>
                  <h3>Периоды с превышением</h3>
                </div>
                {[...a.days, ...a.weeks, ...a.quarters].length === 0 ? (
                  <Empty>Нарушений нет</Empty>
                ) : (
                  <table className="table">
                    <thead>
                      <tr>
                        <th>Тип</th>
                        <th>Период</th>
                        <th className="r">Сделок</th>
                        <th className="r">P&L</th>
                        <th className="r">Результат</th>
                        <th className="r">Лимит</th>
                        <th className="r">Нарушений</th>
                      </tr>
                    </thead>
                    <tbody>
                      {[...a.quarters, ...a.weeks, ...a.days].map((p) => (
                        <tr
                          key={p.kind + p.start}
                          className="clickable"
                          onClick={() => openPeriod(p)}
                        >
                          <td>{{ day: 'День', week: 'Неделя', quarter: 'Квартал' }[p.kind]}</td>
                          <td className="nowrap">
                            {p.kind === 'day' ? fmtDate(p.start) : p.label}
                          </td>
                          <td className="r num">{p.trades}</td>
                          <td className="r num neg">{money(p.pnl, a.currency)}</td>
                          <td className="r num neg">{pct(p.return)}</td>
                          <td className="r num">−{pct(p.limit, 1)}</td>
                          <td className={`r num ${p.violations ? 'neg' : ''}`}>{p.violations}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </div>
              <div className="card" style={{ padding: 0 }}>
                <div className="card-head" style={{ padding: '14px 16px 0' }}>
                  <h3>Сделки при уже превышенном лимите</h3>
                </div>
                {a.violating_trades.length === 0 ? (
                  <Empty>Таких сделок нет</Empty>
                ) : (
                  <table className="table">
                    <thead>
                      <tr>
                        <th>Дата</th>
                        <th>Инструмент</th>
                        <th>Превышен</th>
                        <th className="r">P&L</th>
                        <th className="r">R</th>
                      </tr>
                    </thead>
                    <tbody>
                      {a.violating_trades.map((t) => (
                        <tr
                          key={t.id}
                          className="clickable violation"
                          onClick={() => nav(`/trades/${t.id}`)}
                        >
                          <td className="nowrap">{fmtDateTime(t.entry_at)}</td>
                          <td>
                            <InstrumentLabel instrument={t.instrument} />
                          </td>
                          <td>
                            {t.calc?.violation_periods
                              .map(
                                (k) =>
                                  ({ day: 'день', week: 'неделя', quarter: 'квартал' })[k as 'day'],
                              )
                              .join(', ')}
                          </td>
                          <td className="r">
                            <PnlBadge value={t.calc!.net_base} ccy={a.currency} />
                          </td>
                          <td className="r">
                            <RBadge value={t.calc!.r} />
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </div>
            </div>
          </div>
        ))
      )}
    </>
  )
}
