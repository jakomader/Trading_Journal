import { X } from 'lucide-react'
import { useEffect, useRef, useState, type ReactNode, type RefObject } from 'react'
import { money, pct, rMult } from '../format'
import Buddy from './Buddy'
import type { Currency, Grade, Instrument, LimitState, Outcome } from '../types'

export function Stat({
  label,
  value,
  foot,
  cls,
  big,
  title,
}: {
  label: ReactNode
  value: ReactNode
  foot?: ReactNode
  cls?: string
  big?: boolean
  title?: string
}) {
  return (
    <div className={`stat${big ? ' big' : ''}`} title={title}>
      <div className="label">{label}</div>
      <div className={`value ${cls ?? ''}`}>{value}</div>
      {foot && <div className="foot">{foot}</div>}
    </div>
  )
}

export function PnlBadge({ value, ccy }: { value: number; ccy: Currency }) {
  return (
    <span className={`badge ${value > 0 ? 'badge-pos' : value < 0 ? 'badge-neg' : ''}`}>
      {money(value, ccy, { sign: true })}
    </span>
  )
}

export function RBadge({ value }: { value: number }) {
  return (
    <span className={`badge num ${value > 0 ? 'badge-pos' : value < 0 ? 'badge-neg' : ''}`}>
      {value > 0 ? '↗' : value < 0 ? '↘' : '→'} {rMult(value)}
    </span>
  )
}

export function RetBadge({ value }: { value: number }) {
  return (
    <span className={`badge num ${value > 0 ? 'badge-pos' : value < 0 ? 'badge-neg' : ''}`}>
      {pct(value, 2, true)}
    </span>
  )
}

export function DirBadge({ direction }: { direction: 'long' | 'short' }) {
  return <span className={`dir ${direction}`}>{direction === 'long' ? '↗ Лонг' : '↘ Шорт'}</span>
}

export function GradeBadge({ grade }: { grade: Grade | null }) {
  if (!grade) return <span className="muted">—</span>
  return <span className={`badge grade grade-${grade.replace('+', 'p')}`}>{grade}</span>
}

export function OutcomeBadge({ outcome }: { outcome: Outcome }) {
  return (
    <span
      className={`badge ${outcome === 'win' ? 'badge-pos' : outcome === 'loss' ? 'badge-neg' : ''}`}
    >
      {outcome === 'win' ? 'Прибыль' : outcome === 'loss' ? 'Убыток' : 'БУ'}
    </span>
  )
}

/** Сообщения о лимитах приходят с сервера со значком в начале; состояние уже показано цветом и рамкой. */
export const plainStatus = (s: string) => s.replace(/^[^\p{L}\d]+/u, '')

export function LimitBadge({ state }: { state: LimitState | null | undefined }) {
  if (!state) return <span className="muted">—</span>
  const text =
    state === 'stop' ? 'Превышен — стоп' : state === 'near' ? 'Близко к лимиту' : 'В норме'
  return (
    <span
      className={`badge ${state === 'stop' ? 'badge-neg' : state === 'near' ? 'badge-warn' : 'badge-pos'}`}
    >
      {text}
    </span>
  )
}

export function InstrumentLabel({
  instrument,
  sub,
}: {
  instrument: Instrument | null
  sub?: ReactNode
}) {
  if (!instrument) return <span className="muted">—</span>
  return (
    <div className="inst">
      <InstrumentLogo instrument={instrument} />
      <div style={{ minWidth: 0 }}>
        <div className="sym">{instrument.symbol}</div>
        <div className="desc">
          {sub ?? [instrument.exchange, instrument.description].filter(Boolean).join(' · ')}
        </div>
      </div>
    </div>
  )
}

export function InstrumentLogo({
  instrument,
  size = 26,
}: {
  instrument: Pick<Instrument, 'symbol' | 'logo_url'>
  size?: number
}) {
  const [failed, setFailed] = useState(false)
  return (
    <span className="logo" style={{ width: size, height: size }}>
      {instrument.logo_url && !failed ? (
        <img src={instrument.logo_url} alt="" loading="lazy" onError={() => setFailed(true)} />
      ) : (
        instrument.symbol.slice(0, 2)
      )}
    </span>
  )
}

export function Modal({
  title,
  onClose,
  children,
  wide,
}: {
  title: ReactNode
  onClose: () => void
  children: ReactNode
  wide?: boolean
}) {
  useEffect(() => {
    const handler = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', handler)
    return () => window.removeEventListener('keydown', handler)
  }, [onClose])
  return (
    <div className="modal-bg" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className={`modal${wide ? ' wide' : ''}`} role="dialog" aria-modal="true">
        <div className="modal-head">
          <h2>{title}</h2>
          <button className="icon-btn" onClick={onClose} aria-label="Закрыть">
            <X size={16} />
          </button>
        </div>
        {children}
      </div>
    </div>
  )
}

