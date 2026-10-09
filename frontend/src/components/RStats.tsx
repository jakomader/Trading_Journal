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

export function Tile({ label, children, prev, title }: { label: string; children: ReactNode; prev?: ReactNode; title?: string }) {
  return (
    <div className="stat big" title={title}>
      <div className="label">{label}</div>
      <div className="value">{children}</div>
      {prev && <div className="tile-prev">{prev}</div>}
    </div>
  )
}

/** Плитки периода в R; prev — тот же набор за прошлый период (серым под цифрами). */
export function RTiles({ h, prev, prevLabel, ccy }: { h: RHeadline; prev?: RHeadline; prevLabel?: string; ccy: Currency }) {
  const p = (x: ReactNode) => (prev ? <>{prevLabel}: {x}</> : undefined)
  return (
    <div className="tiles6">
      <Tile label="Итог" prev={prev ? p(rMult(prev.sum_r)) : <>{money(h.pnl, ccy, { sign: true, int: true })}</>}>
        <span className={cls(h.sum_r)}>{rMult(h.sum_r)}</span>
      </Tile>
      <Tile label="Win rate · матожидание" title="Win rate без сделок в ноль; справа — средний R на сделку"
        prev={prev ? p(`${pct(prev.win_rate, 0)} · ${rMult(prev.ev)}`) : <>{h.wins} / {h.losses} / {h.be} · безубыточный WR {h.breakeven_win_rate != null ? pct(h.breakeven_win_rate, 0) : '—'}</>}>
        {pct(h.win_rate, 1)} <small className={cls(h.ev)}>{rMult(h.ev)}</small>
      </Tile>
      <Tile label="Payoff · профит-фактор" title="Средняя прибыль в R к среднему убытку; профит-фактор — в деньгах"
        prev={prev ? p(prev.payoff != null ? num(prev.payoff, 2) : '—') : <>ср. прибыль {rMult(h.avg_win_r)} · убыток {rMult(h.avg_loss_r)}</>}>
        {h.payoff != null ? num(h.payoff, 2) : '—'} <small className="muted">PF {h.profit_factor != null ? num(h.profit_factor, 2) : '—'}</small>
      </Tile>
      <Tile label="Падение от максимума" prev={prev ? p(rMult(prev.drawdown.r)) : <>{h.drawdown.from ? `${fmtDate(h.drawdown.from)} — ${fmtDate(h.drawdown.to)} · ` : ''}{h.drawdown.r < 0 ? (h.drawdown.recovered ? 'отыграно' : 'не отыграно') : 'не было'} · серия убытков {h.loss_streak}</>}>
        <span className={cls(h.drawdown.r)}>{rMult(h.drawdown.r)}</span>
      </Tile>
      <Tile label="Ошибки" title="Сделки с невыполненным правилом, тегом-ошибкой или убытком за стопом"
        prev={prev ? p(String(prev.mistakes)) : <>{h.broke_rule} нарушили правило ({rMult(h.broke_rule_r)}) · {h.overrun} за стопом ({rMult(h.overrun_r)} сверх −1R)</>}>
        {h.mistakes}
      </Tile>
      <Tile label="Лучшая / худшая" prev={prev ? p(`${prev.best ? rMult(prev.best.r) : '—'} / ${prev.worst ? rMult(prev.worst.r) : '—'}`) : <>
        {h.best && <Link to={`/trades/${h.best.id}`}>{h.best.label}</Link>}{h.best && h.worst && ' · '}{h.worst && <Link to={`/trades/${h.worst.id}`}>{h.worst.label}</Link>}</>}>
        <span className="pos">{h.best ? rMult(h.best.r) : '—'}</span> <small className="neg">{h.worst ? rMult(h.worst.r) : '—'}</small>
      </Tile>
    </div>
  )
}

