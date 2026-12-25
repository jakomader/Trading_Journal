import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Archive, ArrowLeftRight, Pencil, Plus, Trash2 } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { api } from '../api'
import { Loading, Modal } from '../components/ui'
import { ACCOUNT_STATUS_RU, fmtDate, fmtDateTime, money, num, pct, toLocalInput } from '../format'
import { useApp, useToast } from '../store'
import type { Account, AccountStatus, CashFlow, Currency, Grade } from '../types'

interface PortfolioResp {
  usd_rub: number
  rate_source: string
  rate_date: string | null
  warning: string | null
  accounts: (Account & { balance_in: Record<Currency, number>; pnl_in: Record<Currency, number> })[]
  totals: Record<Currency, number>
  totals_pnl: Record<Currency, number>
}

const CCYS: Currency[] = ['RUB', 'USD', 'USDT']
const COLORS = [
  '#2340b8',
  '#cf4a1c',
  '#1f7a50',
  '#b27c08',
  '#962c62',
  '#147a88',
  '#6b55b3',
  '#8a4a35',
]
const GRADES: Grade[] = ['A+', 'A', 'B+', 'B']
// Брокеры и проп-фирмы из шаблонов счетов THE EDGE JOURNAL
const BROKERS = [
  'FTMO',
  'The5%ers',
  'E8 Markets',
  'Seacrest Funded',
  'The Funded Trader',
  'FundedNext',
  'Funding Pips',
  'Blue Guardian',
  'Lark Funding',
  'Instant Funding',
  'Maven',
  'FXIFY',
  'Fidelcrest',
  'Spice Prop',
  'Funded Masters',
  'IC Markets',
  'Binance',
  'Bybit',
  'WhiteBIT',
  'Тинькофф Инвестиции',
  'БКС',
  'Финам',
  'Альфа-Инвестиции',
  'Сбер Инвестиции',
]
const STATUSES = Object.entries(ACCOUNT_STATUS_RU) as [AccountStatus, string][]

type Draft = {
  name: string
  base_currency: Currency
  broker: string
  description: string
  color: string
  initial_deposit: string
  limit_day: string
  limit_week: string
  limit_quarter: string
  near_ratio: string
  goal_week: string
  goal_year: string
  grade_risk: Record<Grade, string>
  archived: boolean
  status: AccountStatus
  in_capital: boolean
  prop_max_loss: string
  prop_max_loss_kind: string
  prop_target: string
  prop_min_days: string
  prop_daily_loss: string
  prop_tz: string
  prop_day_start: string
}

const p100 = (v: number) => String(+(v * 100).toFixed(6))
const toDraft = (a?: Account): Draft => ({
  name: a?.name ?? '',
  base_currency: a?.base_currency ?? 'RUB',
  broker: a?.broker ?? '',
  description: a?.description ?? '',
  color: a?.color ?? COLORS[0],
  initial_deposit: a ? String(a.initial_deposit) : '',
  limit_day: p100(a?.limit_day ?? 0.03),
  limit_week: p100(a?.limit_week ?? 0.06),
  limit_quarter: p100(a?.limit_quarter ?? 0.12),
  near_ratio: p100(a?.near_ratio ?? 0.75),
  goal_week: p100(a?.goal_week ?? 0.015),
  goal_year: p100(a?.goal_year ?? 0.3),
  grade_risk: Object.fromEntries(
    GRADES.map((g) => [
      g,
      p100(a?.grade_risk?.[g] ?? { 'A+': 0.02, A: 0.015, 'B+': 0.01, B: 0.005 }[g]),
    ]),
  ) as Record<Grade, string>,
  archived: a?.archived ?? false,
  status: a?.status ?? 'ongoing',
  in_capital: a?.in_capital ?? true,
  prop_max_loss: a?.prop_max_loss ? p100(a.prop_max_loss) : '',
  prop_max_loss_kind: a?.prop_max_loss_kind ?? 'static',
  prop_target: a?.prop_target ? p100(a.prop_target) : '',
  prop_min_days: a?.prop_min_days ? String(a.prop_min_days) : '',
  prop_daily_loss: a?.prop_daily_loss ? p100(a.prop_daily_loss) : '',
  prop_tz: a?.prop_tz ?? '',
  prop_day_start: a?.prop_day_start != null ? String(a.prop_day_start) : '',
})
const orNull = (s: string, k = 1) => (s.trim() === '' ? null : Number(s.replace(',', '.')) / k)
const num_ = (s: string) => Number(String(s).replace(',', '.'))

