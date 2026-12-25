import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Check, Settings2 } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api } from '../../api'
import { parseNum } from '../../finStore'
import type { Overview } from '../../finTypes'
import { money, num, pct } from '../../format'
import { useToast } from '../../store'
import { Loading } from '../ui'

/** Средний расход в месяц: последние до 6 полных месяцев с расходами (иначе - текущий). */
function avgMonthlyExpense(overview: Overview): number {
  const full = overview.months
    .filter((m) => m.start !== overview.month.start && m.expense_total > 0)
    .slice(-6)
  return full.length
    ? full.reduce((a, m) => a + m.expense_total, 0) / full.length
    : overview.month.expense
}

interface Floor {
  n: string
  cls: string
  title: string
  sub: string
  level: number // уровень жидкости 0…1
  value: string
  detail: string
  done: boolean
}

/** Волна поверхности: две синусоиды по ширине, растянутые на 2 периода, - сдвигаются CSS-анимацией. */
const wave = (amp: number, len: number) => {
  let d = 'M0 0'
  for (let x = 0; x <= 2000; x += 20)
    d += ` L${x} ${(Math.sin((x / len) * Math.PI * 2) * amp).toFixed(2)}`
  return `${d} L2000 400 L0 400 Z`
}
const WAVE_A = wave(7, 500)
const WAVE_B = wave(5, 333)

/** Резервуар: стеклянная ёмкость, жидкость до уровня, волна на поверхности, пузырьки, шкала. */
function Tank({ floor }: { floor: Floor }) {
  const level = Math.max(0, Math.min(floor.level, 1))
  const top = 100 - level * 100 // % сверху, где поверхность
  return (
    <div className={`tank ${floor.cls} ${floor.done ? 'done' : ''}`}>
      <div className="tank-glass">
        <div className="tank-liquid" style={{ top: `${top}%` }}>
          {level > 0 && level < 1 && (
            <>
              <svg
                className="tank-wave a"
                viewBox="0 0 1000 40"
                preserveAspectRatio="none"
                aria-hidden="true"
              >
                <path d={WAVE_A} />
              </svg>
              <svg
                className="tank-wave b"
                viewBox="0 0 1000 40"
                preserveAspectRatio="none"
                aria-hidden="true"
              >
                <path d={WAVE_B} />
              </svg>
            </>
          )}
          {level > 0.08 && (
            <div className="tank-bubbles">
              {Array.from({ length: 7 }, (_, i) => (
                <i
                  key={i}
                  className="bubble"
                  style={{
                    left: `${8 + i * 13}%`,
                    animationDelay: `${(i * 0.9) % 4}s`,
                    animationDuration: `${3.2 + (i % 3)}s`,
                  }}
                />
              ))}
            </div>
          )}
        </div>
        {[25, 50, 75].map((m) => (
          <span key={m} className="tank-mark" style={{ bottom: `${m}%` }}>
            {m}%
          </span>
        ))}
        <div className="tank-text">
          <div className="tank-title">
            <span className="tank-n">{floor.n}</span> · {floor.title}
            {floor.done && (
              <span className="tf-done">
                <Check size={14} /> заполнен
              </span>
            )}
          </div>
          <div className="tank-sub">{floor.sub}</div>
          <div className="tank-bottom">
            <span className="tank-value num">{floor.value}</span>
            <span className="tank-detail">{floor.detail}</span>
          </div>
        </div>
        <div className="tank-level num">{pct(level, 0)}</div>
      </div>
    </div>
  )
}

/** Крыша дома: скаты с рядами черепицы, свес над стенами, конёк и труба. */
function Roof() {
  return (
    <svg className="tf-roof" viewBox="0 0 1000 120" preserveAspectRatio="none" aria-hidden="true">
      <defs>
        <clipPath id="roofClip">
          <polygon points="0,104 500,10 1000,104" />
        </clipPath>
      </defs>
      <rect x="760" y="22" width="34" height="60" rx="2" className="roof-chimney" />
      <rect x="752" y="16" width="50" height="10" rx="2" className="roof-chimney-cap" />
      <polygon points="0,104 500,10 1000,104" className="roof-fill" />
      <g clipPath="url(#roofClip)" className="roof-tiles">
        {Array.from({ length: 8 }, (_, i) => (
          <line key={i} x1="0" x2="1000" y1={28 + i * 11} y2={28 + i * 11} />
        ))}
      </g>
      <polyline points="0,104 500,10 1000,104" className="roof-edge" />
      <rect x="0" y="102" width="1000" height="10" rx="3" className="roof-eaves" />
    </svg>
  )
}

