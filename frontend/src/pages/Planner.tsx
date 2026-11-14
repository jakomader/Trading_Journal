import { useQuery, useQueryClient } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { Check, ChevronDown, ChevronRight, Flag, Flame, Pencil, Plus, StickyNote, Trash2 } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api } from '../api'
import { Empty, Loading, Modal } from '../components/ui'
import { pct } from '../format'
import { useToast } from '../store'

interface Habit {
  id: number; name: string; emoji: string | null; color: string | null; time: string | null; weekdays: number[]; target: number
  start_date: string; position: number; archived: boolean; logs: Record<string, number>
  streak: number; best: number; rate30: number | null; total: number
}
interface Task {
  id: number; title: string; notes: string | null; due: string | null; priority: number; list_name: string | null
  position: number; done: boolean; done_at: string | null
}

const WD = ['Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Вс']
const PRIORITY = [
  { label: 'Обычная', color: 'var(--muted)' },
  { label: 'Важная', color: 'var(--accent)' },
  { label: 'Высокая', color: 'var(--warn)' },
  { label: 'Срочно', color: 'var(--neg)' },
]
const iso = (d: dayjs.Dayjs) => d.format('YYYY-MM-DD')
const wd = (d: dayjs.Dayjs) => (d.day() + 6) % 7 // 0 — понедельник
const scheduled = (h: Habit, d: dayjs.Dayjs) => iso(d) >= h.start_date && h.weekdays.includes(wd(d))

const useHabits = () => useQuery({ queryKey: ['habits'], queryFn: () => api.get<Habit[]>('/api/habits') })
const useTasks = () => useQuery({ queryKey: ['tasks'], queryFn: () => api.get<{ items: Task[]; lists: string[] }>('/api/tasks') })

function useLog() {
  const qc = useQueryClient()
  const toast = useToast()
  return async (h: Habit, day: string, value: number) => {
    try {
      const r = await api.put<Habit>(`/api/habits/${h.id}/log`, { day, value })
      qc.setQueryData<Habit[]>(['habits'], (xs) => xs?.map((x) => (x.id === r.id ? r : x)))
    } catch (e) {
      toast('error', (e as Error).message)
    }
  }
}

/** Отметка дня: клик — +1 (по кругу до цели и обратно в 0), правый клик — −1. */
function HabitMark({ h, day, size = 'md' }: { h: Habit; day: dayjs.Dayjs; size?: 'sm' | 'md' }) {
  const log = useLog()
  const k = iso(day)
  const v = h.logs[k] ?? 0
  const future = day.isAfter(dayjs(), 'day')
  const planned = scheduled(h, day)
  const done = v >= h.target
  const next = h.target === 1 ? (v ? 0 : 1) : v >= h.target ? 0 : v + 1
  return (
    <button className={`hmark ${size} ${done ? 'done' : v ? 'part' : ''} ${planned ? '' : 'off'}`} disabled={future}
      style={h.color && (done || v) ? { background: h.color, borderColor: h.color } : undefined}
      title={`${day.format('dd, DD.MM')}${h.target > 1 ? ` · ${v} из ${h.target}` : done ? ' · выполнено' : ''}${planned ? '' : ' · не запланировано'}`}
      onClick={() => log(h, k, next)} onContextMenu={(e) => { e.preventDefault(); if (v) log(h, k, v - 1) }}>
      {done ? <Check size={size === 'sm' ? 11 : 15} /> : h.target > 1 && v ? <span>{v}</span> : null}
    </button>
  )
}

