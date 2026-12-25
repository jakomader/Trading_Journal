import { Trash2 } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { api } from '../../api'
import { useCategories, useHoldings, useRefreshFin, useWallets, parseNum } from '../../finStore'
import type { OpKind, Operation } from '../../finTypes'
import { money, toLocalInput } from '../../format'
import { useAccounts, useToast } from '../../store'
import type { Currency } from '../../types'
import { Modal } from '../ui'

export interface OpPreset {
  kind?: OpKind
  wallet_id?: number
  holding_id?: number
  flow?: 'in' | 'out'
  trading_account_id?: number
  to?: string
}

const KINDS: { k: OpKind; label: string }[] = [
  { k: 'expense', label: 'Расход' },
  { k: 'income', label: 'Доход' },
  { k: 'transfer', label: 'Перевод' },
  { k: 'invest', label: 'Инвестиция' },
]

/** Источник/получатель перевода: кошелёк «w:id» или торговый счёт «t:id». */
function endpointOf(operation?: Operation, side: 'from' | 'to' = 'from'): string {
  if (!operation) return ''
  if (side === 'from')
    return operation.wallet
      ? `w:${operation.wallet.id}`
      : operation.trading_account
        ? `t:${operation.trading_account.id}`
        : ''
  return operation.to_wallet
    ? `w:${operation.to_wallet.id}`
    : operation.trading_account
      ? `t:${operation.trading_account.id}`
      : ''
}

