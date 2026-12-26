import dayjs from 'dayjs'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import {
  ArrowLeft,
  ChevronLeft,
  ChevronRight,
  Copy,
  FileDown,
  Save,
  Share2,
  ShieldCheck,
  Trash2,
} from 'lucide-react'
import TradeCardModal from '../components/TradeCard'
import { useEffect, useMemo, useState } from 'react'
import { useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { api, ApiError, downloadUrl } from '../api'
import InstrumentPicker from '../components/InstrumentPicker'
import Lightbox from '../components/Lightbox'
import MediaGallery, { uploadPending, type PendingItem } from '../components/MediaGallery'
import { Loading, Modal, MultiSelect, TagInput, plainStatus } from '../components/ui'
import RichEditor from '../components/RichEditor'
import {
  DIRECTION_RU,
  FX_SOURCE_RU,
  fmtDate,
  fmtDuration,
  money,
  num,
  pct,
  rMult,
  STATUS_RU,
  toLocalInput,
} from '../format'
import { useLive } from '../live'
import TradeChart from '../components/TradeChart'
import { Fold } from '../components/motion'
import TradePassport from '../components/TradePassport'
import { useAccounts, useApp, useAttrs, useCurrentAccount, useToast } from '../store'
import type {
  Account,
  Currency,
  DictItem,
  Direction,
  Grade,
  Instrument,
  Note,
  Trade,
  TradeStatus,
} from '../types'

const GRADES: Grade[] = ['A+', 'A', 'B+', 'B']

interface FormState {
  account_id: number | null
  instrument: Instrument | null
  direction: Direction
  entry_at: string
  exit_at: string
  setup: string
  grade: Grade | null
  risk_pct: string
  currency: Currency
  fx_rate_manual: string
  entry_price: string
  exit_price: string
  stop_loss: string
  take_profit: string
  volume: string
  leverage: string
  pnl: string
  commission: string
  plan_followed: boolean | null
  checklist: Record<string, boolean>
  manage_checklist: Record<string, boolean>
  reasons: Record<string, string>
  best_price: string
  worst_price: string
  comment: string
  tags: string[]
  note_ids: number[]
  status: TradeStatus
  result_mode: 'money' | 'r'
  result_r: string
  timeframe: string
  style: string
  executions: string[]
  review_html: string
}

interface Check {
  blocked: boolean
  violation: boolean
  blocked_until: string | null
  message: string
}

const n = (s: string): number | null => {
  if (s.trim() === '') return null
  const v = Number(s.replace(/\s/g, '').replace(',', '.'))
  return Number.isFinite(v) ? v : null
}
const s = (v: number | null | undefined) => (v === null || v === undefined ? '' : String(v))

function emptyForm(acc: Account | null): FormState {
  return {
    account_id: acc?.id ?? null,
    instrument: null,
    direction: 'long',
    entry_at: toLocalInput(new Date()),
    exit_at: '',
    setup: '',
    grade: null,
    risk_pct: '',
    currency: acc?.base_currency ?? 'RUB',
    fx_rate_manual: '',
    entry_price: '',
    exit_price: '',
    stop_loss: '',
    take_profit: '',
    volume: '',
    leverage: '',
    pnl: '',
    commission: '',
    plan_followed: true,
    checklist: {},
    manage_checklist: {},
    reasons: {},
    best_price: '',
    worst_price: '',
    comment: '',
    tags: [],
    note_ids: [],
    status: 'closed',
    result_mode: 'money',
    result_r: '',
    timeframe: '',
    style: '',
    executions: [],
    review_html: '',
  }
}

function fromTrade(trade: Trade): FormState {
  return {
    account_id: trade.account_id,
    instrument: trade.instrument,
    direction: trade.direction,
    entry_at: toLocalInput(trade.entry_at),
    exit_at: toLocalInput(trade.exit_at),
    setup: trade.setup ?? '',
    grade: trade.grade,
    risk_pct: s(+(trade.risk_pct * 100).toFixed(6)),
    currency: trade.currency,
    fx_rate_manual: s(trade.fx_rate_manual),
    entry_price: s(trade.entry_price),
    exit_price: s(trade.exit_price),
    stop_loss: s(trade.stop_loss),
    take_profit: s(trade.take_profit),
    volume: s(trade.volume),
    leverage: s(trade.leverage),
    pnl: s(trade.pnl),
    commission: s(trade.commission || null),
    plan_followed: trade.plan_followed,
    checklist: trade.checklist ?? {},
    manage_checklist: trade.manage_checklist ?? {},
    reasons: trade.checklist_reasons ?? {},
    best_price: s(trade.best_price),
    worst_price: s(trade.worst_price),
    comment: trade.comment ?? '',
    tags: trade.tags,
    note_ids: trade.notes.map((x) => x.id),
    status: trade.status,
    result_mode: trade.result_r !== null ? 'r' : 'money',
    result_r: s(trade.result_r),
    timeframe: trade.timeframe ?? '',
    style: trade.style ?? '',
    executions: trade.executions,
    review_html: trade.review_html ?? '',
  }
}

export default function TradeForm() {
  const { id } = useParams()
  const [searchParams] = useSearchParams()
  const attrs = useAttrs()
  const templates = useQuery({
    queryKey: ['templates'],
    queryFn: () => api.get<Record<string, string>>('/api/templates'),
  })
  const [copyOpen, setCopyOpen] = useState(false)
  const [cardOpen, setCardOpen] = useState(false)
  const tradeId = id ? Number(id) : null
  const nav = useNavigate()
  const queryClient = useQueryClient()
  const toast = useToast()
  const { accountId } = useApp()
  const current = useCurrentAccount()
  const accounts = useAccounts()
  const activeAccounts = (accounts.data ?? []).filter((a) => !a.archived)

  const trade = useQuery({
    queryKey: ['trade', tradeId],
    queryFn: () => api.get<Trade>(`/api/trades/${tradeId}`),
    enabled: tradeId !== null,
  })
  const setups = useQuery({
    queryKey: ['setups'],
    queryFn: () => api.get<DictItem[]>('/api/setups'),
  })
  const tags = useQuery({ queryKey: ['tags'], queryFn: () => api.get<DictItem[]>('/api/tags') })
  const notes = useQuery({
    queryKey: ['notes', 'all'],
    queryFn: () => api.get<Note[]>('/api/notes'),
  })
  const settings = useQuery({
    queryKey: ['settings'],
    queryFn: () => api.get<{ common_rules?: string[] }>('/api/settings'),
  })
  const live = useLive(trade.data?.status === 'open')
  const neighbors = useQuery({
    queryKey: ['neighbors', tradeId, accountId],
    queryFn: () =>
      api.get<{ prev: number | null; next: number | null }>(`/api/trades/${tradeId}/neighbors`, {
        account_id: accountId ?? undefined,
      }),
    enabled: tradeId !== null,
  })

  const [f, setF] = useState<FormState>(() => emptyForm(current))
  const [pending, setPending] = useState<PendingItem[]>([])
  const [saving, setSaving] = useState(false)
  const [errors, setErrors] = useState<string[]>([])
  const [lightbox, setLightbox] = useState<number | null>(null)
  const [riskMoney, setRiskMoney] = useState<string | null>(null)
  const [cbr, setCbr] = useState<{ rate: number; source: string; warning: string | null } | null>(
    null,
  )

  useEffect(() => {
    if (trade.data) setF(fromTrade(trade.data))
  }, [trade.data])
  useEffect(() => {
    if (tradeId === null) {
      const base = emptyForm(current ?? activeAccounts[0] ?? null)
      // «Создать сделку» из торгового плана: связь с заметкой и инструмент плана
      const noteId = Number(searchParams.get('note'))
      if (noteId) base.note_ids = [noteId]
      setF(base)
      setPending([])
      const instId = Number(searchParams.get('instrument'))
      if (instId) {
        api
          .get<Instrument[]>('/api/instruments')
          .then((list) => {
            const inst = list.find((x) => x.id === instId)
            if (inst) setF((x) => ({ ...x, instrument: inst }))
          })
          .catch(() => {})
      }
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tradeId, accounts.data])

  const account =
    activeAccounts.find((a) => a.id === f.account_id) ??
    (accounts.data ?? []).find((a) => a.id === f.account_id) ??
    null
  const set = (patch: Partial<FormState>) => setF((x) => ({ ...x, ...patch }))
  const needsRate = account
    ? f.currency !== account.base_currency &&
      (f.currency === 'RUB' || account.base_currency === 'RUB')
    : false

  // Предпроверка лимитов
  const entryIso = f.entry_at ? `${f.entry_at}:00` : ''
  const check = useQuery({
    queryKey: ['check', f.account_id, entryIso, tradeId],
    queryFn: () =>
      api.get<Check>('/api/trades/check', {
        account_id: f.account_id!,
        entry_at: entryIso,
        trade_id: tradeId ?? undefined,
      }),
    enabled: Boolean(f.account_id && entryIso),
  })
  const dateChanged = trade.data
    ? toLocalInput(trade.data.entry_at) !== f.entry_at || trade.data.account_id !== f.account_id
    : true
  const blocked = Boolean(check.data?.blocked && dateChanged)

  // Курс ЦБ на дату для подсказки
  const entryDate = f.entry_at.slice(0, 10)
  useEffect(() => {
    if (!needsRate || !entryDate) {
      setCbr(null)
      return
    }
    let alive = true
    api
      .get<{ rate: number; source: string; warning: string | null }>('/api/fx/usd', {
        on: entryDate,
      })
      .then((r) => alive && setCbr(r))
      .catch(() => {})
    return () => {
      alive = false
    }
  }, [needsRate, entryDate])

  const riskPct = n(f.risk_pct)
  const expected = account && f.grade ? account.grade_risk[f.grade] : null
  const mismatch =
    expected !== null && riskPct !== null && Math.abs(expected * 100 - riskPct) > 1e-9

  // Калькулятор риска и объёма
  const depositBefore = trade.data?.calc?.deposit_before ?? account?.balance ?? 0
  const usdRub = n(f.fx_rate_manual) ?? cbr?.rate ?? null
  const rateToBase = account ? conv(f.currency, account.base_currency, usdRub) : 1
  const riskBase = riskPct !== null ? depositBefore * (riskPct / 100) : null
  const riskCcy = riskBase !== null && rateToBase ? riskBase / rateToBase : null
  const entry = n(f.entry_price),
    stop = n(f.stop_loss),
    exit = n(f.exit_price),
    vol = n(f.volume)
  const suggestedVolume =
    riskCcy !== null && entry !== null && stop !== null && entry !== stop
      ? riskCcy / Math.abs(entry - stop)
      : null
  const pricePnl =
    entry !== null && exit !== null && vol !== null
      ? (exit - entry) * vol * (f.direction === 'long' ? 1 : -1)
      : null

  // Чек-лист входа: общие правила + правила выбранного сетапа
  const setupItem = (setups.data ?? []).find((x) => x.name === f.setup.trim())
  const setupRules = setupItem?.rules ?? []
  const manageRules = setupItem?.manage_rules ?? []
  const rules = [...new Set([...(settings.data?.common_rules ?? []), ...setupRules])]
  const checked = rules.filter((x) => f.checklist[x]).length
  const showManage = f.status === 'closed' && manageRules.length > 0
  const allMet = (cl: Record<string, boolean>, ml: Record<string, boolean>) =>
    rules.every((x) => cl[x]) && (!showManage || manageRules.every((x) => ml[x]))
  const toggleRule = (rule: string) => {
    const next = { ...f.checklist, [rule]: !f.checklist[rule] }
    set({ checklist: next, plan_followed: allMet(next, f.manage_checklist) })
  }
  const toggleManage = (rule: string) => {
    const next = { ...f.manage_checklist, [rule]: !f.manage_checklist[rule] }
    set({ manage_checklist: next, plan_followed: allMet(f.checklist, next) })
  }
  const unmet = [
    ...rules.filter((x) => !f.checklist[x]),
    ...(showManage ? manageRules.filter((x) => !f.manage_checklist[x]) : []),
  ]
  const plannedRr =
    entry !== null && stop !== null && n(f.take_profit) !== null && entry !== stop
      ? Math.abs(n(f.take_profit)! - entry) / Math.abs(entry - stop)
      : null
  const stopDist = entry !== null && stop !== null ? Math.abs(entry - stop) : null
  const liveItem = tradeId !== null ? live.byTrade.get(tradeId) : undefined
  const rMode = f.result_mode === 'r'
  const resultR = n(f.result_r)
  const netPnl = rMode
    ? resultR !== null && riskCcy !== null
      ? resultR * riskCcy
      : 0
    : (n(f.pnl) ?? 0) - (n(f.commission) ?? 0)
  const previewR = rMode ? resultR : riskBase ? (netPnl * rateToBase) / riskBase : null
  const duration =
    f.exit_at && f.entry_at
      ? (new Date(f.exit_at).getTime() - new Date(f.entry_at).getTime()) / 60000
      : null

  const pickGrade = (grade: Grade) => {
    const risk = account?.grade_risk[grade]
    set({
      grade: grade,
      risk_pct: risk !== undefined ? String(+(risk * 100).toFixed(6)) : f.risk_pct,
    })
  }

  const pickInstrument = (instrument: Instrument) => {
    const c = (instrument.currency ?? '').toUpperCase()
    const ccy: Currency | null =
      c === 'RUB' || c === 'RUR'
        ? 'RUB'
        : c === 'USD'
          ? 'USD'
          : c === 'USDT' || c === 'USDC'
            ? 'USDT'
            : null
    set({ instrument: instrument, ...(ccy ? { currency: ccy } : {}) })
  }

  const submit = async (andNew = false) => {
    const errs: string[] = []
    if (!f.account_id) errs.push('Выберите счёт')
    if (!f.instrument) errs.push('Выберите инструмент')
    if (!f.entry_at) errs.push('Укажите дату входа')
    if (tradeId === null && !f.grade && f.status !== 'missed') errs.push('Укажите оценку сетапа')
    if (riskPct === null) errs.push('Укажите риск %')
    if (f.status === 'closed' && (rMode ? resultR === null : n(f.pnl) === null))
      errs.push(rMode ? 'Укажите результат в R' : 'Укажите результат P&L')
    setErrors(errs)
    if (errs.length || blocked) return
    const body: Record<string, unknown> = {
      account_id: f.account_id,
      instrument_id: f.instrument!.id,
      direction: f.direction,
      entry_at: entryIso,
      exit_at: f.exit_at ? `${f.exit_at}:00` : null,
      setup: f.setup || null,
      grade: f.grade,
      currency: f.currency,
      fx_rate_manual: needsRate ? n(f.fx_rate_manual) : null,
      risk_pct: (riskPct ?? 0) / 100,
      entry_price: entry,
      exit_price: exit,
      stop_loss: stop,
      volume: vol,
      leverage: n(f.leverage),
      pnl: n(f.pnl) ?? 0,
      commission: n(f.commission) ?? 0,
      plan_followed: f.plan_followed,
      comment: f.comment || null,
      tags: f.tags,
      note_ids: f.note_ids,
      take_profit: n(f.take_profit),
      checklist: rules.length
        ? Object.fromEntries(rules.map((x) => [x, Boolean(f.checklist[x])]))
        : null,
      manage_checklist: showManage
        ? Object.fromEntries(manageRules.map((x) => [x, Boolean(f.manage_checklist[x])]))
        : null,
      checklist_reasons: Object.fromEntries(
        unmet.filter((x) => f.reasons[x]?.trim()).map((x) => [x, f.reasons[x].trim()]),
      ),
      best_price: n(f.best_price),
      worst_price: n(f.worst_price),
      status: f.status,
      result_r: rMode ? resultR : null,
      timeframe: f.timeframe || null,
      style: f.style || null,
      executions: f.executions,
      review_html: f.review_html,
    }
    if (rMode) body.pnl = 0
    setSaving(true)
    try {
      const saved =
        tradeId === null
          ? await api.post<Trade>('/api/trades', body)
          : await api.put<Trade>(`/api/trades/${tradeId}`, body)
      const warnings = [...(saved.warnings ?? [])]
      if (pending.length) warnings.push(...(await uploadPending(saved.id, pending)))
      setPending([])
      warnings.forEach((w) => toast('warn', w))
      toast(
        'ok',
        `Сделка сохранена: ${money(saved.calc?.net_base ?? 0, account?.base_currency ?? 'RUB', { sign: true })} · ${rMult(saved.calc?.r)}`,
      )
      queryClient.invalidateQueries()
      if (andNew) {
        setF({ ...emptyForm(account), entry_at: toLocalInput(new Date()) })
        nav('/trades/new')
      } else nav(`/trades/${saved.id}`, { replace: true })
    } catch (error) {
      const err = error as ApiError
      setErrors([err.message])
      if (err.status === 423) queryClient.invalidateQueries({ queryKey: ['check'] })
    } finally {
      setSaving(false)
    }
  }

  const remove = async () => {
    if (
      !tradeId ||
      !confirm(
        `Удалить сделку без возможности восстановления? Скриншоты и картинки разбора удалятся с диска.`,
      )
    )
      return
    const result = await api.del<{ backups: number }>(`/api/trades/${tradeId}`)
    queryClient.invalidateQueries()
    toast('ok', 'Сделка удалена')
    if (result?.backups)
      toast(
        'warn',
        `Она осталась в резервных копиях (${result.backups}) — удалите их в «Импорт и экспорт», если нужно`,
      )
    nav('/trades')
  }

  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key === 'Enter') {
        e.preventDefault()
        submit(e.shiftKey)
      }
      if (e.key === 'Escape' && lightbox === null && !(e.target as HTMLElement).closest('.combo'))
        nav(-1)
    }
    window.addEventListener('keydown', handler)
    return () => window.removeEventListener('keydown', handler)
  })

  const media = trade.data?.media ?? []
  const lbItems = useMemo(
    () => (trade.data ? [{ trade: trade.data, media: trade.data.media }] : []),
    [trade.data],
  )
  if (tradeId !== null && trade.isLoading) return <Loading />
  if (!activeAccounts.length && accounts.data) {
    return (
      <div className="card">
        <p>Сначала создайте счёт.</p>
        <button className="btn btn-primary" onClick={() => nav('/portfolio?new=1')}>
          Создать счёт
        </button>
      </div>
    )
  }
  const calc = trade.data?.calc
  const base = account?.base_currency ?? 'RUB'
  const hasPrices = [
    f.entry_price,
    f.stop_loss,
    f.take_profit,
    f.exit_price,
    f.volume,
    f.leverage,
    f.best_price,
    f.worst_price,
  ].some(Boolean)
  const hasLabels =
    Boolean(f.timeframe || f.style) ||
    [f.tags, f.executions, f.note_ids].some((list) => list.length > 0)
  // Пока чек-лист новой сделки не начат, о причинах не спрашиваем
  const askReasons =
    (rules.length > 0 || showManage) &&
    (tradeId !== null || checked > 0 || f.plan_followed === false)

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault()
        submit()
      }}
    >
      <div className="page-head">
        <button
          type="button"
          className="icon-btn"
          onClick={() => nav('/trades')}
          aria-label="К журналу"
        >
          <ArrowLeft size={16} />
        </button>
        <h1>
          {tradeId === null
            ? 'Новая сделка'
            : `Сделка №${calc?.seq ?? ''} · ${trade.data?.instrument?.symbol ?? ''}`}
        </h1>
        {tradeId !== null && (
          <div className="row">
            <button
              type="button"
              className="icon-btn"
              disabled={!neighbors.data?.prev}
              onClick={() => nav(`/trades/${neighbors.data?.prev}`)}
              title="Предыдущая сделка"
            >
              <ChevronLeft size={16} />
            </button>
            <button
              type="button"
              className="icon-btn"
              disabled={!neighbors.data?.next}
              onClick={() => nav(`/trades/${neighbors.data?.next}`)}
              title="Следующая сделка"
            >
              <ChevronRight size={16} />
            </button>
          </div>
        )}
        <div className="actions">
          {tradeId !== null && (
            <button type="button" className="btn btn-danger" onClick={remove}>
              <Trash2 size={15} /> Удалить
            </button>
          )}
          {trade.data && (
            <button
              type="button"
              className="btn"
              onClick={() => setCardOpen(true)}
              title="Карточка для «поделиться», как у бирж"
            >
              <Share2 size={15} /> Карточка
            </button>
          )}
          {trade.data && (
            <a
              className="btn"
              href={downloadUrl('/api/share/trades', { ids: String(trade.data.id) })}
              title="HTML-файл со скриншотами, без денег: только R, % риска и текст"
            >
              <FileDown size={15} /> Поделиться
            </a>
          )}
          {tradeId !== null && activeAccounts.length > 1 && (
            <button
              type="button"
              className="btn"
              onClick={() => setCopyOpen(true)}
              title="Copy Trade: та же сделка на другом счёте"
            >
              <Copy size={15} /> На другой счёт
            </button>
          )}
          {tradeId === null && (
            <button
              type="button"
              className="btn"
              disabled={saving || blocked}
              onClick={() => submit(true)}
              title="Ctrl+Shift+Enter"
            >
              Сохранить и ещё
            </button>
          )}
          <button
            type="submit"
            className="btn btn-primary"
            disabled={saving || blocked}
            title="Ctrl+Enter"
          >
            <Save size={15} /> Сохранить <kbd>⌘↵</kbd>
          </button>
        </div>
      </div>

      {blocked && check.data && (
        <div className="limit-banner stop" style={{ marginBottom: 16 }}>
          <div>
            <div className="title neg">Ввод сделки заблокирован</div>
            <div>{plainStatus(check.data.message)}</div>
            <div className="small muted" style={{ marginTop: 4 }}>
              Сделки задним числом в прошедшие периоды вносить можно — они будут помечены как
              нарушение.
            </div>
          </div>
        </div>
      )}
      {!blocked && check.data?.violation && (
        <div className="warn-box" style={{ marginBottom: 16 }}>
          {plainStatus(check.data.message)}
        </div>
      )}
      {errors.length > 0 && (
        <div className="err-box" style={{ marginBottom: 16 }}>
          {errors.map((e) => (
            <div key={e}>{e}</div>
          ))}
        </div>
      )}

      <div className="split">
        <div className="stack">
          <div className="card">
            <div className="form-grid">
              <div className="field span-2">
                <label>Инструмент</label>
                <InstrumentPicker
                  value={f.instrument}
                  onChange={pickInstrument}
                  autoFocus={tradeId === null && !searchParams.get('instrument')}
                />
              </div>
              <div className="field">
                <label>Счёт</label>
                <select
                  value={f.account_id ?? ''}
                  onChange={(e) => {
                    const next = activeAccounts.find((x) => x.id === Number(e.target.value))
                    set({
                      account_id: Number(e.target.value),
                      ...(next && f.grade
                        ? { risk_pct: String(+(next.grade_risk[f.grade] * 100).toFixed(6)) }
                        : {}),
                    })
                  }}
                >
                  {activeAccounts.map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.name} · {a.base_currency}
                    </option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label>Направление</label>
                <div className="seg">
                  {(['long', 'short'] as Direction[]).map((d) => (
                    <button
                      type="button"
                      key={d}
                      className={`${f.direction === d ? `on ${d === 'long' ? 'pos' : 'neg'}` : ''}`}
                      onClick={() => set({ direction: d })}
                    >
                      {DIRECTION_RU[d]}
                    </button>
                  ))}
                </div>
              </div>
              <div className="field">
                <label>Вход: дата и время</label>
                <input
                  type="datetime-local"
                  value={f.entry_at}
                  onChange={(e) => set({ entry_at: e.target.value })}
                  required
                />
              </div>
              <div className="field">
                <label>Выход: дата и время</label>
                <input
                  type="datetime-local"
                  value={f.exit_at}
                  onChange={(e) => set({ exit_at: e.target.value })}
                />
              </div>
              <div className="field span-2">
                <label>Статус</label>
                <div className="seg">
                  {(['closed', 'open', 'missed'] as TradeStatus[]).map((st) => (
                    <button
                      type="button"
                      key={st}
                      className={f.status === st ? 'on' : ''}
                      onClick={() => set({ status: st })}
                      title={
                        st === 'missed'
                          ? 'Сетап был, но вход не сделан — в P&L не идёт, считается упущенный R'
                          : st === 'open'
                            ? 'Позиция ещё открыта — в статистику не входит'
                            : ''
                      }
                    >
                      {STATUS_RU[st]}
                    </button>
                  ))}
                </div>
              </div>
            </div>
          </div>
          <div className="card">
            <div className="card-head">
              <h3>Риск и результат</h3>
            </div>
            <div className="form-grid">
              <div className="field span-2">
                <label>Сетап</label>
                <input
                  list="setups"
                  value={f.setup}
                  onChange={(e) => set({ setup: e.target.value })}
                  placeholder="Выберите или введите новый"
                />
                <datalist id="setups">
                  {(setups.data ?? []).map((x) => (
                    <option key={x.id} value={x.name} />
                  ))}
                </datalist>
              </div>
              <div className="field">
                <label>Оценка сетапа</label>
                <div className="seg" role="radiogroup" aria-label="Оценка">
                  {GRADES.map((g) => (
                    <button
                      type="button"
                      key={g}
                      className={f.grade === g ? 'on' : ''}
                      onClick={() => pickGrade(g)}
                      title={account ? `риск ${pct(account.grade_risk[g], 1)}` : ''}
                    >
                      {g}
                    </button>
                  ))}
                </div>
                <span className="help">C — не торгуем</span>
              </div>
              <div className="field">
                <label>Риск, % от депозита</label>
                <div className="input-suffix">
                  <input
                    inputMode="decimal"
                    value={f.risk_pct}
                    onChange={(e) => set({ risk_pct: e.target.value })}
                  />
                  <span>%</span>
                </div>
                <div
                  className="input-suffix"
                  title="Риск суммой — пересчитается в % от баланса перед сделкой"
                >
                  <input
                    inputMode="decimal"
                    value={
                      riskMoney ??
                      (riskBase !== null ? String(Math.round(riskBase * 100) / 100) : '')
                    }
                    placeholder="или суммой"
                    onFocus={() =>
                      setRiskMoney(
                        riskBase !== null ? String(Math.round(riskBase * 100) / 100) : '',
                      )
                    }
                    onBlur={() => setRiskMoney(null)}
                    onChange={(e) => {
                      setRiskMoney(e.target.value)
                      const v = n(e.target.value)
                      if (v !== null && depositBefore)
                        set({ risk_pct: String(+((v / depositBefore) * 100).toFixed(4)) })
                    }}
                  />
                  <span>{base}</span>
                </div>
                {mismatch && (
                  <span className="err">
                    Риск не соответствует оценке {f.grade} ({pct(expected, 1)})
                  </span>
                )}
              </div>
              <div className="field">
                <label className="row" style={{ justifyContent: 'space-between' }}>
                  <span>
                    {f.status === 'missed' ? 'Потенциальный результат' : 'Результат'},{' '}
                    {rMode ? 'R' : f.currency}
                  </span>
                  <span className="seg" style={{ padding: 1 }}>
                    <button
                      type="button"
                      className={!rMode ? 'on' : ''}
                      onClick={() => set({ result_mode: 'money' })}
                      style={{ padding: '1px 7px', fontSize: 11 }}
                    >
                      {f.currency}
                    </button>
                    <button
                      type="button"
                      className={rMode ? 'on' : ''}
                      onClick={() => set({ result_mode: 'r' })}
                      style={{ padding: '1px 7px', fontSize: 11 }}
                      title="Ввод в R: P&L = R × риск"
                    >
                      R
                    </button>
                  </span>
                </label>
                {rMode ? (
                  <input
                    inputMode="decimal"
                    value={f.result_r}
                    onChange={(e) => set({ result_r: e.target.value })}
                    placeholder="напр. 2.5 или -1"
                  />
                ) : (
                  <input
                    inputMode="decimal"
                    value={f.pnl}
                    onChange={(e) => set({ pnl: e.target.value })}
                  />
                )}
                {!rMode && pricePnl !== null && (
                  <button
                    type="button"
                    className="btn btn-sm btn-ghost"
                    style={{ alignSelf: 'flex-start' }}
                    onClick={() => set({ pnl: String(+pricePnl.toFixed(8)) })}
                  >
                    из цен: {num(pricePnl, 2)}
                  </button>
                )}
              </div>
              <div className="field" style={{ display: rMode ? 'none' : undefined }}>
                <label>Комиссия, {f.currency}</label>
                <input
                  inputMode="decimal"
                  value={f.commission}
                  onChange={(e) => set({ commission: e.target.value })}
                  placeholder="0"
                />
              </div>
              <div className="field">
                <label>Валюта сделки</label>
                <div className="seg">
                  {(['RUB', 'USD', 'USDT'] as Currency[]).map((x) => (
                    <button
                      type="button"
                      key={x}
                      className={f.currency === x ? 'on' : ''}
                      onClick={() => set({ currency: x })}
                    >
                      {x}
                    </button>
                  ))}
                </div>
              </div>
              {needsRate && (
                <div className="field">
                  <label>Курс USD/RUB</label>
                  <input
                    inputMode="decimal"
                    value={f.fx_rate_manual}
                    onChange={(e) => set({ fx_rate_manual: e.target.value })}
                    placeholder={cbr ? `ЦБ: ${num(cbr.rate, 4)}` : 'курс ЦБ на дату'}
                  />
                  <span className="help">
                    {f.fx_rate_manual
                      ? 'введён вручную'
                      : (cbr?.warning ??
                        (cbr ? `пусто — курс ЦБ ${num(cbr.rate, 4)}` : 'пусто — курс ЦБ на дату'))}
                  </span>
                </div>
              )}
            </div>
          </div>
          <div className="card">
            <div className="card-head">
              <h3>Правила и вывод</h3>
            </div>
            <div className="form-grid">
              <div className="field span-4">
                <label className="row" style={{ justifyContent: 'space-between' }}>
                  <span>Чек-лист входа</span>
                  {rules.length > 0 && (
                    <span className={checked === rules.length ? 'pos' : 'muted'}>
                      {checked} из {rules.length}
                    </span>
                  )}
                </label>
                {rules.length === 0 ? (
                  <span className="help">
                    Правил нет — задайте общие правила и правила сетапов в «Настройках».
                  </span>
                ) : (
                  <div className="checklist">
                    {rules.map((x) => (
                      <label key={x} className={`check-item ${f.checklist[x] ? 'on' : ''}`}>
                        <input
                          type="checkbox"
                          checked={Boolean(f.checklist[x])}
                          onChange={() => toggleRule(x)}
                        />
                        <span>{x}</span>
                        {setupRules.includes(x) && <span className="muted small">· {f.setup}</span>}
                      </label>
                    ))}
                  </div>
                )}
                {showManage && (
                  <>
                    <label style={{ marginTop: 8 }}>
                      Сопровождение позиции{' '}
                      <span className="muted">
                        — отмечается при закрытии
                        {setupItem?.version
                          ? ` · правила v${trade.data?.setup_version ?? setupItem.version}`
                          : ''}
                      </span>
                    </label>
                    <div className="checklist">
                      {manageRules.map((x) => (
                        <label
                          key={x}
                          className={`check-item ${f.manage_checklist[x] ? 'on' : ''}`}
                        >
                          <input
                            type="checkbox"
                            checked={Boolean(f.manage_checklist[x])}
                            onChange={() => toggleManage(x)}
                          />
                          <span>{x}</span>
                        </label>
                      ))}
                    </div>
                  </>
                )}
                {unmet.length > 0 && askReasons && (
                  <div className="stack" style={{ gap: 6, marginTop: 8 }}>
                    <span className="help">
                      Почему пропустили? Причину можно не писать, но так видно, во что обходятся
                      нарушения.
                    </span>
                    {unmet.map((x) => (
                      <div key={x} className="row">
                        <span
                          className="small nowrap"
                          style={{
                            minWidth: 0,
                            maxWidth: '40%',
                            overflow: 'hidden',
                            textOverflow: 'ellipsis',
                          }}
                        >
                          ✗ {x}
                        </span>
                        <input
                          className="grow"
                          value={f.reasons[x] ?? ''}
                          placeholder="причина"
                          onChange={(e) => set({ reasons: { ...f.reasons, [x]: e.target.value } })}
                        />
                      </div>
                    ))}
                  </div>
                )}
              </div>
              <div className="field">
                <label>Соблюдение плана</label>
                <div className="seg">
                  <button
                    type="button"
                    className={f.plan_followed === true ? 'on pos' : ''}
                    onClick={() => set({ plan_followed: true })}
                  >
                    Да
                  </button>
                  <button
                    type="button"
                    className={f.plan_followed === false ? 'on neg' : ''}
                    onClick={() => set({ plan_followed: false })}
                  >
                    Нет
                  </button>
                  <button
                    type="button"
                    className={f.plan_followed === null ? 'on' : ''}
                    onClick={() => set({ plan_followed: null })}
                  >
                    —
                  </button>
                </div>
              </div>
              <div className="field span-4">
                <label>Комментарий</label>
                <textarea
                  value={f.comment}
                  onChange={(e) => set({ comment: e.target.value })}
                  placeholder="Почему вошёл, что пошло по плану, что нет…"
                />
              </div>
            </div>
          </div>
          <Fold id="trade-prices" title="Цены, объём и плечо" filled={hasPrices}>
            <div className="card">
              <div className="form-grid">
                <div className="field">
                  <label>Цена входа</label>
                  <input
                    inputMode="decimal"
                    value={f.entry_price}
                    onChange={(e) => set({ entry_price: e.target.value })}
                  />
                </div>
                <div className="field">
                  <label>Стоп-лосс</label>
                  <input
                    inputMode="decimal"
                    value={f.stop_loss}
                    onChange={(e) => set({ stop_loss: e.target.value })}
                  />
                </div>
                <div className="field">
                  <label>Тейк-профит</label>
                  <input
                    inputMode="decimal"
                    value={f.take_profit}
                    onChange={(e) => set({ take_profit: e.target.value })}
                  />
                  {plannedRr !== null && <span className="help">RR план {num(plannedRr, 2)}</span>}
                </div>
                <div className="field">
                  <label>Цена выхода</label>
                  <input
                    inputMode="decimal"
                    value={f.exit_price}
                    onChange={(e) => set({ exit_price: e.target.value })}
                  />
                </div>
                <div className="field">
                  <label>Объём</label>
                  <input
                    inputMode="decimal"
                    value={f.volume}
                    onChange={(e) => set({ volume: e.target.value })}
                  />
                  {suggestedVolume !== null && (
                    <button
                      type="button"
                      className="btn btn-sm btn-ghost"
                      style={{ alignSelf: 'flex-start' }}
                      onClick={() => set({ volume: String(+suggestedVolume.toPrecision(6)) })}
                    >
                      по риску: {num(suggestedVolume, 4)}
                    </button>
                  )}
                </div>
                <div className="field">
                  <label>
                    Плечо <span className="muted">(если есть)</span>
                  </label>
                  <div className="input-suffix">
                    <input
                      inputMode="decimal"
                      value={f.leverage}
                      onChange={(e) => set({ leverage: e.target.value })}
                      placeholder="нет"
                    />
                    <span>×</span>
                  </div>
                </div>
                {f.status === 'closed' && (
                  <>
                    <div className="field">
                      <label title="Лучшая цена за время сделки (MFE)">Лучшая цена</label>
                      <input
                        inputMode="decimal"
                        value={f.best_price}
                        onChange={(e) => set({ best_price: e.target.value })}
                        placeholder="необязательно"
                      />
                    </div>
                    <div className="field">
                      <label title="Худшая цена за время сделки (MAE)">Худшая цена</label>
                      <input
                        inputMode="decimal"
                        value={f.worst_price}
                        onChange={(e) => set({ worst_price: e.target.value })}
                        placeholder="необязательно"
                      />
                      <span className="help">пусто — посчитаются по свечам Мосбиржи</span>
                    </div>
                  </>
                )}
              </div>
            </div>
          </Fold>
          <Fold id="trade-labels" title="Теги, таймфрейм и заметки" filled={hasLabels}>
            <div className="card">
              <div className="form-grid">
                <div className="field">
                  <label>Таймфрейм входа</label>
                  <input
                    list="tfs"
                    value={f.timeframe}
                    onChange={(e) => set({ timeframe: e.target.value })}
                    placeholder="H1, M15…"
                  />
                  <datalist id="tfs">
                    {(attrs.data?.timeframe ?? []).map((x) => (
                      <option key={x.id} value={x.name} />
                    ))}
                  </datalist>
                </div>
                <div className="field">
                  <label>Стиль</label>
                  <input
                    list="styles"
                    value={f.style}
                    onChange={(e) => set({ style: e.target.value })}
                    placeholder="Интрадей, свинг…"
                  />
                  <datalist id="styles">
                    {(attrs.data?.style ?? []).map((x) => (
                      <option key={x.id} value={x.name} />
                    ))}
                  </datalist>
                </div>
                <div className="field span-2">
                  <label>Теги</label>
                  <TagInput
                    value={f.tags}
                    onChange={(v) => set({ tags: v })}
                    suggestions={(tags.data ?? []).map((t) => t.name)}
                  />
                </div>
                <div className="field span-4">
                  <label>Модели входа</label>
                  <div className="row wrap">
                    {[
                      ...new Set([
                        ...(attrs.data?.execution ?? []).map((x) => x.name),
                        ...f.executions,
                      ]),
                    ].map((name) => {
                      const on = f.executions.includes(name)
                      return (
                        <button
                          type="button"
                          key={name}
                          className={`chip ${on ? 'on' : ''}`}
                          onClick={() =>
                            set({
                              executions: on
                                ? f.executions.filter((x) => x !== name)
                                : [...f.executions, name],
                            })
                          }
                        >
                          {name}
                        </button>
                      )
                    })}
                    <input
                      placeholder="+ новая модель"
                      style={{ width: 150, minHeight: 28, padding: '3px 8px' }}
                      onKeyDown={(e) => {
                        const v = (e.target as HTMLInputElement).value.trim()
                        if (e.key === 'Enter' && v) {
                          e.preventDefault()
                          if (!f.executions.includes(v)) set({ executions: [...f.executions, v] })
                          ;(e.target as HTMLInputElement).value = ''
                        }
                      }}
                    />
                  </div>
                </div>
                <div className="field span-2">
                  <label>Связанные заметки</label>
                  <div className="row wrap">
                    <MultiSelect
                      label="Заметки"
                      value={f.note_ids.map(String)}
                      onChange={(v) => set({ note_ids: v.map(Number) })}
                      options={(notes.data ?? []).map((x) => ({
                        value: String(x.id),
                        label: `${x.title} · ${x.type_name}`,
                      }))}
                    />
                    {f.note_ids.map((nid) => {
                      const note = notes.data?.find((x) => x.id === nid)
                      return note ? (
                        <a
                          key={nid}
                          className="chip"
                          href={`/notes/${nid}`}
                          onClick={(e) => {
                            e.preventDefault()
                            nav(`/notes/${nid}`)
                          }}
                        >
                          {note.title}
                        </a>
                      ) : null
                    })}
                  </div>
                </div>
              </div>
            </div>
          </Fold>
          {trade.data && <TradePassport trade={trade.data} />}
          {trade.data && <PositionCard trade={trade.data} />}
          {trade.data && trade.data.instrument && <TradeChart trade={trade.data} />}
          <div className="card">
            <div className="card-head">
              <h3>Скриншоты</h3>
              <span className="hint">вход, выход, старший ТФ…</span>
            </div>
            <MediaGallery
              tradeId={tradeId}
              media={media}
              pending={pending}
              setPending={setPending}
              onChanged={() => queryClient.invalidateQueries({ queryKey: ['trade', tradeId] })}
              onOpen={(i) => setLightbox(i)}
            />
          </div>
          <div className="card">
            <div className="card-head">
              <h3>Разбор сделки</h3>
              <span className="hint">идея по таймфреймам, момент выхода, выводы</span>
              {!f.review_html && templates.data?.trade && (
                <div className="right">
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={() => set({ review_html: templates.data!.trade })}
                  >
                    Вставить шаблон
                  </button>
                </div>
              )}
            </div>
            <RichEditor
              value={f.review_html}
              onChange={(v) => set({ review_html: v })}
              noteId={null}
              placeholder="Опишите идею и выводы… Ctrl+V вставляет скриншот"
            />
          </div>
        </div>

        <div className="stack">
          <div className="card">
            <div className="card-head">
              <h3>Расчёт</h3>
              <span className="hint">в валюте счёта {base}</span>
            </div>
            <div className="kv">
              <span>Депозит до сделки</span>
              <span>{money(depositBefore, base)}</span>
              <span>Риск в деньгах</span>
              <span>{riskBase !== null ? money(riskBase, base) : '—'}</span>
              {f.currency !== base && (
                <>
                  <span>Риск в {f.currency}</span>
                  <span>{riskCcy !== null ? money(riskCcy, f.currency) : '—'}</span>
                </>
              )}
              <span>Чистый P&L ({f.currency})</span>
              <span className={netPnl >= 0 ? 'pos' : 'neg'}>{money(netPnl, f.currency)}</span>
              {f.currency !== base && (
                <>
                  <span>Чистый P&L ({base})</span>
                  <span className={netPnl >= 0 ? 'pos' : 'neg'}>
                    {money(netPnl * rateToBase, base)}
                  </span>
                </>
              )}
              <span>R (предварительно)</span>
              <span className={(previewR ?? 0) >= 0 ? 'pos' : 'neg'}>{rMult(previewR)}</span>
              <span>Длительность</span>
              <span>{fmtDuration(duration)}</span>
              {trade.data?.mae != null && trade.data.mfe != null && (
                <>
                  <span title="Максимальное движение цены против позиции за время сделки">
                    MAE (против)
                  </span>
                  <span className="neg">
                    {num(trade.data.mae)}
                    {stopDist ? ` · ${num(trade.data.mae / stopDist, 2)}R` : ''}
                  </span>
                  <span title="Максимальное движение цены в вашу сторону за время сделки">
                    MFE (в вашу сторону)
                  </span>
                  <span className="pos">
                    {num(trade.data.mfe)}
                    {stopDist ? ` · ${num(trade.data.mfe / stopDist, 2)}R` : ''}
                  </span>
                </>
              )}
              {liveItem?.price != null && (
                <>
                  <span>Текущая цена</span>
                  <span title={liveItem.source ?? ''}>{num(liveItem.price)}</span>
                  <span>Нереализованный P&L</span>
                  <span className={(liveItem.unrealized ?? 0) >= 0 ? 'pos' : 'neg'}>
                    {money(liveItem.unrealized ?? 0, f.currency, { sign: true })}
                    {liveItem.r != null ? ` · ${rMult(liveItem.r)}` : ''}
                  </span>
                </>
              )}
            </div>
            {liveItem?.price != null && (
              <div className="small muted" style={{ marginTop: 6 }}>
                {liveItem.source} · обновляется раз в 40 секунд
              </div>
            )}
            {f.status !== 'closed' && (
              <div className="small muted" style={{ marginTop: 8 }}>
                {f.status === 'open'
                  ? 'Открытая позиция не входит в баланс и статистику, пока не закрыта.'
                  : 'Пропущенный сетап: в P&L не идёт, учитывается упущенный R.'}
              </div>
            )}
            {trade.data && (trade.data.parent_id || trade.data.copies.length > 0) && (
              <div className="small" style={{ marginTop: 8 }}>
                {trade.data.parent_id && (
                  <div>
                    Копия сделки{' '}
                    <a
                      href={`/trades/${trade.data.parent_id}`}
                      onClick={(e) => {
                        e.preventDefault()
                        nav(`/trades/${trade.data!.parent_id}`)
                      }}
                    >
                      №{trade.data.parent_id}
                    </a>
                  </div>
                )}
                {trade.data.copies.map((c) => (
                  <div key={c.id}>
                    Копия на счёте «{(accounts.data ?? []).find((a) => a.id === c.account_id)?.name}
                    »:{' '}
                    <a
                      href={`/trades/${c.id}`}
                      onClick={(e) => {
                        e.preventDefault()
                        nav(`/trades/${c.id}`)
                      }}
                    >
                      открыть
                    </a>
                  </div>
                ))}
              </div>
            )}
            {calc && (
              <>
                <div className="sep" />
                <div className="small muted" style={{ marginBottom: 6 }}>
                  После сохранения
                </div>
                <div className="kv">
                  <span>№ по хронологии</span>
                  <span>{calc.seq}</span>
                  <span>R</span>
                  <span className={calc.r >= 0 ? 'pos' : 'neg'}>{rMult(calc.r)}</span>
                  <span>Доходность сделки</span>
                  <span className={calc.ret >= 0 ? 'pos' : 'neg'}>{pct(calc.ret, 2, true)}</span>
                  <span>Депозит после</span>
                  <span>{money(calc.deposit_after, base)}</span>
                  <span>Курс расчёта</span>
                  <span>
                    {num(trade.data!.fx_rate, 4)}{' '}
                    <span className="muted small">({FX_SOURCE_RU[trade.data!.fx_source]})</span>
                  </span>
                  <span>Просадка от пика</span>
                  <span className={calc.drawdown < 0 ? 'neg' : ''}>{pct(calc.drawdown)}</span>
                  <span>Результат дня</span>
                  <span className={calc.day_ret >= 0 ? 'pos' : 'neg'}>
                    {pct(calc.day_ret, 2, true)}
                  </span>
                  <span>Результат недели</span>
                  <span className={calc.week_ret >= 0 ? 'pos' : 'neg'}>
                    {pct(calc.week_ret, 2, true)}
                  </span>
                  <span>Результат квартала</span>
                  <span className={calc.quarter_ret >= 0 ? 'pos' : 'neg'}>
                    {pct(calc.quarter_ret, 2, true)}
                  </span>
                  <span>Лимиты после сделки</span>
                  <span>
                    {calc.limits_after.length ? (
                      <span className="neg">
                        {calc.limits_after
                          .map((k) => ({ day: 'день', week: 'неделя', quarter: 'квартал' })[k])
                          .join(', ')}
                      </span>
                    ) : (
                      'OK'
                    )}
                  </span>
                  <span>При превышенном лимите</span>
                  <span>{calc.violation ? <span className="neg">Да</span> : 'Нет'}</span>
                </div>
              </>
            )}
          </div>
          {trade.data && trade.data.notes.length > 0 && (
            <div className="card">
              <div className="card-head">
                <h3>Заметки</h3>
              </div>
              {trade.data.notes.map((x) => (
                <div key={x.id}>
                  <a
                    href={`/notes/${x.id}`}
                    onClick={(e) => {
                      e.preventDefault()
                      nav(`/notes/${x.id}`)
                    }}
                  >
                    {x.title}
                  </a>
                </div>
              ))}
            </div>
          )}
          {trade.data && (
            <div className="small muted">
              Источник:{' '}
              {trade.data.source === 'excel'
                ? 'импорт Excel'
                : trade.data.source === 'csv'
                  ? 'импорт CSV'
                  : 'вручную'}{' '}
              · вход {fmtDate(trade.data.entry_at)}
            </div>
          )}
        </div>
      </div>
      {lightbox !== null && (
        <Lightbox
          items={lbItems}
          start={{ item: 0, image: lightbox }}
          onClose={() => setLightbox(null)}
        />
      )}
      {cardOpen && trade.data && (
        <TradeCardModal trade={trade.data} onClose={() => setCardOpen(false)} />
      )}
      {copyOpen && trade.data && (
        <CopyModal
          trade={trade.data}
          accounts={activeAccounts.filter((a) => a.id !== trade.data!.account_id)}
          onClose={() => setCopyOpen(false)}
          onDone={(ids) => {
            queryClient.invalidateQueries()
            toast('ok', `Создано копий: ${ids.length}`)
            setCopyOpen(false)
          }}
        />
      )}
    </form>
  )
}

