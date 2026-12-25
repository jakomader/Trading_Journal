import { useQuery, useQueryClient } from '@tanstack/react-query'
import TradeCardModal from '../components/TradeCard'
import {
  ArrowDownUp,
  CalendarDays,
  Share2,
  Check,
  ChevronLeft,
  ChevronRight,
  Download,
  LayoutGrid,
  Rows3,
  Trash2,
  X,
} from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, downloadUrl } from '../api'
import FiltersBar from '../components/FiltersBar'
import Lightbox from '../components/Lightbox'
import {
  DirBadge,
  Empty,
  GradeBadge,
  InstrumentLabel,
  Loading,
  PnlBadge,
  RBadge,
  RetBadge,
  Stat,
} from '../components/ui'
import { useLive } from '../live'
import {
  DIRECTION_RU,
  fmtDateTime,
  fmtDuration,
  money,
  num,
  pct,
  rMult,
  STATUS_RU,
  WEEKDAYS,
} from '../format'
import { useAccounts, useCurrentAccount, useScopeParams, useToast } from '../store'
import type { Currency, Summary, Trade } from '../types'
import dayjs from 'dayjs'

interface ListResp {
  total: number
  currency: Summary['currency']
  items: Trade[]
}

// Сначала что и чем кончилось, потом подробности; порядок ячеек в строке таблицы - тот же.
const COLS: { key: string; label: string; sort?: string; right?: boolean }[] = [
  { key: 'date', label: 'Дата', sort: 'date' },
  { key: 'inst', label: 'Инструмент', sort: 'instrument' },
  { key: 'dir', label: 'Позиция' },
  { key: 'pnl', label: 'P&L', sort: 'pnl', right: true },
  { key: 'r', label: 'R', sort: 'r', right: true },
  { key: 'ret', label: 'Доходность', sort: 'ret', right: true },
  { key: 'setup', label: 'Сетап', sort: 'setup' },
  { key: 'grade', label: 'Оценка', sort: 'grade' },
  { key: 'plan', label: 'План' },
  { key: 'risk', label: 'Риск', sort: 'risk', right: true },
  { key: 'tf', label: 'ТФ' },
  { key: 'dur', label: 'Длит.', sort: 'duration' },
  { key: 'tags', label: 'Теги' },
  { key: 'shots', label: 'Скрины' },
]