function HabitModal({ h, onClose }: { h?: Habit; onClose: () => void }) {
  const qc = useQueryClient()
  const toast = useToast()
  const [d, setD] = useState({
    name: h?.name ?? '', emoji: h?.emoji ?? '', color: h?.color ?? '', time: h?.time ?? '', weekdays: h?.weekdays ?? [0, 1, 2, 3, 4, 5, 6],
    target: String(h?.target ?? 1), start_date: h?.start_date ?? iso(dayjs()), archived: h?.archived ?? false,
  })
  const set = (p: Partial<typeof d>) => setD((x) => ({ ...x, ...p }))
  const body = { ...d, emoji: d.emoji || null, color: d.color || null, time: d.time || null, target: Math.max(1, Math.round(Number(d.target) || 1)), position: h?.position ?? 0 }
  const done = () => { qc.invalidateQueries({ queryKey: ['habits'] }); onClose() }
  const save = async () => {
    try {
      if (h) await api.put(`/api/habits/${h.id}`, body)
      else await api.post('/api/habits', body)
      done()
    } catch (e) {
      toast('error', (e as Error).message)
    }
  }
  const remove = async () => {
    if (!h || !confirm(`Удалить привычку «${h.name}» вместе со всей историей отметок? Если просто больше не нужна — лучше «В архив».`)) return
    await api.del(`/api/habits/${h.id}`)
    done()
  }
  const COLORS = ['', 'var(--s1)', 'var(--s3)', 'var(--s4)', 'var(--s5)', 'var(--s7)', 'var(--s2)']
  return (
    <Modal title={h ? h.name : 'Новая привычка'} onClose={onClose}>
      <div className="form-grid" style={{ gridTemplateColumns: '80px minmax(0, 1fr)' }}>
        <div className="field"><label>Значок</label><input value={d.emoji} onChange={(e) => set({ emoji: e.target.value })} placeholder="🏃" maxLength={4} style={{ textAlign: 'center', fontSize: 18 }} /></div>
        <div className="field"><label>Привычка</label><input autoFocus value={d.name} onChange={(e) => set({ name: e.target.value })} placeholder="Зарядка, план на день, 8 стаканов воды…" /></div>
      </div>
      <div className="form-grid" style={{ gridTemplateColumns: 'repeat(3, minmax(0, 1fr))', marginTop: 12 }}>
        <div className="field"><label>Время</label><input type="time" value={d.time} onChange={(e) => set({ time: e.target.value })} />
          <span className="help">со временем — пункт распорядка</span></div>
        <div className="field"><label>Раз в день</label><input inputMode="numeric" value={d.target} onChange={(e) => set({ target: e.target.value })} /></div>
        <div className="field"><label>Начало</label><input type="date" value={d.start_date} onChange={(e) => set({ start_date: e.target.value })} /></div>
        <div className="field span-4"><label>Дни недели</label>
          <div className="row wrap" style={{ gap: 6 }}>
            <div className="seg">{WD.map((w, i) => <button key={w} className={d.weekdays.includes(i) ? 'on' : ''}
              onClick={() => set({ weekdays: d.weekdays.includes(i) ? (d.weekdays.length > 1 ? d.weekdays.filter((x) => x !== i) : d.weekdays) : [...d.weekdays, i].sort() })}>{w}</button>)}</div>
            <button className="btn btn-sm" onClick={() => set({ weekdays: [0, 1, 2, 3, 4, 5, 6] })}>Каждый день</button>
            <button className="btn btn-sm" onClick={() => set({ weekdays: [0, 1, 2, 3, 4] })}>Будни</button>
          </div></div>
        <div className="field span-4"><label>Цвет</label>
          <div className="row" style={{ gap: 6 }}>{COLORS.map((c) => <button key={c} className={`swatch ${d.color === c ? 'on' : ''}`} title={c ? '' : 'Цвет темы'}
            style={{ background: c || 'var(--accent)' }} onClick={() => set({ color: c })} />)}</div></div>
      </div>
      <div className="row" style={{ marginTop: 16 }}>
        {h && <button className="btn" onClick={() => set({ archived: !d.archived })}>{d.archived ? 'Вернуть из архива' : 'В архив'}</button>}
        {h && <button className="btn" onClick={remove}><Trash2 size={14} /> Удалить</button>}
        <span className="grow" />
        <button className="btn" onClick={onClose}>Отмена</button>
        <button className="btn btn-primary" onClick={save} disabled={!d.name.trim()}>Сохранить</button>
      </div>
    </Modal>
  )
}

