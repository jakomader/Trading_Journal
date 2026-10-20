import { useQuery, useQueryClient } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { Check, ExternalLink, ImagePlus, Pencil, Plus, RotateCcw, Trash2, Undo2 } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { api } from '../../api'
import { Empty, Loading, Modal } from '../../components/ui'
import { parseNum, useWallets } from '../../finStore'
import { fmtDate, money, pct } from '../../format'
import { useToast } from '../../store'
import type { Currency } from '../../types'

interface Wish {
  id: number; name: string; price: number; currency: Currency; wallet_id: number | null
  wallet: { id: number; name: string; currency: Currency; balance: number } | null
  saved_manual: number; saved: number; remaining: number; share: number; target_date: string | null
  months_left: number | null; monthly_needed: number | null; url: string | null; comment: string | null
  position: number; done_at: string | null; photo_url: string | null; thumb_url: string | null; price_rub: number
  photo_crop: Crop | null
}

/** Рамка кадра в долях фото: x, y, ширина, высота. Пропорции рамки — как у обложки карточки. */
type Crop = [number, number, number, number]
const ASPECT = 16 / 10
const clamp = (v: number, a: number, b: number) => Math.min(Math.max(v, a), b)

/** Самая большая рамка по центру — так фото кадрируется, пока рамку не двигали. */
function fullCrop(r: number): Crop {
  if (r > ASPECT) { const w = ASPECT / r; return [(1 - w) / 2, 0, w, 1] }
  const h = r / ASPECT
  return [0, (1 - h) / 2, 1, h]
}

/** Обложка: показывает только выбранную рамкой часть фото. */
function CroppedImg({ src, crop, alt }: { src: string; crop: Crop | null; alt: string }) {
  if (!crop) return <img src={src} alt={alt} loading="lazy" />
  const [x, y, w, h] = crop
  return <img src={src} alt={alt} loading="lazy" className="cropped"
    style={{ width: `${100 / w}%`, height: `${100 / h}%`, left: `${(-x / w) * 100}%`, top: `${(-y / h) * 100}%` }} />
}

type Mode = 'move' | 'nw' | 'ne' | 'sw' | 'se'