/** «Три этажа денег»: 01 быт покрыт активами, 02 - $100 000 на торговых счетах, 03 - вечный счёт. */
export default function ThreeFloors() {
  const queryClient = useQueryClient()
  const toast = useToast()
  const query = useQuery({
    queryKey: ['fin', 'overview'],
    queryFn: () => api.get<Overview>('/api/fin/overview'),
  })
  const settings = useQuery({
    queryKey: ['settings'],
    queryFn: () => api.get<Record<string, unknown>>('/api/settings'),
  })
  const months = Number(settings.data?.fin_floor1_months ?? 12)
  const target2 = Number(settings.data?.fin_floor2_usd ?? 100000)
  const [edit, setEdit] = useState(false)
  const [monthsText, setMonthsText] = useState(String(months))
  const [target, setTarget] = useState(String(target2))
  useEffect(() => {
    setMonthsText(String(months))
    setTarget(String(target2))
  }, [months, target2])
  const overview = query.data
  if (!overview) return <Loading />

  const usd = overview.parts.usd_rate || 0
  const exp = avgMonthlyExpense(overview)
  const wallets = overview.parts.totals.wallets
  const need1 = exp * months
  const tradingUsd = usd ? overview.parts.totals.trading / usd : 0
  const eternal = overview.parts.totals.investments
  const living = need1 > 0 ? wallets / need1 : wallets > 0 ? 1 : 0
  const tradingLevel = target2 > 0 ? tradingUsd / target2 : 0
  const eternalLevel = overview.capital > 0 ? Math.max(eternal, 0) / overview.capital : 0

  const floors: Floor[] = [
    {
      n: '03',
      cls: 'f3',
      title: 'Вечный счёт',
      sub: 'копится до конца жизни — не тратится и не торгуется',
      level: eternalLevel,
      done: false,
      value: money(eternal, 'RUB', { int: true }),
      detail: `${usd ? `≈ ${money(eternal / usd, 'USD', { int: true })} · ` : ''}уровень — доля в капитале`,
    },
    {
      n: '02',
      cls: 'f2',
      title: money(target2, 'USD', { int: true }),
      sub: 'деньги на торговом счёте',
      level: tradingLevel,
      done: tradingLevel >= 1,
      value: money(tradingUsd, 'USD', { int: true }),
      detail:
        tradingLevel >= 1
          ? 'этаж заполнен'
          : `осталось ${money(target2 - tradingUsd, 'USD', { int: true })}`,
    },
    {
      n: '01',
      cls: 'f1',
      title: 'Быт',
      sub: `покрыт активами на ${months} мес. расходов`,
      level: living,
      done: living >= 1,
      value: money(wallets, 'RUB', { int: true }),
      detail:
        exp > 0
          ? `${num(wallets / exp, 1)} мес. из ${months} · расход ${money(exp, 'RUB', { int: true })}/мес`
          : 'нет расходов — нечего покрывать',
    },
  ]
  const building = !floors[2].done ? '01' : !floors[1].done ? '02' : '03'

  const save = async () => {
    try {
      await api.put('/api/settings', {
        fin_floor1_months: Math.round(parseNum(monthsText)),
        fin_floor2_usd: parseNum(target),
      })
      queryClient.invalidateQueries({ queryKey: ['settings'] })
      setEdit(false)
    } catch (err) {
      toast('error', (err as Error).message)
    }
  }

  return (
    <>
      <div className="page-head">
        <h1>Три этажа денег</h1>
        <span className="sub">сначала быт, потом торговый капитал, потом вечный счёт</span>
        <div className="actions">
          <button className="btn" onClick={() => setEdit(!edit)}>
            <Settings2 size={15} /> Цели этажей
          </button>
        </div>
      </div>
      {edit && (
        <div className="card row wrap" style={{ marginBottom: 16, gap: 12 }}>
          <div className="field">
            <label>Быт: месяцев расходов</label>
            <input
              inputMode="numeric"
              value={monthsText}
              onChange={(e) => setMonthsText(e.target.value)}
              style={{ width: 140 }}
            />
          </div>
          <div className="field">
            <label>Второй этаж, $</label>
            <input
              inputMode="decimal"
              value={target}
              onChange={(e) => setTarget(e.target.value)}
              style={{ width: 160 }}
            />
          </div>
          <button className="btn btn-primary" style={{ alignSelf: 'flex-end' }} onClick={save}>
            Сохранить
          </button>
        </div>
      )}
      <div className="tf-house">
        <Roof />
        {floors.map((f) => (
          <div key={f.n} className={building === f.n ? 'tf-building' : undefined}>
            {building === f.n && !f.done && <div className="tf-now-label">строится сейчас</div>}
            <Tank floor={f} />
          </div>
        ))}
      </div>
      <p className="small muted">
        «Первые 100 000 долларов — сволочи, но их нужно сделать» (Чарли Мангер). Этаж 01 — кошельки
        против ваших расходов, 02 — торговые счета, входящие в капитал, по курсу ЦБ, 03 —
        инвестиции. Этажи наполняются снизу вверх: сначала быт, потом торговый капитал.
      </p>
    </>
  )
}
