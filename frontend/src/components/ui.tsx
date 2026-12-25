import { X } from 'lucide-react'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { money, pct, rMult } from '../format'
import type { Currency, Grade, Instrument, LimitState, Outcome } from '../types'

export function Stat({ label, value, foot, cls, big, title }: {
  label: ReactNode; value: ReactNode; foot?: ReactNode; cls?: string; big?: boolean; title?: string
}) {
  return (
    <div className={`stat${big ? ' big' : ''}`} title={title}>
      <div className="label">{label}</div>
      <div className={`value ${cls ?? ''}`}>{value}</div>
      {foot && <div className="foot">{foot}</div>}
    </div>
  )
}

export function PnlBadge({ v, ccy }: { v: number; ccy: Currency }) {
  return <span className={`badge ${v > 0 ? 'badge-pos' : v < 0 ? 'badge-neg' : ''}`}>{money(v, ccy, { sign: true })}</span>
}

export function RBadge({ v }: { v: number }) {
  return <span className={`badge num ${v > 0 ? 'badge-pos' : v < 0 ? 'badge-neg' : ''}`}>{v > 0 ? '↗' : v < 0 ? '↘' : '→'} {rMult(v)}</span>
}

export function RetBadge({ v }: { v: number }) {
  return <span className={`badge num ${v > 0 ? 'badge-pos' : v < 0 ? 'badge-neg' : ''}`}>{pct(v, 2, true)}</span>
}

export function DirBadge({ d }: { d: 'long' | 'short' }) {
  return <span className={`dir ${d}`}>{d === 'long' ? '↗ Лонг' : '↘ Шорт'}</span>
}

export function GradeBadge({ g }: { g: Grade | null }) {
  if (!g) return <span className="muted">—</span>
  return <span className={`badge grade grade-${g.replace('+', 'p')}`}>{g}</span>
}

export function OutcomeBadge({ o }: { o: Outcome }) {
  return <span className={`badge ${o === 'win' ? 'badge-pos' : o === 'loss' ? 'badge-neg' : ''}`}>{o === 'win' ? 'Прибыль' : o === 'loss' ? 'Убыток' : 'БУ'}</span>
}

/** Сообщения о лимитах приходят с сервера со значком в начале; состояние уже показано цветом и рамкой. */
export const plainStatus = (s: string) => s.replace(/^[^\p{L}\d]+/u, '')

export function LimitBadge({ s }: { s: LimitState | null | undefined }) {
  if (!s) return <span className="muted">—</span>
  const text = s === 'stop' ? 'Превышен — стоп' : s === 'near' ? 'Близко к лимиту' : 'В норме'
  return <span className={`badge ${s === 'stop' ? 'badge-neg' : s === 'near' ? 'badge-warn' : 'badge-pos'}`}>{text}</span>
}

export function InstrumentLabel({ i, sub }: { i: Instrument | null; sub?: ReactNode }) {
  if (!i) return <span className="muted">—</span>
  return (
    <div className="inst">
      <InstrumentLogo i={i} />
      <div style={{ minWidth: 0 }}>
        <div className="sym">{i.symbol}</div>
        <div className="desc">{sub ?? [i.exchange, i.description].filter(Boolean).join(' · ')}</div>
      </div>
    </div>
  )
}

export function InstrumentLogo({ i, size = 26 }: { i: Pick<Instrument, 'symbol' | 'logo_url'>; size?: number }) {
  const [failed, setFailed] = useState(false)
  return (
    <span className="logo" style={{ width: size, height: size }}>
      {i.logo_url && !failed ? <img src={i.logo_url} alt="" loading="lazy" onError={() => setFailed(true)} /> : i.symbol.slice(0, 2)}
    </span>
  )
}

export function Modal({ title, onClose, children, wide }: { title: ReactNode; onClose: () => void; children: ReactNode; wide?: boolean }) {
  useEffect(() => {
    const h = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', h)
    return () => window.removeEventListener('keydown', h)
  }, [onClose])
  return (
    <div className="modal-bg" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className={`modal${wide ? ' wide' : ''}`} role="dialog" aria-modal="true">
        <div className="modal-head">
          <h2>{title}</h2>
          <button className="icon-btn" onClick={onClose} aria-label="Закрыть"><X size={16} /></button>
        </div>
        {children}
      </div>
    </div>
  )
}

export function TagInput({ value, onChange, suggestions = [], placeholder = 'Добавить тег…' }: {
  value: string[]; onChange: (v: string[]) => void; suggestions?: string[]; placeholder?: string
}) {
  const [text, setText] = useState('')
  const [open, setOpen] = useState(false)
  const add = (t: string) => {
    const v = t.trim()
    if (v && !value.some((x) => x.toLowerCase() === v.toLowerCase())) onChange([...value, v])
    setText('')
  }
  const sugg = suggestions.filter((s) => !value.includes(s) && s.toLowerCase().includes(text.toLowerCase())).slice(0, 8)
  return (
    <div className="combo">
      <div className="tags-input">
        {value.map((t) => (
          <span key={t} className="tag-chip">
            #{t}
            <button type="button" onClick={() => onChange(value.filter((x) => x !== t))} aria-label={`Удалить ${t}`}><X size={12} /></button>
          </span>
        ))}
        <input
          value={text}
          placeholder={value.length ? '' : placeholder}
          onChange={(e) => { setText(e.target.value); setOpen(true) }}
          onFocus={() => setOpen(true)}
          onBlur={() => setTimeout(() => setOpen(false), 150)}
          onKeyDown={(e) => {
            if ((e.key === 'Enter' || e.key === ',') && text.trim()) { e.preventDefault(); add(text) }
            if (e.key === 'Backspace' && !text && value.length) onChange(value.slice(0, -1))
          }}
        />
      </div>
      {open && sugg.length > 0 && (
        <div className="combo-pop">
          {sugg.map((s) => (
            <div key={s} className="combo-item" onMouseDown={(e) => { e.preventDefault(); add(s) }}>#{s}</div>
          ))}
        </div>
      )}
    </div>
  )
}

/** Выпадающий мультивыбор для фильтров. */
export function MultiSelect({ label, options, value, onChange }: {
  label: string; options: { value: string; label: ReactNode }[]; value: string[]; onChange: (v: string[]) => void
}) {
  const [open, setOpen] = useState(false)
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!open) return
    const h = (e: MouseEvent) => { if (!ref.current?.contains(e.target as Node)) setOpen(false) }
    document.addEventListener('mousedown', h)
    return () => document.removeEventListener('mousedown', h)
  }, [open])
  return (
    <div className="ms" ref={ref}>
      <button className={`chip ${value.length ? 'on' : ''}`} onClick={() => setOpen((o) => !o)}>
        {label}{value.length ? `: ${value.length}` : ''}
      </button>
      {open && (
        <div className="ms-pop">
          {options.length === 0 && <div className="muted small" style={{ padding: 8 }}>Нет вариантов</div>}
          {options.map((o) => (
            <label key={o.value}>
              <input type="checkbox" checked={value.includes(o.value)}
                onChange={(e) => onChange(e.target.checked ? [...value, o.value] : value.filter((x) => x !== o.value))} />
              {o.label}
            </label>
          ))}
          {value.length > 0 && <button className="btn btn-sm btn-ghost" onClick={() => onChange([])}>Сбросить</button>}
        </div>
      )}
    </div>
  )
}

export function Loading() {
  return <div className="empty"><div className="spinner" style={{ margin: '0 auto' }} /></div>
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="empty">{children}</div>
}