function TaskModal({ t, lists, onClose }: { t: Task; lists: string[]; onClose: () => void }) {
  const qc = useQueryClient()
  const toast = useToast()
  const [d, setD] = useState({ title: t.title, notes: t.notes ?? '', due: t.due ?? '', priority: t.priority, list_name: t.list_name ?? '' })
  const set = (p: Partial<typeof d>) => setD((x) => ({ ...x, ...p }))
  const save = async () => {
    try {
      await api.put(`/api/tasks/${t.id}`, { ...d, due: d.due || null, list_name: d.list_name || null, notes: d.notes || null, position: t.position, done: t.done })
      qc.invalidateQueries({ queryKey: ['tasks'] })
      onClose()
    } catch (e) {
      toast('error', (e as Error).message)
    }
  }
  const remove = async () => {
    if (!confirm('Удалить задачу?')) return
    await api.del(`/api/tasks/${t.id}`)
    qc.invalidateQueries({ queryKey: ['tasks'] })
    onClose()
  }
  return (
    <Modal title="Задача" onClose={onClose}>
      <div className="stack" style={{ gap: 12 }}>
        <div className="field"><label>Что сделать</label><input autoFocus value={d.title} onChange={(e) => set({ title: e.target.value })} /></div>
        <div className="form-grid" style={{ gridTemplateColumns: 'repeat(3, minmax(0, 1fr))' }}>
          <div className="field"><label>Срок</label><input type="date" value={d.due} onChange={(e) => set({ due: e.target.value })} /></div>
          <div className="field"><label>Приоритет</label>
            <select value={d.priority} onChange={(e) => set({ priority: Number(e.target.value) })}>{PRIORITY.map((p, i) => <option key={i} value={i}>{p.label}</option>)}</select></div>
          <div className="field"><label>Список</label><input list="task-lists" value={d.list_name} onChange={(e) => set({ list_name: e.target.value })} placeholder="Трейдинг, Личное…" /></div>
        </div>
        <div className="field"><label>Заметка</label><textarea rows={4} value={d.notes} onChange={(e) => set({ notes: e.target.value })} /></div>
        <datalist id="task-lists">{lists.map((l) => <option key={l} value={l} />)}</datalist>
      </div>
      <div className="row" style={{ marginTop: 16 }}>
        <button className="btn" onClick={remove}><Trash2 size={14} /> Удалить</button>
        <span className="grow" />
        <button className="btn" onClick={onClose}>Отмена</button>
        <button className="btn btn-primary" onClick={save} disabled={!d.title.trim()}>Сохранить</button>
      </div>
    </Modal>
  )
}

/** Быстрое добавление задачи: Enter — добавить. */
function TaskAdd({ lists, due, list }: { lists: string[]; due?: string; list?: string | null }) {
  const qc = useQueryClient()
  const toast = useToast()
  const [d, setD] = useState({ title: '', due: due ?? '', priority: 0, list_name: list ?? '' })
  useEffect(() => setD((x) => ({ ...x, list_name: list ?? '' })), [list])
  const add = async () => {
    if (!d.title.trim()) return
    try {
      await api.post('/api/tasks', { ...d, due: d.due || null, list_name: d.list_name || null })
      qc.invalidateQueries({ queryKey: ['tasks'] })
      setD((x) => ({ ...x, title: '' }))
    } catch (e) {
      toast('error', (e as Error).message)
    }
  }
  return (
    <div className="task-add" onKeyDown={(e) => e.key === 'Enter' && add()}>
      <Plus size={16} className="muted" />
      <input className="grow" value={d.title} onChange={(e) => setD({ ...d, title: e.target.value })} placeholder="Новая задача — Enter, чтобы добавить" />
      <input type="date" value={d.due} onChange={(e) => setD({ ...d, due: e.target.value })} title="Срок" />
      <select value={d.priority} onChange={(e) => setD({ ...d, priority: Number(e.target.value) })} title="Приоритет">
        {PRIORITY.map((p, i) => <option key={i} value={i}>{p.label}</option>)}</select>
      <input list="task-lists-add" value={d.list_name} onChange={(e) => setD({ ...d, list_name: e.target.value })} placeholder="Список" style={{ width: 120 }} />
      <datalist id="task-lists-add">{lists.map((l) => <option key={l} value={l} />)}</datalist>
    </div>
  )
}

