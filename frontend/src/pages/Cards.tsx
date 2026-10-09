import { useQuery, useQueryClient } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { ArrowLeft, ChevronLeft, ChevronRight, Plus, Save, Trash2 } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { api } from '../api'
import { Empty, Loading } from '../components/ui'
import { money, rMult } from '../format'
import { useScopeParams, useToast } from '../store'
import type { Currency } from '../types'

const GRADES = ['A', 'B', 'C', 'D', 'F']
const FIELDS_DAY: [string, string, string][] = [
  ['focus', 'Фокус', 'над чем работаю сейчас'],
  ['process', 'Торговый процесс', 'как шёл день: подготовка, исполнение, ожидание'],
  ['went_well', 'Что получилось', ''],
  ['errors', 'Ошибки', 'попадут в отчёт месяца'],
  ['best_trade', 'Лучшая сделка дня', 'не по деньгам — по исполнению'],
]
const FIELDS_WEEK: [string, string, string][] = [
  ['focus', 'Фокус недели', ''],
  ['focus_progress', 'Прогресс по фокусу', ''],
  ['process', 'Торговый процесс', ''],
  ['went_well', 'Что получилось', ''],
  ['errors', 'Ошибки', ''],
  ['lesson', 'Главный урок недели', ''],
]

interface CardResp {
  kind: 'day' | 'week'; start: string; end: string; label: string; currency: Currency; exists: boolean
  data: Record<string, string | number>; trade_grades: Record<string, string>
  trades: { id: number; label: string; setup: string | null; r: number; pnl: number; outcome: string }[]
  pnl_auto: number; r_auto: number
}

function GradeSeg({ value, onChange }: { value?: string; onChange: (v: string) => void }) {
  return (
    <div className="seg">{GRADES.map((g) => (
      <button key={g} type="button" className={value === g ? `on ${g <= 'B' ? 'pos' : g >= 'D' ? 'neg' : ''}` : ''} onClick={() => onChange(value === g ? '' : g)}>{g}</button>
    ))}</div>
  )
}

/** Список карточек и кнопки «карточка дня» / «карточка недели». */
export default function Cards() {
  const nav = useNavigate()
  const q = useQuery({ queryKey: ['cards'], queryFn: () => api.get<{ kind: string; start: string; label: string; process_grade?: string; focus?: string; pnl?: number }[]>('/api/cards') })
  return (
    <>
      <div className="page-head"><h1>Карточки</h1><span className="sub">разбор дня и недели: оценка процесса, фокус, ошибки, оценка каждой сделки</span>
        <div className="actions">
          <button className="btn btn-primary" onClick={() => nav(`/cards/day/${dayjs().format('YYYY-MM-DD')}`)}><Plus size={15} /> Карточка дня</button>
          <button className="btn" onClick={() => nav(`/cards/week/${dayjs().format('YYYY-MM-DD')}`)}><Plus size={15} /> Карточка недели</button>
        </div>
      </div>
      {!q.data ? <Loading /> : !q.data.length ? <Empty>Карточек пока нет. Заполните карточку после торгового дня — ошибки попадут в отчёт месяца.</Empty> : (
        <div className="card" style={{ padding: 0 }}>
          <table className="table">
            <thead><tr><th>Период</th><th>Вид</th><th>Процесс</th><th>Фокус</th></tr></thead>
            <tbody>{q.data.map((c) => (
              <tr key={`${c.kind}${c.start}`} className="clickable" onClick={() => nav(`/cards/${c.kind}/${c.start}`)}>
                <td className="nowrap">{c.label}</td><td>{c.kind === 'day' ? 'день' : 'неделя'}</td>
                <td>{c.process_grade ? <span className="badge">{c.process_grade}</span> : '—'}</td>
                <td className="small clip">{c.focus ?? '—'}</td>
              </tr>
            ))}</tbody>
          </table>
        </div>
      )}
    </>
  )
}

