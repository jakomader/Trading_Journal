import { useQuery, useQueryClient } from '@tanstack/react-query'
import dayjs from 'dayjs'
import type { EChartsOption } from 'echarts'
import { ArrowLeft, ImagePlus, Pencil, Settings2, Trash2, X } from 'lucide-react'
import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { api } from '../api'
import { axisStyle, baseOption, EChart, useChartTokens } from '../charts/EChart'
import { RDistribution, TradeBars } from '../components/RCharts'
import { Tile } from '../components/RStats'
import { Empty, Loading } from '../components/ui'
import { parseNum } from '../finStore'
import { fmtDate, num, pct, rMult } from '../format'
import { useToast } from '../store'
import type { RBar, RDist, RHeadline } from '../types'
import { BacktestModal, btBody, VERDICT, type BacktestBase, type VerdictStatus } from './Backtests'

interface BtTrade {
  id: number; at: string; direction: 'long' | 'short'; entry: number | null; stop: number | null; take: number | null; exit: number | null
  r: number; net_r: number; outcome: string; planned_rr: number | null; tags: string[]; comment: string | null
  image_url: string | null; thumb_url: string | null
}
interface Group { name: string | number; trades: number; win_rate: number; ev: number; sum_r: number }
interface BtStats {
  headline: RHeadline & { win_streak: number; std_r: number | null; sqn: number | null; avg_planned_rr: number | null; first: string | null; last: string | null; per_month: number | null }
  verdict: Verdict | null
  curve: { id: number; at: string; cum_r: number }[]
  monte_carlo: { runs: number; dd_median: number; dd_95: number; dd_worst: number; streak_median: number; streak_95: number } | null
  distribution: RDist; bars: RBar[]; weekday: (Group & { day: string })[]; hours: Group[]; direction: Group[]; tags: Group[]
  months: { month: string; trades: number; sum_r: number }[]
}
interface Verdict { status: VerdictStatus; ev: number; ci_low: number; ci_high: number; trades: number; need: number | null; more: number | null }
type Bt = BacktestBase & { trades: BtTrade[]; stats: BtStats; tags: string[] }

const cls = (v: number | null | undefined) => (v == null ? '' : v > 0 ? 'pos' : v < 0 ? 'neg' : '')
const fmtPrice = (v: number | null) => (v == null ? '—' : num(v, v >= 100 ? 2 : 5).replace(/,?0+$/, ''))

/** Предпросмотр R по введённым ценам — так же, как посчитает сервер. */
function rFromPrices(dir: 'long' | 'short', e: number, s: number, x: number): number | null {
  const risk = dir === 'long' ? e - s : s - e
  if (!(risk > 0)) return null
  return dir === 'long' ? (x - e) / risk : (e - x) / risk
}

const emptyForm = (at: string) => ({ at, direction: 'long' as 'long' | 'short', entry: '', stop: '', take: '', exit: '', r: '', tags: '', comment: '' })

