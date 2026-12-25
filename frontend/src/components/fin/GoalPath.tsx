import { useQuery, useQueryClient } from '@tanstack/react-query'
import {
  ArrowDownUp,
  ChevronDown,
  ChevronUp,
  Flag,
  GripVertical,
  Pencil,
  Plus,
  Trash2,
} from 'lucide-react'
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { api } from '../../api'
import { parseNum } from '../../finStore'
import type { Milestone, Milestones } from '../../finTypes'
import { fmtDate, money, num, pct, plural } from '../../format'
import { useToast } from '../../store'
import { Modal } from '../ui'

/* Цель по капиталу: извилистый путь от старта через флажки-этапы, пройденная часть дорисовывается,
   маркер «вы здесь» доезжает до текущего капитала, флажки поднимаются, когда маркер их проходит. */

const H = 210
const PAD_X = 52
const DURATION = 1600

type Pt = { x: number; y: number }

const compact = (v: number) =>
  Math.abs(v) >= 1e6
    ? `${num(v / 1e6, Math.abs(v) >= 1e7 ? 0 : 1)} млн ₽`
    : Math.abs(v) >= 1e3
      ? `${num(v / 1e3, 0)} тыс ₽`
      : money(v, 'RUB', { int: true })
const short = (s: string, n = 22) => (s.length > n ? s.slice(0, n - 1) + '…' : s)

function bez(p0: Pt, c1: Pt, c2: Pt, p1: Pt, t: number): Pt {
  const u = 1 - t
  return {
    x: u * u * u * p0.x + 3 * u * u * t * c1.x + 3 * u * t * t * c2.x + t * t * t * p1.x,
    y: u * u * u * p0.y + 3 * u * u * t * c1.y + 3 * u * t * t * c2.y + t * t * t * p1.y,
  }
}

/** Узлы, svg-путь и таблица «длина → точка» для движения маркера по дуге. */
function geometry(width: number, count: number) {
  const n = Math.max(count, 1)
  const mid = H / 2 + 4
  const nodes: Pt[] = Array.from({ length: n + 1 }, (_, i) => ({
    x: PAD_X + (i * (width - 2 * PAD_X)) / n,
    y: mid + 14 - (28 * i) / n + (i % 2 === 0 ? 26 : -26), // волна и плавный подъём к цели
  }))
  let d = `M ${nodes[0].x} ${nodes[0].y}`
  const samples: { len: number; p: Pt }[] = [{ len: 0, p: nodes[0] }]
  const nodeLen = [0]
  let len = 0
  for (let i = 0; i < n; i++) {
    const a = nodes[i]
    const b = nodes[i + 1]
    const dx = (b.x - a.x) / 2
    const c1 = { x: a.x + dx, y: a.y }
    const c2 = { x: b.x - dx, y: b.y }
    d += ` C ${c1.x} ${c1.y} ${c2.x} ${c2.y} ${b.x} ${b.y}`
    let prev = a
    for (let k = 1; k <= 40; k++) {
      const p = bez(a, c1, c2, b, k / 40)
      len += Math.hypot(p.x - prev.x, p.y - prev.y)
      samples.push({ len, p })
      prev = p
    }
    nodeLen.push(len)
  }
  const at = (s: number): Pt => {
    if (s <= 0) return samples[0].p
    let lo = 0
    let hi = samples.length - 1
    if (s >= samples[hi].len) return samples[hi].p
    while (hi - lo > 1) {
      const m = (lo + hi) >> 1
      if (samples[m].len < s) lo = m
      else hi = m
    }
    const A = samples[lo]
    const B = samples[hi]
    const f = (s - A.len) / (B.len - A.len || 1)
    return { x: A.p.x + (B.p.x - A.p.x) * f, y: A.p.y + (B.p.y - A.p.y) * f }
  }
  return { nodes, d, total: len, nodeLen, at }
}

/** Длина пути, соответствующая капиталу: внутри отрезка между соседними флажками - пропорционально сумме. */
function targetLength(capital: number, items: Milestone[], nodeLen: number[]) {
  const values = [0, ...items.map((m) => m.target)]
  if (capital <= 0) return 0
  for (let i = 0; i < values.length - 1; i++) {
    if (capital < values[i + 1]) {
      const f = (capital - values[i]) / (values[i + 1] - values[i] || 1)
      return nodeLen[i] + f * (nodeLen[i + 1] - nodeLen[i])
    }
  }
  return nodeLen[nodeLen.length - 1]
}

function useWidth() {
  const ref = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(0)
  useLayoutEffect(() => {
    const el = ref.current
    if (!el) return
    setWidth(el.clientWidth)
    const observer = new ResizeObserver(() => setWidth(el.clientWidth))
    observer.observe(el)
    return () => observer.disconnect()
  }, [])
  return [ref, width] as const
}

