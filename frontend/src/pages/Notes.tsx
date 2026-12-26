import { useQuery } from '@tanstack/react-query'
import { Plus, Search } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { api } from '../api'
import { Empty, Loading, useClickAway } from '../components/ui'
import { BIAS_RU, DIRECTION_RU, fmtDate, fmtDateTime } from '../format'
import dayjs from 'dayjs'
import { useSettings } from '../store'
import type { AccountBrief, DictItem, Note, NoteType } from '../types'

interface SearchResp {
  notes: (Note & { snippet: string })[]
  trades: {
    id: number
    entry_at: string
    instrument: string
    account: AccountBrief
    direction: 'long' | 'short'
    snippet: string
    tags: string[]
  }[]
}

function Highlight({ text, searchText }: { text: string; searchText: string }) {
  if (!searchText) return <>{text}</>
  const start = text.toLowerCase().indexOf(searchText.toLowerCase())
  if (start < 0) return <>{text}</>
  return (
    <>
      {text.slice(0, start)}
      <mark style={{ background: 'var(--warn-soft)', color: 'var(--text)' }}>
        {text.slice(start, start + searchText.length)}
      </mark>
      {text.slice(start + searchText.length)}
    </>
  )
}

/** Одна кнопка вместо кнопки на каждый вид заметки. */
function NewNote({ types }: { types: Record<NoteType, string> }) {
  const nav = useNavigate()
  const [open, setOpen] = useState(false)
  const ref = useRef<HTMLDivElement>(null)
  const close = useCallback(() => setOpen(false), [])
  useClickAway(ref, open, close)
  return (
    <div className="acc-switch" ref={ref}>
      <button className="btn" onClick={() => setOpen(!open)} aria-expanded={open}>
        <Plus size={16} /> Заметка
      </button>
      {open && (
        <div className="acc-pop pop">
          {(Object.entries(types) as [NoteType, string][]).map(([k, v]) => (
            <button key={k} className="pop-item" onClick={() => nav(`/notes/new?type=${k}`)}>
              {v}
            </button>
          ))}
        </div>
      )}
    </div>
  )
}