/** Быстрый ввод сделки: время на истории, цены или сразу R, теги, скриншот (Ctrl+V). Enter — добавить. */
function TradeEntry({ bt, editing, onDone }: { bt: Bt; editing: BtTrade | null; onDone: () => void }) {
  const qc = useQueryClient()
  const toast = useToast()
  const last = bt.trades[bt.trades.length - 1]
  const [f, setF] = useState(() => emptyForm(last ? dayjs(last.at).format('YYYY-MM-DDTHH:mm') : dayjs().hour(10).minute(0).format('YYYY-MM-DDTHH:mm')))
  const [file, setFile] = useState<Blob | null>(null)
  const [preview, setPreview] = useState<string | null>(null)
  const input = useRef<HTMLInputElement>(null)
  const set = (p: Partial<typeof f>) => setF((x) => ({ ...x, ...p }))
  useEffect(() => {
    if (!editing) return
    const v = (x: number | null) => (x == null ? '' : String(x))
    setF({ at: dayjs(editing.at).format('YYYY-MM-DDTHH:mm'), direction: editing.direction, entry: v(editing.entry), stop: v(editing.stop),
      take: v(editing.take), exit: v(editing.exit), r: editing.entry != null && editing.exit != null ? '' : String(editing.r),
      tags: editing.tags.join(', '), comment: editing.comment ?? '' })
    setFile(null)
    setPreview(editing.thumb_url)
  }, [editing])
  const pick = (b: Blob | null | undefined) => {
    if (!b || !b.type.startsWith('image/')) return
    setFile(b)
    setPreview(URL.createObjectURL(b))
  }
  useEffect(() => {
    const h = (e: ClipboardEvent) => {
      const img = [...(e.clipboardData?.files ?? [])].find((x) => x.type.startsWith('image/'))
      if (img) { e.preventDefault(); pick(img) }
    }
    window.addEventListener('paste', h)
    return () => window.removeEventListener('paste', h)
  }, [])
  const n = (s: string) => (s.trim() ? parseNum(s) : null)
  const [e, s, x] = [n(f.entry), n(f.stop), n(f.exit)]
  const byPrices = e != null && s != null && x != null
  const rPreview = byPrices ? rFromPrices(f.direction, e, s, x) : n(f.r)
  const ok = Boolean(f.at) && rPreview != null && Number.isFinite(rPreview)
  const save = async () => {
    if (!ok) return
    try {
      const body = { at: f.at, direction: f.direction, entry: e, stop: s, take: n(f.take), exit: x, r: byPrices ? null : n(f.r),
        tags: f.tags.split(',').map((t) => t.trim()).filter(Boolean), comment: f.comment.trim() || null }
      const t = editing ? await api.put<BtTrade>(`/api/backtests/${bt.id}/trades/${editing.id}`, body)
        : await api.post<BtTrade>(`/api/backtests/${bt.id}/trades`, body)
      if (file) {
        const fd = new FormData()
        fd.append('file', file, 'screen')
        await api.post(`/api/backtests/${bt.id}/trades/${t.id}/image`, fd)
      }
      qc.invalidateQueries({ queryKey: ['backtest', bt.id] })
      qc.invalidateQueries({ queryKey: ['backtests'] })
      // время и направление остаются — следующая сделка обычно рядом
      setF((p) => ({ ...emptyForm(p.at), direction: p.direction, tags: editing ? '' : p.tags }))
      setFile(null)
      setPreview(null)
      onDone()
    } catch (err) {
      toast('error', (err as Error).message)
    }
  }
  const onKey = (ev: React.KeyboardEvent) => { if (ev.key === 'Enter' && !(ev.target instanceof HTMLTextAreaElement)) { ev.preventDefault(); save() } }
  return (
    <div className={`card bt-entry ${editing ? 'editing' : ''}`} onKeyDown={onKey}>
      <div className="card-head"><h3>{editing ? 'Изменить сделку' : 'Записать сделку'}</h3>
        <span className="hint">цены входа, стопа и выхода — R посчитается; или только R · Enter — {editing ? 'сохранить' : 'добавить'} · Ctrl+V — скриншот</span>
        {editing && <div className="right"><button className="btn btn-sm" onClick={() => { setF(emptyForm(f.at)); setPreview(null); setFile(null); onDone() }}><X size={13} /> Отмена</button></div>}
      </div>
      <div className="bt-entry-grid">
        <div className="field"><label>Время на истории</label><input type="datetime-local" value={f.at} onChange={(ev) => set({ at: ev.target.value })} /></div>
        <div className="field"><label>Направление</label>
          <div className="seg"><button className={f.direction === 'long' ? 'on' : ''} onClick={() => set({ direction: 'long' })}>Лонг</button>
            <button className={f.direction === 'short' ? 'on' : ''} onClick={() => set({ direction: 'short' })}>Шорт</button></div></div>
        <div className="field"><label>Вход</label><input inputMode="decimal" value={f.entry} onChange={(ev) => set({ entry: ev.target.value })} /></div>
        <div className="field"><label>Стоп</label><input inputMode="decimal" value={f.stop} onChange={(ev) => set({ stop: ev.target.value })} /></div>
        <div className="field"><label>Тейк</label><input inputMode="decimal" value={f.take} onChange={(ev) => set({ take: ev.target.value })} placeholder="план" /></div>
        <div className="field"><label>Выход</label><input inputMode="decimal" value={f.exit} onChange={(ev) => set({ exit: ev.target.value })} /></div>
        <div className="field"><label>Результат, R</label>
          <input inputMode="decimal" value={byPrices ? (rPreview != null ? num(rPreview, 2) : 'стоп не с той стороны') : f.r} disabled={byPrices}
            onChange={(ev) => set({ r: ev.target.value })} placeholder="−1, 2,5…" className={byPrices ? cls(rPreview) : undefined} /></div>
        <div className="field bt-tags"><label>Теги</label><input list="bt-tags" value={f.tags} onChange={(ev) => set({ tags: ev.target.value })} placeholder="через запятую" />
          <datalist id="bt-tags">{bt.tags.map((t) => <option key={t} value={t} />)}</datalist></div>
        <div className="field bt-comment"><label>Комментарий</label><input value={f.comment} onChange={(ev) => set({ comment: ev.target.value })} placeholder="что увидел, почему вышел" /></div>
        <div className="field"><label>Скриншот</label>
          <div className="row" style={{ gap: 6 }}>
            {preview ? <img src={preview} alt="" className="bt-thumb" /> : null}
            <button className="btn btn-sm" onClick={() => input.current?.click()} title="Выбрать файл или Ctrl+V"><ImagePlus size={13} /></button>
            <input ref={input} type="file" accept="image/*" hidden onChange={(ev) => { pick(ev.target.files?.[0]); ev.target.value = '' }} />
          </div></div>
        <div className="field" style={{ alignSelf: 'end' }}><button className="btn btn-primary" disabled={!ok} onClick={save}>{editing ? 'Сохранить' : 'Добавить'}</button></div>
      </div>
    </div>
  )
}

