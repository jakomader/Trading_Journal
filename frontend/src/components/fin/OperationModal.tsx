import { Trash2 } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { api } from '../../api'
import { useCategories, useDebts, useHoldings, useRefreshFin, useWallets, parseNum } from '../../finStore'
import type { OpKind, Operation } from '../../finTypes'
import { money, toLocalInput } from '../../format'
import { useAccounts, useToast } from '../../store'
import type { Currency } from '../../types'
import { Modal } from '../ui'

export interface OpPreset {
  kind?: OpKind
  wallet_id?: number
  debt_id?: number
  holding_id?: number
  flow?: 'in' | 'out'
  trading_account_id?: number
  to?: string
}

const KINDS: { k: OpKind; label: string }[] = [
  { k: 'expense', label: 'Расход' }, { k: 'income', label: 'Доход' }, { k: 'transfer', label: 'Перевод' },
  { k: 'debt', label: 'Долг' }, { k: 'invest', label: 'Инвестиция' },
]

/** Источник/получатель перевода: кошелёк «w:id» или торговый счёт «t:id». */
function endpointOf(o?: Operation, side: 'from' | 'to' = 'from'): string {
  if (!o) return ''
  if (side === 'from') return o.wallet ? `w:${o.wallet.id}` : o.trading_account ? `t:${o.trading_account.id}` : ''
  return o.to_wallet ? `w:${o.to_wallet.id}` : o.trading_account ? `t:${o.trading_account.id}` : ''
}

