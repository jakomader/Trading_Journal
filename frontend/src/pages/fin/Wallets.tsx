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

const COLORS = ['#3987e5', '#d95926', '#199e70', '#c98500', '#d55181', '#008300', '#9085e9', '#e66767']
const CCYS: Currency[] = ['RUB', 'USD', 'USDT']

function WalletModal({ wallet, onClose }: { wallet?: Wallet; onClose: () => void }) {
  const [d, setD] = useState({
    name: wallet?.name ?? '', kind: (wallet?.kind ?? 'card') as WalletKind, currency: (wallet?.currency ?? 'RUB') as Currency,
    initial_balance: wallet ? String(wallet.initial_balance) : '0', opened_at: wallet?.opened_at ?? dayjs().format('YYYY-MM-DD'),
    in_capital: wallet?.in_capital ?? true, color: wallet?.color ?? COLORS[0], archived: wallet?.archived ?? false,
    comment: wallet?.comment ?? '', position: wallet?.position ?? 0,
  })
  const [err, setErr] = useState('')
  const refresh = useRefreshFin()
  const set = (p: Partial<typeof d>) => setD((x) => ({ ...x, ...p }))
  const save = async () => {
    const body = { ...d, initial_balance: parseNum(d.initial_balance || '0'), comment: d.comment || null }
    try {
      if (wallet) await api.put(`/api/fin/wallets/${wallet.id}`, body)
      else await api.post('/api/fin/wallets', body)
      refresh()
      onClose()
    } catch (e) {
      setErr((e as Error).message)
    }
  }
  return (
    <Modal title={wallet ? `Кошелёк «${wallet.name}»` : 'Новый кошелёк'} onClose={onClose}>
      <div className="form-grid" style={{ gridTemplateColumns: 'repeat(2, minmax(0, 1fr))' }}>
        <div className="field span-2"><label>Название</label><input autoFocus value={d.name} onChange={(e) => set({ name: e.target.value })} placeholder="Например: Тинькофф Black" /></div>
        <div className="field"><label>Вид</label>
          <select value={d.kind} onChange={(e) => set({ kind: e.target.value as WalletKind })}>
            {Object.entries(WALLET_KIND_RU).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
          {(d.kind === 'broker' || d.kind === 'crypto') && <span className="help">Для сделок и плана нужен <Link to="/portfolio">торговый счёт</Link>, а не кошелёк — кошелёк хранит только баланс</span>}</div>
        <div className="field"><label>Валюта</label>
          <div className="seg">{CCYS.map((c) => <button key={c} className={d.currency === c ? 'on' : ''} onClick={() => set({ currency: c })}>{c}</button>)}</div></div>
        <div className="field"><label>Начальный остаток, {d.currency}</label><input inputMode="decimal" value={d.initial_balance} onChange={(e) => set({ initial_balance: e.target.value })} /></div>
        <div className="field"><label>На дату</label><input type="date" value={d.opened_at} onChange={(e) => set({ opened_at: e.target.value })} />
          <span className="help">остаток учитывается с начала этого дня</span></div>
        <div className="field span-2"><label>Цвет</label>
          <div className="row">{COLORS.map((c) => <button key={c} type="button" onClick={() => set({ color: c })} aria-label={c}
            style={{ width: 22, height: 22, borderRadius: 6, background: c, border: d.color === c ? '2px solid var(--text)' : '2px solid transparent', cursor: 'pointer' }} />)}</div></div>
        <div className="field span-2"><label>Комментарий</label><input value={d.comment} onChange={(e) => set({ comment: e.target.value })} /></div>
        <label className="row small span-2"><input type="checkbox" checked={d.in_capital} onChange={(e) => set({ in_capital: e.target.checked })} /> Входит в капитал</label>
        {wallet && <label className="row small span-2"><input type="checkbox" checked={d.archived} onChange={(e) => set({ archived: e.target.checked })} /> В архиве (скрыт из выбора)</label>}
      </div>
      {err && <div className="err-box" style={{ marginTop: 12 }}>{err}</div>}
      <div className="row" style={{ marginTop: 16, justifyContent: 'flex-end' }}>
        <button className="btn" onClick={onClose}>Отмена</button>
        <button className="btn btn-primary" onClick={save} disabled={!d.name.trim()}>Сохранить</button>
      </div>
    </Modal>
  )
}

function TradingCard({ a }: { a: Account }) {
  const qc = useQueryClient()
  const toast = useToast()
  const nav = useNavigate()
  const toggle = async () => {
    try {
      // PUT счёта обновляет только переданные поля
      await api.put(`/api/accounts/${a.id}`, { name: a.name, base_currency: a.base_currency, initial_deposit: a.initial_deposit, in_capital: !a.in_capital })
      qc.invalidateQueries()
    } catch (e) {
      toast('error', (e as Error).message)
    }
  }
  return (
    <div className="wallet-card" onClick={() => nav('/portfolio')} style={{ opacity: a.in_capital ? 1 : 0.65 }}>
      <i className="w-stripe" style={{ background: a.color ?? 'var(--s2)' }} />
      <div className="w-top"><span className="badge">{a.base_currency}</span><span className="grow" />
        <label className="row small" onClick={(e) => e.stopPropagation()} title="Учитывать баланс счёта в капитале">
          <input type="checkbox" checked={a.in_capital} onChange={toggle} /> в капитале</label></div>
      <div className="w-name">{a.name}</div>
      <div className="w-bal">{money(a.balance, a.base_currency)}</div>
      <div className="w-foot"><span className={a.pnl >= 0 ? 'pos' : 'neg'}>P&L {money(a.pnl, a.base_currency, { sign: true })}</span> · {a.trades} {plural(a.trades, 'сделка', 'сделки', 'сделок')}</div>
    </div>
  )
}

export default function Wallets() {
  const q = useWallets()
  const accounts = useAccounts().data ?? []
  const [edit, setEdit] = useState<Wallet | 'new' | null>(null)
  const [op, setOp] = useState<OpPreset | null>(null)
  const [showArchived, setShowArchived] = useState(false)
  const [sp, setSp] = useSearchParams()
  const nav = useNavigate()
  const refresh = useRefreshFin()
  const toast = useToast()
  useEffect(() => { if (sp.get('new')) { setEdit('new'); setSp({}, { replace: true }) } }, [sp, setSp])
  const remove = async (w: Wallet) => {
    if (!confirm(`Удалить кошелёк «${w.name}»?`)) return
    try {
      await api.del(`/api/fin/wallets/${w.id}`)
      refresh()
    } catch (e) {
      toast('error', (e as Error).message)
    }
  }
  const list = (q.data ?? []).filter((w) => showArchived || !w.archived)
  const total = (q.data ?? []).filter((w) => w.in_capital && !w.archived).reduce((a, w) => a + w.balance_rub, 0)
  const archived = (q.data ?? []).filter((w) => w.archived).length
  return (
    <>
      <div className="page-head">
        <h1>Кошельки</h1>
        <span className="sub">в капитале {money(total)}</span>
        <div className="actions">
          {archived > 0 && <button className="btn btn-ghost" onClick={() => setShowArchived(!showArchived)}><Archive size={14} /> {showArchived ? 'Скрыть архив' : `Архив (${archived})`}</button>}
          <button className="btn" onClick={() => setOp({ kind: 'transfer' })}><ArrowRightLeft size={15} /> Перевод</button>
          <button className="btn btn-primary" onClick={() => setEdit('new')}><Plus size={15} /> Кошелёк</button>
        </div>
      </div>
      {q.isLoading ? <Loading /> : (
        <>
          <div className="wallet-grid">
            {list.map((w) => (
              <div key={w.id} className="wallet-card" style={{ opacity: w.archived ? 0.5 : 1 }} onClick={() => nav(`/fin/operations?wallet=${w.id}`)}>
                <i className="w-stripe" style={{ background: w.color ?? 'var(--s1)' }} />
                <div className="w-top"><span>{WALLET_KIND_RU[w.kind]}</span><span className="badge">{w.currency}</span>
                  {!w.in_capital && <span className="badge badge-ghost">вне капитала</span>}<span className="grow" />
                  <span onClick={(e) => e.stopPropagation()} className="row" style={{ gap: 2 }}>
                    <button className="icon-btn" title="Операция" onClick={() => setOp({ wallet_id: w.id })}><Plus size={14} /></button>
                    <button className="icon-btn" title="Изменить" onClick={() => setEdit(w)}><Pencil size={13} /></button>
                    <button className="icon-btn" title="Удалить" onClick={() => remove(w)}><Trash2 size={13} /></button>
                  </span></div>
                <div className="w-name">{w.name}</div>
                <div className={`w-bal ${w.balance < 0 ? 'neg' : ''}`}>{money(w.balance, w.currency)}</div>
                <div className="w-foot">{w.currency !== 'RUB' && <>{money(w.balance_rub)} · </>}{w.operations} операций{w.last_at ? ` · последняя ${fmtDate(w.last_at)}` : ''}</div>
              </div>
            ))}
            <button className="wallet-card" style={{ display: 'grid', placeItems: 'center', color: 'var(--muted)', font: 'inherit', borderStyle: 'dashed' }} onClick={() => setEdit('new')}>
              <span className="row"><Plus size={16} /> Добавить кошелёк</span>
            </button>
          </div>
          {accounts.length > 0 && <>
            <h2 style={{ margin: '28px 0 12px' }}>Торговые счета</h2>
            <p className="small muted" style={{ marginTop: -6, marginBottom: 12 }}>Баланс счетов «в капитале» входит в капитал, результат сделок — строкой «Результат трейдинга».
              Проп-счёт можно исключить: тогда выплаты по нему — доход, оплата челленджа — расход.</p>
            <div className="wallet-grid">{accounts.filter((a) => !a.archived).map((a) => <TradingCard key={a.id} a={a} />)}</div>
          </>}
        </>
      )}
      {edit && <WalletModal wallet={edit === 'new' ? undefined : edit} onClose={() => setEdit(null)} />}
      {op && <OperationModal preset={op} onClose={() => setOp(null)} />}
    </>
  )
}
