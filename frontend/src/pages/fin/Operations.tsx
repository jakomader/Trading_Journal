import { useQuery } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { ArrowRightLeft, Plus, Repeat } from 'lucide-react'
import { Fragment, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api } from '../../api'
import OperationModal from '../../components/fin/OperationModal'
import { Empty, Loading } from '../../components/ui'
import { OP_KIND_RU, useCategories, useWallets } from '../../finStore'
import type { OpKind, Operation, OperationsResp } from '../../finTypes'
import { money, WEEKDAYS_FULL } from '../../format'

const PRESETS: { k: string; label: string; range: () => [string, string] }[] = [
  { k: 'month', label: 'Этот месяц', range: () => [dayjs().startOf('month').format('YYYY-MM-DD'), ''] },
  { k: 'prev', label: 'Прошлый месяц', range: () => [dayjs().subtract(1, 'month').startOf('month').format('YYYY-MM-DD'), dayjs().subtract(1, 'month').endOf('month').format('YYYY-MM-DD')] },
  { k: '3m', label: '3 месяца', range: () => [dayjs().subtract(3, 'month').format('YYYY-MM-DD'), ''] },
  { k: 'year', label: 'Этот год', range: () => [dayjs().startOf('year').format('YYYY-MM-DD'), ''] },
  { k: 'all', label: 'Всё время', range: () => ['', ''] },
]

/** Сумма со знаком для отображения: доход +, расход −, перевод и прочее — по движению. */
function signed(o: Operation): { text: string; cls: string } {
  if (o.kind === 'income') return { text: money(o.amount, o.currency, { sign: true }), cls: 'pos' }
  if (o.kind === 'expense') return { text: money(-o.amount, o.currency), cls: '' }
  if (o.kind === 'transfer') return { text: money(o.amount, o.currency), cls: 'muted' }
  return { text: money(o.flow === 'in' ? o.amount : -o.amount, o.currency, { sign: true }), cls: o.flow === 'in' ? 'pos' : '' }
}

function title(o: Operation): string {
  if (o.kind === 'transfer') {
    const from = o.wallet?.name ?? o.trading_account?.name ?? '—'
    const to = o.to_wallet?.name ?? o.trading_account?.name ?? '—'
    return `${from} → ${to}`
  }
  if (o.kind === 'debt') return `${o.debt?.name ?? 'Долг'}: ${o.flow === 'in' ? 'получено' : 'отдано'}`
  if (o.kind === 'invest') return `${o.holding?.name ?? 'Инвестиция'}: ${o.flow === 'out' ? 'покупка' : 'продажа'}${o.quantity ? ` · ${o.quantity} шт.` : ''}`
  return o.category?.name ?? 'Прочее'
}

