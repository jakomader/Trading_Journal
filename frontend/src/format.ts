import dayjs from 'dayjs'
import 'dayjs/locale/ru'
import type { Currency, Direction, GoalState, LimitState, MediaKind, Outcome } from './types'

dayjs.locale('ru')

const nf0 = new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 0 })
const nf2 = new Intl.NumberFormat('ru-RU', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
const nfAny = new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 8 })

export const CURRENCY_SIGN: Record<Currency, string> = { RUB: '₽', USD: '$', USDT: 'USDT' }

export function money(
  v: number | null | undefined,
  ccy: Currency = 'RUB',
  opts: { sign?: boolean; compact?: boolean; int?: boolean } = {},
): string {
  if (v === null || v === undefined || Number.isNaN(v)) return '—'
  const abs = opts.int ? Math.round(Math.abs(v)) : Math.abs(v)
  const body =
    opts.compact && abs >= 10000 ? compact(abs) : opts.int ? nf0.format(abs) : nf2.format(abs)
  const s = v < 0 ? '−' : opts.sign && v > 0 ? '+' : ''
  if (ccy === 'USD') return `${s}$${body}`
  return `${s}${body} ${CURRENCY_SIGN[ccy] ?? ccy}`
}

function compact(abs: number): string {
  if (abs >= 1e6) return `${nf2.format(abs / 1e6)} млн`
  if (abs >= 1e3) return `${nf2.format(abs / 1e3)} тыс`
  return nf2.format(abs)
}

export function pct(v: number | null | undefined, digits = 2, sign = false): string {
  if (v === null || v === undefined || Number.isNaN(v)) return '—'
  const s = v < 0 ? '−' : sign && v > 0 ? '+' : ''
  return `${s}${Math.abs(v * 100)
    .toFixed(digits)
    .replace('.', ',')}%`
}

export function num(v: number | null | undefined, digits?: number): string {
  if (v === null || v === undefined || Number.isNaN(v)) return '—'
  if (digits === undefined) return nfAny.format(v)
  return new Intl.NumberFormat('ru-RU', {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  }).format(v)
}

export function int(v: number | null | undefined): string {
  return v === null || v === undefined ? '—' : nf0.format(v)
}

export function rMult(v: number | null | undefined): string {
  if (v === null || v === undefined || Number.isNaN(v)) return '—'
  return `${v < 0 ? '−' : v > 0 ? '+' : ''}${Math.abs(v).toFixed(2).replace('.', ',')}R`
}

export const fmtDate = (value: string | null | undefined) =>
  value ? dayjs(value).format('DD.MM.YYYY') : '—'
export const fmtDateTime = (value: string | null | undefined) => {
  if (!value) return '—'
  const x = dayjs(value)
  return x.hour() === 0 && x.minute() === 0 ? x.format('DD.MM.YYYY') : x.format('DD.MM.YYYY HH:mm')
}
export const fmtShort = (value: string) => dayjs(value).format('DD.MM')

/** Длительность позиции: «45 мин», «2 ч 30 мин», «3 д 4 ч». */
export function fmtDuration(min: number | null | undefined): string {
  if (min === null || min === undefined || Number.isNaN(min)) return '—'
  const m = Math.round(min)
  if (m < 60) return `${m} мин`
  const h = Math.floor(m / 60)
  if (h < 24) return m % 60 ? `${h} ч ${m % 60} мин` : `${h} ч`
  const d = Math.floor(h / 24)
  return h % 24 ? `${d} д ${h % 24} ч` : `${d} д`
}

export const STATUS_RU = { closed: 'Закрыта', open: 'Открыта', missed: 'Пропущена' } as const
export const BIAS_RU = {
  bullish: 'Бычий',
  bearish: 'Медвежий',
  neutral: 'Нейтральный',
  day_off: 'Выходной',
} as const
export const ACCOUNT_STATUS_RU = {
  not_started: 'Не начат',
  demo: 'Демо',
  ongoing: 'Активен',
  live: 'Live',
  waiting_payment: 'Ожидает выплату',
} as const

export const DIRECTION_RU: Record<Direction, string> = { long: 'Лонг', short: 'Шорт' }
export const OUTCOME_RU: Record<Outcome, string> = { win: 'Прибыль', loss: 'Убыток', be: 'БУ' }
export const LIMIT_RU: Record<LimitState, string> = {
  ok: 'В норме',
  near: 'Близко к лимиту',
  stop: 'Превышен — стоп',
}
export const GOAL_RU: Record<GoalState, string> = {
  above: 'Выше цели',
  near: 'Около цели',
  below: 'Ниже цели',
}
export const KIND_RU: Record<MediaKind, string> = {
  entry: 'Вход',
  exit: 'Выход',
  htf: 'Старший ТФ',
  other: 'Другое',
  note: 'Заметка',
}
export const WEEKDAYS = ['Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Вс']
export const WEEKDAYS_FULL = [
  'Понедельник',
  'Вторник',
  'Среда',
  'Четверг',
  'Пятница',
  'Суббота',
  'Воскресенье',
]
export const FX_SOURCE_RU = {
  fixed: 'без пересчёта',
  manual: 'вручную',
  cbr: 'ЦБ РФ',
  default: 'по умолчанию',
} as const

export function toLocalInput(value: string | Date | null | undefined): string {
  if (!value) return ''
  return dayjs(value).format('YYYY-MM-DDTHH:mm')
}

export function signClass(v: number | null | undefined): string {
  if (!v) return 'neutral'
  return v > 0 ? 'pos' : 'neg'
}

export function plural(count: number, one: string, few: string, many: string): string {
  const m10 = count % 10
  const m100 = count % 100
  if (m10 === 1 && m100 !== 11) return one
  if (m10 >= 2 && m10 <= 4 && (m100 < 10 || m100 >= 20)) return few
  return many
}
