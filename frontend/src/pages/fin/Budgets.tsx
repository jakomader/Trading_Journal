import { useQuery } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { ChevronLeft, ChevronRight } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api } from '../../api'
import { Loading, Stat } from '../../components/ui'
import { parseNum, useCategories, useRefreshFin } from '../../finStore'
import type { BudgetRow, BudgetsResp } from '../../finTypes'
import { money, pct } from '../../format'
import { useToast } from '../../store'

/** Поле бюджета: сохраняется по Enter / уходу фокуса; пусто - удалить. */
function BudgetInput({
  value,
  onSave,
}: {
  value: number | null
  onSave: (v: number | null) => void
}) {
  const [text, setText] = useState(value === null ? '' : String(value))
  useEffect(() => setText(value === null ? '' : String(value)), [value])
  const commit = () => {
    const parsed = text.trim() === '' ? null : parseNum(text)
    if (parsed !== value && (parsed === null || !Number.isNaN(parsed))) onSave(parsed)
  }
  return (
    <input
      className="inline-num"
      inputMode="decimal"
      value={text}
      placeholder="—"
      onChange={(e) => setText(e.target.value)}
      onBlur={commit}
      onKeyDown={(e) => e.key === 'Enter' && (e.target as HTMLInputElement).blur()}
    />
  )
}

export default function Budgets() {
  const [month, setMonth] = useState(dayjs().startOf('month'))
  const [scope, setScope] = useState<'all' | 'month'>('all')
  const cats = useCategories().data ?? []
  const refresh = useRefreshFin()
  const toast = useToast()
  const query = useQuery({
    queryKey: ['fin', 'budgets', month.format('YYYY-MM')],
    queryFn: () => api.get<BudgetsResp>('/api/fin/budgets', { month: month.format('YYYY-MM-DD') }),
  })
  const data = query.data
  const byName = new Map((data?.items ?? []).map((r) => [r.category, r]))
  const rows: (BudgetRow & { id: number | null })[] = [
    ...cats
      .filter((c) => c.kind === 'expense' && !c.archived)
      .map((c) => ({
        ...(byName.get(c.name) ?? {
          category: c.name,
          category_id: c.id,
          budget: null,
          spent: 0,
          remaining: null,
          used: null,
          status: null,
        }),
        id: c.id,
      })),
    ...(data?.items ?? [])
      .filter(
        (r) => !cats.some((c) => c.kind === 'expense' && !c.archived && c.name === r.category),
      )
      .map((r) => ({ ...r, id: r.category_id })),
  ].sort((a, b) => (b.budget ?? -1) - (a.budget ?? -1) || b.spent - a.spent)
  const save = async (category_id: number, amount: number | null) => {
    try {
      await api.put('/api/fin/budgets', {
        category_id,
        amount,
        month: scope === 'month' ? month.format('YYYY-MM-DD') : null,
      })
      refresh()
    } catch (err) {
      toast('error', (err as Error).message)
    }
  }
  const over = rows.filter((r) => r.status === 'over').length
  const isCurrent = month.isSame(dayjs(), 'month')
  const elapsed = isCurrent ? dayjs().date() / month.daysInMonth() : 1
  return (
    <>
      <div className="page-head">
        <h1>Бюджеты</h1>
        <div className="row">
          <button
            className="icon-btn"
            onClick={() => setMonth(month.subtract(1, 'month'))}
            aria-label="Предыдущий месяц"
          >
            <ChevronLeft size={16} />
          </button>
          <b style={{ minWidth: 130, textAlign: 'center' }}>
            {data?.label ?? month.format('MMMM YYYY')}
          </b>
          <button
            className="icon-btn"
            onClick={() => setMonth(month.add(1, 'month'))}
            aria-label="Следующий месяц"
          >
            <ChevronRight size={16} />
          </button>
        </div>
        <div className="actions">
          <div className="seg" title="Куда сохраняются изменения бюджета">
            <button className={scope === 'all' ? 'on' : ''} onClick={() => setScope('all')}>
              Каждый месяц
            </button>
            <button className={scope === 'month' ? 'on' : ''} onClick={() => setScope('month')}>
              Только {month.format('MMMM')}
            </button>
          </div>
        </div>
      </div>
      {!data ? (
        <Loading />
      ) : (
        <>
          <div className="stats-grid" style={{ marginBottom: 16 }}>
            <Stat big label="Бюджет месяца" value={money(data.budget_total)} />
            <Stat
              big
              label="Потрачено"
              value={money(data.spent_total)}
              foot={
                data.budget_total
                  ? `${pct(data.spent_total / data.budget_total, 0)} бюджета${isCurrent ? ` · прошло ${pct(elapsed, 0)} месяца` : ''}`
                  : undefined
              }
            />
            <Stat
              big
              label="Осталось"
              value={money(data.budget_total - data.spent_total)}
              cls={data.budget_total - data.spent_total >= 0 ? 'pos' : 'neg'}
            />
            <Stat
              big
              label="Превышено категорий"
              value={over}
              cls={over ? 'neg' : ''}
              foot={`«близко» от ${pct(data.near, 0)}`}
            />
          </div>
          <div className="card" style={{ padding: 0 }}>
            <table className="table">
              <thead>
                <tr>
                  <th>Категория</th>
                  <th className="r">Бюджет, ₽</th>
                  <th style={{ width: '28%' }}>Использовано</th>
                  <th className="r">Потрачено</th>
                  <th className="r">Осталось</th>
                  <th className="r">Прошлый месяц</th>
                  <th className="r">Среднее за 3 мес.</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.category}>
                    <td>
                      <b>{r.category}</b>
                      {r.custom && (
                        <span className="badge badge-blue" style={{ marginLeft: 6 }}>
                          на этот месяц
                        </span>
                      )}
                    </td>
                    <td className="r">
                      {r.id ? (
                        <BudgetInput value={r.budget} onSave={(v) => save(r.id!, v)} />
                      ) : (
                        money(r.budget)
                      )}
                    </td>
                    <td>
                      {r.budget !== null ? (
                        <div className="row">
                          <div
                            className="progress"
                            style={{ flex: 1, height: 8, position: 'relative' }}
                          >
                            <span
                              style={{
                                width: `${Math.min((r.used ?? 0) * 100, 100)}%`,
                                background:
                                  r.status === 'over'
                                    ? 'var(--neg)'
                                    : r.status === 'near'
                                      ? 'var(--warn)'
                                      : undefined,
                              }}
                            />
                          </div>
                          <span
                            className={`small num ${r.status === 'over' ? 'neg' : ''}`}
                            style={{ width: 44, textAlign: 'right' }}
                          >
                            {pct(r.used, 0)}
                          </span>
                        </div>
                      ) : (
                        <span className="muted small">без бюджета</span>
                      )}
                    </td>
                    <td className="r num">{money(r.spent)}</td>
                    <td className={`r num ${r.remaining !== null && r.remaining < 0 ? 'neg' : ''}`}>
                      {r.remaining === null ? '—' : money(r.remaining)}
                    </td>
                    <td className="r num muted">{r.prev ? money(r.prev) : '—'}</td>
                    <td className="r num muted">{r.avg3 ? money(r.avg3) : '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="small muted" style={{ marginTop: 10 }}>
            Бюджет «каждый месяц» действует для всех месяцев; «только этот месяц» переопределяет его
            для выбранного месяца. Пустое значение удаляет бюджет. Категории настраиваются в разделе
            «Настройки финансов».
          </p>
        </>
      )}
    </>
  )
}
