import { useQuery, useQueryClient } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { ArrowLeft, Save, Trash2 } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { api } from '../api'
import Lightbox from '../components/Lightbox'
import RichEditor from '../components/RichEditor'
import { DirBadge, InstrumentLabel, Loading, PnlBadge, RBadge, Stat, TagInput } from '../components/ui'
import { fmtDate, fmtDateTime, money, num, pct, rMult } from '../format'
import { useCurrentAccount, useSettings, useToast } from '../store'
import type { DictItem, Note, NoteType, Summary, Trade } from '../types'

const PERIOD_KIND: Partial<Record<NoteType, 'day' | 'week' | 'month' | 'quarter'>> = {
  plan_day: 'day', plan_week: 'week', review_month: 'month', review_quarter: 'quarter',
}

function bounds(kind: 'day' | 'week' | 'month' | 'quarter', d: string): [string, string] {
  const x = dayjs(d)
  if (kind === 'day') return [x.format('YYYY-MM-DD'), x.format('YYYY-MM-DD')]
  if (kind === 'week') { const s = x.startOf('week'); return [s.format('YYYY-MM-DD'), s.add(6, 'day').format('YYYY-MM-DD')] }
  if (kind === 'month') return [x.startOf('month').format('YYYY-MM-DD'), x.endOf('month').format('YYYY-MM-DD')]
  const qs = x.month(Math.floor(x.month() / 3) * 3).startOf('month')
  return [qs.format('YYYY-MM-DD'), qs.add(2, 'month').endOf('month').format('YYYY-MM-DD')]
}

function defaultTitle(type: NoteType, start: string): string {
  const x = dayjs(start)
  switch (type) {
    case 'plan_day': return `План на ${x.format('DD.MM.YYYY')}`
    case 'plan_week': return `План на неделю ${x.format('DD.MM')} – ${x.add(6, 'day').format('DD.MM.YYYY')}`
    case 'review_month': { const m = x.format('MMMM YYYY'); return `Разбор: ${m[0].toUpperCase()}${m.slice(1)}` }
    case 'review_quarter': return `Разбор: Q${Math.floor(x.month() / 3) + 1} ${x.year()}`
    default: return 'Заметка'
  }
}