/** Выбор кадра: фото целиком, светлая рамка — то, что попадёт на обложку; двигается и тянется за углы. */
function Cropper({ src, crop, onChange }: { src: string; crop: Crop | null; onChange: (c: Crop) => void }) {
  const box = useRef<HTMLDivElement>(null)
  const [r, setR] = useState<number | null>(null) // ширина/высота фото
  const c = crop ?? (r ? fullCrop(r) : null)
  const start = (mode: Mode) => (e: React.PointerEvent) => {
    if (!c || !r || !box.current) return
    e.preventDefault()
    e.stopPropagation()
    const rect = box.current.getBoundingClientRect()
    const [sx, sy] = [e.clientX, e.clientY]
    const [x0, y0, w0, h0] = c
    const k = r / ASPECT // h = w·k
    const move = (ev: PointerEvent) => {
      const dx = (ev.clientX - sx) / rect.width
      const dy = (ev.clientY - sy) / rect.height
      if (mode === 'move') return onChange([clamp(x0 + dx, 0, 1 - w0), clamp(y0 + dy, 0, 1 - h0), w0, h0])
      const west = mode.includes('w'), north = mode.includes('n')
      const ax = west ? x0 + w0 : x0, ay = north ? y0 + h0 : y0 // противоположный угол стоит на месте
      const byX = west ? w0 - dx : w0 + dx
      const byY = (north ? h0 - dy : h0 + dy) / k
      const maxW = Math.min(west ? ax : 1 - ax, (north ? ay : 1 - ay) / k)
      const w = clamp(Math.abs(byX - w0) >= Math.abs(byY - w0) ? byX : byY, Math.min(0.12, maxW), maxW)
      const h = w * k
      onChange([west ? ax - w : ax, north ? ay - h : ay, w, h])
    }
    const up = () => { window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', up) }
    window.addEventListener('pointermove', move)
    window.addEventListener('pointerup', up)
  }
  return (
    <div ref={box} className="crop-box" style={r ? { aspectRatio: String(r), width: `min(100%, ${Math.round(340 * r)}px)` } : undefined}>
      <img src={src} alt="" draggable={false} onLoad={(e) => setR(e.currentTarget.naturalWidth / e.currentTarget.naturalHeight)} />
      {c && (
        <div className="crop-rect" onPointerDown={start('move')}
          style={{ left: `${c[0] * 100}%`, top: `${c[1] * 100}%`, width: `${c[2] * 100}%`, height: `${c[3] * 100}%` }}>
          {(['nw', 'ne', 'sw', 'se'] as Mode[]).map((m) => <i key={m} className={`crop-h ${m}`} onPointerDown={start(m)} />)}
        </div>
      )}
    </div>
  )
}

const useWishes = () => useQuery({ queryKey: ['fin', 'wishes'], queryFn: () => api.get<Wish[]>('/api/fin/wishes') })

async function uploadPhoto(id: number, file: Blob) {
  const fd = new FormData()
  fd.append('file', file, 'photo')
  return api.post<Wish>(`/api/fin/wishes/${id}/photo`, fd)
}

function WishModal({ wish, onClose }: { wish?: Wish; onClose: () => void }) {
  const qc = useQueryClient()
  const toast = useToast()
  const wallets = (useWallets().data ?? []).filter((w) => !w.archived)
  const [d, setD] = useState({
    name: wish?.name ?? '', price: wish ? String(wish.price) : '', currency: wish?.currency ?? 'RUB' as Currency,
    wallet_id: wish?.wallet_id ? String(wish.wallet_id) : '', saved: wish ? String(wish.saved_manual || '') : '',
    target_date: wish?.target_date ?? '', url: wish?.url ?? '', comment: wish?.comment ?? '',
  })
  const [file, setFile] = useState<Blob | null>(null)
  const [preview, setPreview] = useState<string | null>(wish?.photo_url ?? null)
  const [removePhoto, setRemovePhoto] = useState(false)
  const [crop, setCrop] = useState<Crop | null>(wish?.photo_crop ?? null)
  const input = useRef<HTMLInputElement>(null)
  const set = (p: Partial<typeof d>) => setD((x) => ({ ...x, ...p }))
  const pick = (f: Blob | null | undefined) => {
    if (!f || !f.type.startsWith('image/')) return
    setFile(f)
    setRemovePhoto(false)
    setCrop(null)
    setPreview(URL.createObjectURL(f))
  }
  useEffect(() => {
    const h = (e: ClipboardEvent) => pick([...(e.clipboardData?.files ?? [])][0])
    window.addEventListener('paste', h)
    return () => window.removeEventListener('paste', h)
  }, [])
  const save = async () => {
    try {
      const body = {
        name: d.name.trim(), price: parseNum(d.price), currency: d.currency, wallet_id: d.wallet_id ? Number(d.wallet_id) : null,
        saved: d.wallet_id ? 0 : parseNum(d.saved || '0'), target_date: d.target_date || null, url: d.url.trim() || null,
        comment: d.comment.trim() || null, photo_crop: preview ? crop : null, position: wish?.position ?? 0, done_at: wish?.done_at ?? null,
      }
      const saved = wish ? await api.put<Wish>(`/api/fin/wishes/${wish.id}`, body) : await api.post<Wish>('/api/fin/wishes', body)
      if (file) await uploadPhoto(saved.id, file)
      else if (removePhoto && wish?.photo_url) await api.del(`/api/fin/wishes/${saved.id}/photo`)
      qc.invalidateQueries({ queryKey: ['fin', 'wishes'] })
      onClose()
    } catch (e) {
      toast('error', (e as Error).message)
    }
  }
  return (
    <Modal title={wish ? wish.name : 'Новая цель-покупка'} onClose={onClose} wide>
      <div className="wish-form">
        <input ref={input} type="file" accept="image/*" hidden onChange={(e) => { pick(e.target.files?.[0]); e.target.value = '' }} />
        {preview ? <>
          <div className="crop-wrap" onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); pick(e.dataTransfer.files[0]) }}>
            <Cropper src={preview} crop={crop} onChange={setCrop} />
          </div>
          <div className="row wrap" style={{ gap: 6 }}>
            <span className="small muted grow">Рамка — то, что будет на обложке: перетащите её или потяните за угол.</span>
            {crop && <button className="btn btn-sm" onClick={() => setCrop(null)}><RotateCcw size={13} /> По центру</button>}
            <button className="btn btn-sm" onClick={() => input.current?.click()}><ImagePlus size={13} /> Другое фото</button>
            <button className="btn btn-sm" onClick={() => { setFile(null); setPreview(null); setCrop(null); setRemovePhoto(true) }}><Trash2 size={13} /> Убрать</button>
          </div>
        </> : (
          <div className="wish-drop" onClick={() => input.current?.click()}
            onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); pick(e.dataTransfer.files[0]) }}>
            <div className="muted"><ImagePlus size={28} /><div>Фото цели</div><div className="small">нажмите, перетащите или Ctrl+V</div></div>
          </div>
        )}
        <div className="form-grid" style={{ gridTemplateColumns: 'repeat(2, minmax(0, 1fr))' }}>
          <div className="field span-2"><label>Что хочу</label><input autoFocus value={d.name} onChange={(e) => set({ name: e.target.value })} placeholder="Porsche Panamera" /></div>
          <div className="field"><label>Цена</label><input inputMode="decimal" value={d.price} onChange={(e) => set({ price: e.target.value })} placeholder="15 000 000" /></div>
          <div className="field"><label>Валюта</label>
            <div className="seg">{(['RUB', 'USD', 'USDT'] as Currency[]).map((c) => <button key={c} className={d.currency === c ? 'on' : ''} onClick={() => set({ currency: c })}>{c}</button>)}</div></div>
          <div className="field"><label>Копится в кошельке</label>
            <select value={d.wallet_id} onChange={(e) => set({ wallet_id: e.target.value })}>
              <option value="">— вручную —</option>
              {wallets.map((w) => <option key={w.id} value={w.id}>{w.name} · {w.currency}</option>)}
            </select>
            <span className="help">баланс кошелька и будет «накоплено»</span></div>
          <div className="field"><label>Отложено, {d.currency}</label>
            <input inputMode="decimal" value={d.wallet_id ? '' : d.saved} disabled={Boolean(d.wallet_id)} onChange={(e) => set({ saved: e.target.value })}
              placeholder={d.wallet_id ? 'из кошелька' : '0'} /></div>
          <div className="field"><label>Хочу к дате</label><input type="date" value={d.target_date} onChange={(e) => set({ target_date: e.target.value })} />
            <span className="help">посчитаю, сколько откладывать в месяц</span></div>
          <div className="field"><label>Ссылка</label><input value={d.url} onChange={(e) => set({ url: e.target.value })} placeholder="конфигуратор, объявление…" /></div>
          <div className="field span-2"><label>Комментарий</label><input value={d.comment} onChange={(e) => set({ comment: e.target.value })} placeholder="цвет, комплектация…" /></div>
        </div>
      </div>
      <div className="row" style={{ marginTop: 16, justifyContent: 'flex-end' }}>
        <button className="btn" onClick={onClose}>Отмена</button>
        <button className="btn btn-primary" onClick={save} disabled={!d.name.trim() || !(parseNum(d.price) > 0)}>Сохранить</button>
      </div>
    </Modal>
  )
}

