import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowDownUp, Check, Download, Eye, Image as ImageIcon, Trash2, X } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, downloadUrl } from '../api'
import FiltersBar from '../components/FiltersBar'
import Lightbox from '../components/Lightbox'
import { DirBadge, Empty, GradeBadge, InstrumentLabel, Loading, PnlBadge, RBadge, RetBadge } from '../components/ui'
import { fmtDateTime, pct } from '../format'
import { useAccounts, useCurrentAccount, useScopeParams, useToast } from '../store'
import type { Summary, Trade } from '../types'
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
  const [focus, setFocus] = useState(0)
  const [lb, setLb] = useState<{ item: number; image: number } | null>(null)

  const list = useQuery({
    queryKey: ['trades', params, sort],
    queryFn: () => api.get<ListResp>('/api/trades', { ...params, sort: sort.by, order: sort.order }),
  })
  const summary = useQuery({ queryKey: ['summary', params], queryFn: () => api.get<Summary>('/api/stats/summary', params) })
  const items = useMemo(() => list.data?.items ?? [], [list.data])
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
      if (e.key === 'Enter' && items[focus]) nav(`/trades/${items[focus].id}`)
      if (e.key === ' ' && items[focus]?.media.some((m) => m.url)) { e.preventDefault(); setLb({ item: focus, image: 0 }) }
    }
    window.addEventListener('keydown', h)
    return () => window.removeEventListener('keydown', h)
  }, [items, focus, nav, lb])

  const toggleSort = (by: string) => setSort((s) => ({ by, order: s.by === by && s.order === 'desc' ? 'asc' : 'desc' }))
  const allSelected = items.length > 0 && items.every((t) => selected.has(t.id))

  const deleteSelected = async () => {
    if (!confirm(`Удалить ${selected.size} сделок вместе со скриншотами?`)) return
    for (const id of selected) await api.del(`/api/trades/${id}`)
    setSelected(new Set())
    qc.invalidateQueries()
    toast('ok', 'Сделки удалены')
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
          {selected.size > 0 && (
            <>
              <button className="btn btn-danger" onClick={deleteSelected}><Trash2 size={15} /> Удалить ({selected.size})</button>
              <button className="btn btn-ghost" onClick={() => setSelected(new Set())}><X size={15} /></button>
            </>
          )}
          <a className="btn" href={downloadUrl('/api/export/xlsx', params)}><Download size={15} /> Excel</a>
          <a className="btn" href={downloadUrl('/api/export/csv', params)}><Download size={15} /> CSV</a>
        </div>
      </div>
      <FiltersBar />
      <div className="split">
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
                    const c = t.calc!
                    const shots = t.media.filter((m) => m.url)
                    return (
                      <tr key={t.id} className={`clickable ${c.violation ? 'violation' : ''} ${i === focus ? 'focus' : ''}`}
                        onClick={() => nav(`/trades/${t.id}`)} title={c.violation ? 'Сделка при превышенном лимите' : undefined}>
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
                            <button className={`icon-btn ${t.plan_followed ? 'active' : ''}`} title={t.plan_followed ? 'План соблюдён' : t.plan_followed === false ? 'План нарушен' : 'Не отмечено'}
                              onClick={() => togglePlan(t)} style={{ color: t.plan_followed ? 'var(--pos)' : t.plan_followed === false ? 'var(--neg)' : undefined }}>
                              {t.plan_followed === false ? <X size={15} /> : <Check size={15} />}
                            </button>
                          </div>
                        </td>
                        {showAccount && <td><span className="row nowrap"><i className="acc-dot" style={{ background: t.account?.color ?? 'var(--s1)' }} />{t.account?.name}</span></td>}
                        <td className="num muted">{c.seq}</td>
                        <td className="nowrap">{fmtDateTime(t.entry_at)}</td>
                        <td style={{ minWidth: 160 }}><InstrumentLabel i={t.instrument} sub={t.currency !== ccy ? t.currency : t.instrument?.exchange ?? undefined} /></td>
                        <td><DirBadge d={t.direction} /></td>
                        <td className="small clip" title={t.setup ?? ''}>{t.setup ?? <span className="muted">—</span>}</td>
                        <td><GradeBadge g={t.grade} />{t.risk_mismatch && <span title="Риск не соответствует оценке" className="badge badge-warn" style={{ marginLeft: 4 }}>!</span>}</td>
                        <td>{t.tags.map((x) => <span key={x} className="badge badge-blue" style={{ marginRight: 4 }}>#{x}</span>)}</td>
                        <td className="r num">{pct(t.risk_pct, 1)}</td>
                        <td className="r"><PnlBadge v={c.net_base} ccy={combined ? ccy : t.account?.base_currency ?? ccy} /></td>
                        <td className="r"><RBadge v={c.r} /></td>
                        <td className="r"><RetBadge v={c.ret} /></td>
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
        {summary.data && summary.data.trades > 0 && <SidePanel s={summary.data} />}
      </div>
      {lb && (
        <Lightbox items={items.map((t) => ({ trade: t, media: t.media }))} start={lb} currency={ccy}
          onClose={() => setLb(null)} onOpenTrade={(id) => nav(`/trades/${id}`)} />
      )}
    </>
  )
}
