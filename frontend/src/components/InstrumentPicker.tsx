import { useQuery } from '@tanstack/react-query'
import { Search, Star } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { api } from '../api'
import { useToast } from '../store'
import type { Instrument } from '../types'
import { InstrumentLabel, InstrumentLogo } from './ui'

const TYPES = [
  { v: '', l: 'Все' },
  { v: 'stock', l: 'Акции' },
  { v: 'crypto', l: 'Крипто' },
  { v: 'forex', l: 'Форекс' },
  { v: 'futures', l: 'Фьючерсы' },
  { v: 'index', l: 'Индексы' },
  { v: 'fund', l: 'Фонды' },
  { v: 'bond', l: 'Облигации' },
]

const TYPE_RU: Record<string, string> = {
  stock: 'акция',
  crypto: 'крипто',
  spot: 'крипто',
  forex: 'форекс',
  futures: 'фьючерс',
  index: 'индекс',
  fund: 'фонд',
  bond: 'облигация',
  cfd: 'CFD',
  dr: 'расписка',
  swap: 'своп',
}

interface SearchResult {
  local: Instrument[]
  remote: Instrument[]
  error: string | null
}

function useDebounced<T>(v: T, delay: number): T {
  const [debounced, setDebounced] = useState(v)
  useEffect(() => {
    const timer = setTimeout(() => setDebounced(v), delay)
    return () => clearTimeout(timer)
  }, [v, delay])
  return debounced
}