export default function Operations() {
  const [sp, setSp] = useSearchParams()
  const [preset, setPreset] = useState('month')
  const [range, setRange] = useState<[string, string]>(PRESETS[0].range())
  const [kinds, setKinds] = useState<OpKind[]>([])
  const [category, setCategory] = useState('')
  const [q, setQ] = useState('')
  const [edit, setEdit] = useState<Operation | 'new' | null>(null)
  const wallet = sp.get('wallet') ?? ''
  const wallets = useWallets().data ?? []
  const cats = useCategories().data ?? []
  const params = {
    date_from: range[0] || undefined, date_to: range[1] || undefined, kind: kinds.join(',') || undefined,
    wallet_id: wallet || undefined, category_id: category || undefined, q: q || undefined, limit: 2000,
  }
  const ops = useQuery({ queryKey: ['fin', 'operations', params], queryFn: () => api.get<OperationsResp>('/api/fin/operations', params) })
  const items = ops.data?.items ?? []
  const groups = useMemo(() => {
    const m = new Map<string, Operation[]>()
    for (const o of items) {
      const k = o.at.slice(0, 10)
      m.set(k, [...(m.get(k) ?? []), o])
    }
    return [...m.entries()]
  }, [items])
  const totals = useMemo(() => {
    const inc = items.filter((o) => o.kind === 'income').reduce((a, o) => a + (o.amount_rub ?? 0), 0)
    const exp = items.filter((o) => o.kind === 'expense').reduce((a, o) => a + (o.amount_rub ?? 0), 0)
    return { inc, exp }
  }, [items])
  const setWallet = (v: string) => setSp(v ? { wallet: v } : {}, { replace: true })

  return (
    <>
      <div className="page-head">
        <h1>Операции</h1>
        <span className="sub">доходы, расходы, переводы, долги и инвестиции</span>
        <div className="actions"><button className="btn btn-primary" onClick={() => setEdit('new')}><Plus size={15} /> Операция</button></div>
      </div>
      <div className="card" style={{ marginBottom: 16 }}>
        <div className="row wrap" style={{ gap: 10 }}>
          <div className="seg">{PRESETS.map((p) => <button key={p.k} className={preset === p.k ? 'on' : ''} onClick={() => { setPreset(p.k); setRange(p.range()) }}>{p.label}</button>)}</div>
          <input type="date" style={{ width: 150 }} value={range[0]} onChange={(e) => { setPreset(''); setRange([e.target.value, range[1]]) }} aria-label="С даты" />
          <input type="date" style={{ width: 150 }} value={range[1]} onChange={(e) => { setPreset(''); setRange([range[0], e.target.value]) }} aria-label="По дату" />
          <select style={{ width: 180 }} value={wallet} onChange={(e) => setWallet(e.target.value)} aria-label="Кошелёк">
            <option value="">Все кошельки</option>
            {wallets.map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}
          </select>
          <select style={{ width: 200 }} value={category} onChange={(e) => setCategory(e.target.value)} aria-label="Категория">
            <option value="">Все категории</option>
            {(['income', 'expense'] as const).map((k) => (
              <optgroup key={k} label={k === 'income' ? 'Доходы' : 'Расходы'}>
                {cats.filter((c) => c.kind === k).map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
              </optgroup>
            ))}
          </select>
          <input style={{ width: 200 }} placeholder="Поиск по описанию…" value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
        <div className="row wrap" style={{ marginTop: 10 }}>
          {(Object.keys(OP_KIND_RU) as OpKind[]).map((k) => (
            <button key={k} className={`chip ${kinds.includes(k) ? 'on' : ''}`} onClick={() => setKinds(kinds.includes(k) ? kinds.filter((x) => x !== k) : [...kinds, k])}>{OP_KIND_RU[k]}</button>
          ))}
          <span className="grow" />
          <span className="small muted">{ops.data?.total ?? 0} операций</span>
          <span className="small">доходы <b className="pos num">{money(totals.inc)}</b></span>
          <span className="small">расходы <b className="num">{money(totals.exp)}</b></span>
          <span className="small">итог <b className={`num ${totals.inc - totals.exp >= 0 ? 'pos' : 'neg'}`}>{money(totals.inc - totals.exp, 'RUB', { sign: true })}</b></span>
        </div>
      </div>
      {ops.isLoading ? <Loading /> : items.length === 0 ? <Empty>Операций за период нет</Empty> : (
        <div className="card" style={{ padding: 0 }}>
          <table className="table">
            <thead><tr><th>Операция</th><th>Описание</th><th>Кошелёк</th><th className="r">Сумма</th><th className="r">В рублях</th></tr></thead>
            <tbody>
              {groups.map(([day, list]) => {
                const net = list.reduce((a, o) => a + (o.kind === 'income' ? o.amount_rub ?? 0 : o.kind === 'expense' ? -(o.amount_rub ?? 0) : 0), 0)
                return (
                  <Fragment key={day}>
                    <tr className="day-row"><td colSpan={4}><b>{dayjs(day).format('D MMMM YYYY')}</b> <span className="muted small">{WEEKDAYS_FULL[(dayjs(day).day() + 6) % 7]}</span></td>
                      <td className={`r num small ${net >= 0 ? 'pos' : 'neg'}`}>{net ? money(net, 'RUB', { sign: true }) : ''}</td></tr>
                    {list.map((o) => {
                      const s = signed(o)
                      return (
                        <tr key={o.id} className="clickable" onClick={() => setEdit(o)}>
                          <td>
                            <div className="row">
                              <span className={`badge ${o.kind === 'income' ? 'badge-pos' : o.kind === 'expense' ? '' : 'badge-blue'}`}>{OP_KIND_RU[o.kind]}</span>
                              <b>{title(o)}</b>
                              {o.trading_account && <span className="badge badge-ghost" title="Связано с торговым счётом"><ArrowRightLeft size={11} /> {o.trading_account.name}</span>}
                              {o.recurring_id && <span title="Регулярный платёж" className="muted"><Repeat size={12} /></span>}
                            </div>
                          </td>
                          <td className="small"><div className="clip" style={{ maxWidth: 320 }}>{[o.description, o.comment].filter(Boolean).join(' · ')}</div></td>
                          <td className="small muted">{o.kind === 'transfer' ? '' : o.wallet?.name}</td>
                          <td className={`r op-amt ${s.cls}`}>{s.text}
                            {o.to_amount !== null && o.to_currency && o.to_currency !== o.currency && <div className="small muted">→ {money(o.to_amount, o.to_currency)}</div>}</td>
                          <td className="r num small muted">{o.currency !== 'RUB' && o.amount_rub !== null ? money(o.amount_rub) : ''}</td>
                        </tr>
                      )
                    })}
                  </Fragment>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
      {edit && <OperationModal op={edit === 'new' ? undefined : edit} preset={wallet ? { wallet_id: Number(wallet) } : undefined} onClose={() => setEdit(null)} />}
    </>
  )
}
