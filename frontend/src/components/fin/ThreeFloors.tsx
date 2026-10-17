import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Check, Settings2 } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api } from '../../api'
import { parseNum } from '../../finStore'
import type { Overview } from '../../finTypes'
import { money, num, pct } from '../../format'
import { useToast } from '../../store'

/** Средний расход в месяц: последние до 6 полных месяцев с расходами (иначе — текущий). */
function avgMonthlyExpense(o: Overview): { value: number; months: number } {
  const full = o.months.filter((m) => m.start !== o.month.start && m.expense_total > 0).slice(-6)
  if (full.length) return { value: full.reduce((a, m) => a + m.expense_total, 0) / full.length, months: full.length }
  return { value: o.month.expense, months: 0 }
}

interface Floor {
  n: string
  title: string
  sub: string
  share: number | null // заполненность 0…1; null — этаж без цели
  value: string
  detail: string
  done: boolean
  cls: string
}

/** «Три этажа денег»: 01 быт покрыт активами, 02 — $100 000 на торговых счетах, 03 — вечный счёт.
 *  Этажи строятся снизу вверх; построенный отмечен галочкой. */
export default function ThreeFloors({ o }: { o: Overview }) {
  const qc = useQueryClient()
  const toast = useToast()
  const s = useQuery({ queryKey: ['settings'], queryFn: () => api.get<Record<string, unknown>>('/api/settings') })
  const months = Number(s.data?.fin_floor1_months ?? 12)
  const target2 = Number(s.data?.fin_floor2_usd ?? 100000)
  const [edit, setEdit] = useState(false)
  const [m, setM] = useState(String(months))
  const [t, setT] = useState(String(target2))
  useEffect(() => { setM(String(months)); setT(String(target2)) }, [months, target2])

  const usd = o.parts.usd_rate || 0
  const exp = avgMonthlyExpense(o)
  const wallets = o.parts.totals.wallets
  const need1 = exp.value * months
  const covered = exp.value > 0 ? wallets / exp.value : null
  const trading = o.parts.totals.trading
  const tradingUsd = usd ? trading / usd : 0
  const eternal = o.parts.totals.investments
  const share1 = need1 > 0 ? wallets / need1 : wallets > 0 ? 1 : 0
  const share2 = target2 > 0 ? tradingUsd / target2 : 0

  const floors: Floor[] = [
    { n: '03', title: 'Вечный счёт', sub: 'копится до конца жизни — не тратится и не торгуется', share: null, cls: 'f3',
      value: money(eternal, 'RUB', { int: true }), done: false,
      detail: `инвестиции${usd ? ` · ≈ ${money(eternal / usd, 'USD', { int: true })}` : ''} · ${o.capital > 0 ? pct(eternal / o.capital, 0) : '—'} капитала` },
    { n: '02', title: money(target2, 'USD', { int: true }), sub: 'деньги на торговом счёте', share: share2, cls: 'f2', done: share2 >= 1,
      value: money(tradingUsd, 'USD', { int: true }),
      detail: share2 >= 1 ? 'этаж построен' : `осталось ${money(target2 - tradingUsd, 'USD', { int: true })} · ${pct(share2, 0)}` },
    { n: '01', title: 'Быт', sub: `покрыт активами на ${months} мес. расходов`, share: share1, cls: 'f1', done: share1 >= 1,
      value: money(wallets, 'RUB', { int: true }),
      detail: exp.value > 0
        ? `покрыто ${num(covered ?? 0, 1)} мес. из ${months} · средний расход ${money(exp.value, 'RUB', { int: true })}/мес`
        : 'расходов пока нет — внесите операции, чтобы посчитать' },
  ]
  // этаж «строится», пока не построены нижние
  const building = !floors[2].done ? '01' : !floors[1].done ? '02' : '03'

  const save = async () => {
    try {
      await api.put('/api/settings', { fin_floor1_months: Math.round(parseNum(m)), fin_floor2_usd: parseNum(t) })
      qc.invalidateQueries({ queryKey: ['settings'] })
      setEdit(false)
    } catch (e) {
      toast('error', (e as Error).message)
    }
  }

  return (
    <div className="card three-floors">
      <div className="card-head">
        <h3>Три этажа денег</h3>
        <span className="hint">сначала быт, потом торговый капитал, потом вечный счёт</span>
        <div className="right"><button className="icon-btn" title="Настроить этажи" onClick={() => setEdit(!edit)}><Settings2 size={14} /></button></div>
      </div>
      {edit && (
        <div className="row wrap" style={{ marginBottom: 12, gap: 10 }}>
          <div className="field"><label>Быт: месяцев расходов</label><input inputMode="numeric" value={m} onChange={(e) => setM(e.target.value)} style={{ width: 120 }} /></div>
          <div className="field"><label>Второй этаж, $</label><input inputMode="decimal" value={t} onChange={(e) => setT(e.target.value)} style={{ width: 140 }} /></div>
          <button className="btn btn-primary btn-sm" style={{ alignSelf: 'flex-end' }} onClick={save}>Сохранить</button>
        </div>
      )}
      <div className="tf-house">
        <svg className="tf-roof" viewBox="0 0 100 10" preserveAspectRatio="none" aria-hidden="true"><polygon points="0,10 50,0 100,10" /></svg>
        {floors.map((f) => (
          <div key={f.n} className={`tf-floor ${f.cls} ${f.done ? 'done' : ''} ${building === f.n ? 'building' : ''}`}>
            {f.share !== null && <div className="tf-fill" style={{ width: `${Math.max(0, Math.min(f.share, 1)) * 100}%` }} />}
            <div className="tf-body">
              <div className="tf-left">
                <div className="tf-title"><span className="tf-n">{f.n}</span> · {f.title}
                  {f.done && <span className="tf-done"><Check size={14} /> построен</span>}
                  {building === f.n && !f.done && <span className="tf-now">строится сейчас</span>}</div>
                <div className="tf-sub">{f.sub}</div>
              </div>
              <div className="tf-right">
                <div className="tf-value num">{f.value}</div>
                <div className="tf-detail">{f.detail}</div>
              </div>
            </div>
          </div>
        ))}
      </div>
      <p className="small muted" style={{ marginBottom: 0 }}>
        «Первые 100 000 долларов — сволочи, но их нужно сделать» (Чарли Мангер). Этаж 01 — кошельки против ваших расходов,
        02 — торговые счета, входящие в капитал, по курсу ЦБ, 03 — инвестиции. Цели меняются шестерёнкой.
      </p>
    </div>
  )
}
