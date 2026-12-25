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
import type { DictItem } from '../types'

export interface BacktestBase {
  id: number
  name: string
  setup_id: number | null
  setup: string | null
  instrument: string | null
  timeframe: string | null
  period_from: string | null
  period_to: string | null
  fee_r: number
  rules: string | null
  conclusions: string | null
  position: number
}
interface Brief {
  trades: number
  win_rate: number
  ev: number
  sum_r: number
  profit_factor: number | null
  dd_r: number
  verdict: VerdictStatus | null
  path: number[]
}

export type VerdictStatus = 'few' | 'works' | 'likely' | 'fails' | 'unproven' | 'weak'
export const VERDICT: Record<
  VerdictStatus,
  { label: string; tone: 'pos' | 'neg' | 'warn' | 'muted' }
> = {
  works: { label: 'Работает', tone: 'pos' },
  likely: { label: 'Похоже, работает', tone: 'pos' },
  unproven: { label: 'Пока не доказано', tone: 'warn' },
  weak: { label: 'Скорее не работает', tone: 'neg' },
  fails: { label: 'Не работает', tone: 'neg' },
  few: { label: 'Мало сделок', tone: 'muted' },
}

export const btBody = (b: BacktestBase) => ({
  name: b.name,
  setup_id: b.setup_id,
  instrument: b.instrument,
  timeframe: b.timeframe,
  period_from: b.period_from,
  period_to: b.period_to,
  fee_r: b.fee_r,
  rules: b.rules,
  conclusions: b.conclusions,
  position: b.position,
})

const cls = (v: number | null | undefined) => (v == null ? '' : v > 0 ? 'pos' : v < 0 ? 'neg' : '')