function conv(src: Currency, dst: Currency, usdRub: number | null): number {
  const usdLike = (currency: Currency) => currency === 'USD' || currency === 'USDT'
  if (src === dst || (usdLike(src) && usdLike(dst))) return 1
  if (!usdRub) return 0
  if (usdLike(src) && dst === 'RUB') return usdRub
  return 1 / usdRub
}

function CopyModal({
  trade,
  accounts,
  onClose,
  onDone,
}: {
  trade: Trade
  accounts: Account[]
  onClose: () => void
  onDone: (ids: number[]) => void
}) {
  const [sel, setSel] = useState<number[]>([])
  const [sameR, setSameR] = useState(true)
  const [err, setErr] = useState('')
  const run = async () => {
    try {
      const result = await api.post<{ created: number[] }>(`/api/trades/${trade.id}/copy`, {
        account_ids: sel,
        same_r: sameR,
      })
      onDone(result.created)
    } catch (error) {
      setErr((error as Error).message)
    }
  }
  return (
    <Modal title="Копировать сделку на другие счета" onClose={onClose}>
      <div className="stack">
        {accounts.map((a) => (
          <label key={a.id} className="row">
            <input
              type="checkbox"
              checked={sel.includes(a.id)}
              onChange={(e) =>
                setSel(e.target.checked ? [...sel, a.id] : sel.filter((x) => x !== a.id))
              }
            />
            {a.name}{' '}
            <span className="muted small">
              {a.base_currency} · {money(a.balance, a.base_currency)}
            </span>
          </label>
        ))}
        <label className="row">
          <input type="checkbox" checked={sameR} onChange={(e) => setSameR(e.target.checked)} /> С
          тем же R ({rMult(trade.calc?.r ?? trade.result_r)}) — P&L пересчитается от депозита и
          риска счёта
        </label>
        <div className="small muted">
          Копии помечаются и могут быть исключены из сводной статистики фильтром «Без копий».
        </div>
        {err && <div className="err-box">{err}</div>}
        <div className="row" style={{ justifyContent: 'flex-end' }}>
          <button className="btn" onClick={onClose}>
            Отмена
          </button>
          <button className="btn btn-primary" disabled={!sel.length} onClick={run}>
            Копировать
          </button>
        </div>
      </div>
    </Modal>
  )
}