function WishCard({ w, onEdit }: { w: Wish; onEdit: () => void }) {
  const qc = useQueryClient()
  const toast = useToast()
  const call = async (fn: () => Promise<unknown>) => {
    try { await fn(); qc.invalidateQueries({ queryKey: ['fin', 'wishes'] }) } catch (e) { toast('error', (e as Error).message) }
  }
  const body = (done: string | null) => ({ name: w.name, price: w.price, currency: w.currency, wallet_id: w.wallet_id, saved: w.saved_manual,
    target_date: w.target_date, url: w.url, comment: w.comment, photo_crop: w.photo_crop, position: w.position, done_at: done })
  const share = Math.min(w.share, 1)
  return (
    <div className={`wish ${w.done_at ? 'done' : ''}`}>
      <div className="wish-photo" onClick={onEdit}>
        {w.photo_url ? <CroppedImg src={w.photo_url} crop={w.photo_crop} alt={w.name} /> : <div className="wish-ph"><ImagePlus size={30} /></div>}
        {w.done_at && <span className="wish-badge"><Check size={13} /> куплено {fmtDate(w.done_at)}</span>}
        {!w.done_at && share >= 1 && <span className="wish-badge ready">можно покупать</span>}
      </div>
      <div className="wish-body">
        <div className="row" style={{ alignItems: 'flex-start' }}>
          <div className="grow" style={{ minWidth: 0 }}>
            <div className="wish-name">{w.name}</div>
            <div className="wish-price num">{money(w.price, w.currency, { int: true })}{w.currency !== 'RUB' && <span className="muted small"> · ≈ {money(w.price_rub, 'RUB', { int: true })}</span>}</div>
          </div>
          <div className="row" style={{ gap: 4 }}>
            {w.url && <a className="icon-btn" href={w.url} target="_blank" rel="noreferrer" title="Открыть ссылку"><ExternalLink size={13} /></a>}
            <button className="icon-btn" onClick={onEdit} title="Изменить"><Pencil size={13} /></button>
            <button className="icon-btn" title="Удалить" onClick={() => confirm(`Удалить цель «${w.name}» вместе с фото?`) && call(() => api.del(`/api/fin/wishes/${w.id}`))}><Trash2 size={13} /></button>
          </div>
        </div>
        {!w.done_at && <>
          <div className="wish-bar"><span style={{ width: `${share * 100}%` }} /></div>
          <div className="row small" style={{ justifyContent: 'space-between' }}>
            <span><b className="num">{money(w.saved, w.currency, { int: true })}</b> <span className="muted">{w.wallet ? `в «${w.wallet.name}»` : 'отложено'}</span></span>
            <b className="num">{pct(w.share, 0)}</b>
          </div>
          <div className="small muted" style={{ marginTop: 4 }}>
            {w.remaining > 0 ? <>осталось {money(w.remaining, w.currency, { int: true })}</> : 'накоплено полностью'}
            {w.target_date && w.remaining > 0 && <> · к {dayjs(w.target_date).format('MMM YYYY')}: {w.monthly_needed ? `${money(w.monthly_needed, w.currency, { int: true })}/мес` : 'срок прошёл'}</>}
          </div>
        </>}
        {w.comment && <div className="small muted" style={{ marginTop: 4 }}>{w.comment}</div>}
        <div style={{ marginTop: 10 }}>
          {w.done_at
            ? <button className="btn btn-sm" onClick={() => call(() => api.put(`/api/fin/wishes/${w.id}`, body(null)))}><Undo2 size={13} /> Вернуть в цели</button>
            : <button className="btn btn-sm" onClick={() => call(() => api.put(`/api/fin/wishes/${w.id}`, body(dayjs().format('YYYY-MM-DD'))))}><Check size={13} /> Купил!</button>}
        </div>
      </div>
    </div>
  )
}

