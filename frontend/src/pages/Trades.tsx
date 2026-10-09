import { useQuery, useQueryClient } from '@tanstack/react-query'
import TradeCardModal from '../components/TradeCard'
import { ArrowDownUp, CalendarDays, Share2, Check, ChevronLeft, ChevronRight, Download, Eye, Image as ImageIcon, LayoutGrid, Rows3, Trash2, X } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, downloadUrl } from '../api'
import FiltersBar from '../components/FiltersBar'
import Lightbox from '../components/Lightbox'
import { DirBadge, Empty, GradeBadge, InstrumentLabel, Loading, PnlBadge, RBadge, RetBadge } from '../components/ui'
import { useLive } from '../live'
import { DIRECTION_RU, fmtDateTime, fmtDuration, money, pct, rMult, STATUS_RU, WEEKDAYS } from '../format'
import { useAccounts, useCurrentAccount, useScopeParams, useToast } from '../store'
import type { Currency, Summary, Trade } from '../types'
import dayjs from 'dayjs'
import { SidePanel } from './Dashboard'

interface ListResp {
  total: number
  currency: Summary['currency']
  items: Trade[]
}

const COLS: { key: string; label: string; sort?: string; right?: boolean }[] = [
  { key: 'seq', label: '№', sort: 'date' },
  { key: 'date', label: 'Дата', sort: 'date' },
  { key: 'inst', label: 'Инструмент', sort: 'instrument' },
  { key: 'dir', label: 'Позиция' },
  { key: 'setup', label: 'Сетап', sort: 'setup' },
  { key: 'grade', label: 'Оценка', sort: 'grade' },
  { key: 'tf', label: 'ТФ' },
  { key: 'dur', label: 'Длит.', sort: 'duration' },
  { key: 'tags', label: 'Теги' },
  { key: 'risk', label: 'Риск', sort: 'risk', right: true },
  { key: 'pnl', label: 'P&L', sort: 'pnl', right: true },
  { key: 'r', label: 'R', sort: 'r', right: true },
  { key: 'ret', label: 'Доходность', sort: 'ret', right: true },
  { key: 'shots', label: 'Скрины' },
]

