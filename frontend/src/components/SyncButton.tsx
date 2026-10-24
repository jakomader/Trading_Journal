import { useQuery, useQueryClient } from '@tanstack/react-query'
import { CloudDownload, CloudUpload, FolderSync, RefreshCw } from 'lucide-react'
import { useState } from 'react'
import { api, ApiError } from '../api'
import { fmtDateTime } from '../format'
import { useToast } from '../store'
import { Modal } from './ui'

export interface SyncStatus {
  dir: string | null; last_sync: string | null; suggestions: string[]; error: string | null
  cloud: { at: string; host: string } | null; local_changed: boolean | null; cloud_changed: boolean | null
}
type Result = { action: 'pushed' | 'pulled' | 'none'; at?: string; host?: string }

export const useSyncStatus = () => useQuery({ queryKey: ['sync'], queryFn: () => api.get<SyncStatus>('/api/sync'), refetchOnWindowFocus: false })

/** Выбор папки облака (MEGA, Google Drive, Яндекс Диск…), куда кладётся файл синхронизации. */
export function SyncSetup({ onDone }: { onDone?: () => void }) {
  const qc = useQueryClient()
  const toast = useToast()
  const st = useSyncStatus().data
  const [dir, setDir] = useState<string | null>(null)
  const value = dir ?? st?.dir ?? ''
  const save = async (d: string | null) => {
    try {
      qc.setQueryData(['sync'], await api.put<SyncStatus>('/api/sync', { dir: d }))
      setDir(null)
      onDone?.()
    } catch (e) {
      toast('error', (e as Error).message)
    }
  }
  return (
    <div className="stack" style={{ gap: 10 }}>
      <div className="field"><label>Папка облака на этом компьютере</label>
        <div className="row"><input className="grow" value={value} onChange={(e) => setDir(e.target.value)} placeholder="/Users/…/MEGA" />
          <button className="btn btn-primary" disabled={!value.trim()} onClick={() => save(value.trim())}>Сохранить</button>
          {st?.dir && <button className="btn" onClick={() => save(null)}>Отключить</button>}</div></div>
      {st && st.suggestions.length > 0 && (
        <div className="row wrap" style={{ gap: 6 }}><span className="small muted">Найдено:</span>
          {st.suggestions.map((s) => <button key={s} className="btn btn-sm" onClick={() => setDir(s)} title={s}>{s.split('/').slice(-1)[0]}</button>)}</div>
      )}
      <div className="small muted">Установите приложение облака (MEGA, Google Drive, Яндекс Диск) на оба компьютера и укажите здесь его папку.
        Приложение журнала кладёт туда один файл <code>trading-journal.sync.zip</code> — база и фото, — а облако само переносит его.
        Кнопка «Синхронизировать» отправляет ваши изменения или забирает более свежие. Работайте на одном компьютере за раз и
        нажимайте кнопку, когда садитесь и когда заканчиваете.</div>
      <div className="small muted">Облако хранит корзину и старые версии файлов: удалённое в журнале остаётся в них, пока облако их не очистит.</div>
    </div>
  )
}

/** Кнопка в боковой панели: синхронизировать с облаком (отправить своё или подтянуть свежее). */
export default function SyncButton() {
  const toast = useToast()
  const st = useSyncStatus()
  const [busy, setBusy] = useState(false)
  const [setup, setSetup] = useState(false)
  const [conflict, setConflict] = useState<{ at: string; host: string } | null>(null)
  const run = async (mode?: 'push' | 'pull') => {
    if (!st.data?.dir) return setSetup(true)
    setBusy(true)
    setConflict(null)
    try {
      const r = await api.post<Result>('/api/sync', { mode: mode ?? null })
      if (r.action === 'pulled') {
        toast('ok', `Загружена версия${r.host ? ` с «${r.host}»` : ''}${r.at ? ` от ${fmtDateTime(r.at)}` : ''}`)
        setTimeout(() => window.location.reload(), 600)
        return
      }
      toast('ok', r.action === 'pushed' ? 'Изменения отправлены в облако' : 'Всё актуально — здесь и в облаке одно и то же')
      st.refetch()
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) setConflict((e.detail as { cloud: { at: string; host: string } }).cloud)
      else toast('error', (e as Error).message)
    } finally {
      setBusy(false)
    }
  }
  const fresh = st.data?.cloud_changed || st.data?.local_changed
  const tip = !st.data?.dir ? 'Синхронизация: выбрать папку облака'
    : st.data.error ?? (st.data.cloud_changed ? 'В облаке свежее — синхронизировать'
      : st.data.local_changed ? 'Есть неотправленные изменения — синхронизировать' : 'Синхронизировать')
  return (
    <>
      <button className="nav-link sync-btn" style={{ border: 0, background: 'transparent', cursor: 'pointer' }} onClick={() => run()}
        onContextMenu={(e) => { e.preventDefault(); setSetup(true) }} aria-label="Синхронизировать" disabled={busy}>
        <RefreshCw size={19} className={busy ? 'spin' : undefined} />
        {fresh && !busy && <i className={`sync-dot ${st.data?.cloud_changed ? 'in' : ''}`} />}
        <span className="tip">{tip}{st.data?.dir ? ' · правый клик — папка' : ''}</span>
      </button>
      {setup && <Modal title="Синхронизация через облако" onClose={() => setSetup(false)}><SyncSetup onDone={() => setSetup(false)} /></Modal>}
      {conflict && (
        <Modal title="Данные изменились и здесь, и в облаке" onClose={() => setConflict(null)}>
          <p>В облаке лежит версия с «{conflict.host}» от {fmtDateTime(conflict.at)}, а здесь с прошлой синхронизации тоже что-то меняли.
            Объединить их нельзя — выберите, какая версия останется.</p>
          <div className="stack" style={{ gap: 8, marginTop: 12 }}>
            <button className="btn" onClick={() => confirm('Изменения на этом компьютере будут заменены версией из облака. Продолжить?') && run('pull')}>
              <CloudDownload size={15} /> Взять из облака — здесь станет как там</button>
            <button className="btn" onClick={() => confirm('Версия в облаке будет заменена данными этого компьютера. Продолжить?') && run('push')}>
              <CloudUpload size={15} /> Отправить моё — в облаке станет как здесь</button>
            <button className="btn btn-ghost" onClick={() => setConflict(null)}><FolderSync size={15} /> Отмена</button>
          </div>
        </Modal>
      )}
    </>
  )
}