export function TagInput({
  value,
  onChange,
  suggestions = [],
  placeholder = 'Добавить тег…',
}: {
  value: string[]
  onChange: (v: string[]) => void
  suggestions?: string[]
  placeholder?: string
}) {
  const [text, setText] = useState('')
  const [open, setOpen] = useState(false)
  const add = (t: string) => {
    const parsed = t.trim()
    if (parsed && !value.some((x) => x.toLowerCase() === parsed.toLowerCase()))
      onChange([...value, parsed])
    setText('')
  }
  const sugg = suggestions
    .filter((s) => !value.includes(s) && s.toLowerCase().includes(text.toLowerCase()))
    .slice(0, 8)
  return (
    <div className="combo">
      <div className="tags-input">
        {value.map((t) => (
          <span key={t} className="tag-chip">
            #{t}
            <button
              type="button"
              onClick={() => onChange(value.filter((x) => x !== t))}
              aria-label={`Удалить ${t}`}
            >
              <X size={12} />
            </button>
          </span>
        ))}
        <input
          value={text}
          placeholder={value.length ? '' : placeholder}
          onChange={(e) => {
            setText(e.target.value)
            setOpen(true)
          }}
          onFocus={() => setOpen(true)}
          onBlur={() => setTimeout(() => setOpen(false), 150)}
          onKeyDown={(e) => {
            if ((e.key === 'Enter' || e.key === ',') && text.trim()) {
              e.preventDefault()
              add(text)
            }
            if (e.key === 'Backspace' && !text && value.length) onChange(value.slice(0, -1))
          }}
        />
      </div>
      {open && sugg.length > 0 && (
        <div className="combo-pop">
          {sugg.map((s) => (
            <div
              key={s}
              className="combo-item"
              onMouseDown={(e) => {
                e.preventDefault()
                add(s)
              }}
            >
              #{s}
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

/** Выпадающий мультивыбор для фильтров. */
export function MultiSelect({
  label,
  options,
  value,
  onChange,
}: {
  label: string
  options: { value: string; label: ReactNode }[]
  value: string[]
  onChange: (v: string[]) => void
}) {
  const [open, setOpen] = useState(false)
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!open) return
    const handler = (e: MouseEvent) => {
      if (!ref.current?.contains(e.target as Node)) setOpen(false)
    }
    document.addEventListener('mousedown', handler)
    return () => document.removeEventListener('mousedown', handler)
  }, [open])
  return (
    <div className="ms" ref={ref}>
      <button className={`chip ${value.length ? 'on' : ''}`} onClick={() => setOpen((o) => !o)}>
        {label}
        {value.length ? `: ${value.length}` : ''}
      </button>
      {open && (
        <div className="ms-pop">
          {options.length === 0 && (
            <div className="muted small" style={{ padding: 8 }}>
              Нет вариантов
            </div>
          )}
          {options.map((o) => (
            <label key={o.value}>
              <input
                type="checkbox"
                checked={value.includes(o.value)}
                onChange={(e) =>
                  onChange(
                    e.target.checked ? [...value, o.value] : value.filter((x) => x !== o.value),
                  )
                }
              />
              {o.label}
            </label>
          ))}
          {value.length > 0 && (
            <button className="btn btn-sm btn-ghost" onClick={() => onChange([])}>
              Сбросить
            </button>
          )}
        </div>
      )}
    </div>
  )
}

/** Закрывает всплывающий список щелчком мимо и клавишей Escape. */
export function useClickAway(
  ref: RefObject<HTMLElement | null>,
  active: boolean,
  close: () => void,
) {
  useEffect(() => {
    if (!active) return
    const onMouseDown = (e: MouseEvent) => {
      if (!ref.current?.contains(e.target as Node)) close()
    }
    const onKeyDown = (e: KeyboardEvent) => e.key === 'Escape' && close()
    document.addEventListener('mousedown', onMouseDown)
    document.addEventListener('keydown', onKeyDown)
    return () => {
      document.removeEventListener('mousedown', onMouseDown)
      document.removeEventListener('keydown', onKeyDown)
    }
  }, [ref, active, close])
}

export function Loading() {
  return (
    <div className="empty">
      <div className="spinner" style={{ margin: '0 auto' }} />
    </div>
  )
}

/** Пустое место. `plain` - без персонажа, для небольших блоков внутри карточек. */
export function Empty({ children, plain }: { children: ReactNode; plain?: boolean }) {
  return (
    <div className="empty">
      {!plain && <Buddy size={120} wave />}
      <div>{children}</div>
    </div>
  )
}
