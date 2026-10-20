import { useQuery, useQueryClient } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { Check, ExternalLink, ImagePlus, Pencil, Plus, Trash2, Undo2 } from 'lucide-react'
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
  const input = useRef<HTMLInputElement>(null)
  const set = (p: Partial<typeof d>) => setD((x) => ({ ...x, ...p }))
  const pick = (f: Blob | null | undefined) => {
    if (!f || !f.type.startsWith('image/')) return
    setFile(f)
    setRemovePhoto(false)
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
        comment: d.comment.trim() || null, position: wish?.position ?? 0, done_at: wish?.done_at ?? null,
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
        <div className={`wish-drop ${preview ? 'has' : ''}`} onClick={() => input.current?.click()}
          onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); pick(e.dataTransfer.files[0]) }}>
          {preview ? <><span className="wish-bg" style={{ backgroundImage: `url(${preview})` }} /><img src={preview} alt="" /></> : <div className="muted"><ImagePlus size={28} /><div>Фото цели</div>
            <div className="small">нажмите, перетащите или Ctrl+V</div></div>}
          <input ref={input} type="file" accept="image/*" hidden onChange={(e) => pick(e.target.files?.[0])} />
        </div>
        {preview && <button className="btn btn-sm" style={{ alignSelf: 'flex-start' }}
          onClick={() => { setFile(null); setPreview(null); setRemovePhoto(true) }}><Trash2 size={13} /> Убрать фото</button>}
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
    target_date: w.target_date, url: w.url, comment: w.comment, position: w.position, done_at: done })
  const share = Math.min(w.share, 1)
  return (
    <div className={`wish ${w.done_at ? 'done' : ''}`}>
      <div className="wish-photo" onClick={onEdit}>
        {w.photo_url ? <><span className="wish-bg" style={{ backgroundImage: `url(${w.photo_url})` }} /><img src={w.photo_url} alt={w.name} loading="lazy" /></> : <div className="wish-ph"><ImagePlus size={30} /></div>}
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
