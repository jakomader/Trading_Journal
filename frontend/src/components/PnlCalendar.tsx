import { useQuery } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { ChevronLeft, ChevronRight } from 'lucide-react'
import { useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../api'
import { money, pct, plural } from '../format'
import { EMPTY_FILTERS, useApp, useScopeParams } from '../store'
import type { Currency, PeriodRow } from '../types'

const DAYS = ['Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Вс']
const formatter = (step: number) => new Intl.NumberFormat('ru-RU', { maximumFractionDigits: step })
/** Коротко для ячеек: +620, +3,6 тыс, +187 тыс, +1,2 млн (валюта - в заголовке, точная сумма - в подсказке). */
function short(v: number): string {
  const a = Math.abs(v),
    sign = v > 0 ? '+' : v < 0 ? '−' : ''
  const body =
    a >= 1e6
      ? `${formatter(1).format(a / 1e6)} млн`
      : a >= 1e4
        ? `${formatter(0).format(a / 1e3)} тыс`
        : a >= 1e3
          ? `${formatter(1).format(a / 1e3)} тыс`
          : formatter(0).format(a)
  return sign + body
}

/** Календарь P&L: результат каждого дня месяца, итоги недель и статистика месяца. Клик по дню - сделки дня. */
export default function PnlCalendar() {
  const params = useScopeParams()
  const { setFilters, filters } = useApp()
  const nav = useNavigate()
  const query = useQuery({
    queryKey: ['periods', 'day', params],
    queryFn: () =>
      api.get<{ currency: Currency; items: PeriodRow[] }>('/api/stats/periods/day', params),
  })
  const items = query.data?.items ?? []
  const ccy = query.data?.currency ?? 'RUB'
  const byDay = useMemo(() => new Map(items.map((r) => [r.start.slice(0, 10), r])), [items])
  const latest = items.length ? dayjs(items[0].start) : dayjs()
  const [picked, setMonth] = useState<dayjs.Dayjs | null>(null)
  const month = (picked ?? latest).startOf('month')
  // месяцы для выбора: от первой сделки до текущего (и выбранный, если листали дальше)
  const months = useMemo(() => {
    const oldest = items.length
      ? dayjs(items[items.length - 1].start).startOf('month')
      : dayjs().startOf('month')
    const set = new Set<string>()
    for (let m = dayjs().startOf('month'); !m.isBefore(oldest); m = m.subtract(1, 'month'))
      set.add(m.format('YYYY-MM'))
    set.add(month.format('YYYY-MM'))
    return [...set].sort().reverse()
  }, [items, month])

  const first = month.subtract((month.day() + 6) % 7, 'day') // понедельник недели, где 1-е число
  const weeks = Math.ceil((((month.day() + 6) % 7) + month.daysInMonth()) / 7)
  const today = dayjs().format('YYYY-MM-DD')
  const days = month.daysInMonth()
  const inMonth = Array.from({ length: days }, (_, i) =>
    byDay.get(month.add(i, 'day').format('YYYY-MM-DD')),
  ).filter((x): x is PeriodRow => !!x)

  const total = inMonth.reduce((a, r) => a + r.pnl, 0)
  const green = inMonth.filter((r) => r.pnl > 0)
  const red = inMonth.filter((r) => r.pnl < 0)
  const best = inMonth.reduce<PeriodRow | null>((b, r) => (!b || r.pnl > b.pnl ? r : b), null)
  const worst = inMonth.reduce<PeriodRow | null>((b, r) => (!b || r.pnl < b.pnl ? r : b), null)
  const trades = inMonth.reduce((a, r) => a + r.trades, 0)
  let streak = 0,
    maxStreak = 0
  for (const r of inMonth) {
    streak = r.pnl > 0 ? streak + 1 : 0
    maxStreak = Math.max(maxStreak, streak)
  }

  const open = (row: PeriodRow) => {
    setFilters({
      ...EMPTY_FILTERS,
      ...filters,
      date_from: row.start.slice(0, 10),
      date_to: row.end.slice(0, 10),
    })
    nav('/trades')
  }
  const cls = (v: number) => (v > 0 ? 'pos' : v < 0 ? 'neg' : '')

  return (
    <div className={`card pnl-cal ${query.isFetching ? 'loading-fade' : ''}`}>
      <div className="card-head">
        <h3>Календарь P&L</h3>
        <span className="hint">результат дня за вычетом комиссий, в {ccy}</span>
        <div className="right row" style={{ gap: 6 }}>
          <button
            className="icon-btn"
            onClick={() => setMonth(month.subtract(1, 'month'))}
            aria-label="Предыдущий месяц"
          >
            <ChevronLeft size={16} />
          </button>
          <select
            className="pc-month"
            value={month.format('YYYY-MM')}
            onChange={(e) => setMonth(dayjs(`${e.target.value}-01`))}
          >
            {months.map((m) => (
              <option key={m} value={m}>
                {dayjs(`${m}-01`).format('MMMM YYYY')}
              </option>
            ))}
          </select>
          <button
            className="icon-btn"
            onClick={() => setMonth(month.add(1, 'month'))}
            aria-label="Следующий месяц"
          >
            <ChevronRight size={16} />
          </button>
        </div>
      </div>

      <div className="pc-grid">
        {DAYS.map((d, i) => (
          <div key={d} className={`pc-h ${i > 4 ? 'we' : ''}`}>
            {d}
          </div>
        ))}
        <div className="pc-h">Неделя</div>
        {Array.from({ length: weeks }, (_, w) => {
          const cells = Array.from({ length: 7 }, (_, i) => first.add(w * 7 + i, 'day'))
          const weekRows = cells
            .filter((d) => d.month() === month.month())
            .map((d) => byDay.get(d.format('YYYY-MM-DD')))
            .filter((x): x is PeriodRow => !!x)
          const weekPnl = weekRows.reduce((a, r) => a + r.pnl, 0)
          return [
            ...cells.map((d) => {
              const key = d.format('YYYY-MM-DD')
              const out = d.month() !== month.month()
              const dayRow = out ? undefined : byDay.get(key)
              return (
                <button
                  key={key}
                  className={`pc-d ${out ? 'out' : ''} ${!out && key > today ? 'future' : ''} ${dayRow ? (dayRow.pnl > 0 ? 'win' : dayRow.pnl < 0 ? 'loss' : 'flat') : ''} ${key === today ? 'today' : ''}`}
                  disabled={!dayRow}
                  onClick={() => dayRow && open(dayRow)}
                  title={
                    dayRow
                      ? `${d.format('D MMMM')}: ${money(dayRow.pnl, ccy, { sign: true })} · ${dayRow.trades} ${plural(dayRow.trades, 'сделка', 'сделки', 'сделок')} · win rate ${pct(dayRow.win_rate, 0)}`
                      : undefined
                  }
                >
                  <span className="pc-n">{d.date()}</span>
                  {dayRow ? (
                    <>
                      <span className={`pc-v num ${cls(dayRow.pnl)}`}>{short(dayRow.pnl)}</span>
                      <span className="pc-c">
                        {dayRow.trades} {plural(dayRow.trades, 'сделка', 'сделки', 'сделок')}
                      </span>
                    </>
                  ) : (
                    <span className="pc-v muted">{out || key > today ? '' : '—'}</span>
                  )}
                </button>
              )
            }),
            <div
              key={`w${w}`}
              className={`pc-w ${weekRows.length ? (weekPnl > 0 ? 'win' : weekPnl < 0 ? 'loss' : '') : ''}`}
            >
              <span className="pc-c">Нед. {w + 1}</span>
              <span className={`pc-v num ${cls(weekPnl)}`}>
                {weekRows.length ? short(weekPnl) : '—'}
              </span>
              {weekRows.length > 0 && (
                <span className="pc-c">
                  {weekRows.length} {plural(weekRows.length, 'день', 'дня', 'дней')}
                </span>
              )}
            </div>,
          ]
        })}
      </div>

      <div className="pc-legend legend">
        <span>
          <i className="dot" style={{ background: 'var(--pos)' }} />
          прибыльный день
        </span>
        <span>
          <i className="dot" style={{ background: 'var(--neg)' }} />
          убыточный день
        </span>
        <span>
          <i className="dot" style={{ background: 'var(--surface-3)' }} />
          без сделок
        </span>
      </div>

      <div className="pc-stats">
        <div>
          <span>Итог месяца</span>
          <b className={`num ${cls(total)}`}>{money(total, ccy, { sign: true })}</b>
        </div>
        <div>
          <span>Торговых дней</span>
          <b className="num">{inMonth.length}</b>
          <small>
            {trades} {plural(trades, 'сделка', 'сделки', 'сделок')}
          </small>
        </div>
        <div>
          <span>Прибыльных дней</span>
          <b className="num">{inMonth.length ? pct(green.length / inMonth.length, 0) : '—'}</b>
          <small>
            {green.length} / {red.length} убыт.
          </small>
        </div>
        <div>
          <span>Средний день</span>
          <b className={`num ${cls(total)}`}>
            {inMonth.length ? money(total / inMonth.length, ccy, { sign: true }) : '—'}
          </b>
        </div>
        <div>
          <span>Лучший день</span>
          <b className="num pos">
            {best && best.pnl > 0 ? money(best.pnl, ccy, { sign: true }) : '—'}
          </b>
          <small>{best && best.pnl > 0 ? dayjs(best.start).format('D MMM') : ''}</small>
        </div>
        <div>
          <span>Худший день</span>
          <b className="num neg">
            {worst && worst.pnl < 0 ? money(worst.pnl, ccy, { sign: true }) : '—'}
          </b>
          <small>{worst && worst.pnl < 0 ? dayjs(worst.start).format('D MMM') : ''}</small>
        </div>
        <div>
          <span>Серия прибыльных</span>
          <b className="num">{maxStreak}</b>
          <small>{plural(maxStreak, 'день', 'дня', 'дней')} подряд</small>
        </div>
        <div>
          <span>Средний прибыльный / убыточный</span>
          <b className="num">
            <span className="pos">
              {green.length ? short(green.reduce((a, r) => a + r.pnl, 0) / green.length) : '—'}
            </span>{' '}
            /{' '}
            <span className="neg">
              {red.length ? short(red.reduce((a, r) => a + r.pnl, 0) / red.length) : '—'}
            </span>
          </b>
        </div>
      </div>
    </div>
  )
}
