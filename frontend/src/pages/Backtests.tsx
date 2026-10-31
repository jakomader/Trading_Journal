import { useQuery, useQueryClient } from '@tanstack/react-query'
import { FlaskConical, Plus } from 'lucide-react'
import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../api'
import { RPath } from '../components/RCharts'
import { Empty, Loading, Modal } from '../components/ui'
import { parseNum } from '../finStore'
import { fmtDate, num, pct, rMult } from '../format'
import { useToast } from '../store'
import type { Currency, DictItem } from '../types'

export interface BacktestBase {
  id: number; name: string; setup_id: number | null; setup: string | null; instrument: string | null; timeframe: string | null
  period_from: string | null; period_to: string | null; start_balance: number; currency: Currency; risk_pct: number
  compounding: boolean; fee_r: number; rules: string | null; conclusions: string | null; position: number
}
interface Brief { trades: number; win_rate: number; ev: number; sum_r: number; profit_factor: number | null; dd_r: number; return: number; path: number[] }

export const btBody = (b: BacktestBase) => ({
  name: b.name, setup_id: b.setup_id, instrument: b.instrument, timeframe: b.timeframe, period_from: b.period_from, period_to: b.period_to,
  start_balance: b.start_balance, currency: b.currency, risk_pct: b.risk_pct, compounding: b.compounding, fee_r: b.fee_r,
  rules: b.rules, conclusions: b.conclusions, position: b.position,
})

const cls = (v: number | null | undefined) => (v == null ? '' : v > 0 ? 'pos' : v < 0 ? 'neg' : '')

