import { Pencil, Plus, RefreshCw, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { api } from '../../api'
import OperationModal, { type OpPreset } from '../../components/fin/OperationModal'
import InstrumentPicker from '../../components/InstrumentPicker'
import { Empty, InstrumentLogo, Loading, Modal, Stat } from '../../components/ui'
import { HOLDING_KIND_RU, parseNum, useHoldings, useRefreshFin } from '../../finStore'
import type { Holding, HoldingKind } from '../../finTypes'
import { fmtDateTime, money, num, pct } from '../../format'
import { useToast } from '../../store'
import type { Currency, Instrument } from '../../types'

const COLORS = ['var(--s1)', 'var(--s2)', 'var(--s3)', 'var(--s4)', 'var(--s5)', 'var(--s6)', 'var(--s7)', 'var(--s8)']

function HoldingModal({ h, onClose }: { h?: Holding; onClose: () => void }) {
  const refresh = useRefreshFin()
  const [inst, setInst] = useState<Instrument | null>(h?.instrument ? { id: h.instrument_id, symbol: h.instrument.symbol, exchange: h.instrument.exchange,
    description: h.instrument.description, logo_url: h.instrument.logo_url, type: null, currency: null, logo_id: null } : null)
  const [d, setD] = useState({
    name: h?.name ?? '', kind: (h?.kind ?? 'stock') as HoldingKind, currency: (h?.currency ?? 'RUB') as Currency,
    price: h?.price != null ? String(h.price) : '', archived: h?.archived ?? false, comment: h?.comment ?? '',
  })
  const [err, setErr] = useState('')
  const set = (p: Partial<typeof d>) => setD((x) => ({ ...x, ...p }))
  const pick = (i: Instrument) => {
    setInst(i)
    if (!d.name) set({ name: i.description || i.symbol })
    if (i.currency === 'USD' || i.currency === 'RUB') set({ currency: i.currency as Currency })
    if (i.type === 'fund') set({ kind: 'fund' })
    if (i.type === 'bond') set({ kind: 'bond' })
    if (i.type === 'crypto' || i.type === 'spot') set({ kind: 'crypto' })
  }
  const save = async () => {
    try {
      let instrument_id = inst?.id ?? null
      if (inst && !instrument_id) {
        const saved = await api.post<Instrument>('/api/instruments', { ...inst, source: 'tradingview' })
        instrument_id = saved.id
      }
      const body = { ...d, instrument_id, price: d.price ? parseNum(d.price) : null, comment: d.comment || null }
      if (h) await api.put(`/api/fin/holdings/${h.id}`, body)
      else await api.post('/api/fin/holdings', body)
      refresh()
      onClose()
    } catch (e) {
      setErr((e as Error).message)
    }
  }
  return (
    <Modal title={h ? h.name : 'Новая позиция'} onClose={onClose}>
      <div className="form-grid" style={{ gridTemplateColumns: 'repeat(2, minmax(0, 1fr))' }}>
        <div className="field span-2"><label>Инструмент (необязательно)</label><InstrumentPicker value={inst} onChange={pick} />
          <span className="help">для акций и облигаций Мосбиржи цена обновляется кнопкой «Обновить цены»</span></div>
        <div className="field span-2"><label>Название</label><input value={d.name} onChange={(e) => set({ name: e.target.value })} placeholder="Сбербанк, ОФЗ 26238, вклад…" /></div>
        <div className="field"><label>Вид</label>
          <select value={d.kind} onChange={(e) => set({ kind: e.target.value as HoldingKind })}>
            {Object.entries(HOLDING_KIND_RU).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select></div>
        <div className="field"><label>Валюта</label>
          <div className="seg">{(['RUB', 'USD', 'USDT'] as Currency[]).map((c) => <button key={c} className={d.currency === c ? 'on' : ''} onClick={() => set({ currency: c })}>{c}</button>)}</div></div>
        <div className="field span-2"><label>{d.kind === 'deposit' ? 'Текущая стоимость вклада' : 'Текущая цена за единицу'}, {d.currency}</label>
          <input inputMode="decimal" value={d.price} onChange={(e) => set({ price: e.target.value })} placeholder="пусто — оценка по цене покупки" /></div>
        <div className="field span-2"><label>Комментарий</label><input value={d.comment} onChange={(e) => set({ comment: e.target.value })} /></div>
        {h && <label className="row small span-2"><input type="checkbox" checked={d.archived} onChange={(e) => set({ archived: e.target.checked })} /> В архиве</label>}
      </div>
      {err && <div className="err-box" style={{ marginTop: 12 }}>{err}</div>}
      <div className="row" style={{ marginTop: 16, justifyContent: 'flex-end' }}>
        <button className="btn" onClick={onClose}>Отмена</button>
        <button className="btn btn-primary" onClick={save} disabled={!d.name.trim()}>Сохранить</button>
      </div>
    </Modal>
  )
}

export default function Investments() {
  const q = useHoldings()
  const [edit, setEdit] = useState<Holding | 'new' | null>(null)
  const [op, setOp] = useState<OpPreset | null>(null)
  const [busy, setBusy] = useState(false)
  const refresh = useRefreshFin()
  const toast = useToast()
  const items = q.data ?? []
  const active = items.filter((h) => !h.archived)
  const value = active.reduce((a, h) => a + h.value_rub, 0)
  const rub = (h: Holding, v: number) => (h.value ? (v * h.value_rub) / h.value : v)
  const cost = active.reduce((a, h) => a + rub(h, h.cost), 0)
  const unreal = active.reduce((a, h) => a + rub(h, h.unrealized), 0)
  const income = items.reduce((a, h) => a + rub(h, h.income + h.realized), 0)
  const refreshPrices = async () => {
    setBusy(true)
    try {
      const r = await api.post<{ updated: number; skipped: string[] }>('/api/fin/holdings/refresh')
      refresh()
      toast('ok', `Обновлено цен: ${r.updated}${r.skipped.length ? ` · вручную: ${r.skipped.join(', ')}` : ''}`)
    } catch (e) {
      toast('error', (e as Error).message)
    } finally {
      setBusy(false)
    }
  }
  const remove = async (h: Holding) => {
    if (!confirm(`Удалить «${h.name}»?`)) return
    try {
      await api.del(`/api/fin/holdings/${h.id}`)
      refresh()
    } catch (e) {
      toast('error', (e as Error).message)
    }
  }
  return (
    <>
      <div className="page-head">
        <h1>Инвестиции</h1>
        <span className="sub">долгосрочный портфель: акции, облигации, фонды, вклады</span>
        <div className="actions">
          <button className="btn" onClick={refreshPrices} disabled={busy}><RefreshCw size={14} /> Обновить цены</button>
          <button className="btn btn-primary" onClick={() => setEdit('new')}><Plus size={15} /> Позиция</button>
        </div>
      </div>
      {q.isLoading ? <Loading /> : items.length === 0 ? <Empty>Позиций нет. Добавьте позицию, затем проведите покупку операцией «Инвестиция».</Empty> : (
        <>
          <div className="stats-grid" style={{ marginBottom: 16 }}>
            <Stat big label="Оценка портфеля" value={money(value)} foot={`вложено ${money(cost)}`} />
            <Stat big label="Нереализованный результат" value={money(unreal, 'RUB', { sign: true })} cls={unreal >= 0 ? 'pos' : 'neg'} foot={cost ? pct(unreal / cost, 2, true) : undefined} />
            <Stat big label="Реализовано + дивиденды" value={money(income, 'RUB', { sign: true })} cls={income >= 0 ? 'pos' : 'neg'} />
          </div>
          {value > 0 && (
            <div className="card" style={{ marginBottom: 16 }}>
              <div className="card-head"><h3>Структура портфеля</h3></div>
              <div className="stackbar">{active.filter((h) => h.value_rub > 0).map((h, i) => <span key={h.id} style={{ width: `${(h.share ?? 0) * 100}%`, background: COLORS[i % COLORS.length] }} title={h.name} />)}</div>
              <div className="legend">{active.filter((h) => h.value_rub > 0).map((h, i) => <span key={h.id}><i className="dot" style={{ background: COLORS[i % COLORS.length] }} />{h.name} · {pct(h.share, 1)}</span>)}</div>
            </div>
          )}
          <div className="card" style={{ padding: 0 }}>
            <div className="table-wrap">
              <table className="table">
                <thead><tr><th>Позиция</th><th className="r">Кол-во</th><th className="r">Средняя цена</th><th className="r">Текущая цена</th><th className="r">Вложено</th>
                  <th className="r">Оценка</th><th className="r">Нереализ.</th><th className="r">Реализ. + доход</th><th className="r">Доля</th><th /></tr></thead>
                <tbody>
                  {items.map((h) => (
                    <tr key={h.id} style={{ opacity: h.archived ? 0.5 : 1 }}>
                      <td><div className="row">{h.instrument && <InstrumentLogo i={{ symbol: h.instrument.symbol, logo_url: h.instrument.logo_url }} />}
                        <div><b>{h.name}</b><div className="small muted">{[HOLDING_KIND_RU[h.kind], h.instrument?.symbol, h.currency].filter(Boolean).join(' · ')}</div></div></div></td>
                      <td className="r num">{h.quantity ? num(h.quantity) : '—'}</td>
                      <td className="r num">{h.avg_price !== null ? money(h.avg_price, h.currency) : '—'}</td>
                      <td className="r num">{h.price !== null ? money(h.price, h.currency) : '—'}{h.price_at && <div className="small muted">{fmtDateTime(h.price_at)}</div>}</td>
                      <td className="r num">{money(h.cost, h.currency)}</td>
                      <td className="r num"><b>{money(h.value, h.currency)}</b></td>
                      <td className={`r num ${h.unrealized >= 0 ? 'pos' : 'neg'}`}>{money(h.unrealized, h.currency, { sign: true })}<div className="small">{pct(h.unrealized_pct, 1, true)}</div></td>
                      <td className={`r num ${h.realized + h.income >= 0 ? 'pos' : 'neg'}`}>{money(h.realized + h.income, h.currency, { sign: true })}</td>
                      <td className="r num muted">{pct(h.share, 1)}</td>
                      <td className="r nowrap">
                        <button className="btn btn-sm" onClick={() => setOp({ kind: 'invest', holding_id: h.id, flow: 'out' })}>Купить</button>{' '}
                        <button className="btn btn-sm" onClick={() => setOp({ kind: 'invest', holding_id: h.id, flow: 'in' })} disabled={!h.cost}>Продать</button>{' '}
                        <button className="btn btn-sm" onClick={() => setOp({ kind: 'income', holding_id: h.id })}>Доход</button>
                        <button className="icon-btn" onClick={() => setEdit(h)} title="Изменить"><Pencil size={13} /></button>
                        <button className="icon-btn" onClick={() => remove(h)} title="Удалить"><Trash2 size={13} /></button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
          <p className="small muted" style={{ marginTop: 10 }}>В капитал инвестиции входят по рыночной оценке (если цена указана), в периодах — по стоимости покупки.
            Покупка и продажа — операции «Инвестиция» с кошелька (обычно брокерского счёта).</p>
        </>
      )}
      {edit && <HoldingModal h={edit === 'new' ? undefined : edit} onClose={() => setEdit(null)} />}
      {op && <OperationModal preset={op} onClose={() => setOp(null)} />}
    </>
  )
}