function GroupTable({ title, rows, name }: { title: string; rows: Group[]; name?: (g: Group) => ReactNode }) {
  if (!rows.length) return null
  return (
    <div className="card">
      <div className="card-head"><h3>{title}</h3></div>
      <table className="table compact">
        <thead><tr><th /><th className="r">Сделок</th><th className="r">WR</th><th className="r">EV</th><th className="r">Итог</th></tr></thead>
        <tbody>{rows.map((g) => (
          <tr key={String(g.name)}><td>{name ? name(g) : g.name}</td><td className="r num">{g.trades}</td><td className="r num">{pct(g.win_rate, 0)}</td>
            <td className={`r num ${cls(g.ev)}`}>{rMult(g.ev)}</td><td className={`r num ${cls(g.sum_r)}`}>{rMult(g.sum_r)}</td></tr>
        ))}</tbody>
      </table>
    </div>
  )
}

/** Кривая бэктеста: накопленный R или баланс симулированного счёта — переключателем, одна ось. */
function Curve({ bt }: { bt: Bt }) {
  const t = useChartTokens()
  const pts = bt.stats.curve
  const option = useMemo(() => {
    const ys = pts.map((p) => p.cum_r)
    const base = 0
    return {
      ...baseOption(t),
      grid: { left: 8, right: 16, top: 16, bottom: 4, containLabel: true },
      tooltip: { ...baseOption(t).tooltip, trigger: 'axis' as const,
        formatter: (ps: unknown) => {
          const i = (ps as { dataIndex: number }[])[0].dataIndex
          if (i === 0) return 'Старт'
          const p = pts[i - 1]
          const tr = bt.trades.find((x) => x.id === p.id)
          return `#${i} · ${dayjs(p.at).format('DD.MM.YYYY HH:mm')}<br/>сделка <b>${rMult(tr?.net_r)}</b><br/>итог ${rMult(p.cum_r)}`
        } },
      xAxis: { type: 'category' as const, data: [0, ...pts.map((_, i) => i + 1)], ...axisStyle(t), splitLine: { show: false },
        axisLabel: { color: t.muted, fontSize: 10, hideOverlap: true } },
      yAxis: { type: 'value' as const, scale: true, ...axisStyle(t),
        axisLabel: { color: t.muted, fontSize: 11, formatter: (v: number) => `${v}R` } },
      series: [{
        type: 'line' as const, data: [base, ...ys], showSymbol: false, lineStyle: { width: 2, color: t.accent },
        areaStyle: { color: { type: 'linear' as const, x: 0, y: 0, x2: 0, y2: 1, colorStops: [{ offset: 0, color: t.accent + '33' }, { offset: 1, color: t.accent + '00' }] } },
        markLine: { silent: true, symbol: 'none', label: { show: false }, data: [{ yAxis: base, lineStyle: { color: t.axis, type: 'dashed' as const } }] },
      }],
    } as unknown as EChartsOption
  }, [pts, t, bt])
  return (
    <div className="card">
      <div className="card-head"><h3>Кривая</h3><span className="hint">накопленный R{bt.fee_r ? ' за вычетом комиссии' : ''}; по оси — номер сделки</span></div>
      <EChart option={option} height={260} ariaLabel="Кривая бэктеста" />
    </div>
  )
}

