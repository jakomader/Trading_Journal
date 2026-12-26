import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react'

const calm = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches

/** Число доходит до значения за полсекунды: при первом показе - от нуля, дальше - от прежнего. */
export function CountUp({ value, format }: { value: number; format: (v: number) => string }) {
  const [shown, setShown] = useState(() => (calm() ? value : 0))
  const from = useRef(shown)
  useEffect(() => {
    const start = from.current
    if (start === value) return
    if (calm()) {
      from.current = value
      setShown(value)
      return
    }
    let frame = 0
    const startedAt = performance.now()
    const tick = (now: number) => {
      const t = Math.min((now - startedAt) / 700, 1)
      from.current = t < 1 ? start + (value - start) * (1 - (1 - t) ** 3) : value
      setShown(from.current)
      if (t < 1) frame = requestAnimationFrame(tick)
    }
    frame = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(frame)
  }, [value])
  return <span className="num">{format(shown)}</span>
}

/** Плашка под выбранным пунктом: переезжает к новому, а не перескакивает. Кладётся рядом с пунктами. */
export function Glider({ selector, dep }: { selector: string; dep: unknown }) {
  const ref = useRef<HTMLSpanElement>(null)
  const [rect, setRect] = useState<{ x: number; y: number; w: number; h: number } | null>(null)
  useLayoutEffect(() => {
    const box = ref.current?.parentElement
    if (!box) return
    const measure = () => {
      const on = box.querySelector<HTMLElement>(selector)
      setRect(
        on ? { x: on.offsetLeft, y: on.offsetTop, w: on.offsetWidth, h: on.offsetHeight } : null,
      )
    }
    measure()
    const observer = new ResizeObserver(measure)
    observer.observe(box)
    void document.fonts.ready.then(measure)
    return () => observer.disconnect()
  }, [selector, dep])
  return (
    <span
      ref={ref}
      className="glider"
      aria-hidden="true"
      style={
        rect
          ? { transform: `translate(${rect.x}px, ${rect.y}px)`, width: rect.w, height: rect.h }
          : { display: 'none' }
      }
    />
  )
}

/** Подробности под заголовком. Открытые запоминаются в браузере, а с данными внутри (`filled`) открыты сразу. */
export function Fold({
  id,
  title,
  filled = false,
  children,
}: {
  id: string
  title: string
  filled?: boolean
  children: ReactNode
}) {
  const key = `tj.fold.${id}`
  const [touched, setTouched] = useState<boolean | null>(null)
  const [saved] = useState(() => localStorage.getItem(key) === '1')
  const open = touched ?? (saved || filled)
  return (
    <section className={`fold ${open ? 'open' : ''}`}>
      <button
        type="button"
        className="fold-head"
        aria-expanded={open}
        onClick={() => {
          localStorage.setItem(key, open ? '0' : '1')
          setTouched(!open)
        }}
      >
        <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true">
          <path d="M4 1.5 L8.5 6 L4 10.5" fill="none" stroke="currentColor" strokeWidth="2" />
        </svg>
        {title}
      </button>
      {open && <div className="fold-body stack">{children}</div>}
    </section>
  )
}
