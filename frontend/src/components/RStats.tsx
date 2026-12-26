import { useQuery } from '@tanstack/react-query'
import { useMemo, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api'
import { axisStyle, baseOption, EChart, useChartTokens } from '../charts/EChart'
import { fmtDate, money, num, pct, rMult } from '../format'
import { useScopeParams } from '../store'
import type { Currency, RHeadline, RStatsResp } from '../types'
import { RDistribution, TradeBars } from './RCharts'
import { Empty, Loading } from './ui'

const cls = (v: number | null | undefined) => (v == null ? '' : v > 0 ? 'pos' : v < 0 ? 'neg' : '')

export function Tile({
  label,
  children,
  prev,
  title,
}: {
  label: string
  children: ReactNode
  prev?: ReactNode
  title?: string
}) {
  return (
    <div className="stat big" title={title}>
      <div className="label">{label}</div>
      <div className="value">{children}</div>
      {prev && <div className="tile-prev">{prev}</div>}
    </div>
  )
}

/** Плитки периода в R; prev - тот же набор за прошлый период (серым под цифрами). */
export function RTiles({
  head,
  prev,
  prevLabel,
  ccy,
}: {
  head: RHeadline
  prev?: RHeadline
  prevLabel?: string
  ccy: Currency
}) {
  const p = (x: ReactNode) =>
    prev ? (
      <>
        {prevLabel}: {x}
      </>
    ) : undefined
  return (
    <div className="tiles6">
      <Tile
        label="Итог"
        prev={prev ? p(rMult(prev.sum_r)) : <>{money(head.pnl, ccy, { sign: true, int: true })}</>}
      >
        <span className={cls(head.sum_r)}>{rMult(head.sum_r)}</span>
      </Tile>
      <Tile
        label="Win rate · матожидание"
        title="Win rate без сделок в ноль; справа — средний R на сделку"
        prev={
          prev ? (
            p(`${pct(prev.win_rate, 0)} · ${rMult(prev.ev)}`)
          ) : (
            <>
              {head.wins} / {head.losses} / {head.be} · безубыточный WR{' '}
              {head.breakeven_win_rate != null ? pct(head.breakeven_win_rate, 0) : '—'}
            </>
          )
        }
      >
        {pct(head.win_rate, 1)} <small className={cls(head.ev)}>{rMult(head.ev)}</small>
      </Tile>
      <Tile
        label="Payoff · профит-фактор"
        title="Средняя прибыль в R к среднему убытку; профит-фактор — в деньгах"
        prev={
          prev ? (
            p(prev.payoff != null ? num(prev.payoff, 2) : '—')
          ) : (
            <>
              ср. прибыль {rMult(head.avg_win_r)} · убыток {rMult(head.avg_loss_r)}
            </>
          )
        }
      >
        {head.payoff != null ? num(head.payoff, 2) : '—'}{' '}
        <small className="muted">
          PF {head.profit_factor != null ? num(head.profit_factor, 2) : '—'}
        </small>
      </Tile>
      <Tile
        label="Падение от максимума"
        prev={
          prev ? (
            p(rMult(prev.drawdown.r))
          ) : (
            <>
              {head.drawdown.from
                ? `${fmtDate(head.drawdown.from)} — ${fmtDate(head.drawdown.to)} · `
                : ''}
              {head.drawdown.r < 0
                ? head.drawdown.recovered
                  ? 'отыграно'
                  : 'не отыграно'
                : 'не было'}{' '}
              · серия убытков {head.loss_streak}
            </>
          )
        }
      >
        <span className={cls(head.drawdown.r)}>{rMult(head.drawdown.r)}</span>
      </Tile>
      <Tile
        label="Ошибки"
        title="Сделки с невыполненным правилом, тегом-ошибкой или убытком за стопом"
        prev={
          prev ? (
            p(String(prev.mistakes))
          ) : (
            <>
              {head.broke_rule} нарушили правило ({rMult(head.broke_rule_r)}) · {head.overrun} за
              стопом ({rMult(head.overrun_r)} сверх −1R)
            </>
          )
        }
      >
        {head.mistakes}
      </Tile>
      <Tile
        label="Лучшая / худшая"
        prev={
          prev ? (
            p(`${prev.best ? rMult(prev.best.r) : '—'} / ${prev.worst ? rMult(prev.worst.r) : '—'}`)
          ) : (
            <>
              {head.best && <Link to={`/trades/${head.best.id}`}>{head.best.label}</Link>}
              {head.best && head.worst && ' · '}
              {head.worst && <Link to={`/trades/${head.worst.id}`}>{head.worst.label}</Link>}
            </>
          )
        }
      >
        <span className="pos">{head.best ? rMult(head.best.r) : '—'}</span>{' '}
        <small className="neg">{head.worst ? rMult(head.worst.r) : '—'}</small>
      </Tile>
    </div>
  )
}

export default function RStats() {
  const params = useScopeParams()
  const tokens = useChartTokens()
  const query = useQuery({
    queryKey: ['stats-r', params],
    queryFn: () => api.get<RStatsResp>('/api/stats/r', params),
  })
  const data = query.data
  const weekOption = useMemo(
    () =>
      data && {
        ...baseOption(tokens),
        grid: { left: 8, right: 8, top: 14, bottom: 4, containLabel: true },
        tooltip: {
          ...baseOption(tokens).tooltip,
          trigger: 'axis' as const,
          formatter: (points: unknown) => {
            const w = data.weekday[(points as { dataIndex: number }[])[0].dataIndex]
            return `${w.day}: EV ${rMult(w.ev)} · ${w.trades} сд. · WR ${pct(w.win_rate, 0)} · ${rMult(w.sum_r)}`
          },
        },
        xAxis: {
          type: 'category' as const,
          data: data.weekday.map((w) => w.day),
          ...axisStyle(tokens),
          splitLine: { show: false },
        },
        yAxis: {
          type: 'value' as const,
          ...axisStyle(tokens),
          axisLabel: { color: tokens.muted, fontSize: 11, formatter: (v: number) => `${v}R` },
        },
        series: [
          {
            type: 'bar' as const,
            barMaxWidth: 34,
            data: data.weekday.map((w) => ({
              value: +w.ev.toFixed(3),
              itemStyle: { color: w.ev >= 0 ? tokens.pos : tokens.neg, borderRadius: 0 },
            })),
          },
        ],
      },
    [data, tokens],
  )
  if (query.isLoading || !data) return <Loading />
  if (!data.headline.trades) return <Empty plain>Нет закрытых сделок по выбранным фильтрам.</Empty>
  const breakeven = data.breakeven
  return (
    <div className="stack">
      <RTiles head={data.headline} ccy={data.currency} />
      <div className="card">
        <div className="card-head">
          <h3>Сделка за сделкой</h3>
          <span className="hint">
            R каждой закрытой сделки по порядку; пунктир — стоп (−1R), клик — открыть сделку
          </span>
        </div>
        <TradeBars bars={data.bars} />
      </div>
      <div className="grid grid-2">
        <div className="card">
          <div className="card-head">
            <h3>Распределение R</h3>
            <span className="hint">
              точка — сделка; убытки хуже −{num(data.distribution.stop_edge, 1)}R — ушли за стоп
            </span>
          </div>
          <RDistribution dist={data.distribution} />
        </div>
        <div className="stack">
          <div className="card">
            <div className="card-head">
              <h3>Матожидание по дням недели</h3>
              <span className="hint">средний R сделок, открытых в этот день</span>
            </div>
            {weekOption && (
              <EChart option={weekOption} height={190} ariaLabel="Матожидание по дням недели" />
            )}
          </div>
          <div className="card">
            <div className="card-head">
              <h3>Перенос в безубыток</h3>
              <span className="hint">что дал перенос стопа на вход</span>
            </div>
            <div className="kv3">
              <span />
              <b className="small">Переносили</b>
              <b className="small">Стоп оставался</b>
              <span>Сделок</span>
              <span className="num">{breakeven.moved.trades}</span>
              <span className="num">{breakeven.kept.trades}</span>
              <span>Матожидание</span>
              <span className={`num ${cls(breakeven.moved.ev)}`}>
                {breakeven.moved.trades ? rMult(breakeven.moved.ev) : '—'}
              </span>
              <span className={`num ${cls(breakeven.kept.ev)}`}>{rMult(breakeven.kept.ev)}</span>
              <span>Win rate</span>
              <span className="num">
                {breakeven.moved.trades ? pct(breakeven.moved.win_rate, 0) : '—'}
              </span>
              <span className="num">{pct(breakeven.kept.win_rate, 0)}</span>
              <span>Закрыты около нуля</span>
              <span className="num">
                {breakeven.moved.trades ? pct(breakeven.moved.be_share, 0) : '—'}
              </span>
              <span className="num">{pct(breakeven.kept.be_share, 0)}</span>
              <span>Итого</span>
              <span className={`num ${cls(breakeven.moved.sum_r)}`}>
                {rMult(breakeven.moved.sum_r)}
              </span>
              <span className={`num ${cls(breakeven.kept.sum_r)}`}>
                {rMult(breakeven.kept.sum_r)}
              </span>
            </div>
            {breakeven.moved.trades === 0 && (
              <p className="small muted" style={{ marginBottom: 0 }}>
                Отмечайте «Безубыток» на открытой сделке — здесь появится сравнение.
              </p>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
