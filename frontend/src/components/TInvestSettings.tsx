import { useQuery, useQueryClient } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { Link2, RefreshCw, Unplug } from 'lucide-react'
import { useState } from 'react'
import { api } from '../api'
import { fmtDateTime } from '../format'
import { useAccounts, useToast } from '../store'
import type { Account, SyncInfo } from '../types'

interface Status { has_token: boolean; token_hint: string | null }
interface BrokerAccount { id: string; name: string; type: string; status: string; opened: string | null }

const TYPE_RU: Record<string, string> = {
  ACCOUNT_TYPE_TINKOFF: 'брокерский', ACCOUNT_TYPE_TINKOFF_IIS: 'ИИС', ACCOUNT_TYPE_INVEST_BOX: 'инвесткопилка',
  ACCOUNT_TYPE_INVEST_FUND: 'фонд денежного рынка',
}

export function syncText(i: SyncInfo | null | undefined): string {
  if (!i) return 'ещё не синхронизирован'
  if (!i.ok) return `ошибка: ${i.error}`
  const parts = [i.trades_new ? `новых сделок ${i.trades_new}` : 'новых сделок нет']
  if (i.open) parts.push(`открытых ${i.open}`)
  if (i.cash_new) parts.push(`пополнений/выводов ${i.cash_new}`)
  return parts.join(' · ')
}

/** Полный набор полей счёта для PUT /api/accounts (имя и депозит обязательны). */
const accountBody = (a: Account, patch: Partial<Account>) => ({
  name: a.name, base_currency: a.base_currency, initial_deposit: a.initial_deposit,
  tinvest_account_id: a.tinvest_account_id, api_enabled: a.api_enabled, sync_from: a.sync_from, ...patch,
})