/** Автоматический блок разбора: метрики и сделки периода (по выбранному счёту). */
function PeriodBlock({ from, to, linked, onLink }: { from: string; to: string; linked: number[]; onLink: (ids: number[]) => void }) {
  const acc = useCurrentAccount()
  const nav = useNavigate()
  const params = { account_id: acc?.id, date_from: from, date_to: to }
  const summary = useQuery({ queryKey: ['summary', params], queryFn: () => api.get<Summary>('/api/stats/summary', params) })
  const trades = useQuery({ queryKey: ['trades', params, 'asc'], queryFn: () => api.get<{ items: Trade[]; currency: Summary['currency'] }>('/api/trades', { ...params, order: 'asc' }) })
  const [lb, setLb] = useState<{ item: number; image: number } | null>(null)
  const s = summary.data
  const items = trades.data?.items ?? []
  if (!s) return <Loading />
  const ccy = s.currency
  return (
    <div className="card">
      <div className="card-head">
        <h3>Сделки и метрики периода</h3>
        <span className="hint">{fmtDate(from)} – {fmtDate(to)} · {acc ? acc.name : 'все счета'}</span>
        {items.length > 0 && (
          <div className="right">
            <button className="btn btn-sm" onClick={() => onLink([...new Set([...linked, ...items.map((t) => t.id)])])}>Связать все сделки</button>
          </div>
        )}
      </div>
      {s.trades === 0 ? <div className="muted">В этом периоде сделок нет</div> : (
        <>
          <div className="stats-grid" style={{ marginBottom: 12 }}>
            <Stat label="P&L" value={money(s.total_pnl, ccy, { sign: true })} cls={s.total_pnl >= 0 ? 'pos' : 'neg'} foot={pct(s.total_return, 2, true)} />
            <Stat label="Сделок" value={s.trades} foot={`${s.wins} / ${s.losses} / ${s.breakeven}`} />
            <Stat label="Win rate" value={pct(s.win_rate, 1)} />
            <Stat label="Средний R" value={rMult(s.avg_r)} cls={s.avg_r >= 0 ? 'pos' : 'neg'} foot={`сумма ${rMult(s.total_r)}`} />
            <Stat label="Профит-фактор" value={s.profit_factor === null ? '—' : num(s.profit_factor, 2)} />
            <Stat label="Макс. просадка" value={pct(s.max_drawdown)} cls="neg" />
            <Stat label="Соблюдение плана" value={pct(s.plan_followed_pct, 0)} />
            <Stat label="Нарушения лимитов" value={s.violations} cls={s.violations ? 'neg' : ''} foot={`дней с превышением: ${s.days_limit_exceeded}`} />
          </div>
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Дата</th><th>Инструмент</th><th>Позиция</th><th>Сетап</th><th className="r">P&L</th><th className="r">R</th><th>Комментарий</th><th>Скрины</th><th>Связь</th></tr></thead>
              <tbody>
                {items.map((t, i) => (
                  <tr key={t.id} className={`clickable ${t.calc?.violation ? 'violation' : ''}`} onClick={() => nav(`/trades/${t.id}`)}>
                    <td className="nowrap">{fmtDateTime(t.entry_at)}</td>
                    <td><InstrumentLabel i={t.instrument} /></td>
                    <td><DirBadge d={t.direction} /></td>
                    <td className="small">{t.setup}</td>
                    <td className="r"><PnlBadge v={t.calc!.net_base} ccy={ccy} /></td>
                    <td className="r"><RBadge v={t.calc!.r} /></td>
                    <td className="small muted" style={{ maxWidth: 260 }}>{t.comment}</td>
                    <td onClick={(e) => e.stopPropagation()}>
                      <div className="mini-thumbs">{t.media.filter((m) => m.url).slice(0, 2).map((m, k) => <img key={m.id} src={m.thumb_url!} alt="" onClick={() => setLb({ item: i, image: k })} />)}</div>
                    </td>
                    <td onClick={(e) => e.stopPropagation()}>
                      <input type="checkbox" checked={linked.includes(t.id)} onChange={(e) => onLink(e.target.checked ? [...linked, t.id] : linked.filter((x) => x !== t.id))} aria-label="Связать со заметкой" />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
      {lb && <Lightbox items={items.map((t) => ({ trade: t, media: t.media }))} start={lb} currency={ccy} onClose={() => setLb(null)} onOpenTrade={(id) => nav(`/trades/${id}`)} />}
    </div>
  )
}

export default function NoteEditor() {
  const { id } = useParams()
  const noteId = id ? Number(id) : null
  const [sp] = useSearchParams()
  const nav = useNavigate()
  const qc = useQueryClient()
  const toast = useToast()
  const settings = useSettings()
  const note = useQuery({ queryKey: ['note', noteId], queryFn: () => api.get<Note>(`/api/notes/${noteId}`), enabled: noteId !== null })
  const templates = useQuery({ queryKey: ['templates'], queryFn: () => api.get<Record<NoteType, string>>('/api/templates') })
  const tags = useQuery({ queryKey: ['tags'], queryFn: () => api.get<DictItem[]>('/api/tags') })

  const initialType = (sp.get('type') as NoteType) || 'free'
  const [type, setType] = useState<NoteType>(initialType)
  const [periodDate, setPeriodDate] = useState(dayjs().format('YYYY-MM-DD'))
  const [title, setTitle] = useState('')
  const [titleTouched, setTitleTouched] = useState(false)
  const [html, setHtml] = useState('')
  const [dirtyContent, setDirtyContent] = useState(false)
  const [noteTags, setNoteTags] = useState<string[]>([])
  const [tradeIds, setTradeIds] = useState<number[]>([])
  const [saving, setSaving] = useState(false)
  const [img, setImg] = useState<string | null>(null)

  useEffect(() => {
    if (note.data) {
      setType(note.data.type)
      setTitle(note.data.title)
      setTitleTouched(true)
      setHtml(note.data.content_html ?? '')
      setNoteTags(note.data.tags)
      setTradeIds(note.data.trade_ids)
      if (note.data.period_start) setPeriodDate(note.data.period_start)
    }
  }, [note.data])

  const kind = PERIOD_KIND[type]
  const [from, to] = useMemo(() => (kind ? bounds(kind, periodDate) : ['', '']), [kind, periodDate])

  // Новая заметка: шаблон по типу и автоматический заголовок
  useEffect(() => {
    if (noteId !== null || !templates.data || dirtyContent) return
    setHtml(templates.data[type] ?? '')
  }, [type, templates.data, noteId, dirtyContent])
  useEffect(() => {
    if (noteId === null && !titleTouched) setTitle(defaultTitle(type, from || periodDate))
  }, [type, from, periodDate, noteId, titleTouched])

  const save = async () => {
    if (!title.trim()) { toast('warn', 'Введите заголовок'); return }
    setSaving(true)
    try {
      const body = { type, title, period_start: kind ? from : null, period_end: kind ? to : null, content_html: html, tags: noteTags, trade_ids: tradeIds }
      const saved = noteId === null ? await api.post<Note>('/api/notes', body) : await api.put<Note>(`/api/notes/${noteId}`, body)
      qc.invalidateQueries({ queryKey: ['notes'] })
      qc.invalidateQueries({ queryKey: ['note', saved.id] })
      toast('ok', 'Заметка сохранена')
      if (noteId === null) nav(`/notes/${saved.id}`, { replace: true })
    } catch (e) {
      toast('error', (e as Error).message)
    } finally {
      setSaving(false)
    }
  }

  useEffect(() => {
    const h = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && (e.key === 's' || e.key === 'Enter')) { e.preventDefault(); save() }
    }
    window.addEventListener('keydown', h)
    return () => window.removeEventListener('keydown', h)
  })

  const remove = async () => {
    if (!noteId || !confirm('Удалить заметку?')) return
    await api.del(`/api/notes/${noteId}`)
    qc.invalidateQueries({ queryKey: ['notes'] })
    nav('/notes')
  }

  if (noteId !== null && note.isLoading) return <Loading />
  const types = settings.data?.note_types ?? ({} as Record<NoteType, string>)
  return (
    <>
      <div className="page-head">
        <button className="icon-btn" onClick={() => nav('/notes')} aria-label="К заметкам"><ArrowLeft size={16} /></button>
        <input value={title} onChange={(e) => { setTitle(e.target.value); setTitleTouched(true) }}
          style={{ fontSize: 20, fontWeight: 800, maxWidth: 560, background: 'transparent', border: '1px solid transparent' }} aria-label="Заголовок" />
        <div className="actions">
          {noteId !== null && <button className="btn btn-danger" onClick={remove}><Trash2 size={15} /> Удалить</button>}
          <button className="btn btn-primary" onClick={save} disabled={saving}><Save size={15} /> Сохранить <kbd style={{ color: '#dbe5ff' }}>⌘S</kbd></button>
        </div>
      </div>
      <div className="split">
        <div className="stack">
          <RichEditor value={html} onChange={(v) => { setHtml(v); setDirtyContent(true) }} noteId={noteId} onImageClick={setImg} />
          {kind && from && <PeriodBlock from={from} to={to} linked={tradeIds} onLink={setTradeIds} />}
        </div>
        <div className="stack">
          <div className="card stack">
            <div className="field">
              <label>Тип</label>
              <select value={type} onChange={(e) => setType(e.target.value as NoteType)}>
                {(Object.entries(types) as [NoteType, string][]).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
              </select>
              {noteId === null && !dirtyContent && <span className="help">Шаблон раздела подставлен автоматически (меняется в настройках)</span>}
            </div>
            {kind && (
              <div className="field">
                <label>{{ day: 'День', week: 'Неделя (любой день)', month: 'Месяц (любой день)', quarter: 'Квартал (любой день)' }[kind]}</label>
                <input type="date" value={periodDate} onChange={(e) => setPeriodDate(e.target.value)} />
                <span className="help">{fmtDate(from)} – {fmtDate(to)}</span>
              </div>
            )}
            <div className="field">
              <label>Теги</label>
              <TagInput value={noteTags} onChange={setNoteTags} suggestions={(tags.data ?? []).map((t) => t.name)} />
            </div>
            <div className="field">
              <label>Связанные сделки</label>
              <div className="small muted">{tradeIds.length ? `${tradeIds.length} шт.` : 'нет'} {kind ? '— отметьте в таблице периода' : ''}</div>
            </div>
            {note.data && <div className="small muted">Создано {fmtDateTime(note.data.created_at)} · изменено {fmtDateTime(note.data.updated_at)}</div>}
          </div>
        </div>
      </div>
      {img && <Lightbox items={[{ title, media: [{ id: 0, trade_id: null, note_id: noteId, kind: 'note', caption: null, position: 0, url: img, thumb_url: img, width: null, height: null, source_url: null, link_only: false }] }]} start={{ item: 0, image: 0 }} onClose={() => setImg(null)} />}
    </>
  )
}