/** Параметры бэктеста: что тестируем и как считать счёт. */
export function BacktestModal({
  backtest,
  onClose,
  onSaved,
}: {
  backtest?: BacktestBase
  onClose: () => void
  onSaved?: (id: number) => void
}) {
  const queryClient = useQueryClient()
  const toast = useToast()
  const setups = useQuery({
    queryKey: ['setups'],
    queryFn: () => api.get<DictItem[]>('/api/setups'),
  })
  const [draft, setDraft] = useState({
    name: backtest?.name ?? '',
    setup_id: backtest?.setup_id ? String(backtest.setup_id) : '',
    instrument: backtest?.instrument ?? '',
    timeframe: backtest?.timeframe ?? '',
    period_from: backtest?.period_from ?? '',
    period_to: backtest?.period_to ?? '',
    fee_r: String(backtest?.fee_r ?? 0),
    rules: backtest?.rules ?? '',
  })
  const set = (p: Partial<typeof draft>) => setDraft((x) => ({ ...x, ...p }))
  const save = async () => {
    try {
      const body = {
        ...(backtest ? btBody(backtest) : {}),
        name: draft.name.trim(),
        setup_id: draft.setup_id ? Number(draft.setup_id) : null,
        instrument: draft.instrument || null,
        timeframe: draft.timeframe || null,
        period_from: draft.period_from || null,
        period_to: draft.period_to || null,
        fee_r: parseNum(draft.fee_r || '0'),
        rules: draft.rules || null,
      }
      const saved = backtest
        ? await api.put<BacktestBase>(`/api/backtests/${backtest.id}`, body)
        : await api.post<BacktestBase>('/api/backtests', body)
      queryClient.invalidateQueries({ queryKey: ['backtests'] })
      queryClient.invalidateQueries({ queryKey: ['backtest', saved.id] })
      onSaved?.(saved.id)
      onClose()
    } catch (err) {
      toast('error', (err as Error).message)
    }
  }
  return (
    <Modal title={backtest ? 'Параметры бэктеста' : 'Новый бэктест'} onClose={onClose} wide>
      <div className="form-grid" style={{ gridTemplateColumns: 'repeat(3, minmax(0, 1fr))' }}>
        <div className="field span-2">
          <label>Название</label>
          <input
            autoFocus
            value={draft.name}
            onChange={(e) => set({ name: e.target.value })}
            placeholder="Пробой утреннего диапазона"
          />
        </div>
        <div className="field">
          <label>Сетап</label>
          <select value={draft.setup_id} onChange={(e) => set({ setup_id: e.target.value })}>
            <option value="">—</option>
            {(setups.data ?? []).map((s) => (
              <option key={s.id} value={s.id}>
                {s.name}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label>Инструмент</label>
          <input
            value={draft.instrument}
            onChange={(e) => set({ instrument: e.target.value })}
            placeholder="BTCUSDT, SBER…"
          />
        </div>
        <div className="field">
          <label>Таймфрейм</label>
          <input
            value={draft.timeframe}
            onChange={(e) => set({ timeframe: e.target.value })}
            placeholder="15m"
          />
        </div>
        <div className="field">
          <label>История</label>
          <div className="row" style={{ gap: 6 }}>
            <input
              type="date"
              value={draft.period_from}
              onChange={(e) => set({ period_from: e.target.value })}
            />
            <input
              type="date"
              value={draft.period_to}
              onChange={(e) => set({ period_to: e.target.value })}
            />
          </div>
        </div>
        <div className="field">
          <label>Комиссия + проскальзывание, R</label>
          <input
            inputMode="decimal"
            value={draft.fee_r}
            onChange={(e) => set({ fee_r: e.target.value })}
            placeholder="0,05"
          />
          <span className="help">вычитается из каждой сделки</span>
        </div>
        <div className="field span-4">
          <label>Правила теста</label>
          <textarea
            rows={3}
            value={draft.rules}
            onChange={(e) => set({ rules: e.target.value })}
            placeholder="Вход: … Стоп: … Выход: … Что не берём: …"
          />
        </div>
      </div>
      <div className="row" style={{ marginTop: 16, justifyContent: 'flex-end' }}>
        <button className="btn" onClick={onClose}>
          Отмена
        </button>
        <button
          className="btn btn-primary"
          onClick={save}
          disabled={!draft.name.trim() || !(parseNum(draft.fee_r || '0') >= 0)}
        >
          Сохранить
        </button>
      </div>
    </Modal>
  )
}

/** Бэктесты: список с ключевыми цифрами - чтобы сравнивать сетапы и версии правил между собой. */
export default function Backtests() {
  const nav = useNavigate()
  const query = useQuery({
    queryKey: ['backtests'],
    queryFn: () => api.get<(BacktestBase & { stats: Brief })[]>('/api/backtests'),
  })
  const [create, setCreate] = useState(false)
  const items = query.data ?? []
  return (
    <>
      <div className="page-head">
        <h1>Бэктесты</h1>
        <span className="sub">
          проверка сетапа на истории: вносите сделки — статистика считается сразу
        </span>
        <div className="actions">
          <button className="btn btn-primary" onClick={() => setCreate(true)}>
            <Plus size={15} /> Бэктест
          </button>
        </div>
      </div>
      {query.isLoading ? (
        <Loading />
      ) : !items.length ? (
        <Empty>
          <p>
            <FlaskConical size={18} style={{ verticalAlign: -3 }} /> Прогоните сетап по истории
            (например, в режиме Replay TradingView) и запишите каждую сделку: цены или сразу
            результат в R. Бэктест покажет, работает ли стратегия, — win rate, матожидание,
            профит-фактор, просадку в R и что ждать от серии.
          </p>
          <button className="btn btn-primary" onClick={() => setCreate(true)}>
            <Plus size={15} /> Новый бэктест
          </button>
        </Empty>
      ) : (
        <div className="card" style={{ overflowX: 'auto' }}>
          <table className="table">
            <thead>
              <tr>
                <th>Бэктест</th>
                <th>Инструмент</th>
                <th>История</th>
                <th className="r">Сделок</th>
                <th className="r">Win rate</th>
                <th className="r">Матожидание</th>
                <th className="r">PF</th>
                <th className="r">Итог</th>
                <th className="r">Просадка</th>
                <th>Вердикт</th>
                <th>Путь R</th>
              </tr>
            </thead>
            <tbody>
              {items.map((b) => (
                <tr key={b.id} className="clickable" onClick={() => nav(`/backtests/${b.id}`)}>
                  <td>
                    <b>{b.name}</b>
                    {b.setup && <div className="small muted">{b.setup}</div>}
                  </td>
                  <td className="nowrap">
                    {[b.instrument, b.timeframe].filter(Boolean).join(' · ') || '—'}
                  </td>
                  <td className="nowrap small muted">
                    {b.period_from || b.period_to
                      ? `${fmtDate(b.period_from)} — ${fmtDate(b.period_to)}`
                      : '—'}
                  </td>
                  <td className="r num">{b.stats.trades}</td>
                  <td className="r num">{b.stats.trades ? pct(b.stats.win_rate, 0) : '—'}</td>
                  <td className={`r num ${cls(b.stats.ev)}`}>
                    {b.stats.trades ? rMult(b.stats.ev) : '—'}
                  </td>
                  <td className="r num">
                    {b.stats.profit_factor != null ? num(b.stats.profit_factor, 2) : '—'}
                  </td>
                  <td className={`r num ${cls(b.stats.sum_r)}`}>{rMult(b.stats.sum_r)}</td>
                  <td className={`r num ${cls(b.stats.dd_r)}`}>{rMult(b.stats.dd_r)}</td>
                  <td className="nowrap">
                    {b.stats.verdict ? (
                      <span className={`verdict-chip ${VERDICT[b.stats.verdict].tone}`}>
                        {VERDICT[b.stats.verdict].label}
                      </span>
                    ) : (
                      <span className="muted">—</span>
                    )}
                  </td>
                  <td>
                    <RPath values={b.stats.path} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {create && (
        <BacktestModal onClose={() => setCreate(false)} onSaved={(id) => nav(`/backtests/${id}`)} />
      )}
    </>
  )
}
