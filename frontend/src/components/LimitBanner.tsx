import { plainStatus } from './ui'
import { fmtDate, money, pct } from '../format'
import type { AccountLimits, LimitsStatus } from '../types'

function PeriodMeters({ account }: { account: AccountLimits }) {
  return (
    <div className="period-limits">
      {account.periods.map((p) => {
        const used = Math.min(1, p.used)
        return (
          <div key={p.kind} className="pl">
            <div className="row small">
              <b style={{ textTransform: 'capitalize' }}>{p.name}</b>
              <span className="muted">лимит {pct(p.limit, 1)}</span>
              <span
                className={`${p.result < 0 ? 'neg' : p.result > 0 ? 'pos' : 'muted'} num`}
                style={{ marginLeft: 'auto' }}
              >
                {pct(p.result, 2, true)}
              </span>
            </div>
            <div className={`meter ${p.status}`} title={`Израсходовано ${pct(used, 0)} лимита`}>
              <span style={{ width: `${Math.max(used * 100, used > 0 ? 3 : 0)}%` }} />
            </div>
            <div className="small muted">
              Осталось{' '}
              <b className="num" style={{ color: 'var(--text)' }}>
                {money(p.remaining, account.currency)}
              </b>{' '}
              из {money(p.limit_rub, account.currency)}
            </div>
          </div>
        )
      })}
    </div>
  )
}

export default function LimitBanner({
  data,
  quiet,
}: {
  data: LimitsStatus
  /** Не повторять «торговля разрешена»: об этом уже сказано рядом */
  quiet?: boolean
}) {
  if (data.accounts.length === 0) return null
  return (
    <div className="stack">
      {data.accounts.map((a) => (
        <div key={a.account.id} className={`limit-banner ${a.status}`}>
          {!(quiet && data.accounts.length === 1 && a.status === 'ok') && (
            <div style={{ minWidth: 240 }}>
              <div className="small muted">
                {data.accounts.length > 1 ? a.account.name : 'Статус торговли'} · на{' '}
                {fmtDate(a.date)}
              </div>
              <div
                className="title"
                style={{
                  color:
                    a.status === 'stop'
                      ? 'var(--neg)'
                      : a.status === 'near'
                        ? 'var(--warn)'
                        : 'var(--pos)',
                }}
              >
                {plainStatus(a.message)}
              </div>
              {a.blocked_until && (
                <div className="small" style={{ marginTop: 4 }}>
                  Новые сделки заблокированы до <b>{fmtDate(a.blocked_until)}</b>
                </div>
              )}
            </div>
          )}
          <PeriodMeters account={a} />
        </div>
      ))}
    </div>
  )
}
