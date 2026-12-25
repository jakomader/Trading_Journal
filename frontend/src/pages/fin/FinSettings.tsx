import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Archive, ArchiveRestore, Plus, Trash2 } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api } from '../../api'
import { Loading } from '../../components/ui'
import { parseNum, PERIOD_RU, useCategories, useRefreshFin } from '../../finStore'
import type { FinCategory, PeriodKind } from '../../finTypes'
import { useToast } from '../../store'

function CategoryList({ kind, items }: { kind: 'income' | 'expense'; items: FinCategory[] }) {
  const [name, setName] = useState('')
  const refresh = useRefreshFin()
  const toast = useToast()
  const call = async (action: () => Promise<unknown>) => {
    try {
      await action()
      refresh()
    } catch (err) {
      toast('error', (err as Error).message)
    }
  }
  const put = (c: FinCategory, patch: Partial<FinCategory>) =>
    call(() =>
      api.put(`/api/fin/categories/${c.id}`, {
        kind: c.kind,
        name: c.name,
        color: c.color,
        position: c.position,
        archived: c.archived,
        ...patch,
      }),
    )
  const add = () =>
    call(async () => {
      await api.post('/api/fin/categories', { kind, name: name.trim() })
      setName('')
    })
  return (
    <div className="card">
      <div className="card-head">
        <h3>{kind === 'income' ? 'Категории доходов' : 'Категории расходов'}</h3>
        <span className="hint">{items.length}</span>
      </div>
      <div className="stack" style={{ gap: 6 }}>
        {items.map((c) => (
          <div key={c.id} className="row" style={{ opacity: c.archived ? 0.5 : 1 }}>
            <input
              defaultValue={c.name}
              onBlur={(e) =>
                e.target.value.trim() &&
                e.target.value !== c.name &&
                put(c, { name: e.target.value.trim() })
              }
              onKeyDown={(e) => e.key === 'Enter' && (e.target as HTMLInputElement).blur()}
            />
            <span className="small muted nowrap" style={{ width: 70, textAlign: 'right' }}>
              {c.operations} опер.
            </span>
            <button
              className="icon-btn"
              title={c.archived ? 'Вернуть из архива' : 'В архив'}
              onClick={() => put(c, { archived: !c.archived })}
            >
              {c.archived ? <ArchiveRestore size={14} /> : <Archive size={14} />}
            </button>
            <button
              className="icon-btn"
              title="Удалить"
              disabled={c.operations > 0}
              onClick={() =>
                confirm(`Удалить «${c.name}»?`) &&
                call(() => api.del(`/api/fin/categories/${c.id}`))
              }
            >
              <Trash2 size={14} />
            </button>
          </div>
        ))}
        <div className="row" style={{ marginTop: 6 }}>
          <input
            placeholder="Новая категория"
            value={name}
            onChange={(e) => setName(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && name.trim() && add()}
          />
          <button className="btn" onClick={add} disabled={!name.trim()}>
            <Plus size={14} /> Добавить
          </button>
        </div>
      </div>
    </div>
  )
}

export default function FinSettings() {
  const cats = useCategories()
  const settings = useQuery({
    queryKey: ['settings'],
    queryFn: () => api.get<Record<string, unknown>>('/api/settings'),
  })
  const queryClient = useQueryClient()
  const toast = useToast()
  const [goals, setGoals] = useState<Record<string, string>>({})
  useEffect(() => {
    const values = settings.data
    if (!values) return
    setGoals({
      ...Object.fromEntries(
        (['week', 'month', 'quarter', 'year'] as PeriodKind[]).map((k) => [
          `fin_goal_${k}`,
          String(values[`fin_goal_${k}`] ?? ''),
        ]),
      ),
      fin_budget_near: String(Math.round(Number(values.fin_budget_near ?? 0.75) * 100)),
    })
  }, [settings.data])
  const save = async () => {
    try {
      const body: Record<string, number> = {}
      for (const [k, v] of Object.entries(goals))
        body[k] = k === 'fin_budget_near' ? parseNum(v) / 100 : parseNum(v)
      await api.put('/api/settings', body)
      queryClient.invalidateQueries()
      toast('ok', 'Сохранено')
    } catch (err) {
      toast('error', (err as Error).message)
    }
  }
  const list = cats.data ?? []
  return (
    <>
      <div className="page-head">
        <h1>Настройки финансов</h1>
        <span className="sub">категории, цели сбережений по умолчанию, бюджеты</span>
      </div>
      <div className="card" style={{ marginBottom: 16 }}>
        <div className="card-head">
          <h3>Цели сбережений по умолчанию</h3>
          <span className="hint">как лист «Цели» книги — для периодов без своей цели</span>
        </div>
        <div className="form-grid" style={{ gridTemplateColumns: 'repeat(5, minmax(0, 1fr))' }}>
          {(['week', 'month', 'quarter', 'year'] as PeriodKind[]).map((k) => (
            <div key={k} className="field">
              <label>{PERIOD_RU[k]}, ₽</label>
              <input
                inputMode="decimal"
                value={goals[`fin_goal_${k}`] ?? ''}
                onChange={(e) => setGoals({ ...goals, [`fin_goal_${k}`]: e.target.value })}
              />
            </div>
          ))}
          <div className="field">
            <label>Бюджет «близко» от</label>
            <div className="input-suffix">
              <input
                inputMode="decimal"
                value={goals.fin_budget_near ?? ''}
                onChange={(e) => setGoals({ ...goals, fin_budget_near: e.target.value })}
              />
              <span>%</span>
            </div>
          </div>
        </div>
        <div className="row" style={{ marginTop: 12 }}>
          <button className="btn btn-primary" onClick={save}>
            Сохранить
          </button>
        </div>
      </div>
      {cats.isLoading ? (
        <Loading />
      ) : (
        <div className="grid grid-2">
          <CategoryList kind="income" items={list.filter((c) => c.kind === 'income')} />
          <CategoryList kind="expense" items={list.filter((c) => c.kind === 'expense')} />
        </div>
      )}
    </>
  )
}