export default function OperationModal({ op, preset, onClose }: { op?: Operation; preset?: OpPreset; onClose: () => void }) {
  const wallets = useWallets().data ?? []
  const cats = useCategories().data ?? []
  const debts = useDebts().data ?? []
  const holdings = useHoldings().data ?? []
  const accounts = useAccounts().data ?? []
  const refresh = useRefreshFin()
  const toast = useToast()
  const active = wallets.filter((w) => !w.archived || w.id === op?.wallet?.id)
  const firstWallet = preset?.wallet_id ?? active[0]?.id
  const [kind, setKind] = useState<OpKind>(op?.kind ?? preset?.kind ?? 'expense')
  const [d, setD] = useState({
    at: toLocalInput(op?.at ?? new Date()),
    amount: op ? String(op.amount) : '',
    wallet: String(op?.wallet?.id ?? firstWallet ?? ''),
    category: String(op?.category?.id ?? ''),
    description: op?.description ?? '',
    comment: op?.comment ?? '',
    from: op?.kind === 'transfer' ? endpointOf(op, 'from') : firstWallet ? `w:${firstWallet}` : '',
    to: op?.kind === 'transfer' ? endpointOf(op, 'to') : preset?.to ?? '',
    to_amount: op?.to_amount != null ? String(op.to_amount) : '',
    payout_account: String(op?.kind === 'income' ? op.trading_account?.id ?? '' : preset?.trading_account_id ?? ''),
    debt: String(op?.debt?.id ?? preset?.debt_id ?? ''),
    holding: String(op?.holding?.id ?? preset?.holding_id ?? ''),
    flow: (op?.flow ?? preset?.flow ?? 'out') as 'in' | 'out',
    quantity: op?.quantity != null ? String(op.quantity) : '',
  })
  const [err, setErr] = useState('')
  const set = (p: Partial<typeof d>) => setD((x) => ({ ...x, ...p }))
  // Кошельки загрузились после открытия окна — подставляем первый
  useEffect(() => {
    if (op || !firstWallet) return
    setD((x) => ({ ...x, wallet: x.wallet || String(firstWallet), from: x.from || `w:${firstWallet}` }))
  }, [firstWallet, op])

  const ccyOf = (ep: string): Currency | null => {
    const [t, id] = ep.split(':')
    if (t === 'w') return wallets.find((w) => w.id === Number(id))?.currency ?? null
    if (t === 't') return accounts.find((a) => a.id === Number(id))?.base_currency ?? null
    return null
  }
  const walletCcy = wallets.find((w) => String(w.id) === d.wallet)?.currency ?? 'RUB'
  const fromCcy = ccyOf(d.from)
  const toCcy = ccyOf(d.to)
  const amountCcy: Currency = kind === 'transfer' ? fromCcy ?? 'RUB' : walletCcy
  const catOptions = cats.filter((c) => c.kind === kind && (!c.archived || String(c.id) === d.category))
  const payoutAcc = accounts.find((a) => String(a.id) === d.payout_account)
  const endpoints = useMemo(() => [
    ...active.map((w) => ({ v: `w:${w.id}`, l: `${w.name} · ${w.currency}`, g: 'Кошельки' })),
    ...accounts.filter((a) => !a.archived).map((a) => ({ v: `t:${a.id}`, l: `${a.name} · ${a.base_currency}`, g: 'Торговые счета' })),
  ], [active, accounts])

  const body = () => {
    const base = {
      at: `${d.at}:00`, kind, amount: parseNum(d.amount), description: d.description || null, comment: d.comment || null,
      wallet_id: null as number | null, to_wallet_id: null as number | null, to_amount: null as number | null,
      trading_account_id: null as number | null, category_id: null as number | null, debt_id: null as number | null,
      holding_id: null as number | null, flow: null as 'in' | 'out' | null, quantity: null as number | null,
    }
    if (kind === 'income' || kind === 'expense') {
      base.wallet_id = Number(d.wallet)
      base.category_id = d.category ? Number(d.category) : null
      if (kind === 'income' && d.payout_account) base.trading_account_id = Number(d.payout_account)
      if (kind === 'income' && d.holding) base.holding_id = Number(d.holding)
    } else if (kind === 'transfer') {
      const [ft, fid] = d.from.split(':')
      const [tt, tid] = d.to.split(':')
      if (ft === 'w') base.wallet_id = Number(fid)
      if (tt === 'w') base.to_wallet_id = Number(tid)
      if (ft === 't') base.trading_account_id = Number(fid)
      if (tt === 't') base.trading_account_id = Number(tid)
      if (d.to_amount && fromCcy !== toCcy) base.to_amount = parseNum(d.to_amount)
    } else {
      base.wallet_id = Number(d.wallet)
      base.flow = d.flow
      if (kind === 'debt') base.debt_id = d.debt ? Number(d.debt) : null
      if (kind === 'invest') {
        base.holding_id = d.holding ? Number(d.holding) : null
        base.quantity = d.quantity ? parseNum(d.quantity) : null
      }
    }
    return base
  }

  const save = async (again = false) => {
    setErr('')
    if (kind === 'transfer' && d.from.startsWith('t:') && d.to.startsWith('t:')) {
      setErr('Перевод между торговыми счетами: проведите вывод в кошелёк и пополнение другого счёта')
      return
    }
    try {
      if (op) await api.put(`/api/fin/operations/${op.id}`, body())
      else await api.post('/api/fin/operations', body())
      refresh()
      toast('ok', op ? 'Операция сохранена' : 'Операция добавлена')
      if (again) set({ amount: '', description: '', comment: '', quantity: '', to_amount: '' })
      else onClose()
    } catch (e) {
      setErr((e as Error).message)
    }
  }
  const remove = async () => {
    if (!op || !confirm('Удалить операцию?')) return
    await api.del(`/api/fin/operations/${op.id}`)
    refresh()
    onClose()
  }

  const walletSelect = (label = 'Кошелёк') => (
    <div className="field"><label>{label}</label>
      <select value={d.wallet} onChange={(e) => set({ wallet: e.target.value })}>
        {active.map((w) => <option key={w.id} value={w.id}>{w.name} · {w.currency} · {money(w.balance, w.currency)}</option>)}
      </select></div>
  )
  const endpointSelect = (key: 'from' | 'to', label: string) => (
    <div className="field"><label>{label}</label>
      <select value={d[key]} onChange={(e) => set({ [key]: e.target.value } as Partial<typeof d>)}>
        <option value="">—</option>
        {['Кошельки', 'Торговые счета'].map((g) => (
          <optgroup key={g} label={g}>{endpoints.filter((x) => x.g === g).map((x) => <option key={x.v} value={x.v}>{x.l}</option>)}</optgroup>
        ))}
      </select></div>
  )

  if (wallets.length === 0) {
    return (
      <Modal title="Новая операция" onClose={onClose}>
        <p className="muted">Сначала создайте кошелёк (карта, наличные, счёт) в разделе «Кошельки».</p>
      </Modal>
    )
  }

  return (
    <Modal title={op ? 'Операция' : 'Новая операция'} onClose={onClose} wide>
      <div className="seg" style={{ marginBottom: 14 }}>
        {KINDS.map((x) => (
          <button key={x.k} className={`${kind === x.k ? 'on' : ''} ${kind === x.k && x.k === 'income' ? 'pos' : ''} ${kind === x.k && x.k === 'expense' ? 'neg' : ''}`}
            onClick={() => { setKind(x.k); set({ category: '' }) }}>{x.label}</button>
        ))}
      </div>
      <div className="form-grid">
        <div className="field"><label>Дата</label><input type="datetime-local" value={d.at} onChange={(e) => set({ at: e.target.value })} /></div>
        <div className="field"><label>Сумма, {amountCcy}</label>
          <input inputMode="decimal" autoFocus value={d.amount} onChange={(e) => set({ amount: e.target.value })} placeholder="0" /></div>

        {(kind === 'income' || kind === 'expense') && <>
          {walletSelect(kind === 'income' ? 'Зачислить в кошелёк' : 'Списать с кошелька')}
          <div className="field"><label>Категория</label>
            <select value={d.category} onChange={(e) => set({ category: e.target.value })}>
              <option value="">Прочее</option>
              {catOptions.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
            </select></div>
        </>}

        {kind === 'income' && <>
          <div className="field span-2"><label>Выплата с торгового счёта (необязательно)</label>
            <select value={d.payout_account} onChange={(e) => set({ payout_account: e.target.value })}>
              <option value="">—</option>
              {accounts.filter((a) => !a.archived).map((a) => <option key={a.id} value={a.id}>{a.name} · {a.base_currency}{a.in_capital ? ' · в капитале' : ' · вне капитала'}</option>)}
            </select>
            {payoutAcc && <span className="help">{payoutAcc.in_capital
              ? 'Счёт входит в капитал — операция будет проведена как перевод с торгового счёта в кошелёк (капитал не меняется).'
              : 'Счёт вне капитала (проп) — выплата считается доходом и уменьшает баланс торгового счёта.'}</span>}
          </div>
          <div className="field span-2"><label>Доход по инвестиции (дивиденды, купоны)</label>
            <select value={d.holding} onChange={(e) => set({ holding: e.target.value })}>
              <option value="">—</option>
              {holdings.filter((h) => !h.archived).map((h) => <option key={h.id} value={h.id}>{h.name}</option>)}
            </select></div>
        </>}

        {kind === 'transfer' && <>
          {endpointSelect('from', 'Откуда')}
          {endpointSelect('to', 'Куда')}
          {fromCcy && toCcy && fromCcy !== toCcy && (
            <div className="field"><label>Зачислено, {toCcy}</label>
              <input inputMode="decimal" value={d.to_amount} onChange={(e) => set({ to_amount: e.target.value })} placeholder="по курсу ЦБ" /></div>
          )}
          <div className="span-4 small muted">Перевод между своими счетами не меняет капитал. Пополнение и вывод торгового счёта
            автоматически появятся в его движениях средств.</div>
        </>}

        {kind === 'debt' && <>
          {walletSelect()}
          <div className="field"><label>Долг / кредит</label>
            <select value={d.debt} onChange={(e) => set({ debt: e.target.value })}>
              <option value="">—</option>
              {debts.filter((x) => !x.closed || String(x.id) === d.debt).map((x) => <option key={x.id} value={x.id}>{x.name} · {x.direction === 'borrowed' ? 'я должен' : 'мне должны'}</option>)}
            </select>
            {debts.length === 0 && <span className="help">создайте долг в разделе «Долги»</span>}</div>
          <div className="field span-2"><label>Движение</label>
            <div className="seg">
              <button className={d.flow === 'in' ? 'on' : ''} onClick={() => set({ flow: 'in' })}>Деньги получены</button>
              <button className={d.flow === 'out' ? 'on' : ''} onClick={() => set({ flow: 'out' })}>Деньги отданы</button>
            </div>
            <span className="help">взял в долг / получил возврат — «получены»; погасил / дал в долг — «отданы». Проценты — отдельным расходом.</span></div>
        </>}

        {kind === 'invest' && <>
          {walletSelect()}
          <div className="field"><label>Позиция</label>
            <select value={d.holding} onChange={(e) => set({ holding: e.target.value })}>
              <option value="">—</option>
              {holdings.filter((h) => !h.archived || String(h.id) === d.holding).map((h) => <option key={h.id} value={h.id}>{h.name}</option>)}
            </select>
            {holdings.length === 0 && <span className="help">создайте позицию в разделе «Инвестиции»</span>}</div>
          <div className="field"><label>Движение</label>
            <div className="seg">
              <button className={d.flow === 'out' ? 'on' : ''} onClick={() => set({ flow: 'out' })}>Покупка</button>
              <button className={d.flow === 'in' ? 'on' : ''} onClick={() => set({ flow: 'in' })}>Продажа</button>
            </div></div>
          <div className="field"><label>Количество</label><input inputMode="decimal" value={d.quantity} onChange={(e) => set({ quantity: e.target.value })} placeholder="шт." /></div>
        </>}

        <div className="field span-2"><label>Описание</label><input value={d.description} onChange={(e) => set({ description: e.target.value })} placeholder="Например: продукты" /></div>
        <div className="field span-2"><label>Комментарий</label><input value={d.comment} onChange={(e) => set({ comment: e.target.value })} /></div>
      </div>
      {err && <div className="err-box" style={{ marginTop: 12 }}>{err}</div>}
      <div className="row" style={{ marginTop: 16 }}>
        {op && <button className="btn btn-danger" onClick={remove}><Trash2 size={14} /> Удалить</button>}
        <div style={{ flex: 1 }} />
        <button className="btn" onClick={onClose}>Отмена</button>
        {!op && <button className="btn" onClick={() => save(true)} disabled={!parseNum(d.amount)}>Сохранить и ещё</button>}
        <button className="btn btn-primary" onClick={() => save()} disabled={!parseNum(d.amount)}>Сохранить</button>
      </div>
    </Modal>
  )
}