/** Комбобокс выбора инструмента: локальный справочник + поиск TradingView. */
export default function InstrumentPicker({
  value,
  onChange,
  autoFocus,
}: {
  value: Instrument | null
  onChange: (i: Instrument) => void
  autoFocus?: boolean
}) {
  const toast = useToast()
  const [text, setText] = useState('')
  const [open, setOpen] = useState(false)
  const [type, setType] = useState('')
  const [highlighted, setHighlighted] = useState(0)
  const ref = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLInputElement>(null)
  const search = useDebounced(text, 250)
  const res = useQuery({
    queryKey: ['instr-search', search, type],
    queryFn: () =>
      api.get<SearchResult>('/api/instruments/search', { q: search, type: type || undefined }),
    enabled: open,
    staleTime: 60_000,
  })
  const items = [...(res.data?.local ?? []), ...(res.data?.remote ?? [])]

  useEffect(() => {
    if (!open) return
    const handler = (e: MouseEvent) => {
      if (!ref.current?.contains(e.target as Node)) setOpen(false)
    }
    document.addEventListener('mousedown', handler)
    return () => document.removeEventListener('mousedown', handler)
  }, [open])
  useEffect(() => setHighlighted(0), [search, type])

  const toggleFav = async (instrument: Instrument) => {
    if (!instrument.id) return
    await api.post(`/api/instruments/${instrument.id}/favorite`)
    res.refetch()
  }

  const pick = async (instrument: Instrument) => {
    try {
      const saved = instrument.id
        ? instrument
        : await api.post<Instrument>('/api/instruments', { ...instrument, source: 'tradingview' })
      onChange(saved)
      setOpen(false)
      setText('')
    } catch (err) {
      toast('error', (err as Error).message)
    }
  }

  const createManual = async () => {
    const sym = text.trim().toUpperCase()
    if (!sym) return
    const saved = await api.post<Instrument>('/api/instruments', { symbol: sym, source: 'manual' })
    onChange(saved)
    setOpen(false)
    setText('')
  }

  const localCount = res.data?.local.length ?? 0
  return (
    <div className="combo" ref={ref}>
      {!open && value ? (
        <button
          type="button"
          className="btn"
          style={{ width: '100%', height: 44, justifyContent: 'flex-start', textAlign: 'left' }}
          onClick={() => {
            setOpen(true)
            setTimeout(() => inputRef.current?.focus(), 0)
          }}
        >
          <InstrumentLabel instrument={value} />
        </button>
      ) : (
        <div className="input-suffix">
          <input
            ref={inputRef}
            autoFocus={autoFocus}
            value={text}
            placeholder="Тикер или название: SBER, BTCUSDT, EURUSD…"
            onFocus={() => setOpen(true)}
            onChange={(e) => {
              setText(e.target.value)
              setOpen(true)
            }}
            onKeyDown={(e) => {
              if (e.key === 'ArrowDown') {
                e.preventDefault()
                setHighlighted((h) => Math.min(h + 1, items.length - 1))
              }
              if (e.key === 'ArrowUp') {
                e.preventDefault()
                setHighlighted((h) => Math.max(h - 1, 0))
              }
              if (e.key === 'Enter') {
                e.preventDefault()
                if (items[highlighted]) pick(items[highlighted])
                else createManual()
              }
              if (e.key === 'Escape') setOpen(false)
            }}
          />
          <span>
            <Search size={14} />
          </span>
        </div>
      )}
      {open && (
        <div className="combo-pop" style={{ minWidth: 420 }}>
          <div className="row wrap" style={{ gap: 4, padding: 4 }}>
            {TYPES.map((t) => (
              <button
                type="button"
                key={t.v}
                className={`chip ${type === t.v ? 'on' : ''}`}
                onMouseDown={(e) => {
                  e.preventDefault()
                  setType(t.v)
                }}
              >
                {t.l}
              </button>
            ))}
            {res.isFetching && <div className="spinner" style={{ marginLeft: 'auto' }} />}
          </div>
          {localCount > 0 && (
            <div className="combo-group">
              {res.data?.local[0]?.favorite ? 'Избранное и мои инструменты' : 'Мои инструменты'}
            </div>
          )}
          {items.map((i, idx) => (
            <div key={`${i.id ?? 'r'}-${i.symbol}-${i.exchange}`}>
              {idx === localCount && (res.data?.remote.length ?? 0) > 0 && (
                <div className="combo-group">TradingView</div>
              )}
              <div
                className={`combo-item ${idx === highlighted ? 'hl' : ''}`}
                onMouseEnter={() => setHighlighted(idx)}
                onMouseDown={(e) => {
                  e.preventDefault()
                  pick(i)
                }}
              >
                <InstrumentLogo instrument={i} />
                <div style={{ minWidth: 0 }}>
                  <div>
                    <b>{i.symbol}</b> <span className="muted small">{i.exchange}</span>
                  </div>
                  <div
                    className="small muted"
                    style={{
                      overflow: 'hidden',
                      textOverflow: 'ellipsis',
                      whiteSpace: 'nowrap',
                      maxWidth: 260,
                    }}
                  >
                    {i.description}
                  </div>
                </div>
                <div className="meta">
                  {i.type && <span>{TYPE_RU[i.type] ?? i.type}</span>}
                  {i.currency && <span className="badge">{i.currency}</span>}
                  {i.id && (
                    <button
                      type="button"
                      className={`star ${i.favorite ? 'on' : ''}`}
                      title={i.favorite ? 'Убрать из избранного' : 'В избранное'}
                      onMouseDown={(e) => {
                        e.preventDefault()
                        e.stopPropagation()
                        toggleFav(i)
                      }}
                    >
                      <Star size={14} fill={i.favorite ? 'currentColor' : 'none'} />
                    </button>
                  )}
                </div>
              </div>
            </div>
          ))}
          {res.data?.error && (
            <div className="small muted" style={{ padding: 8 }}>
              {res.data.error} — доступны сохранённые инструменты.
            </div>
          )}
          {text.trim() && (
            <div
              className="combo-item"
              onMouseDown={(e) => {
                e.preventDefault()
                createManual()
              }}
            >
              <span className="muted">Добавить вручную:</span> <b>{text.trim().toUpperCase()}</b>
            </div>
          )}
          {!res.isFetching && items.length === 0 && !text && (
            <div className="small muted" style={{ padding: 8 }}>
              Начните вводить тикер
            </div>
          )}
        </div>
      )}
    </div>
  )
}