function dueLabel(due: string | null) {
  if (!due) return null
  const d = dayjs(due), t = dayjs().startOf('day')
  const diff = d.diff(t, 'day')
  const text = diff === 0 ? 'сегодня' : diff === 1 ? 'завтра' : diff === -1 ? 'вчера' : d.year() === t.year() ? d.format('D MMM') : d.format('D MMM YYYY')
  return <span className={`task-due ${diff < 0 ? 'neg' : diff === 0 ? 'warn' : ''}`}>{text}</span>
}

function TaskRow({ t, onOpen }: { t: Task; onOpen: () => void }) {
  const qc = useQueryClient()
  const toggle = async () => {
    await api.put(`/api/tasks/${t.id}`, { title: t.title, notes: t.notes, due: t.due, priority: t.priority, list_name: t.list_name, position: t.position, done: !t.done })
    qc.invalidateQueries({ queryKey: ['tasks'] })
  }
  return (
    <div className={`task ${t.done ? 'done' : ''}`}>
      <button className="task-check" onClick={toggle} style={{ borderColor: t.done ? undefined : PRIORITY[t.priority].color }} aria-label={t.done ? 'Вернуть' : 'Выполнено'}>
        {t.done && <Check size={13} />}</button>
      <span className="task-title grow" onClick={onOpen}>{t.title}{t.notes && <StickyNote size={12} className="muted" style={{ marginLeft: 6, verticalAlign: -1 }} />}</span>
      {t.priority > 0 && !t.done && <Flag size={13} style={{ color: PRIORITY[t.priority].color }} aria-label={PRIORITY[t.priority].label} />}
      {t.list_name && <span className="badge">{t.list_name}</span>}
      {!t.done && dueLabel(t.due)}
      <button className="icon-btn" onClick={onOpen} title="Изменить"><Pencil size={13} /></button>
    </div>
  )
}