export default function RStats() {
  const params = useScopeParams()
  const t = useChartTokens()
  const q = useQuery({ queryKey: ['stats-r', params], queryFn: () => api.get<RStatsResp>('/api/stats/r', params) })
  const d = q.data
  const weekOption = useMemo(() => d && ({
    ...baseOption(t),
    grid: { left: 8, right: 8, top: 14, bottom: 4, containLabel: true },
    tooltip: { ...baseOption(t).tooltip, trigger: 'axis' as const,
      formatter: (ps: unknown) => { const w = d.weekday[(ps as { dataIndex: number }[])[0].dataIndex]; return `${w.day}: EV ${rMult(w.ev)} · ${w.trades} сд. · WR ${pct(w.win_rate, 0)} · ${rMult(w.sum_r)}` } },
    xAxis: { type: 'category' as const, data: d.weekday.map((w) => w.day), ...axisStyle(t), splitLine: { show: false } },
    yAxis: { type: 'value' as const, ...axisStyle(t), axisLabel: { color: t.muted, fontSize: 11, formatter: (v: number) => `${v}R` } },
    series: [{ type: 'bar' as const, barMaxWidth: 34, data: d.weekday.map((w) => ({ value: +w.ev.toFixed(3),
      itemStyle: { color: w.ev >= 0 ? t.pos : t.neg, borderRadius: w.ev >= 0 ? [4, 4, 0, 0] : [0, 0, 4, 4] } })) }],
  }), [d, t])
  if (q.isLoading || !d) return <Loading />
  if (!d.headline.trades) return <Empty>Нет закрытых сделок по выбранным фильтрам.</Empty>
  const be = d.breakeven
  return (
    <div className="stack">
      <RTiles h={d.headline} ccy={d.currency} />
      <div className="card">
        <div className="card-head"><h3>Сделка за сделкой</h3><span className="hint">R каждой закрытой сделки по порядку; пунктир — стоп (−1R), клик — открыть сделку</span></div>
        <TradeBars bars={d.bars} />
      </div>
      <div className="grid grid-2">
        <div className="card">
          <div className="card-head"><h3>Распределение R</h3><span className="hint">точка — сделка; убытки хуже −{num(d.distribution.stop_edge, 1)}R — ушли за стоп</span></div>
          <RDistribution d={d.distribution} />
        </div>
        <div className="stack">
          <div className="card">
            <div className="card-head"><h3>Матожидание по дням недели</h3><span className="hint">средний R сделок, открытых в этот день</span></div>
            {weekOption && <EChart option={weekOption} height={190} ariaLabel="Матожидание по дням недели" />}
          </div>
          <div className="card">
            <div className="card-head"><h3>Перенос в безубыток</h3><span className="hint">что дал перенос стопа на вход</span></div>
            <div className="kv3">
              <span /><b className="small">Переносили</b><b className="small">Стоп оставался</b>
              <span>Сделок</span><span className="num">{be.moved.trades}</span><span className="num">{be.kept.trades}</span>
              <span>Матожидание</span><span className={`num ${cls(be.moved.ev)}`}>{be.moved.trades ? rMult(be.moved.ev) : '—'}</span><span className={`num ${cls(be.kept.ev)}`}>{rMult(be.kept.ev)}</span>
              <span>Win rate</span><span className="num">{be.moved.trades ? pct(be.moved.win_rate, 0) : '—'}</span><span className="num">{pct(be.kept.win_rate, 0)}</span>
              <span>Закрыты около нуля</span><span className="num">{be.moved.trades ? pct(be.moved.be_share, 0) : '—'}</span><span className="num">{pct(be.kept.be_share, 0)}</span>
              <span>Итого</span><span className={`num ${cls(be.moved.sum_r)}`}>{rMult(be.moved.sum_r)}</span><span className={`num ${cls(be.kept.sum_r)}`}>{rMult(be.kept.sum_r)}</span>
            </div>
            {be.moved.trades === 0 && <p className="small muted" style={{ marginBottom: 0 }}>Отмечайте «Безубыток» на открытой сделке — здесь появится сравнение.</p>}
          </div>
        </div>
      </div>
    </div>
  )
}
