import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { themeById } from '../themes'
import { useApp } from '../store'
import Buddy, { type Mood } from './Buddy'

export interface Point {
  label: string
  value: number
}

const HEIGHT = 268
const TOP = 142 // самая высокая точка холма
const BOTTOM = 222 // самая низкая
const BUDDY = 104

type Sky = 'morning' | 'day' | 'evening' | 'night'

const skyAt = (hour: number): Sky =>
  hour < 5 || hour >= 21 ? 'night' : hour < 10 ? 'morning' : hour < 17 ? 'day' : 'evening'

/** Высота холма в каждом пикселе: данные, растянутые по ширине и слегка сглаженные. */
function ridge(points: Point[], width: number, height: number): number[] {
  const values = points.map((p) => p.value)
  const min = Math.min(...values)
  const span = Math.max(...values) - min || 1
  const at = (x: number) => {
    const t = (x / width) * (values.length - 1)
    const i = Math.min(Math.floor(t), values.length - 2)
    const v = values.length > 1 ? values[i] + (values[i + 1] - values[i]) * (t - i) : values[0]
    const shift = height - HEIGHT
    return BOTTOM + shift - ((v - min) / span) * (BOTTOM - TOP)
  }
  const raw = Array.from({ length: Math.ceil(width) + 1 }, (_, x) => at(Math.min(x, width)))
  const radius = Math.max(10, Math.round(width / 46))
  return raw.map((_, x) => {
    let sum = 0
    let count = 0
    for (let k = Math.max(0, x - radius); k <= Math.min(raw.length - 1, x + radius); k += 3) {
      sum += raw[k]
      count++
    }
    return sum / count
  })
}

const walked = new Set<string>()

/** Обзор раздела: холмы повторяют график, персонаж доходит до сегодняшнего дня. */
export default function Landscape({
  id,
  points,
  format,
  mood = 'calm',
  children,
}: {
  id: string
  points: Point[]
  format: (v: number) => string
  mood?: Mood
  children: ReactNode
}) {
  const { theme } = useApp()
  const ref = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(0)
  const [hover, setHover] = useState<number | null>(null)
  const [step, setStep] = useState(1) // 0…1 - путь персонажа до конца графика
  const sky: Sky = themeById(theme).dark ? 'night' : skyAt(new Date().getHours())

  useEffect(() => {
    if (!ref.current) return
    const observer = new ResizeObserver(([e]) => setWidth(Math.round(e.contentRect.width)))
    observer.observe(ref.current)
    return () => observer.disconnect()
  }, [])

  const ready = width > 0 && points.length > 1
  useEffect(() => {
    if (!ready || walked.has(id)) return
    walked.add(id)
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return
    let frame = 0
    const startedAt = performance.now()
    const tick = (now: number) => {
      const t = Math.min((now - startedAt) / 2200, 1)
      setStep(1 - (1 - t) ** 2)
      if (t < 1) frame = requestAnimationFrame(tick)
    }
    setStep(0)
    frame = requestAnimationFrame(tick)
    return () => {
      cancelAnimationFrame(frame)
      setStep(1)
    }
  }, [ready, id])

  const line = useMemo(
    () => (width ? ridge(points.length ? points : [{ label: '', value: 0 }], width, HEIGHT) : []),
    [points, width],
  )
  const endX = Math.max(60, width - 86)
  const buddyX = Math.round(width * 0.5 + (endX - width * 0.5) * step)
  const hill = (dy: number) =>
    `M0 ${HEIGHT} ${line
      .filter((_, x) => x % 6 === 0)
      .map((y, i) => `L${i * 6} ${(y + dy).toFixed(1)}`)
      .join(' ')} L${width} ${((line[line.length - 1] ?? 0) + dy).toFixed(1)} L${width} ${HEIGHT} Z`
  const index =
    hover === null ? null : Math.round((hover / Math.max(width, 1)) * (points.length - 1))
  const hoverPoint = index === null ? undefined : points[index]

  return (
    <section
      ref={ref}
      className={`land land-${sky}`}
      onMouseMove={(e) => {
        const x = e.clientX - e.currentTarget.getBoundingClientRect().left
        setHover(points.length > 1 ? Math.max(0, Math.min(width, x)) : null)
      }}
      onMouseLeave={() => setHover(null)}
    >
      {width > 0 && (
        <svg width={width} height={HEIGHT} className="land-svg" aria-hidden="true">
          <circle className="land-sun" cx={width * 0.7} cy={62} r={30} />
          {sky === 'night' &&
            [0.42, 0.5, 0.58, 0.64, 0.79, 0.86, 0.93].map((x, i) => (
              <circle
                key={x}
                className="land-star"
                cx={width * x}
                cy={24 + ((i * 37) % 76)}
                r={1.8}
                style={{ animationDelay: `${i * 0.6}s` }}
              />
            ))}
          <g className="land-cloud">
            <path
              d={`M${width * 0.5} 66 h64 a11 11 0 0 0 0 -22 h-6 a17 17 0 0 0 -32 -5 a13 13 0 0 0 -24 5 h-2 a11 11 0 0 0 0 22 Z`}
            />
          </g>
          <path
            className="land-mount"
            d={`M${width * 0.36} ${HEIGHT} L${width * 0.53} 132 L${width * 0.58} 162 L${width * 0.68} 92 L${width * 0.77} 158 L${width * 0.86} 112 L${width * 1.08} ${HEIGHT} Z`}
          />
          <g className="land-rise">
            <path className="land-hill" d={hill(0)} />
            <path className="land-hill2" d={hill(30)} />
          </g>
          {hoverPoint && hover !== null && (
            <g>
              <line
                className="land-line"
                x1={hover}
                x2={hover}
                y1={line[Math.round(hover)]}
                y2={HEIGHT}
              />
              <circle className="land-dot" cx={hover} cy={line[Math.round(hover)]} r={5} />
            </g>
          )}
        </svg>
      )}
      {width > 0 && (
        <div
          className="land-buddy"
          style={{
            transform: `translate(${buddyX - 40}px, ${(line[buddyX] ?? BOTTOM) - BUDDY + 5}px)`,
          }}
        >
          <Buddy size={BUDDY} mood={mood} walking={step < 1} />
        </div>
      )}
      {hoverPoint && hover !== null && (
        <div
          className="land-tip"
          style={{ left: Math.max(70, Math.min(hover, width - 70)), top: HEIGHT - 34 }}
        >
          {hoverPoint.label} <b className="num">{format(hoverPoint.value)}</b>
        </div>
      )}
      <div className="land-text">{children}</div>
    </section>
  )
}