/** Параметры бэктеста: что тестируем и как считать счёт. */
export function BacktestModal({ bt, onClose, onSaved }: { bt?: BacktestBase; onClose: () => void; onSaved?: (id: number) => void }) {
  const qc = useQueryClient()
  const toast = useToast()
  const setups = useQuery({ queryKey: ['setups'], queryFn: () => api.get<DictItem[]>('/api/setups') })
  const [d, setD] = useState({
    name: bt?.name ?? '', setup_id: bt?.setup_id ? String(bt.setup_id) : '', instrument: bt?.instrument ?? '', timeframe: bt?.timeframe ?? '',
    period_from: bt?.period_from ?? '', period_to: bt?.period_to ?? '', start_balance: String(bt?.start_balance ?? 10000),
    currency: bt?.currency ?? ('USD' as Currency), risk_pct: String(+((bt?.risk_pct ?? 0.01) * 100).toFixed(4)),
    compounding: bt?.compounding ?? false, fee_r: String(bt?.fee_r ?? 0), rules: bt?.rules ?? '',
  })
  const set = (p: Partial<typeof d>) => setD((x) => ({ ...x, ...p }))
  const save = async () => {
    try {
      const body = {
        ...(bt ? btBody(bt) : {}), name: d.name.trim(), setup_id: d.setup_id ? Number(d.setup_id) : null, instrument: d.instrument || null,
        timeframe: d.timeframe || null, period_from: d.period_from || null, period_to: d.period_to || null,
        start_balance: parseNum(d.start_balance), currency: d.currency, risk_pct: parseNum(d.risk_pct) / 100,
        compounding: d.compounding, fee_r: parseNum(d.fee_r || '0'), rules: d.rules || null,
      }
      const r = bt ? await api.put<BacktestBase>(`/api/backtests/${bt.id}`, body) : await api.post<BacktestBase>('/api/backtests', body)
      qc.invalidateQueries({ queryKey: ['backtests'] })
      qc.invalidateQueries({ queryKey: ['backtest', r.id] })
      onSaved?.(r.id)
      onClose()
    } catch (e) {
      toast('error', (e as Error).message)
    }
  }
  return (
    <Modal title={bt ? 'Параметры бэктеста' : 'Новый бэктест'} onClose={onClose} wide>
      <div className="form-grid" style={{ gridTemplateColumns: 'repeat(3, minmax(0, 1fr))' }}>
        <div className="field span-2"><label>Название</label><input autoFocus value={d.name} onChange={(e) => set({ name: e.target.value })} placeholder="Пробой утреннего диапазона" /></div>
        <div className="field"><label>Сетап</label>
          <select value={d.setup_id} onChange={(e) => set({ setup_id: e.target.value })}>
            <option value="">—</option>{(setups.data ?? []).map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </select></div>
        <div className="field"><label>Инструмент</label><input value={d.instrument} onChange={(e) => set({ instrument: e.target.value })} placeholder="BTCUSDT, SBER…" /></div>
        <div className="field"><label>Таймфрейм</label><input value={d.timeframe} onChange={(e) => set({ timeframe: e.target.value })} placeholder="15m" /></div>
        <div className="field"><label>История</label>
          <div className="row" style={{ gap: 6 }}><input type="date" value={d.period_from} onChange={(e) => set({ period_from: e.target.value })} />
            <input type="date" value={d.period_to} onChange={(e) => set({ period_to: e.target.value })} /></div></div>
        <div className="field"><label>Стартовый счёт</label><input inputMode="decimal" value={d.start_balance} onChange={(e) => set({ start_balance: e.target.value })} /></div>
        <div className="field"><label>Валюта</label>
          <div className="seg">{(['USD', 'RUB', 'USDT'] as Currency[]).map((c) => <button key={c} className={d.currency === c ? 'on' : ''} onClick={() => set({ currency: c })}>{c}</button>)}</div></div>
        <div className="field"><label>Риск на сделку, %</label><input inputMode="decimal" value={d.risk_pct} onChange={(e) => set({ risk_pct: e.target.value })} /></div>
        <div className="field"><label>Комиссия + проскальзывание, R</label><input inputMode="decimal" value={d.fee_r} onChange={(e) => set({ fee_r: e.target.value })} placeholder="0,05" />
          <span className="help">вычитается из каждой сделки</span></div>
        <div className="field span-2"><label>Риск считать</label>
          <div className="seg"><button className={!d.compounding ? 'on' : ''} onClick={() => set({ compounding: false })}>от стартового счёта</button>
            <button className={d.compounding ? 'on' : ''} onClick={() => set({ compounding: true })}>от текущего (сложный процент)</button></div></div>
        <div className="field span-4"><label>Правила теста</label>
          <textarea rows={3} value={d.rules} onChange={(e) => set({ rules: e.target.value })} placeholder="Вход: … Стоп: … Выход: … Что не берём: …" /></div>
      </div>
      <div className="row" style={{ marginTop: 16, justifyContent: 'flex-end' }}>
        <button className="btn" onClick={onClose}>Отмена</button>
        <button className="btn btn-primary" onClick={save} disabled={!d.name.trim() || !(parseNum(d.start_balance) > 0) || !(parseNum(d.risk_pct) > 0)}>Сохранить</button>
      </div>
    </Modal>
  )
}

/** Бэктесты: список с ключевыми цифрами — чтобы сравнивать сетапы и версии правил между собой. */
export default function Backtests() {
  const nav = useNavigate()
  const q = useQuery({ queryKey: ['backtests'], queryFn: () => api.get<(BacktestBase & { stats: Brief })[]>('/api/backtests') })
  const [create, setCreate] = useState(false)
  const items = q.data ?? []
  return (
    <>
      <div className="page-head">
        <h1>Бэктесты</h1>
        <span className="sub">проверка сетапа на истории: вносите сделки — статистика считается сразу</span>
        <div className="actions"><button className="btn btn-primary" onClick={() => setCreate(true)}><Plus size={15} /> Бэктест</button></div>
      </div>
      {q.isLoading ? <Loading /> : !items.length ? (
        <Empty>
          <p><FlaskConical size={18} style={{ verticalAlign: -3 }} /> Прогоните сетап по истории (например, в режиме Replay TradingView) и запишите каждую сделку:
            цены или сразу результат в R. Бэктест покажет win rate, матожидание, профит-фактор, просадку, кривую счёта и что ждать от серии.</p>
          <button className="btn btn-primary" onClick={() => setCreate(true)}><Plus size={15} /> Новый бэктест</button>
        </Empty>
      ) : (
        <div className="card" style={{ overflowX: 'auto' }}>
          <table className="table">
            <thead><tr><th>Бэктест</th><th>Инструмент</th><th>История</th><th className="r">Сделок</th><th className="r">Win rate</th>
              <th className="r">Матожидание</th><th className="r">PF</th><th className="r">Итог</th><th className="r">Просадка</th><th className="r">Счёт</th><th>Путь R</th></tr></thead>
            <tbody>
              {items.map((b) => (
                <tr key={b.id} className="clickable" onClick={() => nav(`/backtests/${b.id}`)}>
                  <td><b>{b.name}</b>{b.setup && <div className="small muted">{b.setup}</div>}</td>
                  <td className="nowrap">{[b.instrument, b.timeframe].filter(Boolean).join(' · ') || '—'}</td>
                  <td className="nowrap small muted">{b.period_from || b.period_to ? `${fmtDate(b.period_from)} — ${fmtDate(b.period_to)}` : '—'}</td>
                  <td className="r num">{b.stats.trades}</td>
                  <td className="r num">{b.stats.trades ? pct(b.stats.win_rate, 0) : '—'}</td>
                  <td className={`r num ${cls(b.stats.ev)}`}>{b.stats.trades ? rMult(b.stats.ev) : '—'}</td>
                  <td className="r num">{b.stats.profit_factor != null ? num(b.stats.profit_factor, 2) : '—'}</td>
                  <td className={`r num ${cls(b.stats.sum_r)}`}>{rMult(b.stats.sum_r)}</td>
                  <td className={`r num ${cls(b.stats.dd_r)}`}>{rMult(b.stats.dd_r)}</td>
                  <td className={`r num ${cls(b.stats.return)}`}>{pct(b.stats.return, 1, true)}</td>
                  <td><RPath values={b.stats.path} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {create && <BacktestModal onClose={() => setCreate(false)} onSaved={(id) => nav(`/backtests/${id}`)} />}
    </>
  )
}
