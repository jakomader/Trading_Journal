import { GripVertical, ImagePlus, Link2, RefreshCw, Trash2 } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { api } from '../api'
import { KIND_RU } from '../format'
import { useToast } from '../store'
import type { Media, MediaKind } from '../types'

export interface PendingItem {
  key: string
  kind: MediaKind
  caption: string
  file?: File
  url?: string
  preview?: string
}

const KINDS: MediaKind[] = ['entry', 'exit', 'htf', 'other']

function autoKind(count: number): MediaKind {
  return count === 0 ? 'entry' : count === 1 ? 'exit' : 'other'
}

export function imagesFromClipboard(e: ClipboardEvent): File[] {
  const files: File[] = []
  for (const item of Array.from(e.clipboardData?.items ?? [])) {
    if (item.kind === 'file' && item.type.startsWith('image/')) {
      const file = item.getAsFile()
      if (file)
        files.push(
          new File([file], file.name || `screenshot-${Date.now()}.png`, { type: file.type }),
        )
    }
  }
  return files
}

const URL_RE = /^https?:\/\/\S+$/i

/**
 * Скриншоты сделки. Для новой (ещё не сохранённой) сделки файлы копятся в pending и
 * загружаются после сохранения (см. uploadPending).
 */
export default function MediaGallery({
  tradeId,
  media,
  onChanged,
  pending,
  setPending,
  onOpen,
  globalPaste = true,
}: {
  tradeId: number | null
  media: Media[]
  onChanged: () => void
  pending: PendingItem[]
  setPending: (p: PendingItem[]) => void
  onOpen: (index: number) => void
  globalPaste?: boolean
}) {
  const toast = useToast()
  const [over, setOver] = useState(false)
  const [busy, setBusy] = useState(false)
  const [link, setLink] = useState('')
  const [drag, setDrag] = useState<number | null>(null)
  const fileRef = useRef<HTMLInputElement>(null)
  const total = media.length + pending.length

  const addFiles = async (files: File[], kind?: MediaKind) => {
    if (!files.length) return
    if (tradeId === null) {
      setPending([
        ...pending,
        ...files.map((f, i) => ({
          key: `${Date.now()}-${i}`,
          file: f,
          kind: kind ?? autoKind(total + i),
          caption: '',
          preview: URL.createObjectURL(f),
        })),
      ])
      return
    }
    setBusy(true)
    try {
      for (const [i, f] of files.entries()) {
        const formData = new FormData()
        formData.append('files', f)
        formData.append('trade_id', String(tradeId))
        formData.append('kind', kind ?? autoKind(total + i))
        await api.post('/api/media/upload', formData)
      }
      onChanged()
    } catch (err) {
      toast('error', (err as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const addLink = async (url: string) => {
    url = url.trim()
    if (!URL_RE.test(url)) {
      toast('warn', 'Вставьте ссылку http(s)')
      return
    }
    if (tradeId === null) {
      setPending([...pending, { key: `${Date.now()}`, url, kind: autoKind(total), caption: '' }])
      setLink('')
      return
    }
    setBusy(true)
    try {
      const uploaded = await api.post<Media>('/api/media/link', {
        url,
        trade_id: tradeId,
        kind: autoKind(total),
      })
      if (uploaded.warning) toast('warn', uploaded.warning)
      setLink('')
      onChanged()
    } catch (error) {
      toast('error', (error as Error).message)
    } finally {
      setBusy(false)
    }
  }

  // Ctrl+V в любом месте страницы: картинка из буфера → скриншот; ссылка - только если фокус не в поле ввода
  useEffect(() => {
    if (!globalPaste) return
    const handler = (e: ClipboardEvent) => {
      const files = imagesFromClipboard(e)
      if (files.length) {
        const target = e.target as HTMLElement
        if (target.closest?.('.ProseMirror')) return
        e.preventDefault()
        addFiles(files)
        return
      }
      const t = e.target as HTMLElement
      const typing = ['INPUT', 'TEXTAREA'].includes(t.tagName) || t.isContentEditable
      const text = e.clipboardData?.getData('text/plain')?.trim() ?? ''
      if (!typing && URL_RE.test(text)) {
        e.preventDefault()
        addLink(text)
      }
    }
    document.addEventListener('paste', handler)
    return () => document.removeEventListener('paste', handler)
  })

  const update = async (item: Media, patch: Partial<Media>) => {
    try {
      await api.put(`/api/media/${item.id}`, patch)
      onChanged()
    } catch (err) {
      toast('error', (err as Error).message)
    }
  }

  const remove = async (media: Media) => {
    if (!confirm('Удалить скриншот?')) return
    await api.del(`/api/media/${media.id}`)
    onChanged()
  }

  const reorder = async (from: number, to: number) => {
    if (from === to) return
    const ids = media.map((m) => m.id)
    const [moved] = ids.splice(from, 1)
    ids.splice(to, 0, moved)
    await api.post('/api/media/reorder', { ids })
    onChanged()
  }

  const refetch = async (media: Media) => {
    const result = await api.post<Media>(`/api/media/${media.id}/refetch`)
    if (result.warning) toast('warn', result.warning)
    onChanged()
  }

  return (
    <div className="stack">
      <div
        className={`drop ${over ? 'over' : ''}`}
        tabIndex={0}
        onClick={() => fileRef.current?.click()}
        onKeyDown={(e) => (e.key === 'Enter' || e.key === ' ') && fileRef.current?.click()}
        onDragOver={(e) => {
          e.preventDefault()
          setOver(true)
        }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => {
          e.preventDefault()
          setOver(false)
          const files = Array.from(e.dataTransfer.files).filter((f) => f.type.startsWith('image/'))
          if (files.length) addFiles(files)
          else {
            const url =
              e.dataTransfer.getData('text/uri-list') || e.dataTransfer.getData('text/plain')
            if (url) addLink(url)
          }
        }}
      >
        <div className="row" style={{ justifyContent: 'center' }}>
          {busy ? <div className="spinner" /> : <ImagePlus size={18} />}
          <span>
            <b>Ctrl+V</b> — вставить скриншот · перетащите файлы сюда · или нажмите, чтобы выбрать
          </span>
        </div>
        <input
          ref={fileRef}
          type="file"
          accept="image/*"
          multiple
          hidden
          onChange={(e) => {
            addFiles(Array.from(e.target.files ?? []))
            e.target.value = ''
          }}
        />
      </div>
      <div className="row">
        <Link2 size={16} className="muted" />
        <input
          value={link}
          onChange={(e) => setLink(e.target.value)}
          placeholder="Ссылка на снимок TradingView (tradingview.com/x/…) или картинку"
          onKeyDown={(e) => {
            if (e.key === 'Enter') {
              e.preventDefault()
              addLink(link)
            }
          }}
        />
        <button type="button" className="btn" onClick={() => addLink(link)} disabled={!link.trim()}>
          Добавить
        </button>
      </div>
      {(media.length > 0 || pending.length > 0) && (
        <div className="thumbs">
          {media.map((m, i) => (
            <div
              key={m.id}
              className="thumb"
              draggable
              onDragStart={() => setDrag(i)}
              onDragOver={(e) => e.preventDefault()}
              onDrop={(e) => {
                e.preventDefault()
                e.stopPropagation()
                if (drag !== null) reorder(drag, i)
                setDrag(null)
              }}
            >
              {m.link_only ? (
                <div className="linkonly">
                  <div>
                    <div>Превью нет</div>
                    <a href={m.source_url!} target="_blank" rel="noreferrer">
                      {m.source_url}
                    </a>
                  </div>
                </div>
              ) : (
                <img
                  src={m.thumb_url!}
                  alt={m.caption ?? KIND_RU[m.kind]}
                  onClick={() => onOpen(media.filter((x) => x.url).indexOf(m))}
                />
              )}
              <div className="tools">
                <span
                  className="icon-btn"
                  title="Перетащите для смены порядка"
                  style={{ cursor: 'grab' }}
                >
                  <GripVertical size={14} />
                </span>
                {m.link_only && (
                  <button
                    type="button"
                    className="icon-btn"
                    onClick={() => refetch(m)}
                    title="Повторить загрузку превью"
                  >
                    <RefreshCw size={14} />
                  </button>
                )}
                <button
                  type="button"
                  className="icon-btn"
                  onClick={() => remove(m)}
                  title="Удалить"
                >
                  <Trash2 size={14} />
                </button>
              </div>
              <div className="bar">
                <select
                  value={m.kind}
                  onChange={(e) => update(m, { kind: e.target.value as MediaKind })}
                  style={{ width: 110 }}
                >
                  {KINDS.map((k) => (
                    <option key={k} value={k}>
                      {KIND_RU[k]}
                    </option>
                  ))}
                </select>
                <input
                  defaultValue={m.caption ?? ''}
                  placeholder="Подпись"
                  onBlur={(e) =>
                    e.target.value !== (m.caption ?? '') && update(m, { caption: e.target.value })
                  }
                />
              </div>
            </div>
          ))}
          {pending.map((p) => (
            <div key={p.key} className="thumb">
              {p.preview ? <img src={p.preview} alt="" /> : <div className="linkonly">{p.url}</div>}
              <div className="tools">
                <button
                  type="button"
                  className="icon-btn"
                  onClick={() => setPending(pending.filter((x) => x.key !== p.key))}
                  title="Убрать"
                >
                  <Trash2 size={14} />
                </button>
              </div>
              <div className="bar">
                <select
                  value={p.kind}
                  onChange={(e) =>
                    setPending(
                      pending.map((x) =>
                        x.key === p.key ? { ...x, kind: e.target.value as MediaKind } : x,
                      ),
                    )
                  }
                  style={{ width: 110 }}
                >
                  {KINDS.map((k) => (
                    <option key={k} value={k}>
                      {KIND_RU[k]}
                    </option>
                  ))}
                </select>
                <input
                  value={p.caption}
                  placeholder="Подпись"
                  onChange={(e) =>
                    setPending(
                      pending.map((x) => (x.key === p.key ? { ...x, caption: e.target.value } : x)),
                    )
                  }
                />
              </div>
            </div>
          ))}
        </div>
      )}
      {pending.length > 0 && (
        <div className="small muted">Скриншоты загрузятся после сохранения сделки.</div>
      )}
    </div>
  )
}

/** Загрузить отложенные скриншоты новой сделки. Возвращает предупреждения. */
export async function uploadPending(tradeId: number, pending: PendingItem[]): Promise<string[]> {
  const warnings: string[] = []
  for (const p of pending) {
    if (p.file) {
      const formData = new FormData()
      formData.append('files', p.file)
      formData.append('trade_id', String(tradeId))
      formData.append('kind', p.kind)
      if (p.caption) formData.append('caption', p.caption)
      await api.post('/api/media/upload', formData)
    } else if (p.url) {
      const media = await api.post<Media>('/api/media/link', {
        url: p.url,
        trade_id: tradeId,
        kind: p.kind,
        caption: p.caption || null,
      })
      if (media.warning) warnings.push(media.warning)
    }
  }
  return warnings
}
