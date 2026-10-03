import { useQuery } from '@tanstack/react-query'
import { toBlob, toPng } from 'html-to-image'
import { Copy, Download } from 'lucide-react'
import { useMemo, useRef, useState } from 'react'
import { api } from '../api'
import { fmtDateTime, fmtDuration, money, num } from '../format'
import { useToast } from '../store'
import type { Trade } from '../types'
import { InstrumentLogo, Modal } from './ui'

type Metric = 'position' | 'deposit' | 'r'

/** Подпись метрики: при плече доходность позиции — это доходность на маржу. */
function metricLabel(m: Metric, t: Trade): string {
  if (m === 'position') return t.leverage && t.leverage !== 1 ? 'Доходность на маржу' : 'Доходность позиции'
  return m === 'deposit' ? '% от депозита' : 'R-мультипликатор'
}

/** Изменение цены в % с учётом направления. */
function priceChange(t: Trade): number | null {
  if (t.entry_price === null || t.exit_price === null || !t.entry_price) return null
  return ((t.exit_price - t.entry_price) / t.entry_price) * (t.direction === 'long' ? 1 : -1)
}

function metricValue(t: Trade, m: Metric): number | null {
  const pc = priceChange(t)
  // Доходность позиции = изменение цены с учётом направления; плечо, если указано, умножает её
  if (m === 'position') return pc !== null ? pc * (t.leverage || 1) : null
  if (m === 'deposit') return t.calc?.ret ?? null
  return t.calc?.r ?? t.result_r ?? t.potential_r ?? null
}

function bigText(v: number | null, m: Metric): string {
  if (v === null) return '—'
  const sign = v > 0 ? '+' : v < 0 ? '−' : ''
  if (m === 'r') return `${sign}${Math.abs(v).toFixed(2).replace('.', ',')}R`
  return `${sign}${Math.abs(v * 100).toFixed(2).replace('.', ',')}%`
}

function priceText(v: number | null, ccy: string): string {
  if (v === null) return '—'
  const body = num(v)
  return ccy === 'RUB' ? `${body} ₽` : `$${body}`
}

/** Плавная кривая (кубические сплайны) по точкам в рамке w×h. */
function curvePath(values: number[], w: number, h: number): { line: string; area: string; last: [number, number] } {
  const min = Math.min(...values)
  const max = Math.max(...values)
  const span = max - min || 1
  // справа и сверху оставляем место под маркер B/S
  const pts = values.map((v, i) => [(i / Math.max(values.length - 1, 1)) * (w - 22), h - ((v - min) / span) * (h - 52) - 8] as [number, number])
  let d = `M ${pts[0][0]} ${pts[0][1]}`
  for (let i = 1; i < pts.length; i++) {
    const [x0, y0] = pts[i - 1]
    const [x1, y1] = pts[i]
    const cx = (x0 + x1) / 2
    d += ` C ${cx} ${y0}, ${cx} ${y1}, ${x1} ${y1}`
  }
  const last = pts[pts.length - 1]
  return { line: d, area: `${d} L ${last[0]} ${h} L 0 ${h} Z`, last }
}

interface Equity { equity: { trade_id: number; balance: number }[] }