export function CardPage() {
  const { kind = 'day', start = '' } = useParams()
  const params = useScopeParams(false)
  const nav = useNavigate()
  const qc = useQueryClient()
  const toast = useToast()
  const q = useQuery({ queryKey: ['card', kind, start, params], queryFn: () => api.get<CardResp>(`/api/cards/${kind}/${start}`, params) })
  const d = q.data
  const [data, setData] = useState<Record<string, string>>({})
  const [grades, setGrades] = useState<Record<string, string>>({})
  useEffect(() => {
    if (d) {
      setData(Object.fromEntries(Object.entries(d.data).map(([k, v]) => [k, String(v)])))
      setGrades(d.trade_grades)
    }
  }, [d])
  if (!d) return <Loading />
  const set = (k: string, v: string) => setData((x) => ({ ...x, [k]: v }))
  const step = (n: number) => nav(`/cards/${kind}/${dayjs(d.start).add(n, kind === 'day' ? 'day' : 'week').format('YYYY-MM-DD')}`)
  const save = async () => {
    try {
      await api.put(`/api/cards/${kind}/${d.start}`, { data, trade_grades: grades })
      qc.invalidateQueries()
      toast('ok', 'Карточка сохранена')
    } catch (e) {
      toast('error', (e as Error).message)
    }
  }
  const remove = async () => {
    if (!confirm('Удалить карточку?')) return
    await api.del(`/api/cards/${kind}/${d.start}`)
    qc.invalidateQueries()
    nav('/cards')
  }
  const fields = kind === 'day' ? FIELDS_DAY : FIELDS_WEEK
  return (
    <>
      <div className="page-head">
        <Link to="/cards" className="icon-btn" aria-label="К карточкам"><ArrowLeft size={16} /></Link>
        <h1>{kind === 'day' ? 'Карточка дня' : 'Карточка недели'} · {d.label}</h1>
        <div className="row">
          <button className="icon-btn" onClick={() => step(-1)} aria-label="Раньше"><ChevronLeft size={16} /></button>
          <button className="icon-btn" onClick={() => step(1)} aria-label="Позже"><ChevronRight size={16} /></button>
        </div>
        <div className="actions">
          {d.exists && <button className="btn btn-danger" onClick={remove}><Trash2 size={15} /> Удалить</button>}
          <button className="btn btn-primary" onClick={save}><Save size={15} /> Сохранить</button>
        </div>
      </div>
      <div className="split">
        <div className="card">
          <div className="form-grid" style={{ gridTemplateColumns: 'repeat(2, minmax(0, 1fr))' }}>
            <div className="field"><label>Оценка процесса</label><GradeSeg value={data.process_grade} onChange={(v) => set('process_grade', v)} />
              <span className="help">насколько торговали по своим правилам, не по деньгам</span></div>
            <div className="field"><label>Качество возможностей</label><GradeSeg value={data.opportunity} onChange={(v) => set('opportunity', v)} />
              <span className="help">какой рынок дал день</span></div>
            {fields.map(([k, label, help]) => (
              <div key={k} className="field span-2"><label>{label}</label>
                <textarea rows={k === 'focus' || k === 'best_trade' ? 2 : 3} value={data[k] ?? ''} onChange={(e) => set(k, e.target.value)} />
                {help && <span className="help">{help}</span>}</div>
            ))}
          </div>
        </div>
        <div className="stack">
          <div className="card">
            <div className="card-head"><h3>Результат</h3><span className="hint">из сделок; можно изменить</span></div>
            <div className="kv">
              <span>Сделок</span><span>{d.trades.length}</span>
              <span>Итог по сделкам</span><span className={d.pnl_auto >= 0 ? 'pos' : 'neg'}>{money(d.pnl_auto, d.currency, { sign: true })} · {rMult(d.r_auto)}</span>
            </div>
            <div className="field" style={{ marginTop: 10 }}><label>P&L {kind === 'day' ? 'дня' : 'недели'} (если отличается)</label>
              <input inputMode="decimal" value={data.pnl ?? ''} placeholder={String(Math.round(d.pnl_auto * 100) / 100)} onChange={(e) => set('pnl', e.target.value)} /></div>
          </div>
          <div className="card">
            <div className="card-head"><h3>Оценка сделок</h3><span className="hint">исполнение рядом с результатом</span></div>
            {!d.trades.length ? <div className="muted small">Сделок в этот период нет.</div> : (
              <div className="stack" style={{ gap: 8 }}>
                {d.trades.map((t) => (
                  <div key={t.id} className="row" style={{ justifyContent: 'space-between' }}>
                    <div style={{ minWidth: 0 }}><Link to={`/trades/${t.id}`}>{t.label}</Link>
                      <div className="small muted">{t.setup ?? 'без сетапа'} · <span className={t.r >= 0 ? 'pos' : 'neg'}>{rMult(t.r)}</span></div></div>
                    <GradeSeg value={grades[String(t.id)]} onChange={(v) => setGrades((x) => ({ ...x, [String(t.id)]: v }))} />
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>
    </>
  )
}
