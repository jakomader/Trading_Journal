import { useQuery, useQueryClient } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { ArrowLeft, Plus, Save, Trash2 } from 'lucide-react'
import InstrumentPicker from '../components/InstrumentPicker'
import { useEffect, useMemo, useState } from 'react'
import { useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { api } from '../api'
import Lightbox from '../components/Lightbox'
import RichEditor from '../components/RichEditor'
import {
  DirBadge,
  InstrumentLabel,
  Loading,
  PnlBadge,
  RBadge,
  Stat,
  TagInput,
} from '../components/ui'
import {
  BIAS_RU,
  fmtDate,
  fmtDateTime,
  fmtDuration,
  money,
  num,
  pct,
  rMult,
  STATUS_RU,
} from '../format'
import { useCurrentAccount, useSettings, useToast } from '../store'
import type {
  Bias,
  DictItem,
  GroupStats,
  Instrument,
  Note,
  NoteType,
  Summary,
  Trade,
} from '../types'

const PERIOD_KIND: Partial<Record<NoteType, 'day' | 'week' | 'month' | 'quarter'>> = {
  plan_day: 'day',
  plan_week: 'week',
  review_month: 'month',
  review_quarter: 'quarter',
}

function bounds(kind: 'day' | 'week' | 'month' | 'quarter', value: string): [string, string] {
  const x = dayjs(value)
  if (kind === 'day') return [x.format('YYYY-MM-DD'), x.format('YYYY-MM-DD')]
  if (kind === 'week') {
    const s = x.startOf('week')
    return [s.format('YYYY-MM-DD'), s.add(6, 'day').format('YYYY-MM-DD')]
  }
  if (kind === 'month')
    return [x.startOf('month').format('YYYY-MM-DD'), x.endOf('month').format('YYYY-MM-DD')]
  const qs = x.month(Math.floor(x.month() / 3) * 3).startOf('month')
  return [qs.format('YYYY-MM-DD'), qs.add(2, 'month').endOf('month').format('YYYY-MM-DD')]
}

function defaultTitle(type: NoteType, start: string): string {
  const x = dayjs(start)
  switch (type) {
    case 'plan_day':
      return `План на ${x.format('DD.MM.YYYY')}`
    case 'plan_week':
      return `План на неделю ${x.format('DD.MM')} – ${x.add(6, 'day').format('DD.MM.YYYY')}`
    case 'review_month': {
      const m = x.format('MMMM YYYY')
      return `Разбор: ${m[0].toUpperCase()}${m.slice(1)}`
    }
    case 'review_quarter':
      return `Разбор: Q${Math.floor(x.month() / 3) + 1} ${x.year()}`
    default:
      return 'Заметка'
  }
}

/** Автоматический блок разбора: метрики и сделки периода (по выбранному счёту). */
function PeriodBlock({
  from,
  to,
  linked,
  onLink,
}: {
  from: string
  to: string
  linked: number[]
  onLink: (ids: number[]) => void
}) {
  const acc = useCurrentAccount()
  const nav = useNavigate()
  const params = { account_id: acc?.id, date_from: from, date_to: to }
  const summary = useQuery({
    queryKey: ['summary', params],
    queryFn: () => api.get<Summary>('/api/stats/summary', params),
  })
  // Прошлый период такой же длины - для колонки «что улучшилось / ухудшилось»
  const len = dayjs(to).diff(dayjs(from), 'day') + 1
  const prevParams =
    len > 80
      ? {
          account_id: acc?.id,
          date_from: dayjs(from).subtract(3, 'month').format('YYYY-MM-DD'),
          date_to: dayjs(from).subtract(1, 'day').format('YYYY-MM-DD'),
        }
      : len > 20
        ? {
            account_id: acc?.id,
            date_from: dayjs(from).subtract(1, 'month').format('YYYY-MM-DD'),
            date_to: dayjs(from).subtract(1, 'day').format('YYYY-MM-DD'),
          }
        : {
            account_id: acc?.id,
            date_from: dayjs(from).subtract(len, 'day').format('YYYY-MM-DD'),
            date_to: dayjs(from).subtract(1, 'day').format('YYYY-MM-DD'),
          }
  const prev = useQuery({
    queryKey: ['summary', prevParams],
    queryFn: () => api.get<Summary>('/api/stats/summary', prevParams),
  })
  const byAcc = useQuery({
    queryKey: ['breakdown', 'account', params],
    enabled: !acc,
    queryFn: () => api.get<{ items: GroupStats[] }>('/api/stats/breakdown/account', params),
  })
  const trades = useQuery({
    queryKey: ['trades', params, 'asc'],
    queryFn: () =>
      api.get<{ items: Trade[]; currency: Summary['currency'] }>('/api/trades', {
        ...params,
        order: 'asc',
      }),
  })
  const [lightbox, setLightbox] = useState<{ item: number; image: number } | null>(null)
  const stats = summary.data
  const items = trades.data?.items ?? []
  if (!stats) return <Loading />
  const ccy = stats.currency
  return (
    <div className="card">
      <div className="card-head">
        <h3>Сделки и метрики периода</h3>
        <span className="hint">
          {fmtDate(from)} – {fmtDate(to)} · {acc ? acc.name : 'все счета'}
        </span>
        {items.length > 0 && (
          <div className="right">
            <button
              className="btn btn-sm"
              onClick={() => onLink([...new Set([...linked, ...items.map((t) => t.id)])])}
            >
              Связать все сделки
            </button>
          </div>
        )}
      </div>
      {stats.trades === 0 ? (
        <div className="muted">В этом периоде сделок нет</div>
      ) : (
        <>
          <div className="stats-grid" style={{ marginBottom: 12 }}>
            <Stat
              label="P&L"
              value={money(stats.total_pnl, ccy, { sign: true })}
              cls={stats.total_pnl >= 0 ? 'pos' : 'neg'}
              foot={pct(stats.total_return, 2, true)}
            />
            <Stat
              label="Сделок"
              value={stats.trades}
              foot={`${stats.wins} / ${stats.losses} / ${stats.breakeven}`}
            />
            <Stat label="Win rate" value={pct(stats.win_rate, 1)} />
            <Stat
              label="Средний R"
              value={rMult(stats.avg_r)}
              cls={stats.avg_r >= 0 ? 'pos' : 'neg'}
              foot={`сумма ${rMult(stats.total_r)}`}
            />
            <Stat
              label="Профит-фактор"
              value={stats.profit_factor === null ? '—' : num(stats.profit_factor, 2)}
            />
            <Stat label="Макс. просадка" value={pct(stats.max_drawdown)} cls="neg" />
            <Stat label="Соблюдение плана" value={pct(stats.plan_followed_pct, 0)} />
            <Stat
              label="Нарушения лимитов"
              value={stats.violations}
              cls={stats.violations ? 'neg' : ''}
              foot={`дней с превышением: ${stats.days_limit_exceeded}`}
            />
            <Stat label="Среднее время в позиции" value={fmtDuration(stats.avg_duration_min)} />
            <Stat
              label="Пропущено / открыто"
              value={`${stats.missed_trades} / ${stats.open_trades}`}
              foot={stats.missed_trades ? `упущено ${rMult(stats.missed_r)}` : undefined}
            />
          </div>
          {prev.data && prev.data.trades > 0 && (
            <div style={{ marginBottom: 12 }}>
              <div className="small muted" style={{ marginBottom: 6 }}>
                По сравнению с прошлым периодом ({fmtDate(prevParams.date_from)} –{' '}
                {fmtDate(prevParams.date_to)})
              </div>
              <div className="row wrap" style={{ gap: 8 }}>
                <Delta
                  label="P&L"
                  cur={stats.total_pnl}
                  prev={prev.data.total_pnl}
                  fmt={(v) => money(v, ccy, { sign: true })}
                />
                <Delta
                  label="Win rate"
                  cur={stats.win_rate}
                  prev={prev.data.win_rate}
                  fmt={(v) => pct(v, 1)}
                />
                <Delta label="Средний R" cur={stats.avg_r} prev={prev.data.avg_r} fmt={rMult} />
                <Delta
                  label="Сделок"
                  cur={stats.trades}
                  prev={prev.data.trades}
                  fmt={String}
                  neutral
                />
                <Delta
                  label="План"
                  cur={stats.plan_followed_pct}
                  prev={prev.data.plan_followed_pct}
                  fmt={(v) => pct(v, 0)}
                />
                <Delta
                  label="Просадка"
                  cur={stats.max_drawdown}
                  prev={prev.data.max_drawdown}
                  fmt={(v) => pct(v)}
                />
              </div>
            </div>
          )}
          {!acc && (byAcc.data?.items.length ?? 0) > 1 && (
            <div style={{ marginBottom: 12 }}>
              <div className="small muted" style={{ marginBottom: 6 }}>
                По счетам
              </div>
              <div className="row wrap" style={{ gap: 8 }}>
                {byAcc.data!.items.map((g) => (
                  <span key={String(g.key)} className="badge" style={{ padding: '6px 10px' }}>
                    {g.key}:{' '}
                    <b className={g.pnl >= 0 ? 'pos' : 'neg'} style={{ marginLeft: 4 }}>
                      {money(g.pnl, ccy, { sign: true })}
                    </b>
                    <span className="muted" style={{ marginLeft: 6 }}>
                      {g.trades} сд. · WR {pct(g.win_rate, 0)}
                    </span>
                  </span>
                ))}
              </div>
            </div>
          )}
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Дата</th>
                  <th>Инструмент</th>
                  <th>Позиция</th>
                  <th>Сетап</th>
                  <th className="r">P&L</th>
                  <th className="r">R</th>
                  <th>Комментарий</th>
                  <th>Скрины</th>
                  <th>Связь</th>
                </tr>
              </thead>
              <tbody>
                {items.map((t, i) => (
                  <tr
                    key={t.id}
                    className={`clickable ${t.calc?.violation ? 'violation' : ''}`}
                    onClick={() => nav(`/trades/${t.id}`)}
                  >
                    <td className="nowrap">{fmtDateTime(t.entry_at)}</td>
                    <td>
                      <InstrumentLabel instrument={t.instrument} />
                    </td>
                    <td>
                      <DirBadge direction={t.direction} />
                    </td>
                    <td className="small">{t.setup}</td>
                    <td className="r">
                      {t.calc ? (
                        <PnlBadge value={t.calc.net_base} ccy={ccy} />
                      ) : (
                        <span className="badge">{STATUS_RU[t.status]}</span>
                      )}
                    </td>
                    <td className="r">{t.calc ? <RBadge value={t.calc.r} /> : '—'}</td>
                    <td className="small muted" style={{ maxWidth: 260 }}>
                      {t.comment}
                    </td>
                    <td onClick={(e) => e.stopPropagation()}>
                      <div className="mini-thumbs">
                        {t.media
                          .filter((m) => m.url)
                          .slice(0, 2)
                          .map((m, k) => (
                            <img
                              key={m.id}
                              src={m.thumb_url!}
                              alt=""
                              onClick={() => setLightbox({ item: i, image: k })}
                            />
                          ))}
                      </div>
                    </td>
                    <td onClick={(e) => e.stopPropagation()}>
                      <input
                        type="checkbox"
                        checked={linked.includes(t.id)}
                        onChange={(e) =>
                          onLink(
                            e.target.checked ? [...linked, t.id] : linked.filter((x) => x !== t.id),
                          )
                        }
                        aria-label="Связать со заметкой"
                      />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
      {lightbox && (
        <Lightbox
          items={items.map((t) => ({ trade: t, media: t.media }))}
          start={lightbox}
          currency={ccy}
          onClose={() => setLightbox(null)}
          onOpenTrade={(id) => nav(`/trades/${id}`)}
        />
      )}
    </div>
  )
}

export default function NoteEditor() {
  const { id } = useParams()
  const noteId = id ? Number(id) : null
  const [searchParams] = useSearchParams()
  const nav = useNavigate()
  const queryClient = useQueryClient()
  const toast = useToast()
  const settings = useSettings()
  const note = useQuery({
    queryKey: ['note', noteId],
    queryFn: () => api.get<Note>(`/api/notes/${noteId}`),
    enabled: noteId !== null,
  })
  const templates = useQuery({
    queryKey: ['templates'],
    queryFn: () => api.get<Record<NoteType, string>>('/api/templates'),
  })
  const tags = useQuery({ queryKey: ['tags'], queryFn: () => api.get<DictItem[]>('/api/tags') })

  const initialType = (searchParams.get('type') as NoteType) || 'free'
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
  const [bias, setBias] = useState<Bias | null>(null)
  const [instrument, setInstrument] = useState<Instrument | null>(null)
  const [archived, setArchived] = useState(false)
  const [voidReason, setVoidReason] = useState('')

  useEffect(() => {
    if (note.data) {
      setType(note.data.type)
      setTitle(note.data.title)
      setTitleTouched(true)
      setHtml(note.data.content_html ?? '')
      setNoteTags(note.data.tags)
      setTradeIds(note.data.trade_ids)
      if (note.data.period_start) setPeriodDate(note.data.period_start)
      setBias(note.data.bias)
      setInstrument(note.data.instrument)
      setArchived(note.data.archived)
      setVoidReason(note.data.void_reason ?? '')
    }
  }, [note.data])

  const kind = PERIOD_KIND[type]
  const isPlan = type === 'plan_day' || type === 'plan_week'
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
    if (!title.trim()) {
      toast('warn', 'Введите заголовок')
      return
    }
    setSaving(true)
    try {
      const body = {
        type,
        title,
        period_start: kind ? from : null,
        period_end: kind ? to : null,
        content_html: html,
        tags: noteTags,
        trade_ids: tradeIds,
        bias: isPlan ? bias : null,
        instrument_id: isPlan ? (instrument?.id ?? null) : null,
        archived,
        void_reason: isPlan ? voidReason || null : null,
      }
      const saved =
        noteId === null
          ? await api.post<Note>('/api/notes', body)
          : await api.put<Note>(`/api/notes/${noteId}`, body)
      queryClient.invalidateQueries({ queryKey: ['notes'] })
      queryClient.invalidateQueries({ queryKey: ['note', saved.id] })
      toast('ok', 'Заметка сохранена')
      if (noteId === null) nav(`/notes/${saved.id}`, { replace: true })
    } catch (err) {
      toast('error', (err as Error).message)
    } finally {
      setSaving(false)
    }
  }

  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && (e.key === 's' || e.key === 'Enter')) {
        e.preventDefault()
        save()
      }
    }
    window.addEventListener('keydown', handler)
    return () => window.removeEventListener('keydown', handler)
  })

  const remove = async () => {
    if (!noteId || !confirm('Удалить заметку?')) return
    await api.del(`/api/notes/${noteId}`)
    queryClient.invalidateQueries({ queryKey: ['notes'] })
    nav('/notes')
  }

  if (noteId !== null && note.isLoading) return <Loading />
  const types = settings.data?.note_types ?? ({} as Record<NoteType, string>)
  return (
    <>
      <div className="page-head">
        <button className="icon-btn" onClick={() => nav('/notes')} aria-label="К заметкам">
          <ArrowLeft size={16} />
        </button>
        <input
          value={title}
          onChange={(e) => {
            setTitle(e.target.value)
            setTitleTouched(true)
          }}
          style={{
            font: '700 22px/1.1 var(--display)',
            maxWidth: 560,
            background: 'transparent',
            border: '1px solid transparent',
          }}
          aria-label="Заголовок"
        />
        <div className="actions">
          {noteId !== null && (
            <button className="btn btn-danger" onClick={remove}>
              <Trash2 size={15} /> Удалить
            </button>
          )}
          {noteId !== null && isPlan && (
            <button
              className="btn"
              onClick={() =>
                nav(
                  `/trades/new?note=${noteId}${instrument?.id ? `&instrument=${instrument.id}` : ''}`,
                )
              }
              title="Новая сделка, связанная с этим планом"
            >
              <Plus size={15} /> Создать сделку
            </button>
          )}
          <button className="btn btn-primary" onClick={save} disabled={saving}>
            <Save size={15} /> Сохранить <kbd>⌘S</kbd>
          </button>
        </div>
      </div>
      <div className="split">
        <div className="stack">
          <RichEditor
            value={html}
            onChange={(v) => {
              setHtml(v)
              setDirtyContent(true)
            }}
            noteId={noteId}
            onImageClick={setImg}
          />
          {kind && from && (
            <PeriodBlock from={from} to={to} linked={tradeIds} onLink={setTradeIds} />
          )}
        </div>
        <div className="stack">
          <div className="card stack">
            <div className="field">
              <label>Тип</label>
              <select value={type} onChange={(e) => setType(e.target.value as NoteType)}>
                {(Object.entries(types) as [NoteType, string][]).map(([k, v]) => (
                  <option key={k} value={k}>
                    {v}
                  </option>
                ))}
              </select>
              {noteId === null && !dirtyContent && (
                <span className="help">
                  Шаблон раздела подставлен автоматически (меняется в настройках)
                </span>
              )}
            </div>
            {kind && (
              <div className="field">
                <label>
                  {
                    {
                      day: 'День',
                      week: 'Неделя (любой день)',
                      month: 'Месяц (любой день)',
                      quarter: 'Квартал (любой день)',
                    }[kind]
                  }
                </label>
                <input
                  type="date"
                  value={periodDate}
                  onChange={(e) => setPeriodDate(e.target.value)}
                />
                <span className="help">
                  {fmtDate(from)} – {fmtDate(to)}
                </span>
              </div>
            )}
            {isPlan && (
              <>
                <div className="field">
                  <label>Настрой (narrative)</label>
                  <div className="seg">
                    {(Object.keys(BIAS_RU) as Bias[]).map((b) => (
                      <button
                        key={b}
                        className={
                          bias === b
                            ? `on ${b === 'bullish' ? 'pos' : b === 'bearish' ? 'neg' : ''}`
                            : ''
                        }
                        onClick={() => setBias(bias === b ? null : b)}
                      >
                        {BIAS_RU[b]}
                      </button>
                    ))}
                  </div>
                </div>
                <div className="field">
                  <label>Инструмент</label>
                  <InstrumentPicker value={instrument} onChange={setInstrument} />
                </div>
                <div className="field">
                  <label>Аннулирован</label>
                  <input
                    value={voidReason}
                    onChange={(e) => setVoidReason(e.target.value)}
                    placeholder="рынок пошёл против — почему (пусто — план в силе)"
                  />
                </div>
                {note.data?.plan && (
                  <div className="field">
                    <label>Сделки по плану</label>
                    <div className="kv">
                      <span>Закрыто</span>
                      <span>
                        {note.data.plan.closed.trades} ·{' '}
                        <b className={note.data.plan.closed.sum_r >= 0 ? 'pos' : 'neg'}>
                          {rMult(note.data.plan.closed.sum_r)}
                        </b>
                      </span>
                      {(note.data.plan.with.trades > 0 || note.data.plan.against.trades > 0) && (
                        <>
                          <span>По нарративу</span>
                          <span>
                            {note.data.plan.with.trades} ·{' '}
                            <span className={note.data.plan.with.sum_r >= 0 ? 'pos' : 'neg'}>
                              {rMult(note.data.plan.with.sum_r)}
                            </span>
                          </span>
                          <span>Против нарратива</span>
                          <span>
                            {note.data.plan.against.trades} ·{' '}
                            <span className={note.data.plan.against.sum_r >= 0 ? 'pos' : 'neg'}>
                              {rMult(note.data.plan.against.sum_r)}
                            </span>
                          </span>
                        </>
                      )}
                    </div>
                    <div className="stack" style={{ gap: 2, marginTop: 6 }}>
                      {note.data.plan.trades.map((t) => (
                        <a key={t.id} className="small" href={`/trades/${t.id}`}>
                          {t.label} · {t.direction === 'long' ? 'лонг' : 'шорт'}
                          {t.r !== null ? (
                            <span className={t.r >= 0 ? ' pos' : ' neg'}> {rMult(t.r)}</span>
                          ) : (
                            <span className="muted">
                              {' '}
                              · {t.status === 'open' ? 'открыта' : 'пропущена'}
                            </span>
                          )}
                          {t.side && (
                            <span className="muted">
                              {' '}
                              · {t.side === 'with' ? 'по плану' : 'против'}
                            </span>
                          )}
                        </a>
                      ))}
                    </div>
                    <span className="help">
                      Стоило ли следовать плану: итог сделок, взятых по нарративу, против взятых
                      вопреки ему.
                    </span>
                  </div>
                )}
              </>
            )}
            <div className="field">
              <label>Теги</label>
              <TagInput
                value={noteTags}
                onChange={setNoteTags}
                suggestions={(tags.data ?? []).map((t) => t.name)}
              />
            </div>
            <div className="field">
              <label>Связанные сделки</label>
              <div className="small muted">
                {tradeIds.length ? `${tradeIds.length} шт.` : 'нет'}{' '}
                {kind ? '— отметьте в таблице периода' : ''}
              </div>
            </div>
            <label className="row small">
              <input
                type="checkbox"
                checked={archived}
                onChange={(e) => setArchived(e.target.checked)}
              />{' '}
              В архиве
            </label>
            {note.data && note.data.popularity > 0 && (
              <div className="small muted">
                Используется в {note.data.popularity} сделках · последняя{' '}
                {fmtDate(note.data.last_used)}
              </div>
            )}
            {note.data && (
              <div className="small muted">
                Создано {fmtDateTime(note.data.created_at)} · изменено{' '}
                {fmtDateTime(note.data.updated_at)}
              </div>
            )}
          </div>
        </div>
      </div>
      {img && (
        <Lightbox
          items={[
            {
              title,
              media: [
                {
                  id: 0,
                  trade_id: null,
                  note_id: noteId,
                  kind: 'note',
                  caption: null,
                  position: 0,
                  url: img,
                  thumb_url: img,
                  width: null,
                  height: null,
                  source_url: null,
                  link_only: false,
                },
              ],
            },
          ]}
          start={{ item: 0, image: 0 }}
          onClose={() => setImg(null)}
        />
      )}
    </>
  )
}

function Delta({
  label,
  cur,
  prev,
  fmt,
  neutral,
}: {
  label: string
  cur: number
  prev: number
  fmt: (v: number) => string
  neutral?: boolean
}) {
  const diff = cur - prev
  const better = neutral ? null : diff > 1e-9 ? true : diff < -1e-9 ? false : null
  return (
    <span className="badge" style={{ padding: '6px 10px' }} title={`было ${fmt(prev)}`}>
      {label}: <b style={{ marginLeft: 4 }}>{fmt(cur)}</b>
      <span
        className={better === null ? 'muted' : better ? 'pos' : 'neg'}
        style={{ marginLeft: 6 }}
      >
        {diff > 0 ? '▲' : diff < 0 ? '▼' : '='} {fmt(Math.abs(diff))}
      </span>
    </span>
  )
}