/** Карточка сделки для «поделиться» в стиле биржевых карточек (MEXC, Bybit). */
export default function TradeCardModal({ trade, onClose }: { trade: Trade; onClose: () => void }) {
  const toast = useToast()
  const ref = useRef<HTMLDivElement>(null)
  const pc = priceChange(trade)
  const [metric, setMetric] = useState<Metric>(pc !== null ? 'position' : trade.calc ? 'deposit' : 'r')
  const [showPnl, setShowPnl] = useState(false)
  const [showAccount, setShowAccount] = useState(true)
  const [showCurve, setShowCurve] = useState(true)
  const [showSetup, setShowSetup] = useState(true)
  const [busy, setBusy] = useState(false)

  // Кривая баланса счёта до этой сделки включительно (реальные данные, последние 40 сделок)
  const eq = useQuery({
    queryKey: ['card-equity', trade.account_id, trade.entry_at],
    queryFn: () => api.get<Equity>('/api/charts', { account_id: trade.account_id, date_to: trade.entry_at.slice(0, 10) }),
    enabled: Boolean(trade.calc),
  })
  const curve = useMemo(() => {
    const pts = eq.data?.equity ?? []
    const idx = pts.findIndex((p) => p.trade_id === trade.id)
    const slice = (idx >= 0 ? pts.slice(0, idx + 1) : pts).slice(-40).map((p) => p.balance)
    return slice.length >= 3 ? curvePath(slice, 230, 170) : null
  }, [eq.data, trade.id])

  const value = metricValue(trade, metric)
  const up = (value ?? 0) >= 0
  const color = up ? '#3ccf6e' : '#f0605d'
  const ccy = trade.currency
  const METRICS: Metric[] = ['position', 'deposit', 'r']
  const available = METRICS.filter((m) => metricValue(trade, m) !== null)

  const render = async (kind: 'png' | 'blob') => {
    if (!ref.current) return null
    const opts = { pixelRatio: 2, cacheBust: true, backgroundColor: '#000' }
    return kind === 'png' ? toPng(ref.current, opts) : toBlob(ref.current, opts)
  }
  const download = async () => {
    setBusy(true)
    try {
      const url = (await render('png')) as string
      const a = document.createElement('a')
      a.href = url
      a.download = `${trade.instrument?.symbol ?? 'trade'}_${trade.entry_at.slice(0, 10)}.png`
      a.click()
    } finally {
      setBusy(false)
    }
  }
  const copy = async () => {
    setBusy(true)
    try {
      const blob = (await render('blob')) as Blob
      await navigator.clipboard.write([new ClipboardItem({ 'image/png': blob })])
      toast('ok', 'Карточка скопирована — вставьте в Telegram или чат')
    } catch {
      toast('error', 'Не удалось скопировать — используйте «Скачать PNG»')
    } finally {
      setBusy(false)
    }
  }

  return (
    <Modal title="Карточка сделки" onClose={onClose} wide>
      <div className="row" style={{ alignItems: 'flex-start', gap: 24, flexWrap: 'wrap' }}>
        <div ref={ref} className="share-card">
          <div className="sc-top">
            <div className="sc-brand"><span className="sc-logo">TJ</span> Торговый журнал</div>
            {showAccount && trade.account && <span className="sc-chip">{trade.account.name}</span>}
          </div>
          <div className="sc-date">Сделка {fmtDateTime(trade.entry_at)}{trade.duration_min ? ` · ${fmtDuration(trade.duration_min)}` : ''}</div>
          <div className="sc-body">
            <div className="sc-left">
              <div className="sc-sym">
                {trade.instrument && <InstrumentLogo i={trade.instrument} size={30} />}
                <span>{trade.instrument?.symbol}</span>
                {trade.instrument?.exchange && <span className="sc-exch">{trade.instrument.exchange}</span>}
              </div>
              <div className="sc-dir">
                <span style={{ color: trade.direction === 'long' ? '#3ccf6e' : '#f0605d' }}>{trade.direction === 'long' ? 'Лонг' : 'Шорт'}</span>
                {trade.leverage && trade.leverage !== 1 ? <><span className="sc-sep" /> <span>{num(trade.leverage)}X</span></> : null}
                {trade.status !== 'closed' && <><span className="sc-sep" /> <span>{trade.status === 'open' ? 'открыта' : 'пропущена'}</span></>}
              </div>
              <div className="sc-big" style={{ color }}>{bigText(value, metric)}</div>
              <div className="sc-metric">{metricLabel(metric, trade).toUpperCase()}</div>
            </div>
            {showCurve && curve && (
              <svg className="sc-curve" viewBox="0 0 230 170" width="230" height="170" aria-hidden>
                <defs>
                  <linearGradient id="scg" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor="#c9d6ff" stopOpacity="0.28" />
                    <stop offset="100%" stopColor="#c9d6ff" stopOpacity="0" />
                  </linearGradient>
                </defs>
                <path d={curve.area} fill="url(#scg)" />
                <path d={curve.line} fill="none" stroke="#dfe6ff" strokeWidth="2.5" strokeLinecap="round" />
                <circle cx={curve.last[0]} cy={curve.last[1]} r="4" fill={color} />
                <g transform={`translate(${curve.last[0] - 12}, ${Math.max(curve.last[1] - 38, 0)})`}>
                  <rect width="24" height="26" rx="6" fill={color} />
                  <text x="12" y="18" textAnchor="middle" fontSize="13" fontWeight="800" fill="#fff">{trade.direction === 'long' ? 'B' : 'S'}</text>
                </g>
              </svg>
            )}
          </div>
          <div className="sc-rows">
            <div><span>Цена входа</span><b>{priceText(trade.entry_price, ccy)}</b></div>
            <div><span>Цена выхода</span><b>{priceText(trade.exit_price, ccy)}</b></div>
            {metric !== 'r' && (trade.calc || trade.result_r !== null) && (
              <div><span>R</span><b style={{ color }}>{bigText(trade.calc?.r ?? trade.result_r, 'r')}</b></div>
            )}
            {showPnl && trade.calc && (
              <div><span>P&L</span><b style={{ color }}>{money(trade.calc.net_base, trade.account?.base_currency ?? 'RUB', { sign: true })}</b></div>
            )}
          </div>
          {showSetup && (trade.setup || trade.grade || trade.timeframe || trade.executions.length > 0) && (
            <div className="sc-foot">
              {[trade.grade && `Оценка ${trade.grade}`, trade.setup, trade.timeframe, ...trade.executions].filter(Boolean).join(' · ')}
              {trade.plan_followed === true && <span className="sc-ok">✓ по плану</span>}
            </div>
          )}
        </div>
        <div className="stack" style={{ minWidth: 260, flex: 1 }}>
          <div className="field">
            <label>Крупная цифра</label>
            <div className="stack" style={{ gap: 6 }}>
              {METRICS.map((m) => (
                <label key={m} className="row small" style={{ opacity: available.includes(m) ? 1 : 0.4 }}>
                  <input type="radio" checked={metric === m} disabled={!available.includes(m)} onChange={() => setMetric(m)} />
                  {metricLabel(m, trade)}
                  {m === 'position' && pc === null && <span className="muted">(нужны цены входа и выхода)</span>}
                </label>
              ))}
            </div>
          </div>
          <label className="row small"><input type="checkbox" checked={showPnl} onChange={(e) => setShowPnl(e.target.checked)} /> Показывать P&L в деньгах</label>
          <label className="row small"><input type="checkbox" checked={showAccount} onChange={(e) => setShowAccount(e.target.checked)} /> Название счёта</label>
          <label className="row small"><input type="checkbox" checked={showCurve} onChange={(e) => setShowCurve(e.target.checked)} disabled={!curve} /> Кривая баланса счёта до сделки</label>
          <label className="row small"><input type="checkbox" checked={showSetup} onChange={(e) => setShowSetup(e.target.checked)} /> Оценка, сетап, ТФ, модели входа</label>
          <div className="row" style={{ marginTop: 8 }}>
            <button className="btn btn-primary" onClick={download} disabled={busy}><Download size={15} /> Скачать PNG</button>
            <button className="btn" onClick={copy} disabled={busy}><Copy size={15} /> Копировать</button>
          </div>
          <div className="small muted">Доходность позиции — изменение цены от входа до выхода с учётом направления (без комиссий).
            Если в сделке указано плечо, она умножается на него, как в карточках бирж.</div>
        </div>
      </div>
    </Modal>
  )
}