export function AccountModal({ account, onClose }: { account?: Account; onClose: () => void }) {
  const [draft, setDraft] = useState<Draft>(toDraft(account))
  const [err, setErr] = useState('')
  const queryClient = useQueryClient()
  const toast = useToast()
  const { setAccountId } = useApp()
  const set = (p: Partial<Draft>) => setDraft((x) => ({ ...x, ...p }))
  const save = async () => {
    const body = {
      name: draft.name,
      base_currency: draft.base_currency,
      broker: draft.broker || null,
      description: draft.description || null,
      color: draft.color,
      initial_deposit: num_(draft.initial_deposit || '0'),
      limit_day: num_(draft.limit_day) / 100,
      limit_week: num_(draft.limit_week) / 100,
      limit_quarter: num_(draft.limit_quarter) / 100,
      near_ratio: num_(draft.near_ratio) / 100,
      goal_week: num_(draft.goal_week) / 100,
      goal_year: num_(draft.goal_year) / 100,
      grade_risk: Object.fromEntries(GRADES.map((g) => [g, num_(draft.grade_risk[g]) / 100])),
      archived: draft.archived,
      status: draft.status,
      in_capital: draft.in_capital,
      prop_max_loss: orNull(draft.prop_max_loss, 100),
      prop_max_loss_kind: draft.prop_max_loss ? draft.prop_max_loss_kind : null,
      prop_target: orNull(draft.prop_target, 100),
      prop_min_days: orNull(draft.prop_min_days),
      prop_daily_loss: orNull(draft.prop_daily_loss, 100),
      prop_tz: draft.prop_tz.trim() || null,
      prop_day_start: orNull(draft.prop_day_start),
    }
    try {
      const saved = account
        ? await api.put<Account>(`/api/accounts/${account.id}`, body)
        : await api.post<Account>('/api/accounts', body)
      queryClient.invalidateQueries()
      toast('ok', account ? 'Счёт сохранён' : 'Счёт создан')
      if (!account) setAccountId(saved.id)
      onClose()
    } catch (error) {
      setErr((error as Error).message)
    }
  }
  const pctField = (
    label: string,
    key: 'limit_day' | 'limit_week' | 'limit_quarter' | 'near_ratio' | 'goal_week' | 'goal_year',
    help?: string,
  ) => (
    <div className="field">
      <label>{label}</label>
      <div className="input-suffix">
        <input
          inputMode="decimal"
          value={draft[key]}
          onChange={(e) => set({ [key]: e.target.value } as Partial<Draft>)}
        />
        <span>%</span>
      </div>
      {help && <span className="help">{help}</span>}
    </div>
  )
  return (
    <Modal title={account ? `Счёт «${account.name}»` : 'Новый счёт'} onClose={onClose} wide>
      <div className="form-grid">
        <div className="field span-2">
          <label>Название</label>
          <input
            value={draft.name}
            onChange={(e) => set({ name: e.target.value })}
            autoFocus
            placeholder="Например: Bybit USDT"
          />
        </div>
        <div className="field">
          <label>Брокер / биржа / проп</label>
          <input
            list="brokers"
            value={draft.broker}
            onChange={(e) => set({ broker: e.target.value })}
          />
          <datalist id="brokers">
            {BROKERS.map((b) => (
              <option key={b} value={b} />
            ))}
          </datalist>
        </div>
        <div className="field">
          <label>Цвет</label>
          <div className="row">
            {COLORS.map((c) => (
              <button
                key={c}
                type="button"
                onClick={() => set({ color: c })}
                aria-label={c}
                style={{
                  width: 22,
                  height: 22,
                  borderRadius: 2,
                  background: c,
                  border: draft.color === c ? '2px solid var(--text)' : '2px solid transparent',
                  cursor: 'pointer',
                }}
              />
            ))}
          </div>
        </div>
        <div className="field">
          <label>Базовая валюта</label>
          <div className="seg">
            {CCYS.map((c) => (
              <button
                key={c}
                type="button"
                className={draft.base_currency === c ? 'on' : ''}
                onClick={() => set({ base_currency: c })}
              >
                {c}
              </button>
            ))}
          </div>
          <span className="help">в ней считаются баланс, R и лимиты</span>
        </div>
        <div className="field">
          <label>Начальный депозит, {draft.base_currency}</label>
          <input
            inputMode="decimal"
            value={draft.initial_deposit}
            onChange={(e) => set({ initial_deposit: e.target.value })}
          />
        </div>
        <div className="field">
          <label>Статус</label>
          <select
            value={draft.status}
            onChange={(e) => set({ status: e.target.value as AccountStatus })}
          >
            {STATUSES.map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label>Описание</label>
          <input value={draft.description} onChange={(e) => set({ description: e.target.value })} />
        </div>
        <div className="span-4 sep" />
        {pctField('Макс. убыток за день', 'limit_day')}
        {pctField('Макс. убыток за неделю', 'limit_week')}
        {pctField('Макс. убыток за квартал', 'limit_quarter')}
        {pctField('«Близко к лимиту» от', 'near_ratio', 'доля израсходованного лимита')}
        <div className="span-4 sep" />
        <div className="span-4">
          <b>Правила проп-фирмы</b>{' '}
          <span className="small muted">
            — если счёт проповый; пустые поля не проверяются. Скопируйте со страницы фирмы.
          </span>
        </div>
        <div className="field">
          <label>Дневной убыток, % от старта</label>
          <div className="input-suffix">
            <input
              inputMode="decimal"
              value={draft.prop_daily_loss}
              onChange={(e) => set({ prop_daily_loss: e.target.value })}
              placeholder="напр. 5"
            />
            <span>%</span>
          </div>
          <span className="help">с риском открытых позиций до стопов</span>
        </div>
        <div className="field">
          <label>Макс. убыток, % от старта</label>
          <div className="input-suffix">
            <input
              inputMode="decimal"
              value={draft.prop_max_loss}
              onChange={(e) => set({ prop_max_loss: e.target.value })}
              placeholder="напр. 10"
            />
            <span>%</span>
          </div>
        </div>
        <div className="field">
          <label>Вид макс. убытка</label>
          <select
            value={draft.prop_max_loss_kind}
            onChange={(e) => set({ prop_max_loss_kind: e.target.value })}
          >
            <option value="static">от стартового баланса</option>
            <option value="trailing">плавающий за максимумом</option>
            <option value="trailing_lock">плавающий до уровня старта</option>
          </select>
        </div>
        <div className="field">
          <label>Цель по прибыли, %</label>
          <div className="input-suffix">
            <input
              inputMode="decimal"
              value={draft.prop_target}
              onChange={(e) => set({ prop_target: e.target.value })}
              placeholder="напр. 8"
            />
            <span>%</span>
          </div>
        </div>
        <div className="field">
          <label>Мин. торговых дней</label>
          <input
            inputMode="numeric"
            value={draft.prop_min_days}
            onChange={(e) => set({ prop_min_days: e.target.value })}
          />
        </div>
        <div className="field">
          <label>Часовой пояс дня фирмы</label>
          <input
            value={draft.prop_tz}
            onChange={(e) => set({ prop_tz: e.target.value })}
            placeholder="America/New_York"
          />
          <span className="help">пусто — время этого компьютера</span>
        </div>
        <div className="field">
          <label>День начинается в</label>
          <div className="input-suffix">
            <input
              inputMode="numeric"
              value={draft.prop_day_start}
              onChange={(e) => set({ prop_day_start: e.target.value })}
              placeholder="0"
            />
            <span>ч</span>
          </div>
          <span className="help">17 — «день» с 17:00 до 17:00</span>
        </div>
        <div className="span-4 sep" />
        {GRADES.map((g) => (
          <div className="field" key={g}>
            <label>Риск для оценки {g}</label>
            <div className="input-suffix">
              <input
                inputMode="decimal"
                value={draft.grade_risk[g]}
                onChange={(e) => set({ grade_risk: { ...draft.grade_risk, [g]: e.target.value } })}
              />
              <span>%</span>
            </div>
          </div>
        ))}
        <div className="span-4 sep" />
        {pctField(
          'Цель: доходность в неделю',
          'goal_week',
          `≈ ${pct((1 + num_(draft.goal_week) / 100) ** 52 - 1, 0)} годовых`,
        )}
        {pctField(
          'Цель: доходность в год',
          'goal_year',
          `≈ ${pct((1 + num_(draft.goal_year) / 100) ** (1 / 52) - 1, 2)} в неделю`,
        )}
        <div className="field span-2">
          <label>Личные финансы</label>
          <label className="row">
            <input
              type="checkbox"
              checked={draft.in_capital}
              onChange={(e) => set({ in_capital: e.target.checked })}
            />{' '}
            баланс счёта входит в капитал
          </label>
          <span className="help">
            снимите для проп-счёта: тогда выплаты — доход, оплата челленджа — расход
          </span>
        </div>
        {account && (
          <div className="field">
            <label>Архив</label>
            <label className="row">
              <input
                type="checkbox"
                checked={draft.archived}
                onChange={(e) => set({ archived: e.target.checked })}
              />{' '}
              скрыть из сводки
            </label>
          </div>
        )}
      </div>
      {err && (
        <div className="err-box" style={{ marginTop: 12 }}>
          {err}
        </div>
      )}
      <div className="row" style={{ marginTop: 16, justifyContent: 'flex-end' }}>
        <button className="btn" onClick={onClose}>
          Отмена
        </button>
        <button className="btn btn-primary" onClick={save}>
          Сохранить
        </button>
      </div>
    </Modal>
  )
}

export default function Portfolio() {
  const query = useQuery({
    queryKey: ['portfolio'],
    queryFn: () => api.get<PortfolioResp>('/api/portfolio'),
  })
  const [edit, setEdit] = useState<Account | 'new' | null>(null)
  const [flows, setFlows] = useState<Account | null>(null)
  const [searchParams, setSearchParams] = useSearchParams()
  const { setAccountId } = useApp()
  const nav = useNavigate()
  const queryClient = useQueryClient()
  const toast = useToast()
  useEffect(() => {
    if (searchParams.get('new')) {
      setEdit('new')
      setSearchParams({}, { replace: true })
    }
  }, [searchParams, setSearchParams])

  const remove = async (account: Account) => {
    if (!confirm(`Удалить счёт «${account.name}»?`)) return
    try {
      await api.del(`/api/accounts/${account.id}`)
      queryClient.invalidateQueries()
    } catch (err) {
      toast('error', (err as Error).message)
    }
  }

  const data = query.data
  return (
    <>
      <div className="page-head">
        <h1>Счета и портфель</h1>
        {data && (
          <span className="sub">
            курс USD/RUB {num(data.usd_rub, 4)} (
            {data.rate_source === 'cbr'
              ? `ЦБ РФ${data.rate_date ? ` на ${fmtDate(data.rate_date)}` : ''}`
              : 'по умолчанию'}
            ) · USDT = USD
          </span>
        )}
        <div className="actions">
          <button className="btn btn-primary" onClick={() => setEdit('new')}>
            <Plus size={15} /> Новый счёт
          </button>
        </div>
      </div>
      {data?.warning && (
        <div className="warn-box" style={{ marginBottom: 16 }}>
          {data.warning}
        </div>
      )}
      {!data ? (
        <Loading />
      ) : (
        <>
          <div className="stats-grid" style={{ marginBottom: 16 }}>
            {CCYS.map((c) => (
              <div key={c} className="stat big">
                <div className="label">Портфель в {c}</div>
                <div className="value">{money(data.totals[c], c)}</div>
                <div className={`foot ${data.totals_pnl[c] >= 0 ? 'pos' : 'neg'}`}>
                  P&L {money(data.totals_pnl[c], c, { sign: true })}
                </div>
              </div>
            ))}
          </div>
          {data.accounts.some((a) => a.prop && !a.archived) && (
            <div className="grid grid-3" style={{ marginBottom: 16 }}>
              {data.accounts
                .filter((a) => a.prop && !a.archived)
                .map((a) => (
                  <PropCard key={a.id} account={a} />
                ))}
            </div>
          )}
          <div className="card" style={{ padding: 0 }}>
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>Счёт</th>
                    <th>Валюта</th>
                    <th className="r">Сделок</th>
                    <th className="r">Начальный депозит</th>
                    <th className="r">Баланс</th>
                    <th className="r">P&L</th>
                    <th className="r">Доходность</th>
                    {CCYS.map((c) => (
                      <th key={c} className="r">
                        в {c}
                      </th>
                    ))}
                    <th className="r">WR</th>
                    <th className="r">Макс. просадка</th>
                    <th className="r">Выплаты</th>
                    <th>Лимиты д/н/к</th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {data.accounts.map((a) => (
                    <tr
                      key={a.id}
                      className="clickable"
                      style={{ opacity: a.archived ? 0.5 : 1 }}
                      onClick={() => {
                        setAccountId(a.id)
                        nav('/trading')
                      }}
                    >
                      <td>
                        <span className="row">
                          <i className="acc-dot" style={{ background: a.color ?? 'var(--s1)' }} />
                          <b>{a.name}</b>
                          {a.archived && (
                            <span className="badge">
                              <Archive size={11} /> архив
                            </span>
                          )}
                        </span>
                        <div className="small muted">
                          {[a.broker, ACCOUNT_STATUS_RU[a.status]].filter(Boolean).join(' · ')}
                          {a.open_trades ? ` · открытых: ${a.open_trades}` : ''}
                        </div>
                      </td>
                      <td>
                        <span className="badge">{a.base_currency}</span>
                      </td>
                      <td className="r num">{a.trades}</td>
                      <td className="r num">{money(a.initial_deposit, a.base_currency)}</td>
                      <td className="r num">
                        <b>{money(a.balance, a.base_currency)}</b>
                      </td>
                      <td className={`r num ${a.pnl >= 0 ? 'pos' : 'neg'}`}>
                        {money(a.pnl, a.base_currency, { sign: true })}
                      </td>
                      <td className={`r num ${a.return >= 0 ? 'pos' : 'neg'}`}>
                        {pct(a.return, 2, true)}
                      </td>
                      {CCYS.map((c) => (
                        <td key={c} className="r num muted">
                          {money(a.balance_in[c], c)}
                        </td>
                      ))}
                      <td className="r num">{pct(a.win_rate, 0)}</td>
                      <td className="r num neg">{pct(a.max_drawdown)}</td>
                      <td className="r num">
                        {a.payouts ? money(a.payouts, a.base_currency) : '—'}
                      </td>
                      <td className="small muted nowrap">
                        {pct(a.limit_day, 1)} / {pct(a.limit_week, 1)} / {pct(a.limit_quarter, 1)}
                      </td>
                      <td onClick={(e) => e.stopPropagation()}>
                        <div className="row">
                          <button
                            className="icon-btn"
                            onClick={() => setFlows(a)}
                            title="Пополнения, выводы, выплаты"
                          >
                            <ArrowLeftRight size={14} />
                          </button>
                          <button className="icon-btn" onClick={() => setEdit(a)} title="Изменить">
                            <Pencil size={14} />
                          </button>
                          <button className="icon-btn" onClick={() => remove(a)} title="Удалить">
                            <Trash2 size={14} />
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {data.accounts.length === 0 && (
              <div className="empty">
                Счетов нет — создайте первый или импортируйте Excel-журнал.
              </div>
            )}
          </div>
        </>
      )}
      {edit && (
        <AccountModal account={edit === 'new' ? undefined : edit} onClose={() => setEdit(null)} />
      )}
      {flows && <CashFlowsModal account={flows} onClose={() => setFlows(null)} />}
    </>
  )
}

const FLOW_KIND = {
  deposit: 'Пополнение',
  withdrawal: 'Вывод',
  payout: 'Выплата (проп)',
  correction: 'Корректировка',
} as const
const NEW_FLOW_KINDS = ['deposit', 'withdrawal', 'payout'] as const

function PropMeter({
  label,
  share,
  state,
  text,
}: {
  label: string
  share: number | null | undefined
  state: string
  text: string
}) {
  return (
    <div className="prop-row">
      <span>{label}</span>
      <span
        className={
          state === 'stop' ? 'neg' : state === 'near' ? 'warn' : state === 'done' ? 'pos' : ''
        }
      >
        {text}
      </span>
      <div className={`prop-bar ${state}`}>
        <span style={{ width: `${Math.max(0, Math.min(share ?? 0, 1)) * 100}%` }} />
      </div>
    </div>
  )
}

/** Где счёт стоит против правил проп-фирмы. */
export function PropCard({ account }: { account: Account }) {
  const prop = account.prop
  if (!prop) return null
  const currency = account.base_currency
  return (
    <div className="card">
      <div className="card-head">
        <h3>{account.name}</h3>
        <span className="hint">правила проп-фирмы · баланс {money(prop.balance, currency)}</span>
      </div>
      {prop.daily && (
        <PropMeter
          label={`Дневной убыток (${prop.daily.tz}, с ${prop.daily.day_start}:00)`}
          share={prop.daily.share}
          state={prop.daily.state}
          text={`${money(prop.daily.used, currency)} из ${money(prop.daily.limit, currency)} · осталось ${money(prop.daily.left, currency)}`}
        />
      )}
      {prop.max_loss && (
        <PropMeter
          label={`Макс. убыток · ${{ static: 'от старта', trailing: 'плавающий', trailing_lock: 'плавающий до старта' }[prop.max_loss.kind]}`}
          share={prop.max_loss.share}
          state={prop.max_loss.state}
          text={`до дна ${money(prop.max_loss.room, currency)} · у стопов ${money(prop.max_loss.room_at_stops, currency)} · дно ${money(prop.max_loss.floor, currency)}`}
        />
      )}
      {prop.target && (
        <PropMeter
          label="Цель по прибыли"
          share={prop.target.share}
          state={prop.target.state}
          text={`${money(prop.target.made, currency, { sign: true })} из ${money(prop.target.amount, currency)}`}
        />
      )}
      {prop.days && (
        <PropMeter
          label="Торговых дней"
          share={prop.days.done / prop.days.min}
          state={prop.days.state}
          text={`${prop.days.done} из ${prop.days.min}`}
        />
      )}
    </div>
  )
}

/** Движения средств (Payouts в Notion): меняют баланс и базу риска, но не считаются просадкой. */
function CashFlowsModal({ account, onClose }: { account: Account; onClose: () => void }) {
  const queryClient = useQueryClient()
  const toast = useToast()
  const query = useQuery({
    queryKey: ['cashflows', account.id],
    queryFn: () => api.get<CashFlow[]>(`/api/accounts/${account.id}/cashflows`),
  })
  const [form, setForm] = useState({
    at: toLocalInput(new Date()),
    kind: 'payout' as CashFlow['kind'],
    amount: '',
    comment: '',
  })
  const add = async () => {
    try {
      await api.post(`/api/accounts/${account.id}/cashflows`, {
        at: `${form.at}:00`,
        kind: form.kind,
        amount: Number(form.amount.replace(',', '.')),
        comment: form.comment || null,
      })
      setForm({ ...form, amount: '', comment: '' })
      queryClient.invalidateQueries()
    } catch (err) {
      toast('error', (err as Error).message)
    }
  }
  const del = async (flow: CashFlow) => {
    if (!confirm('Удалить операцию?')) return
    await api.del(`/api/cashflows/${flow.id}`)
    queryClient.invalidateQueries()
  }
  const total = (query.data ?? []).reduce((a, f) => a + f.amount, 0)
  const [real, setReal] = useState('')
  const reconcile = async () => {
    try {
      const result = await api.post<{ diff: number }>(`/api/accounts/${account.id}/reconcile`, {
        balance: Number(real.replace(/\s/g, '').replace(',', '.')),
        comment: 'Сверка с брокером',
      })
      toast(
        result.diff ? 'ok' : 'warn',
        result.diff
          ? `Записана корректировка ${money(result.diff, account.base_currency, { sign: true })}`
          : 'Баланс совпадает — корректировка не нужна',
      )
      setReal('')
      queryClient.invalidateQueries()
    } catch (error) {
      toast('error', (error as Error).message)
    }
  }
  return (
    <Modal title={`Движения средств — ${account.name}`} onClose={onClose} wide>
      <div className="form-grid" style={{ marginBottom: 12 }}>
        <div className="field">
          <label>Дата</label>
          <input
            type="datetime-local"
            value={form.at}
            onChange={(e) => setForm({ ...form, at: e.target.value })}
          />
        </div>
        <div className="field">
          <label>Тип</label>
          <select
            value={form.kind}
            onChange={(e) => setForm({ ...form, kind: e.target.value as CashFlow['kind'] })}
          >
            {NEW_FLOW_KINDS.map((k) => (
              <option key={k} value={k}>
                {FLOW_KIND[k]}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label>Сумма, {account.base_currency}</label>
          <input
            inputMode="decimal"
            value={form.amount}
            onChange={(e) => setForm({ ...form, amount: e.target.value })}
          />
        </div>
        <div className="field">
          <label>Комментарий</label>
          <input
            value={form.comment}
            onChange={(e) => setForm({ ...form, comment: e.target.value })}
          />
        </div>
      </div>
      <div className="row" style={{ marginBottom: 12 }}>
        <button
          className="btn btn-primary"
          onClick={add}
          disabled={!Number(form.amount.replace(',', '.'))}
        >
          <Plus size={15} /> Добавить
        </button>
        <span className="small muted">
          Пополнения увеличивают, выводы и выплаты уменьшают баланс и базу для риска %. Просадкой не
          считаются.
        </span>
      </div>
      <div className="row" style={{ marginBottom: 12 }}>
        <span className="small">Баланс у брокера:</span>
        <input
          inputMode="decimal"
          style={{ width: 160 }}
          value={real}
          onChange={(e) => setReal(e.target.value)}
          placeholder={String(Math.round(account.balance * 100) / 100)}
        />
        <button className="btn btn-sm" onClick={reconcile} disabled={!real.trim()}>
          Сверить
        </button>
        <span className="small muted">
          разница запишется корректировкой с комментарием — история сделок не меняется
        </span>
      </div>
      {(query.data ?? []).length === 0 ? (
        <div className="muted">Операций пока нет</div>
      ) : (
        <table className="table">
          <thead>
            <tr>
              <th>Дата</th>
              <th>Тип</th>
              <th className="r">Сумма</th>
              <th>Комментарий</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {query.data!.map((f) => (
              <tr key={f.id}>
                <td className="nowrap">{fmtDateTime(f.at)}</td>
                <td>{FLOW_KIND[f.kind]}</td>
                <td className={`r num ${f.amount >= 0 ? 'pos' : 'neg'}`}>
                  {money(f.amount, account.base_currency, { sign: true })}
                </td>
                <td className="small">
                  {f.comment}
                  {f.fin_operation_id && (
                    <span className="badge badge-blue" style={{ marginLeft: 6 }}>
                      из «Финансов»
                    </span>
                  )}
                </td>
                <td className="r">
                  {f.fin_operation_id ? (
                    <Link
                      to="/fin/operations"
                      className="small"
                      title="Создано операцией в разделе «Финансы» — меняется там"
                    >
                      в операциях
                    </Link>
                  ) : (
                    <button className="icon-btn" onClick={() => del(f)} title="Удалить">
                      <Trash2 size={13} />
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr>
              <td colSpan={2}>
                <b>Итого</b>
              </td>
              <td className={`r num ${total >= 0 ? 'pos' : 'neg'}`}>
                <b>{money(total, account.base_currency, { sign: true })}</b>
              </td>
              <td colSpan={2} />
            </tr>
          </tfoot>
        </table>
      )}
    </Modal>
  )
}