/** Задачи: группы по сроку, фильтр по списку, выполненные за 30 дней — свёрнуты. */
function Tasks() {
  const q = useTasks()
  const [list, setList] = useState<string | null>(null)
  const [open, setOpen] = useState<Task | null>(null)
  const [showDone, setShowDone] = useState(false)
  const data = q.data
  if (!data) return <Loading />
  const items = data.items.filter((t) => !list || t.list_name === list)
  const today = iso(dayjs()), tomorrow = iso(dayjs().add(1, 'day')), week = iso(dayjs().add(7, 'day'))
  const active = items.filter((t) => !t.done)
  const groups: [string, Task[]][] = [
    ['Просрочено', active.filter((t) => t.due && t.due < today)],
    ['Сегодня', active.filter((t) => t.due === today)],
    ['Завтра', active.filter((t) => t.due === tomorrow)],
    ['На неделе', active.filter((t) => t.due && t.due > tomorrow && t.due <= week)],
    ['Позже', active.filter((t) => t.due && t.due > week)],
    ['Без срока', active.filter((t) => !t.due)],
  ]
  const done = items.filter((t) => t.done)
  return (
    <div className="stack">
      {data.lists.length > 0 && (
        <div className="seg" style={{ alignSelf: 'flex-start' }}>
          <button className={!list ? 'on' : ''} onClick={() => setList(null)}>Все</button>
          {data.lists.map((l) => <button key={l} className={list === l ? 'on' : ''} onClick={() => setList(l)}>{l}</button>)}
        </div>
      )}
      <div className="card">
        <TaskAdd lists={data.lists} list={list} />
        {!active.length && <div className="muted small" style={{ padding: '12px 4px 0' }}>Открытых задач нет.</div>}
        {groups.filter(([, xs]) => xs.length).map(([name, xs]) => (
          <div key={name} className="task-group">
            <div className={`task-group-h ${name === 'Просрочено' ? 'neg' : ''}`}>{name} <span className="muted">{xs.length}</span></div>
            {xs.map((t) => <TaskRow key={t.id} t={t} onOpen={() => setOpen(t)} />)}
          </div>
        ))}
        {done.length > 0 && (
          <div className="task-group">
            <button className="task-group-h link-btn" onClick={() => setShowDone(!showDone)}>
              {showDone ? <ChevronDown size={14} /> : <ChevronRight size={14} />} Выполнено за 30 дней <span className="muted">{done.length}</span></button>
            {showDone && done.map((t) => <TaskRow key={t.id} t={t} onOpen={() => setOpen(t)} />)}
          </div>
        )}
      </div>
      {open && <TaskModal t={open} lists={data.lists} onClose={() => setOpen(null)} />}
    </div>
  )
}

/** Привычки: отметки за 2 недели, серии, % за 30 дней и карта за полгода. */
function Habits({ onEdit }: { onEdit: (h: Habit | 'new') => void }) {
  const q = useHabits()
  const [archived, setArchived] = useState(false)
  const all = useQuery({ queryKey: ['habits', 'archived'], queryFn: () => api.get<Habit[]>('/api/habits', { archived: true }), enabled: archived })
  const days = useMemo(() => Array.from({ length: 14 }, (_, i) => dayjs().subtract(13 - i, 'day')), [])
  if (!q.data) return <Loading />
  const hs = q.data
  const arch = (all.data ?? []).filter((h) => h.archived)
  if (!hs.length) return (
    <Empty><p>Добавьте привычки и распорядок дня: подъём в 06:30, зарядка, план на торговый день, без сделок после 18:00, 8 стаканов воды.
      Пункты со временем выстраиваются в распорядок на вкладке «Сегодня».</p>
      <button className="btn btn-primary" onClick={() => onEdit('new')}><Plus size={15} /> Привычка</button></Empty>
  )
  return (
    <div className="stack">
      <div className="card" style={{ overflowX: 'auto' }}>
        <table className="table habits-table">
          <thead><tr><th>Привычка</th>
            {days.map((d) => <th key={iso(d)} className={`c ${d.isSame(dayjs(), 'day') ? 'today' : ''}`}><div className="small muted">{d.format('dd')}</div>{d.format('D')}</th>)}
            <th className="r" title="Подряд выполненные запланированные дни">Серия</th><th className="r">Лучшая</th><th className="r">30 дней</th><th /></tr></thead>
          <tbody>
            {hs.map((h) => (
              <tr key={h.id}>
                <td className="nowrap"><span className="habit-name">{h.emoji && <span className="habit-emoji">{h.emoji}</span>}{h.name}</span>
                  <div className="small muted">{[h.time, h.weekdays.length === 7 ? 'каждый день' : h.weekdays.join() === '0,1,2,3,4' ? 'будни' : h.weekdays.map((i) => WD[i]).join(' '),
                    h.target > 1 ? `${h.target} раз` : null].filter(Boolean).join(' · ')}</div></td>
                {days.map((d) => <td key={iso(d)} className="c"><HabitMark h={h} day={d} size="sm" /></td>)}
                <td className="r num">{h.streak > 0 ? <span className="streak"><Flame size={13} />{h.streak}</span> : <span className="muted">0</span>}</td>
                <td className="r num muted">{h.best}</td>
                <td className="r num">{h.rate30 != null ? pct(h.rate30, 0) : '—'}</td>
                <td><button className="icon-btn" onClick={() => onEdit(h)} title="Изменить"><Pencil size={13} /></button></td>
              </tr>
            ))}
          </tbody>
        </table>
        <div className="small muted" style={{ marginTop: 8 }}>Клик — отметить (для «N раз в день» — +1), правый клик — снять одну отметку. Бледные клетки — день не запланирован.</div>
      </div>
      <div className="habit-heat-grid">
        {hs.map((h) => <HabitHeat key={h.id} h={h} />)}
      </div>
      <button className="link-btn small" style={{ alignSelf: 'flex-start' }} onClick={() => setArchived(!archived)}>{archived ? 'Скрыть архив' : 'Показать архив'}</button>
      {archived && (arch.length ? <div className="card">{arch.map((h) => (
        <div key={h.id} className="row" style={{ padding: '6px 0' }}><span className="grow">{h.emoji} {h.name}</span>
          <span className="small muted">выполнено {h.total} раз · лучшая серия {h.best}</span>
          <button className="icon-btn" onClick={() => onEdit(h)}><Pencil size={13} /></button></div>))}</div>
        : <div className="small muted">Архив пуст.</div>)}
    </div>
  )
}