export default function OperationModal({
  operation,
  preset,
  onClose,
}: {
  operation?: Operation
  preset?: OpPreset
  onClose: () => void
}) {
  const wallets = useWallets().data ?? []
  const cats = useCategories().data ?? []
  const holdings = useHoldings().data ?? []
  const accounts = useAccounts().data ?? []
  const refresh = useRefreshFin()
  const toast = useToast()
  const active = wallets.filter((w) => !w.archived || w.id === operation?.wallet?.id)
  const firstWallet = preset?.wallet_id ?? active[0]?.id
  const [kind, setKind] = useState<OpKind>(operation?.kind ?? preset?.kind ?? 'expense')
  const [draft, setDraft] = useState({
    at: toLocalInput(operation?.at ?? new Date()),
    amount: operation ? String(operation.amount) : '',
    wallet: String(operation?.wallet?.id ?? firstWallet ?? ''),
    category: String(operation?.category?.id ?? ''),
    description: operation?.description ?? '',
    comment: operation?.comment ?? '',
    from:
      operation?.kind === 'transfer'
        ? endpointOf(operation, 'from')
        : firstWallet
          ? `w:${firstWallet}`
          : '',
    to: operation?.kind === 'transfer' ? endpointOf(operation, 'to') : (preset?.to ?? ''),
    to_amount: operation?.to_amount != null ? String(operation.to_amount) : '',
    payout_account: String(
      operation?.kind === 'income'
        ? (operation.trading_account?.id ?? '')
        : (preset?.trading_account_id ?? ''),
    ),
    holding: String(operation?.holding?.id ?? preset?.holding_id ?? ''),
    flow: (operation?.flow ?? preset?.flow ?? 'out') as 'in' | 'out',
    quantity: operation?.quantity != null ? String(operation.quantity) : '',
  })
  const [err, setErr] = useState('')
  const set = (p: Partial<typeof draft>) => setDraft((x) => ({ ...x, ...p }))
  // Кошельки загрузились после открытия окна - подставляем первый
  useEffect(() => {
    if (operation || !firstWallet) return
    setDraft((x) => ({
      ...x,
      wallet: x.wallet || String(firstWallet),
      from: x.from || `w:${firstWallet}`,
    }))
  }, [firstWallet, operation])

  const ccyOf = (endpoint: string): Currency | null => {
    const [t, id] = endpoint.split(':')
    if (t === 'w') return wallets.find((w) => w.id === Number(id))?.currency ?? null
    if (t === 't') return accounts.find((a) => a.id === Number(id))?.base_currency ?? null
    return null
  }
  const walletCcy = wallets.find((w) => String(w.id) === draft.wallet)?.currency ?? 'RUB'
  const fromCcy = ccyOf(draft.from)
  const toCcy = ccyOf(draft.to)
  const amountCcy: Currency = kind === 'transfer' ? (fromCcy ?? 'RUB') : walletCcy
  const catOptions = cats.filter(
    (c) => c.kind === kind && (!c.archived || String(c.id) === draft.category),
  )
  const payoutAcc = accounts.find((a) => String(a.id) === draft.payout_account)
  const endpoints = useMemo(
    () => [
      ...active.map((w) => ({ v: `w:${w.id}`, l: `${w.name} · ${w.currency}`, g: 'Кошельки' })),
      ...accounts
        .filter((a) => !a.archived)
        .map((a) => ({ v: `t:${a.id}`, l: `${a.name} · ${a.base_currency}`, g: 'Торговые счета' })),
    ],
    [active, accounts],
  )

  const body = () => {
    const base = {
      at: `${draft.at}:00`,
      kind,
      amount: parseNum(draft.amount),
      description: draft.description || null,
      comment: draft.comment || null,
      wallet_id: null as number | null,
      to_wallet_id: null as number | null,
      to_amount: null as number | null,
      trading_account_id: null as number | null,
      category_id: null as number | null,
      holding_id: null as number | null,
      flow: null as 'in' | 'out' | null,
      quantity: null as number | null,
    }
    if (kind === 'income' || kind === 'expense') {
      base.wallet_id = Number(draft.wallet)
      base.category_id = draft.category ? Number(draft.category) : null
      if (kind === 'income' && draft.payout_account)
        base.trading_account_id = Number(draft.payout_account)
      if (kind === 'income' && draft.holding) base.holding_id = Number(draft.holding)
    } else if (kind === 'transfer') {
      const [fromType, fid] = draft.from.split(':')
      const [toType, tid] = draft.to.split(':')
      if (fromType === 'w') base.wallet_id = Number(fid)
      if (toType === 'w') base.to_wallet_id = Number(tid)
      if (fromType === 't') base.trading_account_id = Number(fid)
      if (toType === 't') base.trading_account_id = Number(tid)
      if (draft.to_amount && fromCcy !== toCcy) base.to_amount = parseNum(draft.to_amount)
    } else {
      base.wallet_id = Number(draft.wallet)
      base.flow = draft.flow
      if (kind === 'invest') {
        base.holding_id = draft.holding ? Number(draft.holding) : null
        base.quantity = draft.quantity ? parseNum(draft.quantity) : null
      }
    }
    return base
  }

  const save = async (again = false) => {
    setErr('')
    if (kind === 'transfer' && draft.from.startsWith('t:') && draft.to.startsWith('t:')) {
      setErr(
        'Перевод между торговыми счетами: проведите вывод в кошелёк и пополнение другого счёта',
      )
      return
    }
    try {
      if (operation) await api.put(`/api/fin/operations/${operation.id}`, body())
      else await api.post('/api/fin/operations', body())
      refresh()
      toast('ok', operation ? 'Операция сохранена' : 'Операция добавлена')
      if (again) set({ amount: '', description: '', comment: '', quantity: '', to_amount: '' })
      else onClose()
    } catch (error) {
      setErr((error as Error).message)
    }
  }
  const remove = async () => {
    if (!operation || !confirm('Удалить операцию?')) return
    await api.del(`/api/fin/operations/${operation.id}`)
    refresh()
    onClose()
  }

  const walletSelect = (label = 'Кошелёк') => (
    <div className="field">
      <label>{label}</label>
      <select value={draft.wallet} onChange={(e) => set({ wallet: e.target.value })}>
        {active.map((w) => (
          <option key={w.id} value={w.id}>
            {w.name} · {w.currency} · {money(w.balance, w.currency)}
          </option>
        ))}
      </select>
    </div>
  )
  const endpointSelect = (key: 'from' | 'to', label: string) => (
    <div className="field">
      <label>{label}</label>
      <select
        value={draft[key]}
        onChange={(e) => set({ [key]: e.target.value } as Partial<typeof draft>)}
      >
        <option value="">—</option>
        {['Кошельки', 'Торговые счета'].map((g) => (
          <optgroup key={g} label={g}>
            {endpoints
              .filter((x) => x.g === g)
              .map((x) => (
                <option key={x.v} value={x.v}>
                  {x.l}
                </option>
              ))}
          </optgroup>
        ))}
      </select>
    </div>
  )

  if (wallets.length === 0) {
    return (
      <Modal title="Новая операция" onClose={onClose}>
        <p className="muted">
          Сначала создайте кошелёк (карта, наличные, счёт) в разделе «Кошельки».
        </p>
      </Modal>
    )
  }

  return (
    <Modal title={operation ? 'Операция' : 'Новая операция'} onClose={onClose} wide>
      <div className="seg" style={{ marginBottom: 14 }}>
        {KINDS.map((x) => (
          <button
            key={x.k}
            className={`${kind === x.k ? 'on' : ''} ${kind === x.k && x.k === 'income' ? 'pos' : ''} ${kind === x.k && x.k === 'expense' ? 'neg' : ''}`}
            onClick={() => {
              setKind(x.k)
              set({ category: '' })
            }}
          >
            {x.label}
          </button>
        ))}
      </div>
      <div className="form-grid">
        <div className="field">
          <label>Дата</label>
          <input
            type="datetime-local"
            value={draft.at}
            onChange={(e) => set({ at: e.target.value })}
          />
        </div>
        <div className="field">
          <label>Сумма, {amountCcy}</label>
          <input
            inputMode="decimal"
            autoFocus
            value={draft.amount}
            onChange={(e) => set({ amount: e.target.value })}
            placeholder="0"
          />
        </div>

        {(kind === 'income' || kind === 'expense') && (
          <>
            {walletSelect(kind === 'income' ? 'Зачислить в кошелёк' : 'Списать с кошелька')}
            <div className="field">
              <label>Категория</label>
              <select value={draft.category} onChange={(e) => set({ category: e.target.value })}>
                <option value="">Прочее</option>
                {catOptions.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </select>
            </div>
          </>
        )}

        {kind === 'income' && (
          <>
            <div className="field span-2">
              <label>Выплата с торгового счёта (необязательно)</label>
              <select
                value={draft.payout_account}
                onChange={(e) => set({ payout_account: e.target.value })}
              >
                <option value="">—</option>
                {accounts
                  .filter((a) => !a.archived)
                  .map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.name} · {a.base_currency}
                      {a.in_capital ? ' · в капитале' : ' · вне капитала'}
                    </option>
                  ))}
              </select>
              {payoutAcc && (
                <span className="help">
                  {payoutAcc.in_capital
                    ? 'Счёт входит в капитал — операция будет проведена как перевод с торгового счёта в кошелёк (капитал не меняется).'
                    : 'Счёт вне капитала (проп) — выплата считается доходом и уменьшает баланс торгового счёта.'}
                </span>
              )}
            </div>
            <div className="field span-2">
              <label>Доход по инвестиции (дивиденды, купоны)</label>
              <select value={draft.holding} onChange={(e) => set({ holding: e.target.value })}>
                <option value="">—</option>
                {holdings
                  .filter((h) => !h.archived)
                  .map((h) => (
                    <option key={h.id} value={h.id}>
                      {h.name}
                    </option>
                  ))}
              </select>
            </div>
          </>
        )}

        {kind === 'transfer' && (
          <>
            {endpointSelect('from', 'Откуда')}
            {endpointSelect('to', 'Куда')}
            {fromCcy && toCcy && fromCcy !== toCcy && (
              <div className="field">
                <label>Зачислено, {toCcy}</label>
                <input
                  inputMode="decimal"
                  value={draft.to_amount}
                  onChange={(e) => set({ to_amount: e.target.value })}
                  placeholder="по курсу ЦБ"
                />
              </div>
            )}
            <div className="span-4 small muted">
              Перевод между своими счетами не меняет капитал. Пополнение и вывод торгового счёта
              автоматически появятся в его движениях средств.
            </div>
          </>
        )}

        {kind === 'invest' && (
          <>
            {walletSelect()}
            <div className="field">
              <label>Позиция</label>
              <select value={draft.holding} onChange={(e) => set({ holding: e.target.value })}>
                <option value="">—</option>
                {holdings
                  .filter((h) => !h.archived || String(h.id) === draft.holding)
                  .map((h) => (
                    <option key={h.id} value={h.id}>
                      {h.name}
                    </option>
                  ))}
              </select>
              {holdings.length === 0 && (
                <span className="help">создайте позицию в разделе «Инвестиции»</span>
              )}
            </div>
            <div className="field">
              <label>Движение</label>
              <div className="seg">
                <button
                  className={draft.flow === 'out' ? 'on' : ''}
                  onClick={() => set({ flow: 'out' })}
                >
                  Покупка
                </button>
                <button
                  className={draft.flow === 'in' ? 'on' : ''}
                  onClick={() => set({ flow: 'in' })}
                >
                  Продажа
                </button>
              </div>
            </div>
            <div className="field">
              <label>Количество</label>
              <input
                inputMode="decimal"
                value={draft.quantity}
                onChange={(e) => set({ quantity: e.target.value })}
                placeholder="шт."
              />
            </div>
          </>
        )}

        <div className="field span-2">
          <label>Описание</label>
          <input
            value={draft.description}
            onChange={(e) => set({ description: e.target.value })}
            placeholder="Например: продукты"
          />
        </div>
        <div className="field span-2">
          <label>Комментарий</label>
          <input value={draft.comment} onChange={(e) => set({ comment: e.target.value })} />
        </div>
      </div>
      {err && (
        <div className="err-box" style={{ marginTop: 12 }}>
          {err}
        </div>
      )}
      <div className="row" style={{ marginTop: 16 }}>
        {operation && (
          <button className="btn btn-danger" onClick={remove}>
            <Trash2 size={14} /> Удалить
          </button>
        )}
        <div style={{ flex: 1 }} />
        <button className="btn" onClick={onClose}>
          Отмена
        </button>
        {!operation && (
          <button className="btn" onClick={() => save(true)} disabled={!parseNum(draft.amount)}>
            Сохранить и ещё
          </button>
        )}
        <button
          className="btn btn-primary"
          onClick={() => save()}
          disabled={!parseNum(draft.amount)}
        >
          Сохранить
        </button>
      </div>
    </Modal>
  )
}