/** Цели-покупки: машина, квартира, часы — с фото, ценой и прогрессом накопления. */
export default function Wishes() {
  const q = useWishes()
  const [edit, setEdit] = useState<Wish | 'new' | null>(null)
  const items = q.data ?? []
  const active = items.filter((w) => !w.done_at)
  const done = items.filter((w) => w.done_at)
  const totalRub = active.reduce((a, w) => a + w.price_rub, 0)
  return (
    <>
      <div className="page-head">
        <h1>Цели-покупки</h1>
        <span className="sub">{active.length ? `${active.length} целей на ${money(totalRub, 'RUB', { int: true })}` : 'машина, квартира, часы — с фото и прогрессом'}</span>
        <div className="actions"><button className="btn btn-primary" onClick={() => setEdit('new')}><Plus size={15} /> Цель</button></div>
      </div>
      {q.isLoading ? <Loading /> : !items.length ? (
        <Empty>
          <p>Добавьте то, ради чего копите: Porsche Panamera, квартира, Rolex. Загрузите фото — так цель перед глазами.</p>
          <button className="btn btn-primary" onClick={() => setEdit('new')}><Plus size={15} /> Добавить цель</button>
        </Empty>
      ) : (
        <>
          <div className="wish-grid">{active.map((w) => <WishCard key={w.id} w={w} onEdit={() => setEdit(w)} />)}</div>
          {done.length > 0 && <>
            <h2 style={{ margin: '28px 0 12px' }}>Уже куплено</h2>
            <div className="wish-grid">{done.map((w) => <WishCard key={w.id} w={w} onEdit={() => setEdit(w)} />)}</div>
          </>}
        </>
      )}
      {edit && <WishModal wish={edit === 'new' ? undefined : edit} onClose={() => setEdit(null)} />}
    </>
  )
}