const rr = (v: number) => rMult(v)

/** Вердикт: работает ли стратегия — по 95% доверительному интервалу матожидания. */
function VerdictCard({ v }: { v: Verdict }) {
  const meta = VERDICT[v.status]
  const text: Record<VerdictStatus, ReactNode> = {
    works: <>С 95% уверенностью матожидание выше нуля: истинное значение — от {rr(v.ci_low)} до {rr(v.ci_high)} на сделку. Плюс не случаен.</>,
    likely: <>Матожидание выше нуля даже по нижней границе ({rr(v.ci_low)}), но сделок всего {v.trades} — доберите хотя бы до 30, чтобы исключить везение.</>,
    unproven: <>Плюс есть ({rr(v.ev)} на сделку), но пока он может быть случайностью: истинное матожидание где-то от {rr(v.ci_low)} до {rr(v.ci_high)}.
      {v.more ? <> Чтобы подтвердить, нужно ещё ≈ {v.more} сделок с такими же результатами.</> : null}</>,
    weak: <>Матожидание {rr(v.ev)} — стратегия в среднем не зарабатывает. Даже в лучшем случае (до {rr(v.ci_high)}) плюс небольшой.</>,
    fails: <>Даже верхняя граница матожидания ({rr(v.ci_high)}) ниже нуля — стратегия теряет на каждой сделке в среднем {rr(v.ev)}.</>,
    few: <>Сделок {v.trades} — для вывода мало. Запишите хотя бы 10, а лучше 30 и больше.</>,
  }
  // шкала R: интервал матожидания, точка — текущее, вертикаль — ноль
  const lo = Math.min(v.ci_low, -0.25), hi = Math.max(v.ci_high, 0.25)
  const pad = (hi - lo) * 0.08
  const X = (x: number) => `${((x - lo + pad) / (hi - lo + 2 * pad)) * 100}%`
  return (
    <div className={`card verdict ${meta.tone}`}>
      <div className="verdict-head"><span className={`verdict-chip ${meta.tone}`}>{meta.label}</span>
        <span className="small muted">{v.trades} сделок · матожидание {rr(v.ev)} · 95% интервал {rr(v.ci_low)} … {rr(v.ci_high)}</span></div>
      <p style={{ margin: '8px 0 12px' }}>{text[v.status]}</p>
      {v.status !== 'few' && (
        <div className="ci-scale" aria-label={`Матожидание ${rr(v.ev)}, интервал от ${rr(v.ci_low)} до ${rr(v.ci_high)}`}>
          <i className="ci-zero" style={{ left: X(0) }}><span>0</span></i>
          <i className={`ci-band ${meta.tone}`} style={{ left: X(v.ci_low), width: `calc(${X(v.ci_high)} - ${X(v.ci_low)})` }} />
          <i className="ci-dot" style={{ left: X(v.ev) }} />
          <span className="ci-lab" style={{ left: X(v.ci_low) }}>{rr(v.ci_low)}</span>
          <span className="ci-lab" style={{ left: X(v.ci_high) }}>{rr(v.ci_high)}</span>
        </div>
      )}
    </div>
  )
}