/** Карта привычки за 26 недель: столбец — неделя, строка — день недели. */
function HabitHeat({ h }: { h: Habit }) {
  const start = dayjs().subtract(25, 'week').subtract(wd(dayjs()), 'day')
  const cells = Array.from({ length: 26 * 7 }, (_, i) => start.add(i, 'day'))
  return (
    <div className="card habit-heat">
      <div className="row small" style={{ marginBottom: 8 }}><b>{h.emoji} {h.name}</b><span className="grow" />
        <span className="muted">выполнено {h.total} · лучшая серия {h.best}</span></div>
      <div className="hh-grid">
        {cells.map((d) => {
          const v = h.logs[iso(d)] ?? 0
          const future = d.isAfter(dayjs(), 'day')
          const lvl = future ? 'future' : v >= h.target ? 'full' : v ? 'part' : scheduled(h, d) ? 'miss' : 'off'
          return <i key={iso(d)} className={`hh ${lvl}`} style={h.color && (lvl === 'full' || lvl === 'part') ? { background: h.color } : undefined}
            title={`${d.format('dd, DD.MM.YYYY')}${v ? ` · ${v}` : ''}`} />
        })}
      </div>
    </div>
  )
}

/** Сегодня: распорядок по времени с отметкой «сейчас», привычки на день и задачи на сегодня. */
function Today({ onEdit }: { onEdit: (h: Habit | 'new') => void }) {
  const hq = useHabits()
  const tq = useTasks()
  const [open, setOpen] = useState<Task | null>(null)
  const [now, setNow] = useState(dayjs())
  useEffect(() => { const t = setInterval(() => setNow(dayjs()), 60_000); return () => clearInterval(t) }, [])
  if (!hq.data || !tq.data) return <Loading />
  const today = dayjs()
  const hs = hq.data.filter((h) => scheduled(h, today))
  const timed = hs.filter((h) => h.time)
  const free = hs.filter((h) => !h.time)
  const doneN = hs.filter((h) => (h.logs[iso(today)] ?? 0) >= h.target).length
  const hm = now.format('HH:mm')
  const nowIdx = timed.findIndex((h) => (h.time as string) > hm)
  const t0 = iso(today)
  const tasks = tq.data.items.filter((t) => !t.done && t.due && t.due <= t0)
  const doneToday = tq.data.items.filter((t) => t.done && t.done_at && t.done_at.slice(0, 10) === t0)
  const share = hs.length ? doneN / hs.length : 0
  const row = (h: Habit) => {
    const v = h.logs[t0] ?? 0
    return (
      <div key={h.id} className={`routine-item ${v >= h.target ? 'done' : ''}`}>
        {h.time && <span className="routine-time num">{h.time}</span>}
        <HabitMark h={h} day={today} />
        <span className="grow routine-name" onClick={() => onEdit(h)}>{h.emoji && <span className="habit-emoji">{h.emoji}</span>}{h.name}
          {h.target > 1 && <span className="muted small"> · {v} из {h.target}</span>}</span>
        {h.streak > 0 && <span className="streak small" title="Серия"><Flame size={12} />{h.streak}</span>}
      </div>
    )
  }
  return (
    <div className="grid grid-2" style={{ alignItems: 'start' }}>
      <div className="card">
        <div className="card-head"><h3>Распорядок и привычки</h3><span className="hint">{today.format('dddd, D MMMM')}</span>
          <div className="right"><span className="day-progress"><i style={{ width: `${share * 100}%` }} /></span><b className="num small">{doneN}/{hs.length}</b></div></div>
        {!hs.length ? <div className="muted small">На сегодня ничего не запланировано. <button className="link-btn" onClick={() => onEdit('new')}>Добавить привычку</button></div> : <>
          {timed.length > 0 && <div className="routine">
            {timed.map((h, i) => <div key={h.id}>{i === nowIdx && <div className="routine-now"><span>сейчас {hm}</span></div>}{row(h)}</div>)}
            {nowIdx === -1 && <div className="routine-now"><span>сейчас {hm}</span></div>}
          </div>}
          {free.length > 0 && <>
            {timed.length > 0 && <div className="small muted" style={{ margin: '14px 0 4px' }}>В течение дня</div>}
            {free.map(row)}
          </>}
        </>}
      </div>
      <div className="card">
        <div className="card-head"><h3>Задачи на сегодня</h3><span className="hint">и просроченные</span></div>
        <TaskAdd lists={tq.data.lists} due={t0} />
        {tasks.map((t) => <TaskRow key={t.id} t={t} onOpen={() => setOpen(t)} />)}
        {!tasks.length && <div className="muted small" style={{ padding: '10px 4px' }}>{doneToday.length ? 'Всё на сегодня сделано 👍' : 'Задач на сегодня нет.'}</div>}
        {doneToday.length > 0 && <div className="task-group"><div className="task-group-h">Сделано сегодня <span className="muted">{doneToday.length}</span></div>
          {doneToday.map((t) => <TaskRow key={t.id} t={t} onOpen={() => setOpen(t)} />)}</div>}
      </div>
      {open && <TaskModal t={open} lists={tq.data.lists} onClose={() => setOpen(null)} />}
    </div>
  )
}

export default function Planner() {
  const [sp, setSp] = useSearchParams()
  const tab = sp.get('tab') ?? 'today'
  const [edit, setEdit] = useState<Habit | 'new' | null>(null)
  return (
    <>
      <div className="page-head">
        <h1>Привычки и задачи</h1>
        <span className="sub">распорядок дня, трекер привычек и список дел</span>
        <div className="actions"><button className="btn" onClick={() => setEdit('new')}><Plus size={15} /> Привычка</button></div>
      </div>
      <div className="tabs">
        {([['today', 'Сегодня'], ['habits', 'Привычки'], ['tasks', 'Задачи']] as const).map(([k, l]) =>
          <button key={k} className={tab === k ? 'on' : ''} onClick={() => setSp(k === 'today' ? {} : { tab: k })}>{l}</button>)}
      </div>
      {tab === 'today' && <Today onEdit={setEdit} />}
      {tab === 'habits' && <Habits onEdit={setEdit} />}
      {tab === 'tasks' && <Tasks />}
      {edit && <HabitModal h={edit === 'new' ? undefined : edit} onClose={() => setEdit(null)} />}
    </>
  )
}
