import { useEffect, useRef } from 'react'

interface P {
  x: number
  y: number
  vx: number
  vy: number
  r: number
  vr: number
  w: number
  h: number
  c: string
  round: boolean
  life: number
}

const COLORS = ['--s1', '--s2', '--s3', '--s4', '--s5', '--s7', '--pos', '--warn']

/** Салют из конфетти поверх страницы: несколько залпов, частицы падают с вращением и гаснут. ~4 секунды. */
export default function Confetti({ onDone }: { onDone?: () => void }) {
  const ref = useRef<HTMLCanvasElement>(null)
  useEffect(() => {
    const canvas = ref.current
    const ctx = canvas?.getContext('2d')
    if (!canvas || !ctx || window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
      onDone?.()
      return
    }
    const dpr = window.devicePixelRatio || 1
    const W = window.innerWidth,
      H = window.innerHeight
    canvas.width = W * dpr
    canvas.height = H * dpr
    ctx.scale(dpr, dpr)
    const css = getComputedStyle(document.documentElement)
    const colors = COLORS.map((v) => css.getPropertyValue(v).trim()).filter(Boolean)
    const parts: P[] = []
    const burst = (x: number, y: number, count: number, power: number) => {
      for (let i = 0; i < count; i++) {
        const a = Math.random() * Math.PI * 2
        const v = power * (0.35 + Math.random() * 0.65)
        parts.push({
          x,
          y,
          vx: Math.cos(a) * v,
          vy: Math.sin(a) * v - power * 0.35,
          r: Math.random() * Math.PI,
          vr: (Math.random() - 0.5) * 0.3,
          w: 6 + Math.random() * 6,
          h: 4 + Math.random() * 6,
          c: colors[(Math.random() * colors.length) | 0],
          round: Math.random() < 0.3,
          life: 1,
        })
      }
    }
    // залпы: два снизу по бокам, затем «фейерверк» в разных точках
    const shots: [number, number, number, number, number][] = [
      [0, W * 0.12, H * 0.9, 90, 17],
      [0, W * 0.88, H * 0.9, 90, 17],
      [350, W * 0.5, H * 0.3, 110, 13],
      [700, W * 0.25, H * 0.35, 80, 11],
      [950, W * 0.75, H * 0.28, 80, 11],
      [1300, W * 0.5, H * 0.45, 70, 10],
    ]
    const timers = shots.map(([t, x, y, n, p]) => window.setTimeout(() => burst(x, y, n, p), t))
    const lastShot = Math.max(...shots.map((s) => s[0]))
    let raf = 0
    const startedAt = performance.now()
    const tick = (now: number) => {
      ctx.clearRect(0, 0, W, H)
      let alive = 0
      for (const p of parts) {
        p.vx *= 0.985
        p.vy = p.vy * 0.985 + 0.32 // сопротивление воздуха и гравитация
        p.x += p.vx
        p.y += p.vy
        p.r += p.vr
        if (now - startedAt > 2600) p.life -= 0.02
        // погасла или вылетела за край (сверху не считается - оттуда ещё упадёт) - удаляется из массива
        if (p.life <= 0 || p.y > H + 20 || p.x < -20 || p.x > W + 20) continue
        parts[alive++] = p
        ctx.save()
        ctx.globalAlpha = Math.max(p.life, 0)
        ctx.translate(p.x, p.y)
        ctx.rotate(p.r)
        ctx.fillStyle = p.c
        if (p.round) {
          ctx.beginPath()
          ctx.arc(0, 0, p.h / 2, 0, Math.PI * 2)
          ctx.fill()
        } else {
          ctx.fillRect(
            -p.w / 2,
            (-p.h / 2) * Math.abs(Math.cos(p.r * 2)),
            p.w,
            p.h * Math.abs(Math.cos(p.r * 2)) + 1,
          ) // «переворачивается» в полёте
        }
        ctx.restore()
      }
      parts.length = alive
      const over = now - startedAt > lastShot + 100 && alive === 0 // все залпы отстреляны и частиц не осталось
      if (!over && now - startedAt < 4600) raf = requestAnimationFrame(tick)
      else {
        ctx.clearRect(0, 0, W, H)
        onDone?.()
      }
    }
    raf = requestAnimationFrame(tick)
    return () => {
      cancelAnimationFrame(raf)
      timers.forEach(clearTimeout)
    }
  }, [onDone])
  return <canvas ref={ref} className="confetti" aria-hidden="true" />
}