export default function TInvestSettings() {
  const qc = useQueryClient()
  const toast = useToast()
  const status = useQuery({ queryKey: ['tinvest', 'status'], queryFn: () => api.get<Status>('/api/tinvest/status') })
  const brokers = useQuery({
    queryKey: ['tinvest', 'accounts'], queryFn: () => api.get<BrokerAccount[]>('/api/tinvest/accounts'),
    enabled: Boolean(status.data?.has_token), retry: false,
  })
  const accounts = useAccounts()
  const [token, setToken] = useState('')
  const [busy, setBusy] = useState<string | null>(null)
  const journal = (accounts.data ?? []).filter((a) => !a.archived)

  const run = async (key: string, fn: () => Promise<unknown>, ok?: string) => {
    setBusy(key)
    try {
      await fn()
      if (ok) toast('ok', ok)
      qc.invalidateQueries()
    } catch (e) {
      toast('error', (e as Error).message)
    } finally {
      setBusy(null)
    }
  }
  const connect = () => run('token', async () => { await api.put('/api/tinvest/token', { token: token.trim() }); setToken('') }, 'T-Invest подключён')
  const disconnect = () => confirm('Удалить токен T-Invest? Импортированные сделки останутся в журнале.')
    && run('token', () => api.del('/api/tinvest/token'), 'Токен удалён')
  const link = (broker: BrokerAccount, accountId: number | null) => run(`link-${broker.id}`, async () => {
    const prev = journal.find((a) => a.tinvest_account_id === broker.id)
    if (prev && prev.id !== accountId) await api.put(`/api/accounts/${prev.id}`, accountBody(prev, { tinvest_account_id: null, api_enabled: false }))
    const acc = journal.find((a) => a.id === accountId)
    if (acc) await api.put(`/api/accounts/${acc.id}`, accountBody(acc, { tinvest_account_id: broker.id, api_enabled: true, sync_from: acc.sync_from ?? dayjs().format('YYYY-MM-DD') }))
  })
  const patch = (a: Account, p: Partial<Account>) => run(`acc-${a.id}`, () => api.put(`/api/accounts/${a.id}`, accountBody(a, p)))
  const sync = (a: Account) => run(`sync-${a.id}`, async () => {
    const r = await api.post<{ results: (SyncInfo & { name: string })[] }>('/api/tinvest/sync', { account_id: a.id })
    toast('ok', `${a.name}: ${syncText(r.results[0])}`)
  })

  const s = status.data
  return (
    <div className="card">
      <div className="card-head">
        <h3>T-Invest API</h3>
        <span className="hint">автоимпорт сделок, пополнений и котировок из Т-Инвестиций</span>
        {s?.has_token && <div className="right"><button className="btn btn-sm" disabled={busy === 'token'} onClick={disconnect}><Unplug size={13} /> Отключить</button></div>}
      </div>
      {!s ? null : !s.has_token ? (
        <div className="stack" style={{ gap: 10 }}>
          <p className="small muted" style={{ margin: 0 }}>
            Выпустите токен <b>«Только для чтения»</b>: Т-Инвестиции → Настройки → Токены T-Invest API
            (<a href="https://www.tbank.ru/invest/settings/api/" target="_blank" rel="noreferrer">tbank.ru/invest/settings/api</a>).
            Такой токен не может торговать и выводить деньги. Он хранится только в базе журнала на этом компьютере — и в её резервных копиях.
          </p>
          <div className="row">
            <input type="password" className="grow" placeholder="t.xxxxxxxx…" value={token} onChange={(e) => setToken(e.target.value)} autoComplete="off" />
            <button className="btn btn-primary" disabled={token.trim().length < 10 || busy === 'token'} onClick={connect}><Link2 size={14} /> Подключить</button>
          </div>
        </div>
      ) : (
        <div className="stack" style={{ gap: 10 }}>
          <div className="small muted">Токен {s.token_hint} · сделки собираются из исполнений брокера: позиция от открытия до полного закрытия — одна сделка (доливки и частичные выходы внутри неё).
            Синхронизация — кнопкой или сама при открытии журнала (не чаще раза в 5 минут). Вносить сделки вручную можно всегда; выключите импорт у счёта, чтобы вести его только вручную.</div>
          {brokers.error && <div className="err-box">{(brokers.error as Error).message}</div>}
          {(brokers.data ?? []).length > 0 && (
            <div className="table-wrap">
              <table className="table">
                <thead><tr><th>Счёт T-Invest</th><th>Счёт журнала</th><th>Импорт</th><th>Сделки с даты</th><th>Синхронизация</th><th /></tr></thead>
                <tbody>
                  {brokers.data!.map((b) => {
                    const acc = journal.find((a) => a.tinvest_account_id === b.id)
                    return (
                      <tr key={b.id}>
                        <td><b>{b.name}</b><div className="small muted">{TYPE_RU[b.type] ?? b.type} · {b.id}{b.status === 'ACCOUNT_STATUS_CLOSED' ? ' · закрыт' : ''}</div></td>
                        <td>
                          <select value={acc?.id ?? ''} disabled={busy === `link-${b.id}`} onChange={(e) => link(b, e.target.value ? Number(e.target.value) : null)}>
                            <option value="">— не связан —</option>
                            {journal.map((a) => <option key={a.id} value={a.id} disabled={Boolean(a.tinvest_account_id && a.tinvest_account_id !== b.id)}>{a.name} · {a.base_currency}</option>)}
                          </select>
                        </td>
                        <td>{acc && (
                          <div className="seg" style={{ padding: 1 }}>
                            <button className={acc.api_enabled ? 'on pos' : ''} onClick={() => patch(acc, { api_enabled: true })}>Авто</button>
                            <button className={!acc.api_enabled ? 'on' : ''} onClick={() => patch(acc, { api_enabled: false })} title="Сделки этого счёта только вручную">Вручную</button>
                          </div>
                        )}</td>
                        <td>{acc && <input type="date" value={acc.sync_from ?? ''} onChange={(e) => e.target.value && patch(acc, { sync_from: e.target.value })} style={{ width: 150 }} />}</td>
                        <td className="small">{acc && <>
                          <div className={acc.last_sync_info && !acc.last_sync_info.ok ? 'neg' : ''}>{syncText(acc.last_sync_info)}</div>
                          {acc.last_sync_at && <div className="muted">{fmtDateTime(acc.last_sync_at)}</div>}
                          {(acc.last_sync_info?.skipped ?? []).map((x) => <div key={x} className="muted">{x}</div>)}
                        </>}</td>
                        <td className="r">{acc && (
                          <button className="btn btn-sm" disabled={busy === `sync-${acc.id}`} onClick={() => sync(acc)}>
                            <RefreshCw size={13} className={busy === `sync-${acc.id}` ? 'spin' : ''} /> Синхронизировать
                          </button>
                        )}</td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          )}
          <div className="small muted">Сделки до даты начала не импортируются. Пополнения и выводы тоже переносятся; если такое пополнение уже внесено вручную
            или переводом в «Финансах» (та же сумма, ±3 дня), оно связывается, а не дублируется. С токеном графики сделок и цены открытых позиций берутся
            из T-Invest в реальном времени, без токена — с Мосбиржи с задержкой до 15 минут.</div>
        </div>
      )}
    </div>
  )
}