function PathSvg({ data, width }: { data: Milestones; width: number }) {
  const g = useMemo(() => geometry(width, data.items.length), [width, data.items.length])
  const goal = targetLength(data.capital, data.items, g.nodeLen)
  const [progress, setProgress] = useState(0)
  const from = useRef(0)
  useEffect(() => {
    const reduce = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
    if (reduce) {
      setProgress(goal)
      from.current = goal
      return
    }
    const start = performance.now()
    const startAt = from.current
    let raf = 0
    const tick = (now: number) => {
      const t = Math.min((now - start) / DURATION, 1)
      const e = 1 - Math.pow(1 - t, 3)
      const v = startAt + (goal - startAt) * e
      from.current = v
      setProgress(v)
      if (t < 1) raf = requestAnimationFrame(tick)
    }
    raf = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(raf)
  }, [goal])
  const marker = g.at(progress)
  // подпись «вы здесь» - с той стороны дороги, где нет подписи ближайшего флажка
  const near = g.nodes.reduce(
    (b, p, i) => (Math.abs(p.x - marker.x) < Math.abs(g.nodes[b].x - marker.x) ? i : b),
    0,
  )
  const hereBelow = near > 0 && g.nodes[near].y < H / 2 + 4
  const nextIdx = data.items.findIndex((m) => !m.reached)
  return (
    <svg
      className="gp-svg"
      width={width}
      height={H}
      viewBox={`0 0 ${width} ${H}`}
      role="img"
      aria-label={`Пройдено ${data.done} из ${data.total} этапов, капитал ${money(data.capital, 'RUB', { int: true })}`}
    >
      <path className="gp-road" d={g.d} pathLength={1} />
      <path className="gp-lane" d={g.d} />
      <path
        className="gp-done"
        d={g.d}
        pathLength={g.total}
        strokeDasharray={`${progress} ${g.total + 20}`}
      />
      <g className="gp-node gp-start" transform={`translate(${g.nodes[0].x} ${g.nodes[0].y})`}>
        <circle r={6} />
        <text y={24} className="gp-name" textAnchor="middle">
          Старт
        </text>
        <text y={38} className="gp-sum" textAnchor="middle">
          0 ₽
        </text>
      </g>
      {data.items.map((m, i) => {
        const p = g.nodes[i + 1]
        const up = progress >= g.nodeLen[i + 1] - 0.5 && m.reached
        const top = p.y < H / 2 + 4
        const last = i === data.items.length - 1
        const anchor = last && width - p.x < 70 ? 'end' : 'middle'
        const tx = anchor === 'end' ? 14 : 0
        return (
          <g
            key={m.id}
            className={`gp-node gp-flag${up ? ' up' : ''}${i === nextIdx ? ' next' : ''}`}
            transform={`translate(${p.x} ${p.y})`}
          >
            <title>{`${m.name} · ${money(m.target, 'RUB', { int: true })}${m.reached_at ? ` · достигнут на неделе с ${fmtDate(m.reached_at)}` : m.reached ? '' : ` · осталось ${money(m.target - data.capital, 'RUB', { int: true })}`}`}</title>
            <circle r={5} className="gp-dot" />
            <line x1={0} y1={0} x2={0} y2={-30} className="gp-pole" />
            <path
              d="M 0 -30 C 6 -33 12 -27 19 -29 L 19 -17 C 12 -15 6 -21 0 -18 Z"
              className="gp-cloth"
            />
            <text
              x={tx}
              y={top ? -50 : 24}
              className={`gp-name${m.reached ? ' on' : ''}`}
              textAnchor={anchor}
            >
              {short(m.name)}
            </text>
            <text x={tx} y={top ? -36 : 38} className="gp-sum" textAnchor={anchor}>
              {compact(m.target)}
            </text>
          </g>
        )
      })}
      <g className="gp-me" transform={`translate(${marker.x} ${marker.y})`}>
        <circle r={10} className="gp-pulse" />
        <circle r={8} className="gp-marker" />
        <g className="gp-here" transform={`translate(0 ${hereBelow ? 26 : -26})`}>
          <rect x={-31} y={-10} width={62} height={20} />
          <text y={4} textAnchor="middle">
            вы здесь
          </text>
        </g>
        <title>{`Вы здесь: ${money(data.capital, 'RUB', { int: true })}`}</title>
      </g>
    </svg>
  )
}

type Row = { key: number; name: string; target: string }
let rowKey = 0

