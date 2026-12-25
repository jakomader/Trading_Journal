import { useQuery, useQueryClient } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { ArrowLeft, Save, Share2 } from 'lucide-react'
import { Fragment, useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { api, downloadUrl } from '../api'
import { IsoMonth, RDistribution, RPath, TradeBars, YearHeat } from '../components/RCharts'
import RichEditor from '../components/RichEditor'
import { RTiles } from '../components/RStats'
import { Empty, Loading } from '../components/ui'
import { fmtDate, money, pct, rMult } from '../format'
import { EMPTY_FILTERS, useApp, useScopeParams, useToast } from '../store'
import type { Currency, RBar, RDay, RDist, RHeadline, ShelfPeriod } from '../types'

const cls = (v: number) => (v > 0 ? 'pos' : v < 0 ? 'neg' : '')

function useOpenDay() {
  const { setFilters, filters } = useApp()
  const nav = useNavigate()
  return (from: string, to = from) => {
    setFilters({ ...EMPTY_FILTERS, ...filters, date_from: from, date_to: to })
    nav('/trades')
  }
}

function Counts({ period }: { period: ShelfPeriod }) {
  return (
    <span className="wlb" title="прибыльные / убыточные / в ноль / открытые">
      <span className="w">{period.wins}</span> / <span className="l">{period.losses}</span>
      {period.be > 0 && (
        <>
          {' '}
          / <span className="b">{period.be}</span>
        </>
      )}
      {period.open > 0 && (
        <>
          {' '}
          / <span className="o">{period.open}</span>
        </>
      )}
    </span>
  )
}

function ShelfRow({ period, ccy, sub }: { period: ShelfPeriod; ccy: Currency; sub?: boolean }) {
  const nav = useNavigate()
  return (
    <tr
      className={`clickable ${sub ? 'm' : 'q'}`}
      onClick={() => nav(`/reports/${period.kind}/${period.start}`)}
    >
      <td className="nowrap">
        {period.label}
        {period.running && (
          <span className="badge badge-blue badge-run" style={{ marginLeft: 6 }}>
            ИДЁТ
          </span>
        )}
        {period.has_conclusions && (
          <span title="Выводы написаны" style={{ marginLeft: 6 }}>
            ✎
          </span>
        )}
      </td>
      <td className="r num">{period.trades}</td>
      <td>
        <Counts period={period} />
      </td>
      <td className="r num">{period.wins + period.losses ? pct(period.win_rate, 1) : '—'}</td>
      <td className={`r num ${cls(period.sum_r)}`}>{period.trades ? rMult(period.sum_r) : '—'}</td>
      <td className={`r num ${cls(period.ev)}`}>{period.trades ? rMult(period.ev) : '—'}</td>
      <td>
        <RPath values={period.path} />
      </td>
      <td className={`r num ${cls(period.pnl)}`}>
        {period.trades ? money(period.pnl, ccy, { sign: true, int: true }) : '—'}
      </td>
      <td className="r num" title="карточки дня, написанные в дни со сделками">
        {period.trading_days ? `${period.cards} / ${period.trading_days}` : '—'}
      </td>
    </tr>
  )
}

/** Полка отчётов: каждый квартал и месяц с первой сделки, и год по дням. */
export default function Reports() {
  const params = useScopeParams(false)
  const openDay = useOpenDay()
  const shelf = useQuery({
    queryKey: ['shelf', params],
    queryFn: () =>
      api.get<{ currency: Currency; years: { year: number; quarters: ShelfPeriod[] }[] }>(
        '/api/reports/shelf',
        params,
      ),
  })
  const [year, setYear] = useState(dayjs().year())
  const days = useQuery({
    queryKey: ['year-days', year, params],
    queryFn: () => api.get<{ days: RDay[] }>('/api/reports/days', { ...params, year }),
  })
  const ccy = shelf.data?.currency ?? 'RUB'
  const years = shelf.data?.years ?? []
  return (
    <>
      <div className="page-head">
        <h1>Отчёты</h1>
        <span className="sub">месяцы и кварталы с первой сделки — клик открывает отчёт</span>
      </div>
      {!shelf.data ? (
        <Loading />
      ) : !years.length ? (
        <Empty>Сделок пока нет.</Empty>
      ) : (
        <div className="stack">
          <div className="card" style={{ padding: 0 }}>
            <div className="table-wrap">
              <table className="table shelf">
                <thead>
                  <tr>
                    <th>Период</th>
                    <th className="r">Сделок</th>
                    <th>П / У / 0 / откр.</th>
                    <th className="r">WR</th>
                    <th className="r">Σ R</th>
                    <th className="r">EV</th>
                    <th>Путь R</th>
                    <th className="r">Σ {ccy}</th>
                    <th className="r">Карточки</th>
                  </tr>
                </thead>
                <tbody>
                  {years.map((y) => (
                    <Fragment key={y.year}>
                      <tr className="year">
                        <td colSpan={9}>{y.year}</td>
                      </tr>
                      {y.quarters.map((search) => (
                        <Fragment key={search.start}>
                          <ShelfRow period={search} ccy={ccy} />
                          {search.months?.map((m) => (
                            <ShelfRow key={m.start} period={m} ccy={ccy} sub />
                          ))}
                        </Fragment>
                      ))}
                    </Fragment>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
          <div className="card">
            <div className="card-head">
              <h3>{year} по дням</h3>
              <span className="hint">
                зелёный — день в плюс по R, красный — в минус, ярче — сильнее; клик — сделки дня
              </span>
              <div className="right seg">
                {years.map((y) => (
                  <button
                    key={y.year}
                    className={year === y.year ? 'on' : ''}
                    onClick={() => setYear(y.year)}
                  >
                    {y.year}
                  </button>
                ))}
              </div>
            </div>
            {days.data && <YearHeat year={year} days={days.data.days} onPick={(d) => openDay(d)} />}
          </div>
        </div>
      )}
    </>
  )
}

interface ReportResp {
  kind: 'month' | 'quarter'
  start: string
  end: string
  label: string
  prev_label: string
  currency: Currency
  current: RHeadline
  previous: RHeadline
  bars: RBar[]
  distribution: RDist
  days: RDay[]
  months: string[]
  rules: {
    trades: number
    discipline: number
    rules: { rule: string; trades: number; avg_r: number; total_r: number; pnl: number }[]
  }
  mistakes: {
    items: { tag: string; kind: string; trades: number; avg_r: number; cost: number }[]
    total_cost: number
  }
  trading_days: number
  cards_written: number
  card_errors: { date: string; text: string }[]
  conclusions_html: string
}

/** Отчёт месяца или квартала: плитки против прошлого периода, сделки, распределение, день за днём, правила, выводы. */
export function ReportPage() {
  const { kind = 'month', start = '' } = useParams()
  const params = useScopeParams(false)
  const openDay = useOpenDay()
  const queryClient = useQueryClient()
  const toast = useToast()
  const query = useQuery({
    queryKey: ['report', kind, start, params],
    queryFn: () => api.get<ReportResp>(`/api/reports/${kind}/${start}`, params),
  })
  const data = query.data
  const [html, setHtml] = useState('')
  useEffect(() => {
    if (data) setHtml(data.conclusions_html)
  }, [data])
  if (!data) return <Loading />
  const save = async () => {
    try {
      await api.put(`/api/reports/${kind}/${data.start}`, { html })
      queryClient.invalidateQueries({ queryKey: ['shelf'] })
      toast('ok', 'Выводы сохранены')
    } catch (err) {
      toast('error', (err as Error).message)
    }
  }
  const shareUrl = downloadUrl('/api/share/trades', {
    ...params,
    date_from: data.start,
    date_to: data.end,
    title: `Отчёт · ${data.label}`,
  })
  return (
    <>
      <div className="page-head">
        <Link to="/reports" className="icon-btn" aria-label="К отчётам">
          <ArrowLeft size={16} />
        </Link>
        <h1>{data.label}</h1>
        <span className="sub">
          {fmtDate(data.start)} — {fmtDate(data.end)} · {data.current.trades} закрытых сделок ·
          сравнение с {data.prev_label}
        </span>
        <div className="actions">
          <a className="btn" href={shareUrl} title="HTML-файл без денег: только R и текст">
            <Share2 size={15} /> Поделиться
          </a>
        </div>
      </div>
      {!data.current.trades ? (
        <Empty>В этом периоде нет закрытых сделок.</Empty>
      ) : (
        <div className="stack">
          <RTiles
            head={data.current}
            prev={data.previous}
            prevLabel={data.prev_label}
            ccy={data.currency}
          />
          <div className="small muted">
            Карточки дня: {data.cards_written} из {data.trading_days} дней со сделками · итог в
            деньгах {money(data.current.pnl, data.currency, { sign: true })}
          </div>
          <div className="grid grid-2">
            <div className="card">
              <div className="card-head">
                <h3>Сделка за сделкой</h3>
                <span className="hint">пунктир — стоп; линия — новый месяц</span>
              </div>
              <TradeBars bars={data.bars} />
            </div>
            <div className="card">
              <div className="card-head">
                <h3>Распределение R</h3>
                <span className="hint">
                  {data.current.wins} прибыльных · {data.current.losses} убыточных ·{' '}
                  {data.current.be} в ноль
                </span>
              </div>
              <RDistribution dist={data.distribution} />
            </div>
          </div>
          <div className="card">
            <div className="card-head">
              <h3>День за днём</h3>
              <span className="hint">высота — R дня, клик — сделки дня</span>
            </div>
            <div
              className={data.months.length > 1 ? 'grid grid-3' : ''}
              style={data.months.length === 1 ? { maxWidth: 560, margin: '0 auto' } : undefined}
            >
              {data.months.map((m) => (
                <IsoMonth key={m} month={m} days={data.days} onPick={(x) => openDay(x)} />
              ))}
            </div>
          </div>
          <div className="grid grid-2">
            <div className="card">
              <div className="card-head">
                <h3>Какие правила не выполнены</h3>
                <span className="hint">и что дали эти сделки</span>
              </div>
              {!data.rules.rules.length ? (
                <div className="muted small">
                  {data.rules.trades
                    ? 'Все правила чек-листа выполнены.'
                    : 'Чек-лист в сделках не отмечали.'}
                </div>
              ) : (
                <table className="table compact">
                  <thead>
                    <tr>
                      <th>Правило</th>
                      <th className="r">Раз</th>
                      <th className="r">Средний R</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.rules.rules.map((r) => (
                      <tr key={r.rule}>
                        <td>{r.rule}</td>
                        <td className="r num">{r.trades}</td>
                        <td className={`r num ${cls(r.avg_r)}`}>{rMult(r.avg_r)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
              {data.mistakes.items.length > 0 && (
                <>
                  <div className="sep" />
                  <table className="table compact">
                    <thead>
                      <tr>
                        <th>Ошибка (тег)</th>
                        <th className="r">Сделок</th>
                        <th className="r">Цена</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.mistakes.items.map((x) => (
                        <tr key={x.tag}>
                          <td>#{x.tag}</td>
                          <td className="r num">{x.trades}</td>
                          <td className={`r num ${x.cost > 0 ? 'neg' : 'pos'}`}>
                            {money(-x.cost, data.currency, { sign: true, int: true })}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </>
              )}
            </div>
            <div className="card">
              <div className="card-head">
                <h3>Ошибки из карточек дня</h3>
              </div>
              {!data.card_errors.length ? (
                <div className="muted small">
                  Нет — или карточки не писали. <Link to="/cards">Карточки →</Link>
                </div>
              ) : (
                <div className="stack" style={{ gap: 6 }}>
                  {data.card_errors.map((e) => (
                    <div key={e.date} className="small">
                      <Link to={`/cards/day/${e.date}`}>{dayjs(e.date).format('D MMM')}</Link> —{' '}
                      {e.text}
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
          <div className="card">
            <div className="card-head">
              <h3>Выводы</h3>
              <span className="hint">хранятся с отчётом; цифры выше всегда считаются заново</span>
              <div className="right">
                <button className="btn btn-primary btn-sm" onClick={save}>
                  <Save size={13} /> Сохранить
                </button>
              </div>
            </div>
            <RichEditor
              value={html}
              onChange={setHtml}
              noteId={null}
              placeholder="Что сработало, что нет, что меняю в следующем периоде…"
            />
          </div>
        </div>
      )}
    </>
  )
}
