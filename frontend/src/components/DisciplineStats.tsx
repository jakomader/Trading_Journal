import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Calculator } from 'lucide-react'
import { useMemo, useState } from 'react'
import { api } from '../api'
import { axisStyle, baseOption, EChart, useChartTokens } from '../charts/EChart'
import { money, num, pct, rMult } from '../format'
import { useScopeParams, useToast } from '../store'
import type { Currency, GroupStats } from '../types'
import { Empty, Loading } from './ui'

type Stats = Omit<GroupStats, 'key'>
interface Point {
  id: number
  r: number
  outcome: string
  pnl: number
  mae_r: number | null
  mfe_r: number | null
  capture: number | null
}
interface Resp {
  currency: Currency
  checklist: {
    trades: number
    total: number
    followed: Stats
    violated: Stats
    discipline: number
    rules: (Stats & { rule: string })[]
  }
  mistakes: {
    items: (Stats & { tag: string; kind: string; cost: number })[]
    clean: Stats
    with_mistakes: Stats
    share: number
    total_cost: number
  }
  excursions: {
    measured: number
    with_stop: number
    total: number
    win_mae_r: number
    win_mfe_r: number
    loss_mae_r: number
    loss_mfe_r: number
    losses_were_1r: number
    wins_near_stop: number
    capture: number | null
    points: Point[]
  }
}

const R2 = (v: number | null | undefined) => (v === null || v === undefined ? '—' : `${num(v, 2)}R`)

function Compare({
  a,
  b,
  ccy,
  labelA,
  labelB,
}: {
  a: Stats
  b: Stats
  ccy: Currency
  labelA: string
  labelB: string
}) {
  const row = (label: string, f: (s: Stats) => string) => (
    <>
      <span>{label}</span>
      <span className="num">{f(a)}</span>
      <span className="num">{f(b)}</span>
    </>
  )
  return (
    <div className="kv3">
      <span />
      <b className="small">{labelA}</b>
      <b className="small">{labelB}</b>
      {row('Сделок', (s) => String(s.trades))}
      {row('Win rate', (s) => (s.trades ? pct(s.win_rate, 0) : '—'))}
      {row('Средний R', (s) => (s.trades ? rMult(s.avg_r) : '—'))}
      {row('Средний результат', (s) =>
        s.trades ? money(s.avg_pnl, ccy, { sign: true, int: true }) : '—',
      )}
      {row('Итого', (s) => money(s.pnl, ccy, { sign: true, int: true }))}
    </div>
  )
}

function ExcursionButton({ left }: { left: number }) {
  const queryClient = useQueryClient()
  const toast = useToast()
  const [busy, setBusy] = useState<string | null>(null)
  const run = async () => {
    let done = 0,
      failed = 0
    try {
      for (let i = 0; i < 50; i++) {
        setBusy(`посчитано ${done}…`)
        const result = await api.post<{
          done: number
          failed: number
          left: number
          errors: string[]
        }>('/api/market/excursions', { limit: 40 })
        done += result.done
        failed += result.failed
        if (result.errors.length) toast('warn', result.errors[0])
        if (!result.left) break
      }
      toast('ok', `MAE/MFE посчитаны: ${done}${failed ? `, без котировок: ${failed}` : ''}`)
      queryClient.invalidateQueries()
    } catch (err) {
      toast('error', (err as Error).message)
    } finally {
      setBusy(null)
    }
  }
  return (
    <button
      className="btn btn-sm"
      onClick={run}
      disabled={busy !== null}
      title="Берёт свечи Мосбиржи за время каждой закрытой сделки"
    >
      <Calculator size={13} /> {busy ?? `Рассчитать по истории${left ? ` (${left})` : ''}`}
    </button>
  )
}