/** Открытая позиция: «Безубыток» (стоп на входе - дневной лимит её больше не считает) и обновления с датой. */
function PositionCard({ trade }: { trade: Trade }) {
  const queryClient = useQueryClient()
  const toast = useToast()
  const [text, setText] = useState('')
  const call = async (action: () => Promise<unknown>) => {
    try {
      await action()
      queryClient.invalidateQueries()
    } catch (err) {
      toast('error', (err as Error).message)
    }
  }
  if (trade.status !== 'open' && !trade.updates.length && !trade.breakeven_at) return null
  return (
    <div className="card">
      <div className="card-head">
        <h3>{trade.status === 'open' ? 'Позиция' : 'Ход сделки'}</h3>
        {trade.breakeven_at && (
          <span className="badge badge-warn">
            стоп в безубытке с {dayjs(trade.breakeven_at).format('DD.MM HH:mm')}
          </span>
        )}
        {trade.status === 'open' && (
          <div className="right">
            <button
              type="button"
              className={`btn btn-sm ${trade.breakeven_at ? '' : 'btn-primary'}`}
              onClick={() =>
                call(() =>
                  api.post(`/api/trades/${trade.id}/breakeven`, undefined, {
                    on: !trade.breakeven_at,
                  }),
                )
              }
              title="Стоп перенесён на вход: позиция больше не может потерять риск, дневной лимит её не считает. R считается от исходного стопа."
            >
              <ShieldCheck size={13} /> {trade.breakeven_at ? 'Отменить безубыток' : 'Безубыток'}
            </button>
          </div>
        )}
      </div>
      <div className="updates-list">
        {trade.updates.map((u) => (
          <div key={u.id} className="u">
            <time>{dayjs(u.at).format('DD.MM HH:mm')}</time>
            <span className="grow">{u.text}</span>
            <button
              type="button"
              className="icon-btn"
              title="Удалить"
              onClick={() =>
                confirm('Удалить запись?') && call(() => api.del(`/api/trades/updates/${u.id}`))
              }
            >
              <Trash2 size={12} />
            </button>
          </div>
        ))}
        {!trade.updates.length && (
          <span className="small muted">
            Пишите, что происходит с позицией: перенос стопа, частичная фиксация, новости. Скриншоты
            — в «Скриншоты».
          </span>
        )}
      </div>
      <div className="row" style={{ marginTop: 10 }}>
        <input
          className="grow"
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder="Обновление: что изменилось"
          onKeyDown={(e) => {
            if (e.key === 'Enter' && text.trim()) {
              e.preventDefault()
              call(() => api.post(`/api/trades/${trade.id}/updates`, { text })).then(() =>
                setText(''),
              )
            }
          }}
        />
        <button
          type="button"
          className="btn btn-sm"
          disabled={!text.trim()}
          onClick={() =>
            call(() => api.post(`/api/trades/${trade.id}/updates`, { text })).then(() =>
              setText(''),
            )
          }
        >
          Добавить
        </button>
      </div>
    </div>
  )
}