/** Нарушения порядка: минимальный набор «не на своём месте» этапов - всё, что вне самой длинной
    неубывающей по сумме цепочки (так виноват переставленный этап, а не все его соседи).
    Для каждого - с кем конфликтует: этап ниже с меньшей суммой или этап выше с большей. */
function orderErrors(rows: Row[]): Map<number, { other: Row; below: boolean }> {
  const v = rows.map((r) => parseNum(r.target))
  const idx = rows.map((_, i) => i).filter((i) => v[i] > 0)
  const len = idx.map(() => 1)
  const prev = idx.map(() => -1)
  for (let a = 0; a < idx.length; a++)
    for (let b = 0; b < a; b++)
      if (v[idx[b]] <= v[idx[a]] && len[b] + 1 > len[a]) {
        len[a] = len[b] + 1
        prev[a] = b
      }
  const keep = new Set<number>()
  for (let k = len.length ? len.indexOf(Math.max(...len)) : -1; k >= 0; k = prev[k])
    keep.add(idx[k])
  const errs = new Map<number, { other: Row; below: boolean }>()
  for (const i of idx) {
    if (keep.has(i)) continue
    const lower = idx.find((k) => k > i && v[k] < v[i])
    const higher = [...idx].reverse().find((k) => k < i && v[k] > v[i])
    if (lower !== undefined) errs.set(rows[i].key, { other: rows[lower], below: true })
    else if (higher !== undefined) errs.set(rows[i].key, { other: rows[higher], below: false })
  }
  return errs
}

function Editor({ items, onClose }: { items: Milestone[]; onClose: () => void }) {
  const queryClient = useQueryClient()
  const toast = useToast()
  const [rows, setRows] = useState<Row[]>(() =>
    (items.length ? items : [{ name: 'Подушка безопасности', target: 0 }]).map((m) => ({
      key: ++rowKey,
      name: m.name,
      target: m.target ? String(m.target) : '',
    })),
  )
  const [drag, setDrag] = useState<number | null>(null)
  const set = (key: number, p: Partial<Row>) =>
    setRows((r) => r.map((x) => (x.key === key ? { ...x, ...p } : x)))
  const move = (from: number, to: number) =>
    setRows((r) => {
      if (to < 0 || to >= r.length || from === to) return r
      const next = [...r]
      const [moved] = next.splice(from, 1)
      next.splice(to, 0, moved)
      return next
    })
  const errs = orderErrors(rows)
  const filled = rows.every((r) => r.name.trim() && parseNum(r.target) > 0)
  const sortByAmount = () =>
    setRows((r) =>
      [...r].sort((a, b) => (parseNum(a.target) || Infinity) - (parseNum(b.target) || Infinity)),
    )
  const save = async () => {
    try {
      const data = await api.put<Milestones>('/api/fin/milestones', {
        items: rows.map((r) => ({ name: r.name.trim(), target: parseNum(r.target) })),
      })
      queryClient.setQueryData(['fin', 'milestones'], data)
      onClose()
    } catch (err) {
      toast('error', (err as Error).message)
    }
  }
  return (
    <Modal title="Этапы цели по капиталу" onClose={onClose}>
      <p className="small muted" style={{ marginTop: 0 }}>
        Этапы идут по пути сверху вниз: сумма каждого не меньше, чем у предыдущего. Переставляйте,
        перетаскивая за <GripVertical size={12} style={{ verticalAlign: -2 }} />, или стрелками.
        Этап пройден, когда капитал (как на главной) не меньше его суммы.
      </p>
      <div className="stack ms-list" style={{ gap: 8 }}>
        {rows.map((r, i) => {
          const bad = errs.get(r.key)
          return (
            <div
              key={r.key}
              className={`ms-row${drag === r.key ? ' dragging' : ''}${bad ? ' bad' : ''}`}
              onDragOver={(e) => {
                if (drag === null) return
                e.preventDefault()
                const from = rows.findIndex((x) => x.key === drag)
                if (from !== i) move(from, i)
              }}
              onDrop={(e) => e.preventDefault()}
            >
              <div className="row">
                <span
                  className="ms-grip"
                  draggable
                  title="Перетащите, чтобы переставить"
                  onDragStart={(e) => {
                    e.dataTransfer.effectAllowed = 'move'
                    e.dataTransfer.setData('text/plain', r.name)
                    setDrag(r.key)
                  }}
                  onDragEnd={() => setDrag(null)}
                >
                  <GripVertical size={15} />
                </span>
                <span className="ms-num">{i + 1}</span>
                <input
                  className="grow"
                  placeholder="Название"
                  value={r.name}
                  onChange={(e) => set(r.key, { name: e.target.value })}
                  autoFocus={i === rows.length - 1 && !r.name}
                />
                <div className="input-suffix" style={{ width: 160 }}>
                  <input
                    inputMode="decimal"
                    placeholder="Сумма"
                    value={r.target}
                    onChange={(e) => set(r.key, { target: e.target.value })}
                  />
                  <span>₽</span>
                </div>
                <div className="ms-arrows">
                  <button
                    className="icon-btn"
                    title="Выше"
                    disabled={i === 0}
                    onClick={() => move(i, i - 1)}
                  >
                    <ChevronUp size={14} />
                  </button>
                  <button
                    className="icon-btn"
                    title="Ниже"
                    disabled={i === rows.length - 1}
                    onClick={() => move(i, i + 1)}
                  >
                    <ChevronDown size={14} />
                  </button>
                </div>
                <button
                  className="icon-btn"
                  title="Удалить"
                  onClick={() => setRows(rows.filter((x) => x.key !== r.key))}
                >
                  <Trash2 size={14} />
                </button>
              </div>
              {bad && (
                <div className="ms-err">
                  {money(parseNum(r.target), 'RUB', { int: true })} —{' '}
                  {bad.below ? 'больше' : 'меньше'}, чем у «{bad.other.name || 'без названия'}» (
                  {money(parseNum(bad.other.target), 'RUB', { int: true })}){' '}
                  {bad.below ? 'ниже' : 'выше'}: переставьте этап или исправьте сумму
                </div>
              )}
            </div>
          )
        })}
        <div>
          <button
            className="btn btn-sm"
            onClick={() => setRows([...rows, { key: ++rowKey, name: '', target: '' }])}
          >
            <Plus size={13} /> Этап
          </button>
        </div>
      </div>
      {errs.size > 0 && (
        <div className="err-box row" style={{ marginTop: 12 }}>
          <span className="grow">Цель на меньшую сумму не может стоять после цели на бо́льшую.</span>
          <button className="btn btn-sm" onClick={sortByAmount}>
            <ArrowDownUp size={13} /> Расставить по сумме
          </button>
        </div>
      )}
      <div className="row" style={{ marginTop: 16, justifyContent: 'flex-end' }}>
        <button className="btn" onClick={onClose}>
          Отмена
        </button>
        <button className="btn btn-primary" onClick={save} disabled={!filled || errs.size > 0}>
          Сохранить
        </button>
      </div>
    </Modal>
  )
}

