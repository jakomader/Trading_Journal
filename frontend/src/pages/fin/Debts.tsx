import dayjs from 'dayjs'
import { ArrowDownLeft, ArrowUpRight, Pencil, Plus, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { api } from '../../api'
import OperationModal, { type OpPreset } from '../../components/fin/OperationModal'
import { Empty, Loading, Modal, Stat } from '../../components/ui'
import { parseNum, useDebts, useRefreshFin } from '../../finStore'
import type { Debt } from '../../finTypes'
import { fmtDate, money, pct } from '../../format'
import { useToast } from '../../store'
import type { Currency } from '../../types'

function DebtModal({ debt, onClose }: { debt?: Debt; onClose: () => void }) {
  const refresh = useRefreshFin()
  const [d, setD] = useState({
    name: debt?.name ?? '', direction: debt?.direction ?? 'borrowed', currency: (debt?.currency ?? 'RUB') as Currency,
    initial_balance: debt ? String(debt.initial_balance) : '0', opened_at: debt?.opened_at ?? dayjs().format('YYYY-MM-DD'),
    due_date: debt?.due_date ?? '', interest_rate: debt?.interest_rate != null ? String(+(debt.interest_rate * 100).toFixed(4)) : '',
    monthly_payment: debt?.monthly_payment != null ? String(debt.monthly_payment) : '', closed: debt?.closed ?? false, comment: debt?.comment ?? '',
  })
  const [err, setErr] = useState('')
  const set = (p: Partial<typeof d>) => setD((x) => ({ ...x, ...p }))
  const save = async () => {
    const body = {
      ...d, initial_balance: parseNum(d.initial_balance || '0'), due_date: d.due_date || null,
      interest_rate: d.interest_rate ? parseNum(d.interest_rate) / 100 : null, monthly_payment: d.monthly_payment ? parseNum(d.monthly_payment) : null,
      comment: d.comment || null,
    }
    try {
      if (debt) await api.put(`/api/fin/debts/${debt.id}`, body)
      else await api.post('/api/fin/debts', body)
      refresh()
      onClose()
    } catch (e) {
      setErr((e as Error).message)
    }
  }
  return (
    <Modal title={debt ? debt.name : 'Новый долг или кредит'} onClose={onClose}>
      <div className="form-grid" style={{ gridTemplateColumns: 'repeat(2, minmax(0, 1fr))' }}>
        <div className="field span-2"><label>Название</label><input autoFocus value={d.name} onChange={(e) => set({ name: e.target.value })} placeholder="Ипотека, кредитка, долг другу…" /></div>
        <div className="field span-2"><label>Направление</label>
          <div className="seg">
            <button className={d.direction === 'borrowed' ? 'on' : ''} onClick={() => set({ direction: 'borrowed' })}>Я должен</button>
            <button className={d.direction === 'lent' ? 'on' : ''} onClick={() => set({ direction: 'lent' })}>Мне должны</button>
          </div></div>
        <div className="field"><label>Валюта</label>
          <div className="seg">{(['RUB', 'USD', 'USDT'] as Currency[]).map((c) => <button key={c} className={d.currency === c ? 'on' : ''} onClick={() => set({ currency: c })}>{c}</button>)}</div></div>
        <div className="field"><label>Дата</label><input type="date" value={d.opened_at} onChange={(e) => set({ opened_at: e.target.value })} /></div>
        <div className="field span-2"><label>Остаток на дату, {d.currency}</label><input inputMode="decimal" value={d.initial_balance} onChange={(e) => set({ initial_balance: e.target.value })} />
          <span className="help">для уже существующего долга. Новый долг удобнее провести операцией «Долг → деньги получены» — тогда деньги появятся в кошельке.</span></div>
        <div className="field"><label>Ставка, % годовых</label><input inputMode="decimal" value={d.interest_rate} onChange={(e) => set({ interest_rate: e.target.value })} /></div>
        <div className="field"><label>Платёж в месяц</label><input inputMode="decimal" value={d.monthly_payment} onChange={(e) => set({ monthly_payment: e.target.value })} /></div>
        <div className="field"><label>Срок</label><input type="date" value={d.due_date} onChange={(e) => set({ due_date: e.target.value })} /></div>
        <div className="field"><label>Комментарий</label><input value={d.comment} onChange={(e) => set({ comment: e.target.value })} /></div>
        {debt && <label className="row small span-2"><input type="checkbox" checked={d.closed} onChange={(e) => set({ closed: e.target.checked })} /> Закрыт</label>}
      </div>
      {err && <div className="err-box" style={{ marginTop: 12 }}>{err}</div>}
      <div className="row" style={{ marginTop: 16, justifyContent: 'flex-end' }}>
        <button className="btn" onClick={onClose}>Отмена</button>
        <button className="btn btn-primary" onClick={save} disabled={!d.name.trim()}>Сохранить</button>
      </div>
    </Modal>
  )
}

export default function Debts() {
  const q = useDebts()
  const [edit, setEdit] = useState<Debt | 'new' | null>(null)
  const [op, setOp] = useState<OpPreset | null>(null)
  const refresh = useRefreshFin()
  const toast = useToast()
  const remove = async (x: Debt) => {
    if (!confirm(`Удалить «${x.name}»?`)) return
    try {
      await api.del(`/api/fin/debts/${x.id}`)
      refresh()
    } catch (e) {
      toast('error', (e as Error).message)
    }
  }
  const items = q.data ?? []
  const owe = items.filter((x) => x.direction === 'borrowed' && !x.closed).reduce((a, x) => a + x.balance_rub, 0)
  const owed = items.filter((x) => x.direction === 'lent' && !x.closed).reduce((a, x) => a + x.balance_rub, 0)
  const monthly = items.filter((x) => x.direction === 'borrowed' && !x.closed && x.balance > 0).reduce((a, x) => a + (x.monthly_payment ?? 0), 0)
  return (
    <>
      <div className="page-head">
        <h1>Долги и кредиты</h1>
        <span className="sub">остаток уменьшает капитал; займы другим — увеличивают</span>
        <div className="actions"><button className="btn btn-primary" onClick={() => setEdit('new')}><Plus size={15} /> Долг</button></div>
      </div>
      {q.isLoading ? <Loading /> : items.length === 0 ? <Empty>Долгов нет — и это прекрасно.</Empty> : (
        <>
          <div className="stats-grid" style={{ marginBottom: 16 }}>
            <Stat big label="Я должен" value={money(owe)} cls={owe ? 'neg' : ''} />
            <Stat big label="Мне должны" value={money(owed)} />
            <Stat big label="Платежи в месяц" value={money(monthly)} foot="по указанным платежам" />
          </div>
          <div className="grid grid-2">
            {items.map((x) => (
              <div key={x.id} className="card" style={{ opacity: x.closed ? 0.55 : 1 }}>
                <div className="card-head">
                  <h3>{x.name}</h3>
                  <span className={`badge ${x.direction === 'borrowed' ? 'badge-neg' : 'badge-pos'}`}>{x.direction === 'borrowed' ? 'я должен' : 'мне должны'}</span>
                  {x.closed && <span className="badge">закрыт</span>}
                  <div className="right">
                    <button className="btn btn-sm" title="Получил деньги" onClick={() => setOp({ kind: 'debt', debt_id: x.id, flow: 'in' })}><ArrowDownLeft size={13} /> Получено</button>
                    <button className="btn btn-sm" title="Отдал деньги" onClick={() => setOp({ kind: 'debt', debt_id: x.id, flow: 'out' })}><ArrowUpRight size={13} /> {x.direction === 'borrowed' ? 'Погасить' : 'Выдать'}</button>
                    <button className="icon-btn" onClick={() => setEdit(x)} title="Изменить"><Pencil size={13} /></button>
                    <button className="icon-btn" onClick={() => remove(x)} title="Удалить"><Trash2 size={13} /></button>
                  </div>
                </div>
                <div className="row" style={{ alignItems: 'baseline' }}>
                  <span style={{ fontSize: 24, fontWeight: 800 }} className="num">{money(x.balance, x.currency)}</span>
                  <span className="muted small">остаток{x.currency !== 'RUB' ? ` · ${money(x.balance_rub)}` : ''}</span>
                </div>
                {x.progress !== null && (
                  <div style={{ margin: '10px 0' }}>
                    <div className="progress"><span style={{ width: `${Math.max(0, Math.min(x.progress, 1)) * 100}%`, background: 'var(--pos)' }} /></div>
                    <div className="small muted" style={{ marginTop: 4 }}>{x.direction === 'borrowed' ? 'погашено' : 'возвращено'} {money(x.repaid, x.currency)} из {money(x.principal, x.currency)} · {pct(x.progress, 0)}</div>
                  </div>
                )}
                <div className="kv">
                  <span>Открыт</span><span>{fmtDate(x.opened_at)}</span>
                  {x.due_date && <><span>Срок</span><span>{fmtDate(x.due_date)}</span></>}
                  {x.interest_rate !== null && <><span>Ставка</span><span>{pct(x.interest_rate, 2)} годовых</span></>}
                  {x.monthly_payment !== null && <><span>Платёж в месяц</span><span>{money(x.monthly_payment, x.currency)}</span></>}
                  {x.months_left !== null && <><span>Осталось платежей</span><span>≈ {x.months_left}</span></>}
                  <span>Операций</span><span>{x.operations}</span>
                </div>
                {x.comment && <p className="small muted" style={{ marginTop: 8 }}>{x.comment}</p>}
              </div>
            ))}
          </div>
          <p className="small muted" style={{ marginTop: 10 }}>Проценты по кредиту проводите отдельным расходом с категорией «Проценты по кредитам» — так видно реальную стоимость долга.</p>
        </>
      )}
      {edit && <DebtModal debt={edit === 'new' ? undefined : edit} onClose={() => setEdit(null)} />}
      {op && <OperationModal preset={op} onClose={() => setOp(null)} />}
    </>
  )
}