/** Конспект: правила и выводы — сохраняются, когда уходите из поля. */
function Notes({ bt }: { bt: Bt }) {
  const qc = useQueryClient()
  const toast = useToast()
  const [c, setC] = useState(bt.conclusions ?? '')
  useEffect(() => setC(bt.conclusions ?? ''), [bt.conclusions])
  const save = async () => {
    if ((bt.conclusions ?? '') === c) return
    try {
      await api.put(`/api/backtests/${bt.id}`, { ...btBody(bt), conclusions: c || null })
      qc.invalidateQueries({ queryKey: ['backtest', bt.id] })
    } catch (e) {
      toast('error', (e as Error).message)
    }
  }
  return (
    <div className="grid grid-2">
      <div className="card"><div className="card-head"><h3>Правила теста</h3></div>
        {bt.rules ? <div style={{ whiteSpace: 'pre-wrap' }}>{bt.rules}</div> : <div className="muted small">Не записаны — добавьте в параметрах бэктеста.</div>}</div>
      <div className="card"><div className="card-head"><h3>Выводы</h3><span className="hint">сохраняется само</span></div>
        <textarea rows={5} style={{ width: '100%' }} value={c} onChange={(e) => setC(e.target.value)} onBlur={save}
          placeholder="Что работает, что нет, что поменять в правилах, брать ли сетап в реальную торговлю" /></div>
    </div>
  )
}