export default function Notes() {
  const nav = useNavigate()
  const [searchParams, setSearchParams] = useSearchParams()
  const settings = useSettings()
  const [type, setType] = useState<string>(searchParams.get('type') ?? '')
  const [tag, setTag] = useState('')
  const [searchText, setSearchText] = useState(searchParams.get('q') ?? '')
  const [archived, setArchived] = useState(false)
  const [sort, setSort] = useState<'date' | 'popularity'>('date')
  const searchRef = useRef<HTMLInputElement>(null)
  const tags = useQuery({ queryKey: ['tags'], queryFn: () => api.get<DictItem[]>('/api/tags') })
  const notes = useQuery({
    queryKey: ['notes', type, tag, archived, sort],
    queryFn: () => api.get<Note[]>('/api/notes', { type, tag, archived, sort }),
  })
  const search = useQuery({
    queryKey: ['search', searchText, tag],
    queryFn: () => api.get<SearchResp>('/api/search', { q: searchText, tag }),
    enabled: searchText.trim().length >= 2,
  })

  useEffect(() => {
    if (searchParams.get('search')) {
      searchRef.current?.focus()
      setSearchParams({}, { replace: true })
    }
  }, [searchParams, setSearchParams])

  const types = settings.data?.note_types ?? ({} as Record<NoteType, string>)
  return (
    <>
      <div className="page-head">
        <h1>Заметки и разборы</h1>
        <div className="actions">
          <NewNote types={types} />
        </div>
      </div>
      <div className="filters">
        <div className="input-suffix" style={{ width: 380 }}>
          <input
            ref={searchRef}
            value={searchText}
            onChange={(e) => setSearchText(e.target.value)}
            placeholder="Поиск по заметкам и комментариям сделок…"
          />
          <span>
            <Search size={14} />
          </span>
        </div>
        <div className="seg">
          <button className={!type ? 'on' : ''} onClick={() => setType('')}>
            Все
          </button>
          {(Object.entries(types) as [NoteType, string][]).map(([k, v]) => (
            <button key={k} className={type === k ? 'on' : ''} onClick={() => setType(k)}>
              {v.replace('Торговый план на ', 'План: ')}
            </button>
          ))}
        </div>
        <select
          value={tag}
          onChange={(e) => setTag(e.target.value)}
          style={{ width: 180, minHeight: 32, padding: '4px 28px 4px 10px' }}
          aria-label="Тег"
        >
          <option value="">Все теги</option>
          {(tags.data ?? []).map((t) => (
            <option key={t.id} value={t.name}>
              #{t.name}
            </option>
          ))}
        </select>
        <select
          value={sort}
          onChange={(e) => setSort(e.target.value as 'date')}
          style={{ width: 190, minHeight: 32, padding: '4px 28px 4px 10px' }}
          aria-label="Сортировка"
        >
          <option value="date">Сначала новые</option>
          <option value="popularity">По популярности</option>
        </select>
        <button className={`chip ${archived ? 'on' : ''}`} onClick={() => setArchived(!archived)}>
          Архив
        </button>
      </div>

      {searchText.trim().length >= 2 ? (
        !search.data ? (
          <Loading />
        ) : (
          <div className="grid grid-2">
            <div className="card">
              <div className="card-head">
                <h3>Заметки</h3>
                <span className="hint">{search.data.notes.length}</span>
              </div>
              {search.data.notes.length === 0 && <div className="muted">Ничего не найдено</div>}
              {search.data.notes.map((n) => (
                <div
                  key={n.id}
                  style={{
                    padding: '10px 0',
                    borderBottom: '1px solid var(--border)',
                    cursor: 'pointer',
                  }}
                  onClick={() => nav(`/notes/${n.id}`)}
                >
                  <div className="row">
                    <b>{n.title}</b>
                    <span className="badge">{n.type_name}</span>
                  </div>
                  <div className="small muted">
                    <Highlight text={n.snippet} searchText={searchText} />
                  </div>
                </div>
              ))}
            </div>
            <div className="card">
              <div className="card-head">
                <h3>Комментарии сделок</h3>
                <span className="hint">{search.data.trades.length}</span>
              </div>
              {search.data.trades.length === 0 && <div className="muted">Ничего не найдено</div>}
              {search.data.trades.map((t) => (
                <div
                  key={t.id}
                  style={{
                    padding: '10px 0',
                    borderBottom: '1px solid var(--border)',
                    cursor: 'pointer',
                  }}
                  onClick={() => nav(`/trades/${t.id}`)}
                >
                  <div className="row">
                    <b>{t.instrument}</b>
                    <span className="muted small">
                      {DIRECTION_RU[t.direction]} · {fmtDateTime(t.entry_at)} · {t.account.name}
                    </span>
                  </div>
                  <div className="small muted">
                    <Highlight text={t.snippet} searchText={searchText} />
                  </div>
                </div>
              ))}
            </div>
          </div>
        )
      ) : !notes.data ? (
        <Loading />
      ) : notes.data.length === 0 ? (
        <Empty>Заметок пока нет. Начните с торгового плана на день или разбора месяца.</Empty>
      ) : (
        <div className="grid grid-3">
          {notes.data.map((n) => (
            <div
              key={n.id}
              className="card"
              style={{ cursor: 'pointer' }}
              onClick={() => nav(`/notes/${n.id}`)}
            >
              <div className="row wrap" style={{ marginBottom: 6 }}>
                <span className="badge badge-blue">{n.type_name}</span>
                {n.bias && (
                  <span
                    className={`badge ${n.bias === 'bullish' ? 'badge-pos' : n.bias === 'bearish' ? 'badge-neg' : ''}`}
                  >
                    {BIAS_RU[n.bias]}
                  </span>
                )}
                {n.instrument && <span className="badge">{n.instrument.symbol}</span>}
                {n.period_start && (
                  <span className="small muted">
                    {fmtDate(n.period_start)}
                    {n.period_end && n.period_end !== n.period_start
                      ? ` – ${fmtDate(n.period_end)}`
                      : ''}
                  </span>
                )}
              </div>
              <h3>{n.title}</h3>
              <p
                className="small muted"
                style={{
                  margin: '6px 0',
                  display: '-webkit-box',
                  WebkitLineClamp: 3,
                  WebkitBoxOrient: 'vertical',
                  overflow: 'hidden',
                }}
              >
                {n.excerpt}
              </p>
              <div className="row wrap">
                {n.tags.map((t) => (
                  <span key={t} className="badge badge-blue">
                    #{t}
                  </span>
                ))}
                {n.popularity > 0 && (
                  <span className="small muted" title="Сколько сделок ссылается на заметку">
                    ★ {n.popularity}
                  </span>
                )}
                {n.last_used && (
                  <span
                    className="small"
                    title="Последнее использование в сделке"
                    style={{
                      color:
                        dayjs().diff(dayjs(n.last_used), 'day') > 30
                          ? 'var(--warn)'
                          : 'var(--muted)',
                    }}
                  >
                    исп. {fmtDate(n.last_used)}
                  </span>
                )}
                <span className="small muted" style={{ marginLeft: 'auto' }}>
                  изм. {fmtDate(n.updated_at)}
                </span>
              </div>
            </div>
          ))}
        </div>
      )}
    </>
  )
}
