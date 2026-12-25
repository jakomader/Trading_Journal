import { useQueryClient } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { Archive, ArrowRightLeft, Pencil, Plus, Trash2 } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { api } from '../../api'
import OperationModal, { type OpPreset } from '../../components/fin/OperationModal'
import { Loading, Modal } from '../../components/ui'
import { parseNum, useRefreshFin, useWallets, WALLET_KIND_RU } from '../../finStore'
import type { Wallet, WalletKind } from '../../finTypes'
import { fmtDate, money, plural } from '../../format'
import { useAccounts, useToast } from '../../store'
import type { Account, Currency } from '../../types'

const COLORS = [
  '#2340b8',
  '#cf4a1c',
  '#1f7a50',
  '#b27c08',
  '#962c62',
  '#147a88',
  '#6b55b3',
  '#8a4a35',
]
const CCYS: Currency[] = ['RUB', 'USD', 'USDT']

function WalletModal({ wallet, onClose }: { wallet?: Wallet; onClose: () => void }) {
  const [draft, setDraft] = useState({
    name: wallet?.name ?? '',
    kind: (wallet?.kind ?? 'card') as WalletKind,
    currency: (wallet?.currency ?? 'RUB') as Currency,
    initial_balance: wallet ? String(wallet.initial_balance) : '0',
    opened_at: wallet?.opened_at ?? dayjs().format('YYYY-MM-DD'),
    in_capital: wallet?.in_capital ?? true,
    color: wallet?.color ?? COLORS[0],
    archived: wallet?.archived ?? false,
    comment: wallet?.comment ?? '',
    position: wallet?.position ?? 0,
  })
  const [err, setErr] = useState('')
  const refresh = useRefreshFin()
  const set = (p: Partial<typeof draft>) => setDraft((x) => ({ ...x, ...p }))
  const save = async () => {
    const body = {
      ...draft,
      initial_balance: parseNum(draft.initial_balance || '0'),
      comment: draft.comment || null,
    }
    try {
      if (wallet) await api.put(`/api/fin/wallets/${wallet.id}`, body)
      else await api.post('/api/fin/wallets', body)
      refresh()
      onClose()
    } catch (error) {
      setErr((error as Error).message)
    }
  }
  return (
    <Modal title={wallet ? `Кошелёк «${wallet.name}»` : 'Новый кошелёк'} onClose={onClose}>
      <div className="form-grid" style={{ gridTemplateColumns: 'repeat(2, minmax(0, 1fr))' }}>
        <div className="field span-2">
          <label>Название</label>
          <input
            autoFocus
            value={draft.name}
            onChange={(e) => set({ name: e.target.value })}
            placeholder="Например: Тинькофф Black"
          />
        </div>
        <div className="field">
          <label>Вид</label>
          <select value={draft.kind} onChange={(e) => set({ kind: e.target.value as WalletKind })}>
            {Object.entries(WALLET_KIND_RU).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
          {(draft.kind === 'broker' || draft.kind === 'crypto') && (
            <span className="help">
              Для сделок и плана нужен <Link to="/portfolio">торговый счёт</Link>, а не кошелёк —
              кошелёк хранит только баланс
            </span>
          )}
        </div>
        <div className="field">
          <label>Валюта</label>
          <div className="seg">
            {CCYS.map((c) => (
              <button
                key={c}
                className={draft.currency === c ? 'on' : ''}
                onClick={() => set({ currency: c })}
              >
                {c}
              </button>
            ))}
          </div>
        </div>
        <div className="field">
          <label>Начальный остаток, {draft.currency}</label>
          <input
            inputMode="decimal"
            value={draft.initial_balance}
            onChange={(e) => set({ initial_balance: e.target.value })}
          />
        </div>
        <div className="field">
          <label>На дату</label>
          <input
            type="date"
            value={draft.opened_at}
            onChange={(e) => set({ opened_at: e.target.value })}
          />
          <span className="help">остаток учитывается с начала этого дня</span>
        </div>
        <div className="field span-2">
          <label>Цвет</label>
          <div className="row">
            {COLORS.map((c) => (
              <button
                key={c}
                type="button"
                onClick={() => set({ color: c })}
                aria-label={c}
                style={{
                  width: 22,
                  height: 22,
                  borderRadius: 2,
                  background: c,
                  border: draft.color === c ? '2px solid var(--text)' : '2px solid transparent',
                  cursor: 'pointer',
                }}
              />
            ))}
          </div>
        </div>
        <div className="field span-2">
          <label>Комментарий</label>
          <input value={draft.comment} onChange={(e) => set({ comment: e.target.value })} />
        </div>
        <label className="row small span-2">
          <input
            type="checkbox"
            checked={draft.in_capital}
            onChange={(e) => set({ in_capital: e.target.checked })}
          />{' '}
          Входит в капитал
        </label>
        {wallet && (
          <label className="row small span-2">
            <input
              type="checkbox"
              checked={draft.archived}
              onChange={(e) => set({ archived: e.target.checked })}
            />{' '}
            В архиве (скрыт из выбора)
          </label>
        )}
      </div>
      {err && (
        <div className="err-box" style={{ marginTop: 12 }}>
          {err}
        </div>
      )}
      <div className="row" style={{ marginTop: 16, justifyContent: 'flex-end' }}>
        <button className="btn" onClick={onClose}>
          Отмена
        </button>
        <button className="btn btn-primary" onClick={save} disabled={!draft.name.trim()}>
          Сохранить
        </button>
      </div>
    </Modal>
  )
}

function TradingCard({ account }: { account: Account }) {
  const queryClient = useQueryClient()
  const toast = useToast()
  const nav = useNavigate()
  const toggle = async () => {
    try {
      // PUT счёта обновляет только переданные поля
      await api.put(`/api/accounts/${account.id}`, {
        name: account.name,
        base_currency: account.base_currency,
        initial_deposit: account.initial_deposit,
        in_capital: !account.in_capital,
      })
      queryClient.invalidateQueries()
    } catch (err) {
      toast('error', (err as Error).message)
    }
  }
  return (
    <div
      className="wallet-card"
      onClick={() => nav('/portfolio')}
      style={{ opacity: account.in_capital ? 1 : 0.65 }}
    >
      <i className="w-stripe" style={{ background: account.color ?? 'var(--s2)' }} />
      <div className="w-top">
        <span className="badge">{account.base_currency}</span>
        <span className="grow" />
        <label
          className="row small"
          onClick={(e) => e.stopPropagation()}
          title="Учитывать баланс счёта в капитале"
        >
          <input type="checkbox" checked={account.in_capital} onChange={toggle} /> в капитале
        </label>
      </div>
      <div className="w-name">{account.name}</div>
      <div className="w-bal">{money(account.balance, account.base_currency)}</div>
      <div className="w-foot">
        <span className={account.pnl >= 0 ? 'pos' : 'neg'}>
          P&L {money(account.pnl, account.base_currency, { sign: true })}
        </span>{' '}
        · {account.trades} {plural(account.trades, 'сделка', 'сделки', 'сделок')}
      </div>
    </div>
  )
}

export default function Wallets() {
  const walletsQuery = useWallets()
  const accounts = useAccounts().data ?? []
  const [edit, setEdit] = useState<Wallet | 'new' | null>(null)
  const [preset, setPreset] = useState<OpPreset | null>(null)
  const [showArchived, setShowArchived] = useState(false)
  const [searchParams, setSearchParams] = useSearchParams()
  const nav = useNavigate()
  const refresh = useRefreshFin()
  const toast = useToast()
  useEffect(() => {
    if (searchParams.get('new')) {
      setEdit('new')
      setSearchParams({}, { replace: true })
    }
  }, [searchParams, setSearchParams])
  const remove = async (wallet: Wallet) => {
    if (!confirm(`Удалить кошелёк «${wallet.name}»?`)) return
    try {
      await api.del(`/api/fin/wallets/${wallet.id}`)
      refresh()
    } catch (err) {
      toast('error', (err as Error).message)
    }
  }
  const list = (walletsQuery.data ?? []).filter((w) => showArchived || !w.archived)
  const total = (walletsQuery.data ?? [])
    .filter((w) => w.in_capital && !w.archived)
    .reduce((a, w) => a + w.balance_rub, 0)
  const archived = (walletsQuery.data ?? []).filter((w) => w.archived).length
  return (
    <>
      <div className="page-head">
        <h1>Кошельки</h1>
        <span className="sub">в капитале {money(total)}</span>
        <div className="actions">
          {archived > 0 && (
            <button className="btn btn-ghost" onClick={() => setShowArchived(!showArchived)}>
              <Archive size={14} /> {showArchived ? 'Скрыть архив' : `Архив (${archived})`}
            </button>
          )}
          <button className="btn" onClick={() => setPreset({ kind: 'transfer' })}>
            <ArrowRightLeft size={15} /> Перевод
          </button>
          <button className="btn btn-primary" onClick={() => setEdit('new')}>
            <Plus size={15} /> Кошелёк
          </button>
        </div>
      </div>
      {walletsQuery.isLoading ? (
        <Loading />
      ) : (
        <>
          <div className="wallet-grid">
            {list.map((w) => (
              <div
                key={w.id}
                className="wallet-card"
                style={{ opacity: w.archived ? 0.5 : 1 }}
                onClick={() => nav(`/fin/operations?wallet=${w.id}`)}
              >
                <i className="w-stripe" style={{ background: w.color ?? 'var(--s1)' }} />
                <div className="w-top">
                  <span>{WALLET_KIND_RU[w.kind]}</span>
                  <span className="badge">{w.currency}</span>
                  {!w.in_capital && <span className="badge badge-ghost">вне капитала</span>}
                  <span className="grow" />
                  <span onClick={(e) => e.stopPropagation()} className="row" style={{ gap: 2 }}>
                    <button
                      className="icon-btn"
                      title="Операция"
                      onClick={() => setPreset({ wallet_id: w.id })}
                    >
                      <Plus size={14} />
                    </button>
                    <button className="icon-btn" title="Изменить" onClick={() => setEdit(w)}>
                      <Pencil size={13} />
                    </button>
                    <button className="icon-btn" title="Удалить" onClick={() => remove(w)}>
                      <Trash2 size={13} />
                    </button>
                  </span>
                </div>
                <div className="w-name">{w.name}</div>
                <div className={`w-bal ${w.balance < 0 ? 'neg' : ''}`}>
                  {money(w.balance, w.currency)}
                </div>
                <div className="w-foot">
                  {w.currency !== 'RUB' && <>{money(w.balance_rub)} · </>}
                  {w.operations} операций{w.last_at ? ` · последняя ${fmtDate(w.last_at)}` : ''}
                </div>
              </div>
            ))}
            <button
              className="wallet-card"
              style={{
                display: 'grid',
                placeItems: 'center',
                color: 'var(--muted)',
                font: 'inherit',
                borderStyle: 'dashed',
              }}
              onClick={() => setEdit('new')}
            >
              <span className="row">
                <Plus size={16} /> Добавить кошелёк
              </span>
            </button>
          </div>
          {accounts.length > 0 && (
            <>
              <h2 style={{ margin: '28px 0 12px' }}>Торговые счета</h2>
              <p className="small muted" style={{ marginTop: -6, marginBottom: 12 }}>
                Баланс счетов «в капитале» входит в капитал, результат сделок — строкой «Результат
                трейдинга». Проп-счёт можно исключить: тогда выплаты по нему — доход, оплата
                челленджа — расход.
              </p>
              <div className="wallet-grid">
                {accounts
                  .filter((a) => !a.archived)
                  .map((a) => (
                    <TradingCard key={a.id} account={a} />
                  ))}
              </div>
            </>
          )}
        </>
      )}
      {edit && (
        <WalletModal wallet={edit === 'new' ? undefined : edit} onClose={() => setEdit(null)} />
      )}
      {preset && <OperationModal preset={preset} onClose={() => setPreset(null)} />}
    </>
  )
}