export default function DisciplineStats() {
  const params = useScopeParams()
  const tokens = useChartTokens()
  const query = useQuery({
    queryKey: ['discipline', params],
    queryFn: () => api.get<Resp>('/api/stats/discipline', params),
  })
  const data = query.data
  const scatter = useMemo(() => {
    const pts = (data?.excursions.points ?? []).filter((p) => p.mfe_r !== null)
    const max = Math.max(1, ...pts.map((p) => Math.max(p.mfe_r ?? 0, p.r)))
    const ser = (name: string, color: string, keep: (p: Point) => boolean) => ({
      type: 'scatter' as const,
      name,
      symbolSize: 9,
      itemStyle: { color, borderColor: tokens.surface, borderWidth: 2 },
      data: pts.filter(keep).map((p) => ({ value: [p.mfe_r, p.r], id: p.id })),
    })
    return {
      ...baseOption(tokens),
      tooltip: {
        ...baseOption(tokens).tooltip,
        formatter: (x: unknown) => {
          const v = (x as { value: [number, number] }).value
          return `MFE ${num(v[0], 2)}R → итог ${rMult(v[1])}`
        },
      },
      xAxis: {
        type: 'value' as const,
        name: 'MFE, R',
        nameLocation: 'middle' as const,
        nameGap: 24,
        ...axisStyle(tokens),
        min: 0,
      },
      yAxis: { type: 'value' as const, name: 'Итог, R', ...axisStyle(tokens) },
      grid: { left: 8, right: 16, top: 28, bottom: 28, containLabel: true },
      series: [
        ser('Прибыльные', tokens.series[0], (p) => p.r > 0),
        ser('Убыточные', tokens.series[1], (p) => p.r <= 0),
        {
          type: 'line' as const,
          name: 'Забрали всё движение',
          data: [
            [0, 0],
            [max, max],
          ],
          showSymbol: false,
          silent: true,
          lineStyle: { color: tokens.muted, type: 'dashed' as const, width: 1 },
        },
      ],
    }
  }, [data, tokens])
  if (query.isLoading || !data) return <Loading />
  const ccy = data.currency
  const checklist = data.checklist,
    mistakes = data.mistakes,
    excursions = data.excursions
  return (
    <div className="stack">
      <div className="grid grid-2">
        <div className="card">
          <div className="card-head">
            <h3>Чек-лист входа</h3>
            <span className="hint">
              {checklist.trades} из {checklist.total} сделок с чек-листом
            </span>
          </div>
          {checklist.trades === 0 ? (
            <Empty plain>
              Отмечайте правила в форме сделки — здесь появится сравнение «по плану» и «с
              нарушением».
            </Empty>
          ) : (
            <>
              <div className="row" style={{ alignItems: 'baseline', marginBottom: 10 }}>
                <span
                  style={{ font: '700 27px/1.1 var(--display)', whiteSpace: 'nowrap' }}
                  className="num"
                >
                  {pct(checklist.discipline, 0)}
                </span>
                <span className="muted small">сделок — все правила соблюдены</span>
              </div>
              <Compare
                a={checklist.followed}
                b={checklist.violated}
                ccy={ccy}
                labelA="Все правила"
                labelB="С нарушением"
              />
              {checklist.rules.length > 0 && (
                <>
                  <div className="sep" />
                  <div className="small muted" style={{ marginBottom: 6 }}>
                    Чаще всего нарушаете
                  </div>
                  <table className="table compact">
                    <thead>
                      <tr>
                        <th>Правило</th>
                        <th className="r">Раз</th>
                        <th className="r">Средний R</th>
                        <th className="r">Итого</th>
                      </tr>
                    </thead>
                    <tbody>
                      {checklist.rules.slice(0, 8).map((r) => (
                        <tr key={r.rule}>
                          <td>{r.rule}</td>
                          <td className="r num">{r.trades}</td>
                          <td className={`r num ${r.avg_r >= 0 ? 'pos' : 'neg'}`}>
                            {rMult(r.avg_r)}
                          </td>
                          <td className={`r num ${r.pnl >= 0 ? 'pos' : 'neg'}`}>
                            {money(r.pnl, ccy, { sign: true, int: true })}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </>
              )}
            </>
          )}
        </div>
        <div className="card">
          <div className="card-head">
            <h3>Цена ошибок</h3>
            <span className="hint">теги «ошибка» и «эмоция»</span>
          </div>
          {mistakes.items.length === 0 ? (
            <Empty plain>
              Пометьте теги как «ошибка» или «эмоция» в «Настройках» и ставьте их сделкам — здесь
              будет видно, сколько они стоят.
            </Empty>
          ) : (
            <>
              <div className="row" style={{ alignItems: 'baseline', marginBottom: 10 }}>
                <span
                  style={{ font: '700 27px/1.1 var(--display)', whiteSpace: 'nowrap' }}
                  className={`num ${mistakes.total_cost > 0 ? 'neg' : ''}`}
                >
                  {money(-mistakes.total_cost, ccy, { int: true })}
                </span>
                <span className="muted small">
                  недополучено из-за ошибок · {pct(mistakes.share, 0)} сделок с ошибками
                </span>
              </div>
              <table className="table compact">
                <thead>
                  <tr>
                    <th>Ошибка</th>
                    <th className="r">Сделок</th>
                    <th className="r">Win rate</th>
                    <th className="r">Средний R</th>
                    <th className="r">Цена</th>
                  </tr>
                </thead>
                <tbody>
                  {mistakes.items.map((x) => (
                    <tr key={x.tag}>
                      <td>
                        #{x.tag}{' '}
                        <span className="muted small">
                          {x.kind === 'emotion' ? 'эмоция' : 'ошибка'}
                        </span>
                      </td>
                      <td className="r num">{x.trades}</td>
                      <td className="r num">{pct(x.win_rate, 0)}</td>
                      <td className={`r num ${x.avg_r >= 0 ? 'pos' : 'neg'}`}>{rMult(x.avg_r)}</td>
                      <td className={`r num ${x.cost > 0 ? 'neg' : 'pos'}`}>
                        {money(-x.cost, ccy, { sign: true, int: true })}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <p className="small muted" style={{ marginBottom: 0 }}>
                Цена = (средний результат сделок без ошибок − средний результат сделок с этой
                ошибкой) × число сделок с ней. Без ошибок: {mistakes.clean.trades} сделок, в среднем{' '}
                {money(mistakes.clean.avg_pnl, ccy, { sign: true, int: true })}.
              </p>
            </>
          )}
        </div>
      </div>
      <div className="card">
        <div className="card-head">
          <h3>MAE / MFE</h3>
          <span className="hint">
            насколько цена уходила против позиции (MAE) и в её сторону (MFE) · посчитано{' '}
            {excursions.measured} из {excursions.total}, в R — где есть стоп ({excursions.with_stop}
            )
          </span>
          <div className="right">
            <ExcursionButton left={excursions.total - excursions.measured} />
          </div>
        </div>
        {excursions.with_stop === 0 ? (
          <Empty plain>
            MAE/MFE считаются по свечам Мосбиржи за время сделки и выражаются в R через стоп.
            Откройте сделку (график посчитает их сам) или нажмите «Рассчитать по истории».
          </Empty>
        ) : (
          <div className="grid grid-2">
            <div className="kv">
              <span>Прибыльные: MAE / MFE</span>
              <span className="num">
                {R2(excursions.win_mae_r)} / {R2(excursions.win_mfe_r)}
              </span>
              <span>Убыточные: MAE / MFE</span>
              <span className="num">
                {R2(excursions.loss_mae_r)} / {R2(excursions.loss_mfe_r)}
              </span>
              <span title="Какую часть максимального движения в вашу сторону забрали прибыльные сделки">
                Эффективность выхода
              </span>
              <span className="num">
                {excursions.capture !== null ? pct(excursions.capture, 0) : '—'}
              </span>
              <span title="Убыточные сделки, которые успели пройти 1R в плюс">
                Убыточные, бывшие +1R
              </span>
              <span className={`num ${excursions.losses_were_1r > 0.3 ? 'neg' : ''}`}>
                {pct(excursions.losses_were_1r, 0)}
              </span>
              <span title="Прибыльные сделки, где цена подходила к стопу ближе 0,2R">
                Прибыльные почти у стопа
              </span>
              <span className="num">{pct(excursions.wins_near_stop, 0)}</span>
              <span className="small muted" style={{ gridColumn: '1 / -1', marginTop: 6 }}>
                Много убыточных, бывших в +1R, — стоит переносить стоп в безубыток. Низкая
                эффективность выхода — тейк ставится рано. Много прибыльных почти у стопа — стоп
                впритык, легко выбивает.
              </span>
            </div>
            <div>
              <div className="legend" style={{ marginBottom: 6 }}>
                <span>
                  <i className="dot" style={{ background: tokens.series[0] }} />
                  Прибыльные
                </span>
                <span>
                  <i className="dot" style={{ background: tokens.series[1] }} />
                  Убыточные
                </span>
                <span className="muted">ниже пунктира — отдали часть движения</span>
              </div>
              <EChart option={scatter} height={260} ariaLabel="MFE и итог сделки в R" />
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