export default function Trades() {
  const params = useScopeParams()
  const acc = useCurrentAccount()
  const nav = useNavigate()
  const queryClient = useQueryClient()
  const toast = useToast()
  const [sort, setSort] = useState({ by: 'date', order: 'desc' })
  const [selected, setSelected] = useState<Set<number>>(new Set())
  const [focus, setFocus] = useState(-1) // −1 - строка не выбрана, пока не нажаты ↑↓ / j k
  const [lightbox, setLightbox] = useState<{ item: number; image: number } | null>(null)
  const [shareCard, setShareCard] = useState<Trade | null>(null)
  const [view, setView] = useState<'table' | 'gallery' | 'calendar'>(() => {
    try {
      return (localStorage.getItem('tj.tradesView') as 'table') || 'table'
    } catch {
      return 'table'
    }
  })
  const changeView = (v: typeof view) => {
    setView(v)
    try {
      localStorage.setItem('tj.tradesView', v)
    } catch {
      /* ignore */
    }
  }

  const list = useQuery({
    queryKey: ['trades', params, sort],
    queryFn: () =>
      api.get<ListResp>('/api/trades', { ...params, sort: sort.by, order: sort.order }),
  })
  const summary = useQuery({
    queryKey: ['summary', params],
    queryFn: () => api.get<Summary>('/api/stats/summary', params),
  })
  const items = useMemo(() => list.data?.items ?? [], [list.data])
  const live = useLive(items.some((t) => t.status === 'open'))
  const ccy = list.data?.currency ?? 'RUB'
  const accounts = useAccounts()
  const combined = !acc
  const showAccount = combined && (accounts.data ?? []).filter((a) => !a.archived).length > 1

  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement
      if (['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName) || lightbox) return
      if (e.key === 'j' || e.key === 'ArrowDown') {
        e.preventDefault()
        setFocus((f) => Math.min(f + 1, items.length - 1))
      }
      if (e.key === 'k' || e.key === 'ArrowUp') {
        e.preventDefault()
        setFocus((f) => Math.max(f - 1, 0))
      }
      if (e.key === 'Escape') setFocus(-1)
      if (e.key === 'Enter' && items[focus]) nav(`/trades/${items[focus].id}`)
      if (e.key === ' ' && items[focus]?.media.some((m) => m.url)) {
        e.preventDefault()
        setLightbox({ item: focus, image: 0 })
      }
    }
    window.addEventListener('keydown', handler)
    return () => window.removeEventListener('keydown', handler)
  }, [items, focus, nav, lightbox])

  const toggleSort = (by: string) =>
    setSort((s) => ({ by, order: s.by === by && s.order === 'desc' ? 'asc' : 'desc' }))
  const allSelected = items.length > 0 && items.every((t) => selected.has(t.id))

  const deleteSelected = async () => {
    if (
      !confirm(
        `Удалить ${selected.size} сделок без возможности восстановления? Скриншоты и картинки разбора удалятся с диска.`,
      )
    )
      return
    let backups = 0
    for (const id of selected)
      backups = Math.max(
        backups,
        (await api.del<{ backups: number }>(`/api/trades/${id}`))?.backups ?? 0,
      )
    setSelected(new Set())
    queryClient.invalidateQueries()
    toast('ok', 'Сделки удалены')
    if (backups)
      toast(
        'warn',
        `Они остались в резервных копиях (${backups}) — удалите их в «Импорт и экспорт», если нужно`,
      )
  }

  const togglePlan = async (trade: Trade) => {
    // PUT заменяет сделку целиком: всё, что не передано, стирается, поэтому берём полную сделку и отправляем каждое поле
    const full = await api.get<Trade>(`/api/trades/${trade.id}`)
    await api.put(`/api/trades/${trade.id}`, {
      account_id: full.account_id,
      instrument_id: full.instrument?.id,
      direction: full.direction,
      entry_at: full.entry_at,
      exit_at: full.exit_at,
      setup: full.setup,
      grade: full.grade,
      currency: full.currency,
      fx_rate_manual: full.fx_rate_manual,
      risk_pct: full.risk_pct,
      entry_price: full.entry_price,
      exit_price: full.exit_price,
      stop_loss: full.stop_loss,
      volume: full.volume,
      pnl: full.pnl,
      commission: full.commission,
      plan_followed: !full.plan_followed,
      take_profit: full.take_profit,
      leverage: full.leverage,
      status: full.status,
      result_r: full.result_r,
      checklist: full.checklist,
      manage_checklist: full.manage_checklist,
      checklist_reasons: full.checklist_reasons,
      timeframe: full.timeframe,
      style: full.style,
      executions: full.executions,
      comment: full.comment,
      tags: full.tags,
      note_ids: full.notes.map((n) => n.id),
    })
    queryClient.invalidateQueries()
  }

  return (
    <>
      <div className="page-head">
        <h1>Журнал сделок</h1>
        <span className="sub">
          {list.data ? `${list.data.total} сделок` : ''} · ↑↓ / j k — выбор, Enter — открыть, Пробел
          — скрины
        </span>
        <div className="actions">
          <div className="seg" aria-label="Вид">
            <button
              className={view === 'table' ? 'on' : ''}
              onClick={() => changeView('table')}
              title="Таблица"
            >
              <Rows3 size={15} />
            </button>
            <button
              className={view === 'gallery' ? 'on' : ''}
              onClick={() => changeView('gallery')}
              title="Галерея"
            >
              <LayoutGrid size={15} />
            </button>
            <button
              className={view === 'calendar' ? 'on' : ''}
              onClick={() => changeView('calendar')}
              title="Календарь"
            >
              <CalendarDays size={15} />
            </button>
          </div>
          {selected.size > 0 && (
            <>
              <button className="btn btn-danger" onClick={deleteSelected}>
                <Trash2 size={15} /> Удалить ({selected.size})
              </button>
              <button className="btn btn-ghost" onClick={() => setSelected(new Set())}>
                <X size={15} />
              </button>
            </>
          )}
          <a className="btn" href={downloadUrl('/api/export/xlsx', params)}>
            <Download size={15} /> Excel
          </a>
          <a className="btn" href={downloadUrl('/api/export/csv', params)}>
            <Download size={15} /> CSV
          </a>
          <a
            className="btn"
            href={downloadUrl('/api/share/trades', params)}
            title="Сделки по фильтрам одним HTML-файлом со скриншотами — без денег: только R, % риска и текст"
          >
            <Share2 size={15} /> Поделиться
          </a>
        </div>
      </div>
      <FiltersBar />
      {summary.data && summary.data.trades > 0 && (
        <div className="stats-grid slim" style={{ marginBottom: 16 }}>
          <Stat
            label="Результат"
            value={money(summary.data.total_pnl, summary.data.currency, { sign: true })}
            cls={summary.data.total_pnl >= 0 ? 'pos' : 'neg'}
            foot={rMult(summary.data.total_r)}
          />
          <Stat
            label="Win rate"
            value={pct(summary.data.win_rate, 1)}
            foot={`${summary.data.wins} приб. · ${summary.data.losses} убыт. · ${summary.data.breakeven} БУ`}
          />
          <Stat
            label="Средняя прибыль"
            value={money(summary.data.avg_win, summary.data.currency)}
            cls="pos"
            foot={pct(summary.data.avg_win_pct, 2, true)}
          />
          <Stat
            label="Средний убыток"
            value={money(summary.data.avg_loss, summary.data.currency)}
            cls="neg"
            foot={pct(summary.data.avg_loss_pct, 2, true)}
          />
          <Stat
            label="Профит-фактор"
            value={summary.data.profit_factor === null ? '—' : num(summary.data.profit_factor, 2)}
            foot={`${summary.data.trades} сделок`}
          />
        </div>
      )}
      <div>
        {view === 'gallery' && list.data ? (
          <Gallery
            items={items}
            ccy={ccy}
            onOpen={(id) => nav(`/trades/${id}`)}
            onShots={(i) => setLightbox({ item: i, image: 0 })}
          />
        ) : view === 'calendar' && list.data ? (
          <TradeCalendar items={items} ccy={ccy} onOpen={(id) => nav(`/trades/${id}`)} />
        ) : (
          <div className={`card ${list.isFetching ? 'loading-fade' : ''}`} style={{ padding: 0 }}>
            {!list.data ? (
              <Loading />
            ) : items.length === 0 ? (
              <Empty>Сделок не найдено</Empty>
            ) : (
              <div className="table-wrap" style={{ maxHeight: 'calc(100vh - 230px)' }}>
                <table className="table">
                  <thead>
                    <tr>
                      <th>
                        <input
                          type="checkbox"
                          checked={allSelected}
                          onChange={() =>
                            setSelected(allSelected ? new Set() : new Set(items.map((t) => t.id)))
                          }
                          aria-label="Выбрать все"
                        />
                      </th>
                      {COLS.map((c) => (
                        <th
                          key={c.key}
                          className={`${c.sort ? 'sortable' : ''} ${c.right ? 'r' : ''}`}
                          onClick={() => c.sort && toggleSort(c.sort)}
                        >
                          {c.label}{' '}
                          {c.sort && (
                            <ArrowDownUp
                              size={12}
                              style={{ opacity: sort.by === c.sort ? 1 : 0.35, verticalAlign: -1 }}
                            />
                          )}
                        </th>
                      ))}
                      {showAccount && <th>Счёт</th>}
                      <th>№</th>
                      <th aria-label="Действия" />
                    </tr>
                  </thead>
                  <tbody>
                    {items.map((t, i) => {
                      const calc = t.calc
                      const shots = t.media.filter((m) => m.url)
                      return (
                        <tr
                          key={t.id}
                          className={`clickable ${calc?.violation ? 'violation' : ''} ${i === focus ? 'focus' : ''}`}
                          onClick={() => nav(`/trades/${t.id}`)}
                          title={calc?.violation ? 'Сделка при превышенном лимите' : undefined}
                          style={{ opacity: t.status === 'missed' ? 0.7 : 1 }}
                        >
                          <td onClick={(e) => e.stopPropagation()}>
                            <input
                              type="checkbox"
                              checked={selected.has(t.id)}
                              onChange={(e) => {
                                const s = new Set(selected)
                                if (e.target.checked) s.add(t.id)
                                else s.delete(t.id)
                                setSelected(s)
                              }}
                              aria-label="Выбрать"
                            />
                          </td>
                          <td className="nowrap">{fmtDateTime(t.entry_at)}</td>
                          <td style={{ minWidth: 160 }}>
                            <InstrumentLabel
                              instrument={t.instrument}
                              sub={
                                t.currency !== ccy
                                  ? t.currency
                                  : (t.instrument?.exchange ?? undefined)
                              }
                            />
                          </td>
                          <td>
                            <DirBadge direction={t.direction} />
                          </td>
                          {calc ? (
                            <>
                              <td className="r">
                                <PnlBadge
                                  value={calc.net_base}
                                  ccy={combined ? ccy : (t.account?.base_currency ?? ccy)}
                                />
                              </td>
                              <td className="r">
                                <RBadge value={calc.r} />
                              </td>
                              <td className="r">
                                <RetBadge value={calc.ret} />
                              </td>
                            </>
                          ) : (
                            <>
                              <td className="r">
                                {live.byTrade.get(t.id)?.unrealized_base != null ? (
                                  <span
                                    title={`Нереализованный P&L · ${live.byTrade.get(t.id)!.source} · цена ${live.byTrade.get(t.id)!.price}`}
                                  >
                                    <PnlBadge
                                      value={live.byTrade.get(t.id)!.unrealized_base!}
                                      ccy={t.account?.base_currency ?? ccy}
                                    />{' '}
                                    <span className="badge badge-blue">●</span>
                                  </span>
                                ) : (
                                  <StatusBadge trade={t} />
                                )}
                              </td>
                              <td className="r small muted">
                                {t.potential_r != null ? (
                                  `упущено ${rMult(t.potential_r)}`
                                ) : live.byTrade.get(t.id)?.r != null ? (
                                  <RBadge value={live.byTrade.get(t.id)!.r!} />
                                ) : (
                                  '—'
                                )}
                              </td>
                              <td className="r muted">—</td>
                            </>
                          )}
                          <td className="small clip" title={t.setup ?? ''}>
                            {t.setup ?? <span className="muted">—</span>}
                          </td>
                          <td>
                            <GradeBadge grade={t.grade} />
                            {t.risk_mismatch && (
                              <span
                                title="Риск не соответствует оценке"
                                className="badge badge-warn"
                                style={{ marginLeft: 4 }}
                              >
                                !
                              </span>
                            )}
                          </td>
                          <td onClick={(e) => e.stopPropagation()}>
                            <button
                              className="icon-btn quiet"
                              title={
                                t.plan_followed
                                  ? 'План соблюдён'
                                  : t.plan_followed === false
                                    ? 'План нарушен'
                                    : 'Не отмечено'
                              }
                              onClick={() => togglePlan(t)}
                              style={{
                                color: t.plan_followed
                                  ? 'var(--pos)'
                                  : t.plan_followed === false
                                    ? 'var(--neg)'
                                    : undefined,
                              }}
                            >
                              {t.plan_followed == null ? (
                                '—'
                              ) : t.plan_followed ? (
                                <Check size={16} />
                              ) : (
                                <X size={16} />
                              )}
                            </button>
                          </td>
                          <td className="r num">{pct(t.risk_pct, 1)}</td>
                          <td className="small">
                            {t.timeframe ?? <span className="muted">—</span>}
                          </td>
                          <td className="small nowrap">{fmtDuration(t.duration_min)}</td>
                          <td>
                            {t.tags.map((x) => (
                              <span key={x} className="badge badge-blue" style={{ marginRight: 4 }}>
                                #{x}
                              </span>
                            ))}
                          </td>
                          <td onClick={(e) => e.stopPropagation()}>
                            <div className="mini-thumbs">
                              {shots.slice(0, 3).map((m, k) => (
                                <img
                                  key={m.id}
                                  src={m.thumb_url!}
                                  alt=""
                                  onClick={() => setLightbox({ item: i, image: k })}
                                />
                              ))}
                              {t.media.some((m) => m.link_only) && (
                                <span className="badge" title="Есть ссылки без превью">
                                  ссылка
                                </span>
                              )}
                            </div>
                          </td>
                          {showAccount && (
                            <td>
                              <span className="row nowrap">
                                <i
                                  className="acc-dot"
                                  style={{ background: t.account?.color ?? 'var(--s1)' }}
                                />
                                {t.account?.name}
                              </span>
                            </td>
                          )}
                          <td className="num muted">
                            {calc?.seq ?? '—'}
                            {t.parent_id && (
                              <span
                                className="badge"
                                title="Копия сделки"
                                style={{ marginLeft: 4 }}
                              >
                                ⧉
                              </span>
                            )}
                          </td>
                          <td onClick={(e) => e.stopPropagation()}>
                            <button
                              className="icon-btn quiet"
                              title="Карточка сделки"
                              onClick={() => setShareCard(t)}
                            >
                              <Share2 size={15} />
                            </button>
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
      </div>
      {shareCard && <TradeCardModal trade={shareCard} onClose={() => setShareCard(null)} />}
      {lightbox && (
        <Lightbox
          items={items.map((t) => ({ trade: t, media: t.media }))}
          start={lightbox}
          currency={ccy}
          onClose={() => setLightbox(null)}
          onOpenTrade={(id) => nav(`/trades/${id}`)}
        />
      )}
    </>
  )
}

function StatusBadge({ trade }: { trade: Trade }) {
  if (trade.status === 'open') return <span className="badge badge-blue">● {STATUS_RU.open}</span>
  if (trade.status === 'missed') return <span className="badge">○ {STATUS_RU.missed}</span>
  return null
}

/** Галерея: карточки с первым скриншотом (как gallery-вид журнала в Notion). */
function Gallery({
  items,
  ccy,
  onOpen,
  onShots,
}: {
  items: Trade[]
  ccy: Currency
  onOpen: (id: number) => void
  onShots: (i: number) => void
}) {
  const [card, setCard] = useState<Trade | null>(null)
  if (!items.length)
    return (
      <div className="card">
        <Empty>Сделок не найдено</Empty>
      </div>
    )
  return (
    <div className="gallery">
      {card && <TradeCardModal trade={card} onClose={() => setCard(null)} />}
      {items.map((t, i) => {
        const cover = t.media.find((m) => m.url)
        const calc = t.calc
        return (
          <div
            key={t.id}
            className={`gcard ${calc?.violation ? 'violation' : ''}`}
            onClick={() => onOpen(t.id)}
          >
            <div
              className="gcover"
              onClick={(e) => {
                if (cover) {
                  e.stopPropagation()
                  onShots(i)
                }
              }}
            >
              {cover ? (
                <img src={cover.thumb_url!} alt="" loading="lazy" />
              ) : (
                <span className="muted small">нет скриншота</span>
              )}
            </div>
            <div className="gbody">
              <div className="row">
                <InstrumentLabel instrument={t.instrument} sub={fmtDateTime(t.entry_at)} />
                <button
                  className="icon-btn"
                  style={{ marginLeft: 'auto', width: 30, height: 30 }}
                  title="Карточка сделки"
                  onClick={(e) => {
                    e.stopPropagation()
                    setCard(t)
                  }}
                >
                  <Share2 size={14} />
                </button>
              </div>
              <div className="row wrap" style={{ gap: 6 }}>
                <DirBadge direction={t.direction} />
                {calc ? <PnlBadge value={calc.net_base} ccy={ccy} /> : <StatusBadge trade={t} />}
                {calc && <RBadge value={calc.r} />}
                <GradeBadge grade={t.grade} />
              </div>
              <div
                className="small muted"
                style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}
              >
                {[t.setup, t.timeframe, ...t.executions].filter(Boolean).join(' · ') ||
                  DIRECTION_RU[t.direction]}
              </div>
            </div>
          </div>
        )
      })}
    </div>
  )
}

/** Календарь месяца: P&L дня и сделки (Calendar-вид журнала в Notion). */
function TradeCalendar({
  items,
  ccy,
  onOpen,
}: {
  items: Trade[]
  ccy: Currency
  onOpen: (id: number) => void
}) {
  const latest = items.length ? dayjs(items[0].entry_at) : dayjs()
  const [month, setMonth] = useState(latest.startOf('month'))
  const byDay = new Map<string, Trade[]>()
  for (const t of items) {
    const dayKey = dayjs(t.entry_at).format('YYYY-MM-DD')
    byDay.set(dayKey, [...(byDay.get(dayKey) ?? []), t])
  }
  const start = month.startOf('week')
  const days = Array.from({ length: 42 }, (_, i) => start.add(i, 'day'))
  const weeks = days[35].month() === month.month() ? 6 : 5
  const monthPnl = items
    .filter((t) => t.calc && dayjs(t.entry_at).isSame(month, 'month'))
    .reduce((a, t) => a + t.calc!.net_base, 0)
  return (
    <div className="card">
      <div className="card-head">
        <button
          className="icon-btn"
          onClick={() => setMonth(month.subtract(1, 'month'))}
          aria-label="Предыдущий месяц"
        >
          <ChevronLeft size={16} />
        </button>
        <h3 style={{ textTransform: 'capitalize', minWidth: 140, textAlign: 'center' }}>
          {month.format('MMMM YYYY')}
        </h3>
        <button
          className="icon-btn"
          onClick={() => setMonth(month.add(1, 'month'))}
          aria-label="Следующий месяц"
        >
          <ChevronRight size={16} />
        </button>
        <span
          className={`badge ${monthPnl > 0 ? 'badge-pos' : monthPnl < 0 ? 'badge-neg' : ''}`}
          style={{ marginLeft: 8 }}
        >
          {money(monthPnl, ccy, { sign: true })}
        </span>
      </div>
      <div className="cal">
        {WEEKDAYS.map((w) => (
          <div key={w} className="cal-h">
            {w}
          </div>
        ))}
        {days.slice(0, weeks * 7).map((d) => {
          const key = d.format('YYYY-MM-DD')
          const trades = byDay.get(key) ?? []
          const pnl = trades.reduce((a, t) => a + (t.calc?.net_base ?? 0), 0)
          const closed = trades.filter((t) => t.calc)
          return (
            <div
              key={key}
              className={`cal-d ${d.month() !== month.month() ? 'out' : ''} ${closed.length ? (pnl > 0 ? 'win' : pnl < 0 ? 'loss' : '') : ''}`}
            >
              <div className="row">
                <span className="small muted">{d.date()}</span>
                {closed.length > 0 && (
                  <b
                    className={`small num ${pnl > 0 ? 'pos' : pnl < 0 ? 'neg' : ''}`}
                    style={{ marginLeft: 'auto' }}
                  >
                    {money(pnl, ccy, { sign: true, compact: true })}
                  </b>
                )}
              </div>
              {trades.slice(0, 3).map((t) => (
                <div
                  key={t.id}
                  className="cal-t"
                  onClick={() => onOpen(t.id)}
                  title={t.comment ?? ''}
                >
                  <span
                    className={
                      t.calc
                        ? t.calc.net_base > 0
                          ? 'pos'
                          : t.calc.net_base < 0
                            ? 'neg'
                            : ''
                        : 'muted'
                    }
                  >
                    ●
                  </span>{' '}
                  {t.instrument?.symbol}
                  {t.calc ? ` ${rMult(t.calc.r)}` : ` · ${STATUS_RU[t.status].toLowerCase()}`}
                </div>
              ))}
              {trades.length > 3 && <div className="small muted">ещё {trades.length - 3}</div>}
            </div>
          )
        })}
      </div>
    </div>
  )
}
