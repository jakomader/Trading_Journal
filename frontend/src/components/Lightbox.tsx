import { ChevronDown, ChevronLeft, ChevronRight, ChevronUp, ExternalLink, X } from 'lucide-react'
import { useCallback, useEffect, useMemo, useState } from 'react'
import { fmtDateTime, KIND_RU, money, rMult } from '../format'
import type { Currency, Media, Trade } from '../types'

export interface LightboxItem {
  trade?: Trade
  title?: string
  media: Media[]
}

interface Props {
  items: LightboxItem[]
  start: { item: number; image: number }
  onClose: () => void
  onOpenTrade?: (id: number) => void
  currency?: Currency
}

/** Полноэкранный просмотр: ←/→ - картинки, ↑/↓ - предыдущая/следующая сделка, Esc - закрыть. */
export default function Lightbox({ items, start, onClose, onOpenTrade, currency }: Props) {
  const withImages = useMemo(
    () =>
      items
        .map((it, idx) => ({ ...it, idx, media: it.media.filter((m) => m.url) }))
        .filter((it) => it.media.length > 0),
    [items],
  )
  const initial = Math.max(
    0,
    withImages.findIndex((x) => x.idx === start.item),
  )
  const [pos, setPos] = useState({ item: initial, image: start.image })
  const cur = withImages[pos.item]
  const img = cur?.media[Math.min(pos.image, (cur?.media.length ?? 1) - 1)]

  const step = useCallback(
    (delta: number) => {
      setPos((p) => {
        const item = withImages[p.item]
        const nextImage = p.image + delta
        if (nextImage >= 0 && nextImage < item.media.length) return { ...p, image: nextImage }
        const nItem = p.item + delta
        if (nItem < 0 || nItem >= withImages.length) return p
        return { item: nItem, image: delta > 0 ? 0 : withImages[nItem].media.length - 1 }
      })
    },
    [withImages],
  )
  const jump = useCallback(
    (step: number) => {
      setPos((p) => {
        const nextItem = p.item + step
        return nextItem < 0 || nextItem >= withImages.length ? p : { item: nextItem, image: 0 }
      })
    },
    [withImages],
  )

  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
      else if (e.key === 'ArrowRight') step(1)
      else if (e.key === 'ArrowLeft') step(-1)
      else if (e.key === 'ArrowDown' || e.key === 'PageDown') {
        e.preventDefault()
        jump(1)
      } else if (e.key === 'ArrowUp' || e.key === 'PageUp') {
        e.preventDefault()
        jump(-1)
      } else return
      e.stopPropagation()
    }
    window.addEventListener('keydown', handler, true)
    const prev = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    return () => {
      window.removeEventListener('keydown', handler, true)
      document.body.style.overflow = prev
    }
  }, [step, jump, onClose])

  if (!cur || !img) return null
  const trade = cur.trade
  const ccy = currency ?? trade?.account?.base_currency ?? 'RUB'
  return (
    <div className="lightbox" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="lb-top">
        {trade ? (
          <div className="row wrap" style={{ gap: 12 }}>
            <b style={{ fontSize: 16 }}>{trade.instrument?.symbol}</b>
            <span className={`badge ${trade.direction === 'long' ? 'badge-pos' : 'badge-neg'}`}>
              {trade.direction === 'long' ? 'Лонг' : 'Шорт'}
            </span>
            <span>{fmtDateTime(trade.entry_at)}</span>
            {trade.calc && (
              <span className={trade.calc.net_base >= 0 ? 'pos' : 'neg'}>
                {money(trade.calc.net_base, ccy, { sign: true })} · {rMult(trade.calc.r)}
              </span>
            )}
            {trade.setup && <span className="muted">{trade.setup}</span>}
            {onOpenTrade && (
              <button className="btn btn-sm" onClick={() => onOpenTrade(trade.id)}>
                Открыть сделку
              </button>
            )}
          </div>
        ) : (
          <b>{cur.title}</b>
        )}
        <span style={{ marginLeft: 'auto' }} className="small">
          {KIND_RU[img.kind]}
          {img.caption ? ` · ${img.caption}` : ''} · {pos.image + 1}/{cur.media.length}
        </span>
        {img.source_url && (
          <a
            className="icon-btn"
            href={img.source_url}
            target="_blank"
            rel="noreferrer"
            title="Исходная ссылка"
          >
            <ExternalLink size={16} />
          </a>
        )}
        <button className="icon-btn" onClick={onClose} aria-label="Закрыть">
          <X size={18} />
        </button>
      </div>
      <div className="lb-img" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
        <img src={img.url!} alt={img.caption ?? KIND_RU[img.kind]} />
        <button
          className="icon-btn nav l"
          onClick={() => step(-1)}
          aria-label="Предыдущая картинка"
        >
          <ChevronLeft />
        </button>
        <button className="icon-btn nav r" onClick={() => step(1)} aria-label="Следующая картинка">
          <ChevronRight />
        </button>
      </div>
      <div className="lb-bottom">
        <button className="btn btn-sm" disabled={pos.item === 0} onClick={() => jump(-1)}>
          <ChevronUp size={14} /> Пред. сделка
        </button>
        <div className="strip">
          {cur.media.map((m, i) => (
            <img
              key={m.id}
              src={m.thumb_url ?? m.url!}
              className={i === pos.image ? 'on' : ''}
              onClick={() => setPos({ ...pos, image: i })}
              alt=""
            />
          ))}
        </div>
        <button
          className="btn btn-sm"
          disabled={pos.item >= withImages.length - 1}
          onClick={() => jump(1)}
        >
          След. сделка <ChevronDown size={14} />
        </button>
        <span style={{ width: '100%', textAlign: 'center' }}>
          ← → картинки · ↑ ↓ сделки · Esc закрыть
        </span>
      </div>
    </div>
  )
}