export default function GoalPath() {
  const query = useQuery({
    queryKey: ['fin', 'milestones'],
    queryFn: () => api.get<Milestones>('/api/fin/milestones'),
  })
  const [edit, setEdit] = useState(false)
  const [ref, width] = useWidth()
  const data = query.data
  const next = data?.items.find((m) => !m.reached)
  const prevTarget = data ? ([...data.items].reverse().find((m) => m.reached)?.target ?? 0) : 0
  return (
    <div className="card goal-path">
      <div className="card-head">
        <h3>Цель по капиталу</h3>
        {data && data.total > 0 && (
          <span className="hint">
            {data.done} из {data.total} {plural(data.total, 'этапа', 'этапов', 'этапов')} пройдено
          </span>
        )}
        <div className="right">
          <button className="icon-btn" title="Изменить этапы" onClick={() => setEdit(true)}>
            <Pencil size={14} />
          </button>
        </div>
      </div>
      <div ref={ref} className="gp-wrap">
        {!data ? null : data.total === 0 ? (
          <div className="gp-empty">
            <Flag size={22} />
            <div>
              Расставьте флажки на пути к цели: «Подушка 300 тыс», «1 млн», «Квартира 5 млн» — и
              смотрите, как продвигаетесь.
            </div>
            <button className="btn btn-primary btn-sm" onClick={() => setEdit(true)}>
              <Plus size={13} /> Задать этапы
            </button>
          </div>
        ) : (
          width > 0 && <PathSvg data={data} width={width} />
        )}
      </div>
      {data && data.total > 0 && (
        <div className="row small gp-foot">
          <span>
            Сейчас <b className="num">{money(data.capital, 'RUB', { int: true })}</b>
          </span>
          <span className="grow" />
          {next ? (
            <span className="muted">
              до «{next.name}» осталось{' '}
              <b className="num" style={{ color: 'var(--text)' }}>
                {money(next.target - data.capital, 'RUB', { int: true })}
              </b>{' '}
              · этап пройден на{' '}
              {pct(Math.max(0, (data.capital - prevTarget) / (next.target - prevTarget || 1)), 0)}
            </span>
          ) : (
            <span className="pos">
              <b>Все этапы пройдены</b> — время поставить следующий флажок
            </span>
          )}
        </div>
      )}
      {edit && data && <Editor items={data.items} onClose={() => setEdit(false)} />}
    </div>
  )
}