export default function Trades() {
  const params = useScopeParams()
  const acc = useCurrentAccount()
  const nav = useNavigate()
  const qc = useQueryClient()
  const toast = useToast()
  const [sort, setSort] = useState({ by: 'date', order: 'desc' })
  const [selected, setSelected] = useState<Set<number>>(new Set())
  const [focus, setFocus] = useState(-1)  // −1 — строка не выбрана, пока не нажаты ↑↓ / j k
  const [lb, setLb] = useState<{ item: number; image: number } | null>(null)
  const [shareCard, setShareCard] = useState<Trade | null>(null)
  const [view, setView] = useState<'table' | 'gallery' | 'calendar'>(() => {
    try { return (localStorage.getItem('tj.tradesView') as 'table') || 'table' } catch { return 'table' }
  })
  const changeView = (v: typeof view) => { setView(v); try { localStorage.setItem('tj.tradesView', v) } catch { /* ignore */ } }

  const list = useQuery({
    queryKey: ['trades', params, sort],
    queryFn: () => api.get<ListResp>('/api/trades', { ...params, sort: sort.by, order: sort.order }),
  })
  const summary = useQuery({ queryKey: ['summary', params], queryFn: () => api.get<Summary>('/api/stats/summary', params) })
  const items = useMemo(() => list.data?.items ?? [], [list.data])
  const live = useLive(items.some((t) => t.status === 'open'))
  const ccy = list.data?.currency ?? 'RUB'
  const accounts = useAccounts()
  const combined = !acc
  const showAccount = combined && (accounts.data ?? []).filter((a) => !a.archived).length > 1

  useEffect(() => {
    const h = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement
      if (['INPUT', 'TEXTAREA', 'SELECT'].includes(t.tagName) || lb) return
      if (e.key === 'j' || e.key === 'ArrowDown') { e.preventDefault(); setFocus((f) => Math.min(f + 1, items.length - 1)) }
      if (e.key === 'k' || e.key === 'ArrowUp') { e.preventDefault(); setFocus((f) => Math.max(f - 1, 0)) }
      if (e.key === 'Escape') setFocus(-1)
      if (e.key === 'Enter' && items[focus]) nav(`/trades/${items[focus].id}`)
      if (e.key === ' ' && items[focus]?.media.some((m) => m.url)) { e.preventDefault(); setLb({ item: focus, image: 0 }) }
    }
    window.addEventListener('keydown', h)
    return () => window.removeEventListener('keydown', h)
  }, [items, focus, nav, lb])

  const toggleSort = (by: string) => setSort((s) => ({ by, order: s.by === by && s.order === 'desc' ? 'asc' : 'desc' }))
  const allSelected = items.length > 0 && items.every((t) => selected.has(t.id))

  const deleteSelected = async () => {
    if (!confirm(`Удалить ${selected.size} сделок без возможности восстановления? Скриншоты и картинки разбора удалятся с диска.`)) return
    let backups = 0
    for (const id of selected) backups = Math.max(backups, (await api.del<{ backups: number }>(`/api/trades/${id}`))?.backups ?? 0)
    setSelected(new Set())
    qc.invalidateQueries()
    toast('ok', 'Сделки удалены')
    if (backups) toast('warn', `Они остались в резервных копиях (${backups}) — удалите их в «Импорт и экспорт», если нужно`)
  }

  const togglePlan = async (t: Trade) => {
    // в списке комментарий укорочен — берём полную сделку
    const full = await api.get<Trade>(`/api/trades/${t.id}`)
    await api.put(`/api/trades/${t.id}`, {
      account_id: full.account_id, instrument_id: full.instrument?.id, direction: full.direction, entry_at: full.entry_at,
      exit_at: full.exit_at, setup: full.setup, grade: full.grade, currency: full.currency, fx_rate_manual: full.fx_rate_manual,
      risk_pct: full.risk_pct, entry_price: full.entry_price, exit_price: full.exit_price, stop_loss: full.stop_loss,
      volume: full.volume, pnl: full.pnl, commission: full.commission, plan_followed: !full.plan_followed,
      comment: full.comment, tags: full.tags, note_ids: full.notes.map((n) => n.id),
    })
    qc.invalidateQueries()
  }

  return (
    <>
      <div className="page-head">
        <h1>Журнал сделок</h1>
        <span className="sub">{list.data ? `${list.data.total} сделок` : ''} · ↑↓ / j k — выбор, Enter — открыть, Пробел — скрины</span>
        <div className="actions">
          <div className="seg" aria-label="Вид">
            <button className={view === 'table' ? 'on' : ''} onClick={() => changeView('table')} title="Таблица"><Rows3 size={15} /></button>
            <button className={view === 'gallery' ? 'on' : ''} onClick={() => changeView('gallery')} title="Галерея"><LayoutGrid size={15} /></button>
            <button className={view === 'calendar' ? 'on' : ''} onClick={() => changeView('calendar')} title="Календарь"><CalendarDays size={15} /></button>
          </div>
          {selected.size > 0 && (
            <>
              <button className="btn btn-danger" onClick={deleteSelected}><Trash2 size={15} /> Удалить ({selected.size})</button>
              <button className="btn btn-ghost" onClick={() => setSelected(new Set())}><X size={15} /></button>
            </>
          )}
          <a className="btn" href={downloadUrl('/api/export/xlsx', params)}><Download size={15} /> Excel</a>
          <a className="btn" href={downloadUrl('/api/export/csv', params)}><Download size={15} /> CSV</a>
          <a className="btn" href={downloadUrl('/api/share/trades', params)} title="Сделки по фильтрам одним HTML-файлом со скриншотами — без денег: только R, % риска и текст"><Share2 size={15} /> Поделиться</a>
        </div>
      </div>
      <FiltersBar />
      <div className="split">
        {view === 'gallery' && list.data ? (
          <Gallery items={items} ccy={ccy} onOpen={(id) => nav(`/trades/${id}`)} onShots={(i) => setLb({ item: i, image: 0 })} />
        ) : view === 'calendar' && list.data ? (
          <TradeCalendar items={items} ccy={ccy} onOpen={(id) => nav(`/trades/${id}`)} />
        ) : (
        <div className={`card ${list.isFetching ? 'loading-fade' : ''}`} style={{ padding: 0 }}>
          {!list.data ? <Loading /> : items.length === 0 ? <Empty>Сделок не найдено</Empty> : (
            <div className="table-wrap" style={{ maxHeight: 'calc(100vh - 230px)' }}>
              <table className="table">
                <thead>
                  <tr>
                    <th><input type="checkbox" checked={allSelected} onChange={() => setSelected(allSelected ? new Set() : new Set(items.map((t) => t.id)))} aria-label="Выбрать все" /></th>
                    <th>Действия</th>
                    {showAccount && <th>Счёт</th>}
                    {COLS.map((c) => (
                      <th key={c.key} className={`${c.sort ? 'sortable' : ''} ${c.right ? 'r' : ''}`} onClick={() => c.sort && toggleSort(c.sort)}>
                        {c.label} {c.sort && <ArrowDownUp size={12} style={{ opacity: sort.by === c.sort ? 1 : 0.35, verticalAlign: -1 }} />}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {items.map((t, i) => {
                    const c = t.calc
                    const shots = t.media.filter((m) => m.url)
                    return (
                      <tr key={t.id} className={`clickable ${c?.violation ? 'violation' : ''} ${i === focus ? 'focus' : ''}`}
                        onClick={() => nav(`/trades/${t.id}`)} title={c?.violation ? 'Сделка при превышенном лимите' : undefined}
                        style={{ opacity: t.status === 'missed' ? 0.7 : 1 }}>
                        <td onClick={(e) => e.stopPropagation()}>
                          <input type="checkbox" checked={selected.has(t.id)} onChange={(e) => {
                            const s = new Set(selected)
                            if (e.target.checked) s.add(t.id)
                            else s.delete(t.id)
                            setSelected(s)
                          }} aria-label="Выбрать" />
                        </td>
                        <td onClick={(e) => e.stopPropagation()}>
                          <div className="row" style={{ gap: 6 }}>
                            <button className="icon-btn" title="Открыть" onClick={() => nav(`/trades/${t.id}`)}><Eye size={15} /></button>
                            <button className="icon-btn" title="Скриншоты" disabled={!shots.length} style={{ opacity: shots.length ? 1 : 0.35 }}
                              onClick={() => setLb({ item: i, image: 0 })}><ImageIcon size={15} /></button>
                            <button className="icon-btn" title="Карточка сделки" onClick={() => setShareCard(t)}><Share2 size={15} /></button>
                            <button className={`icon-btn ${t.plan_followed ? 'active' : ''}`} title={t.plan_followed ? 'План соблюдён' : t.plan_followed === false ? 'План нарушен' : 'Не отмечено'}
                              onClick={() => togglePlan(t)} style={{ color: t.plan_followed ? 'var(--pos)' : t.plan_followed === false ? 'var(--neg)' : undefined }}>
                              {t.plan_followed === false ? <X size={15} /> : <Check size={15} />}
                            </button>
                          </div>
                        </td>
                        {showAccount && <td><span className="row nowrap"><i className="acc-dot" style={{ background: t.account?.color ?? 'var(--s1)' }} />{t.account?.name}</span></td>}
                        <td className="num muted">{c?.seq ?? '—'}{t.parent_id && <span className="badge" title="Копия сделки" style={{ marginLeft: 4 }}>⧉</span>}</td>
                        <td className="nowrap">{fmtDateTime(t.entry_at)}</td>
                        <td style={{ minWidth: 160 }}><InstrumentLabel i={t.instrument} sub={t.currency !== ccy ? t.currency : t.instrument?.exchange ?? undefined} /></td>
                        <td><DirBadge d={t.direction} /></td>
                        <td className="small clip" title={t.setup ?? ''}>{t.setup ?? <span className="muted">—</span>}</td>
                        <td><GradeBadge g={t.grade} />{t.risk_mismatch && <span title="Риск не соответствует оценке" className="badge badge-warn" style={{ marginLeft: 4 }}>!</span>}</td>
                        <td className="small">{t.timeframe ?? <span className="muted">—</span>}</td>
                        <td className="small nowrap">{fmtDuration(t.duration_min)}</td>
                        <td>{t.tags.map((x) => <span key={x} className="badge badge-blue" style={{ marginRight: 4 }}>#{x}</span>)}</td>
                        <td className="r num">{pct(t.risk_pct, 1)}</td>
                        {c ? (
                          <>
                            <td className="r"><PnlBadge v={c.net_base} ccy={combined ? ccy : t.account?.base_currency ?? ccy} /></td>
                            <td className="r"><RBadge v={c.r} /></td>
                            <td className="r"><RetBadge v={c.ret} /></td>
                          </>
                        ) : (
                          <>
                            <td className="r">{live.byTrade.get(t.id)?.unrealized_base != null
                              ? <span title={`Нереализованный P&L · ${live.byTrade.get(t.id)!.source} · цена ${live.byTrade.get(t.id)!.price}`}>
                                  <PnlBadge v={live.byTrade.get(t.id)!.unrealized_base!} ccy={t.account?.base_currency ?? ccy} /> <span className="badge badge-blue">●</span></span>
                              : <StatusBadge t={t} />}</td>
                            <td className="r small muted">{t.potential_r != null ? `упущено ${rMult(t.potential_r)}` : live.byTrade.get(t.id)?.r != null ? <RBadge v={live.byTrade.get(t.id)!.r!} /> : '—'}</td>
                            <td className="r muted">—</td>
                          </>
                        )}
                        <td onClick={(e) => e.stopPropagation()}>
                          <div className="mini-thumbs">
                            {shots.slice(0, 3).map((m, k) => <img key={m.id} src={m.thumb_url!} alt="" onClick={() => setLb({ item: i, image: k })} />)}
                            {t.media.some((m) => m.link_only) && <span className="badge" title="Есть ссылки без превью">🔗</span>}
                          </div>
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
        )}
        {summary.data && summary.data.trades > 0 && <SidePanel s={summary.data} />}
      </div>
      {shareCard && <TradeCardModal trade={shareCard} onClose={() => setShareCard(null)} />}
      {lb && (
        <Lightbox items={items.map((t) => ({ trade: t, media: t.media }))} start={lb} currency={ccy}
          onClose={() => setLb(null)} onOpenTrade={(id) => nav(`/trades/${id}`)} />
      )}
    </>
  )
}


function StatusBadge({ t }: { t: Trade }) {
  if (t.status === 'open') return <span className="badge badge-blue">● {STATUS_RU.open}</span>
  if (t.status === 'missed') return <span className="badge">○ {STATUS_RU.missed}</span>
  return null
}

/** Галерея: карточки с первым скриншотом (как gallery-вид журнала в Notion). */
function Gallery({ items, ccy, onOpen, onShots }: { items: Trade[]; ccy: Currency; onOpen: (id: number) => void; onShots: (i: number) => void }) {
  const [card, setCard] = useState<Trade | null>(null)
  if (!items.length) return <div className="card"><Empty>Сделок не найдено</Empty></div>
  return (
    <div className="gallery">
      {card && <TradeCardModal trade={card} onClose={() => setCard(null)} />}
      {items.map((t, i) => {
        const cover = t.media.find((m) => m.url)
        const c = t.calc
        return (
          <div key={t.id} className={`gcard ${c?.violation ? 'violation' : ''}`} onClick={() => onOpen(t.id)}>
            <div className="gcover" onClick={(e) => { if (cover) { e.stopPropagation(); onShots(i) } }}>
              {cover ? <img src={cover.thumb_url!} alt="" loading="lazy" /> : <span className="muted small">нет скриншота</span>}
            </div>
            <div className="gbody">
              <div className="row"><InstrumentLabel i={t.instrument} sub={fmtDateTime(t.entry_at)} />
                <button className="icon-btn" style={{ marginLeft: 'auto', width: 30, height: 30 }} title="Карточка сделки"
                  onClick={(e) => { e.stopPropagation(); setCard(t) }}><Share2 size={14} /></button>
              </div>
              <div className="row wrap" style={{ gap: 6 }}>
                <DirBadge d={t.direction} />
                {c ? <PnlBadge v={c.net_base} ccy={ccy} /> : <StatusBadge t={t} />}
                {c && <RBadge v={c.r} />}
                <GradeBadge g={t.grade} />
              </div>
              <div className="small muted" style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                {[t.setup, t.timeframe, ...t.executions].filter(Boolean).join(' · ') || DIRECTION_RU[t.direction]}
              </div>
            </div>
          </div>
        )
      })}
    </div>
  )
}

/** Календарь месяца: P&L дня и сделки (Calendar-вид журнала в Notion). */
function TradeCalendar({ items, ccy, onOpen }: { items: Trade[]; ccy: Currency; onOpen: (id: number) => void }) {
  const latest = items.length ? dayjs(items[0].entry_at) : dayjs()
  const [month, setMonth] = useState(latest.startOf('month'))
  const byDay = new Map<string, Trade[]>()
  for (const t of items) {
    const k = dayjs(t.entry_at).format('YYYY-MM-DD')
    byDay.set(k, [...(byDay.get(k) ?? []), t])
  }
  const start = month.startOf('week')
  const days = Array.from({ length: 42 }, (_, i) => start.add(i, 'day'))
  const weeks = days[35].month() === month.month() ? 6 : 5
  const monthPnl = items.filter((t) => t.calc && dayjs(t.entry_at).isSame(month, 'month')).reduce((a, t) => a + t.calc!.net_base, 0)
  return (
    <div className="card">
      <div className="card-head">
        <button className="icon-btn" onClick={() => setMonth(month.subtract(1, 'month'))} aria-label="Предыдущий месяц"><ChevronLeft size={16} /></button>
        <h3 style={{ textTransform: 'capitalize', minWidth: 140, textAlign: 'center' }}>{month.format('MMMM YYYY')}</h3>
        <button className="icon-btn" onClick={() => setMonth(month.add(1, 'month'))} aria-label="Следующий месяц"><ChevronRight size={16} /></button>
        <span className={`badge ${monthPnl > 0 ? 'badge-pos' : monthPnl < 0 ? 'badge-neg' : ''}`} style={{ marginLeft: 8 }}>{money(monthPnl, ccy, { sign: true })}</span>
      </div>
      <div className="cal">
        {WEEKDAYS.map((w) => <div key={w} className="cal-h">{w}</div>)}
        {days.slice(0, weeks * 7).map((d) => {
          const k = d.format('YYYY-MM-DD')
          const ts = byDay.get(k) ?? []
          const pnl = ts.reduce((a, t) => a + (t.calc?.net_base ?? 0), 0)
          const closed = ts.filter((t) => t.calc)
          return (
            <div key={k} className={`cal-d ${d.month() !== month.month() ? 'out' : ''} ${closed.length ? (pnl > 0 ? 'win' : pnl < 0 ? 'loss' : '') : ''}`}>
              <div className="row"><span className="small muted">{d.date()}</span>
                {closed.length > 0 && <b className={`small num ${pnl > 0 ? 'pos' : pnl < 0 ? 'neg' : ''}`} style={{ marginLeft: 'auto' }}>{money(pnl, ccy, { sign: true, compact: true })}</b>}
              </div>
              {ts.slice(0, 3).map((t) => (
                <div key={t.id} className="cal-t" onClick={() => onOpen(t.id)} title={t.comment ?? ''}>
                  <span className={t.calc ? (t.calc.net_base > 0 ? 'pos' : t.calc.net_base < 0 ? 'neg' : '') : 'muted'}>●</span> {t.instrument?.symbol}
                  {t.calc ? ` ${rMult(t.calc.r)}` : ` · ${STATUS_RU[t.status].toLowerCase()}`}
                </div>
              ))}
              {ts.length > 3 && <div className="small muted">ещё {ts.length - 3}</div>}
            </div>
          )
        })}
      </div>
    </div>
  )
}