export default function BacktestPage() {
  const { id } = useParams()
  const bid = Number(id)
  const nav = useNavigate()
  const qc = useQueryClient()
  const toast = useToast()
  const q = useQuery({ queryKey: ['backtest', bid], queryFn: () => api.get<Bt>(`/api/backtests/${bid}`) })
  const [edit, setEdit] = useState(false)
  const [editing, setEditing] = useState<BtTrade | null>(null)
  const [big, setBig] = useState<string | null>(null)
  const bt = q.data
  if (q.isLoading) return <Loading />
  if (!bt) return <Empty>Бэктест не найден. <Link to="/backtests">К списку</Link></Empty>
  const st = bt.stats
  const h = st.headline
  const mc = st.monte_carlo
  const pickTrade = (tid: number) => {
    const t = bt.trades.find((x) => x.id === tid)
    if (t) { setEditing(t); window.scrollTo({ top: 0, behavior: 'smooth' }) }
  }
  const remove = async () => {
    if (!confirm(`Удалить бэктест «${bt.name}» со всеми сделками и скриншотами? Восстановить будет нельзя.`)) return
    await api.del(`/api/backtests/${bt.id}`)
    qc.invalidateQueries({ queryKey: ['backtests'] })
    nav('/backtests')
  }
  const delTrade = async (t: BtTrade) => {
    if (!confirm('Удалить сделку бэктеста?')) return
    try {
      await api.del(`/api/backtests/${bt.id}/trades/${t.id}`)
      if (editing?.id === t.id) setEditing(null)
      qc.invalidateQueries({ queryKey: ['backtest', bt.id] })
      qc.invalidateQueries({ queryKey: ['backtests'] })
    } catch (e) {
      toast('error', (e as Error).message)
    }
  }
  const sub = [bt.setup, bt.instrument, bt.timeframe, bt.period_from || bt.period_to ? `${fmtDate(bt.period_from)} — ${fmtDate(bt.period_to)}` : null].filter(Boolean).join(' · ')
  return (
    <>
      <div className="page-head">
        <Link to="/backtests" className="icon-btn" title="Все бэктесты"><ArrowLeft size={16} /></Link>
        <h1>{bt.name}</h1>
        {sub && <span className="sub">{sub}</span>}
        <div className="actions">
          <button className="btn" onClick={() => setEdit(true)}><Settings2 size={15} /> Параметры</button>
          <button className="btn" onClick={remove}><Trash2 size={15} /> Удалить</button>
        </div>
      </div>
      <div className="stack">
        <TradeEntry bt={bt} editing={editing} onDone={() => setEditing(null)} />
        {!h.trades ? <Empty>Запишите первую сделку — статистика появится сразу.</Empty> : <>
          {st.verdict && <VerdictCard v={st.verdict} />}
          <div className="tiles6">
            <Tile label="Сделок" prev={<>{h.first ? `${fmtDate(h.first)} — ${fmtDate(h.last)}` : ''}{h.per_month ? ` · ${num(h.per_month, 1)} в мес.` : ''}</>}>{h.trades}</Tile>
            <Tile label="Win rate · матожидание" title="Win rate без безубытков (|R| ≤ 0,05); матожидание — средний R на сделку после комиссии"
              prev={<>{h.wins} / {h.losses} / {h.be} · безубыточный WR {h.breakeven_win_rate != null ? pct(h.breakeven_win_rate, 0) : '—'}</>}>
              {pct(h.win_rate, 1)} <small className={cls(h.ev)}>{rMult(h.ev)}</small></Tile>
            <Tile label="Профит-фактор · payoff" title="Сумма прибыльных R к сумме убыточных; payoff — средняя прибыль к среднему убытку"
              prev={<>ср. прибыль {rMult(h.avg_win_r)} · убыток {rMult(h.avg_loss_r)}{h.avg_planned_rr != null ? ` · план RR ${num(h.avg_planned_rr, 2)}` : ''}</>}>
              {h.profit_factor != null ? num(h.profit_factor, 2) : '—'} <small className="muted">{h.payoff != null ? num(h.payoff, 2) : '—'}</small></Tile>
            <Tile label="Итог" prev={<>{h.best ? `лучшая ${rMult(h.best.r)}` : ''}{h.worst ? ` · худшая ${rMult(h.worst.r)}` : ''}</>}>
              <span className={cls(h.sum_r)}>{rMult(h.sum_r)}</span></Tile>
            <Tile label="Просадка" title="Самое глубокое падение накопленного R от максимума"
              prev={<>{h.drawdown.r < 0 ? (h.drawdown.recovered ? 'отыграна' : 'не отыграна') : 'не было'}</>}>
              <span className={cls(h.drawdown.r)}>{rMult(h.drawdown.r)}</span></Tile>
            <Tile label="Серии" title="Самые длинные серии прибыльных и убыточных сделок подряд" prev={<>подряд: прибыльных · убыточных</>}>
              <span className="pos">{h.win_streak}</span> <small className="neg">{h.loss_streak}</small></Tile>
            <Tile label="SQN" title="System Quality Number (Van Tharp): √N × матожидание / разброс R. До 1,6 — слабо, 2–3 — хорошо, выше 3 — отлично"
              prev={<>разброс R {h.std_r != null ? num(h.std_r, 2) : '—'} · {h.sqn == null ? 'мало сделок' : h.sqn < 1.6 ? 'слабо' : h.sqn < 2 ? 'средне' : h.sqn < 3 ? 'хорошо' : 'отлично'}</>}>
              {h.sqn != null ? num(h.sqn, 2) : '—'}</Tile>
            <Tile label="Чего ждать (Монте-Карло)" title={mc ? `Те же сделки перемешаны ${mc.runs} раз: в 95% случаев просадка не глубже и серия убытков не длиннее этих` : 'Нужно хотя бы 10 сделок'}
              prev={mc ? <>серия убытков до {mc.streak_95} · в половине случаев {rMult(mc.dd_median)}</> : 'нужно ≥ 10 сделок'}>
              {mc ? <span className="neg">{rMult(mc.dd_95)}</span> : '—'}</Tile>
          </div>
          <Curve bt={bt} />
          <div className="card">
            <div className="card-head"><h3>Сделка за сделкой</h3><span className="hint">R каждой сделки; клик — изменить</span></div>
            <TradeBars bars={st.bars} onPick={pickTrade} />
          </div>
          <div className="grid grid-2">
            <div className="card">
              <div className="card-head"><h3>Распределение R</h3><span className="hint">точка — сделка</span></div>
              <RDistribution d={st.distribution} onPick={pickTrade} />
            </div>
            <div className="stack">
              <GroupTable title="Лонг и шорт" rows={st.direction} />
              <GroupTable title="Дни недели" rows={st.weekday.filter((w) => w.trades).map((w) => ({ ...w, name: w.day }))} />
            </div>
          </div>
          <div className="grid grid-2">
            <GroupTable title="Часы входа" rows={st.hours} name={(g) => `${String(g.name).padStart(2, '0')}:00`} />
            <GroupTable title="Теги" rows={st.tags} />
            <GroupTable title="Месяцы истории" rows={st.months.map((m) => ({ name: dayjs(m.month + '-01').format('MMM YYYY'), trades: m.trades, sum_r: m.sum_r,
              ev: m.sum_r / m.trades, win_rate: NaN }))} />
          </div>
        </>}
        {bt.trades.length > 0 && (
          <div className="card" style={{ overflowX: 'auto' }}>
            <div className="card-head"><h3>Сделки</h3><span className="hint">новые сверху; клик по строке — изменить</span></div>
            <table className="table">
              <thead><tr><th>#</th><th>Время</th><th /><th className="r">Вход</th><th className="r">Стоп</th><th className="r">Тейк</th><th className="r">Выход</th>
                <th className="r">План RR</th><th className="r">R</th><th>Теги</th><th>Комментарий</th><th /><th /></tr></thead>
              <tbody>
                {[...bt.trades].reverse().map((t, i) => (
                  <tr key={t.id} className={`clickable ${editing?.id === t.id ? 'selected' : ''}`} onClick={() => pickTrade(t.id)}>
                    <td className="muted num">{bt.trades.length - i}</td>
                    <td className="nowrap">{dayjs(t.at).format('DD.MM.YYYY HH:mm')}</td>
                    <td><span className={`badge ${t.direction === 'long' ? 'badge-pos' : 'badge-neg'}`}>{t.direction === 'long' ? 'Лонг' : 'Шорт'}</span></td>
                    <td className="r num">{fmtPrice(t.entry)}</td><td className="r num">{fmtPrice(t.stop)}</td>
                    <td className="r num">{fmtPrice(t.take)}</td><td className="r num">{fmtPrice(t.exit)}</td>
                    <td className="r num">{t.planned_rr != null ? num(t.planned_rr, 2) : '—'}</td>
                    <td className={`r num ${t.outcome === 'win' ? 'pos' : t.outcome === 'loss' ? 'neg' : 'muted'}`} title={bt.fee_r ? `${rMult(t.r)} до комиссии` : undefined}><b>{rMult(t.net_r)}</b></td>
                    <td>{t.tags.map((x) => <span key={x} className="badge" style={{ marginRight: 4 }}>{x}</span>)}</td>
                    <td className="small" style={{ maxWidth: 280 }}>{t.comment}</td>
                    <td>{t.thumb_url && <img src={t.thumb_url} alt="" className="bt-thumb" onClick={(e) => { e.stopPropagation(); setBig(t.image_url) }} />}</td>
                    <td className="nowrap">
                      <button className="icon-btn" title="Изменить" onClick={(e) => { e.stopPropagation(); pickTrade(t.id) }}><Pencil size={13} /></button>
                      <button className="icon-btn" title="Удалить" onClick={(e) => { e.stopPropagation(); delTrade(t) }}><Trash2 size={13} /></button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <Notes bt={bt} />
      </div>
      {edit && <BacktestModal bt={bt} onClose={() => setEdit(false)} />}
      {big && <div className="bt-lightbox" onClick={() => setBig(null)}><img src={big} alt="" /></div>}
    </>
  )
}
