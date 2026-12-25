import { useQuery } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { Pencil, Play, Plus, SkipForward, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { api } from '../../api'
import { Empty, Loading, Modal, Stat } from '../../components/ui'
import {
  OP_KIND_RU,
  parseNum,
  UNIT_RU,
  useCategories,
  useRefreshFin,
  useWallets,
} from '../../finStore'
import type { Recurring, RepeatUnit } from '../../finTypes'
import { fmtDate, money } from '../../format'
import { useToast } from '../../store'

type Kind = Recurring['kind']

function RecurringModal({ item, onClose }: { item?: Recurring; onClose: () => void }) {
  const wallets = (useWallets().data ?? []).filter((w) => !w.archived)
  const cats = useCategories().data ?? []
  const refresh = useRefreshFin()
  const [draft, setDraft] = useState({
    name: item?.name ?? '',
    kind: (item?.kind ?? 'expense') as Kind,
    amount: item ? String(item.amount) : '',
    wallet_id: String(item?.wallet_id ?? wallets[0]?.id ?? ''),
    to_wallet_id: String(item?.to_wallet_id ?? ''),
    category_id: String(item?.category_id ?? ''),
    every: String(item?.every ?? 1),
    unit: (item?.unit ?? 'month') as RepeatUnit,
    next_date: item?.next_date ?? dayjs().format('YYYY-MM-DD'),
    end_date: item?.end_date ?? '',
    auto_create: item?.auto_create ?? false,
    active: item?.active ?? true,
    comment: item?.comment ?? '',
  })
  const [err, setErr] = useState('')
  const set = (p: Partial<typeof draft>) => setDraft((x) => ({ ...x, ...p }))
  const save = async () => {
    const body = {
      ...draft,
      amount: parseNum(draft.amount),
      every: Number(draft.every) || 1,
      wallet_id: draft.wallet_id ? Number(draft.wallet_id) : null,
      to_wallet_id:
        draft.kind === 'transfer' && draft.to_wallet_id ? Number(draft.to_wallet_id) : null,
      category_id:
        draft.kind !== 'transfer' && draft.category_id ? Number(draft.category_id) : null,
      end_date: draft.end_date || null,
      comment: draft.comment || null,
    }
    try {
      if (item) await api.put(`/api/fin/recurring/${item.id}`, body)
      else await api.post('/api/fin/recurring', body)
      refresh()
      onClose()
    } catch (error) {
      setErr((error as Error).message)
    }
  }
  return (
    <Modal title={item ? item.name : 'Новый регулярный платёж'} onClose={onClose} wide>
      <div className="seg" style={{ marginBottom: 14 }}>
        {(['expense', 'income', 'transfer'] as Kind[]).map((k) => (
          <button
            key={k}
            className={draft.kind === k ? 'on' : ''}
            onClick={() => set({ kind: k, category_id: '' })}
          >
            {OP_KIND_RU[k]}
          </button>
        ))}
      </div>
      <div className="form-grid">
        <div className="field span-2">
          <label>Название</label>
          <input
            autoFocus
            value={draft.name}
            onChange={(e) => set({ name: e.target.value })}
            placeholder="Аренда, подписка, зарплата…"
          />
        </div>
        <div className="field">
          <label>Сумма</label>
          <input
            inputMode="decimal"
            value={draft.amount}
            onChange={(e) => set({ amount: e.target.value })}
          />
        </div>
        <div className="field">
          <label>{draft.kind === 'transfer' ? 'Откуда' : 'Кошелёк'}</label>
          <select value={draft.wallet_id} onChange={(e) => set({ wallet_id: e.target.value })}>
            {wallets.map((w) => (
              <option key={w.id} value={w.id}>
                {w.name} · {w.currency}
              </option>
            ))}
          </select>
        </div>
        {draft.kind === 'transfer' ? (
          <div className="field">
            <label>Куда</label>
            <select
              value={draft.to_wallet_id}
              onChange={(e) => set({ to_wallet_id: e.target.value })}
            >
              <option value="">—</option>
              {wallets.map((w) => (
                <option key={w.id} value={w.id}>
                  {w.name} · {w.currency}
                </option>
              ))}
            </select>
          </div>
        ) : (
          <div className="field">
            <label>Категория</label>
            <select
              value={draft.category_id}
              onChange={(e) => set({ category_id: e.target.value })}
            >
              <option value="">Прочее</option>
              {cats
                .filter((c) => c.kind === draft.kind && !c.archived)
                .map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
            </select>
          </div>
        )}
        <div className="field">
          <label>Каждые</label>
          <div className="row">
            <input
              inputMode="numeric"
              style={{ width: 70 }}
              value={draft.every}
              onChange={(e) => set({ every: e.target.value })}
            />
            <select
              value={draft.unit}
              onChange={(e) => set({ unit: e.target.value as RepeatUnit })}
            >
              {Object.entries(UNIT_RU).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </select>
          </div>
        </div>
        <div className="field">
          <label>Следующая дата</label>
          <input
            type="date"
            value={draft.next_date}
            onChange={(e) => set({ next_date: e.target.value })}
          />
        </div>
        <div className="field">
          <label>До (необязательно)</label>
          <input
            type="date"
            value={draft.end_date}
            onChange={(e) => set({ end_date: e.target.value })}
          />
        </div>
        <div className="field span-2">
          <label>Комментарий</label>
          <input value={draft.comment} onChange={(e) => set({ comment: e.target.value })} />
        </div>
        <label className="row small span-2">
          <input
            type="checkbox"
            checked={draft.auto_create}
            onChange={(e) => set({ auto_create: e.target.checked })}
          />
          Проводить автоматически в дату платежа
        </label>
        {item && (
          <label className="row small span-2">
            <input
              type="checkbox"
              checked={draft.active}
              onChange={(e) => set({ active: e.target.checked })}
            />{' '}
            Активен
          </label>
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
        <button
          className="btn btn-primary"
          onClick={save}
          disabled={!draft.name.trim() || !parseNum(draft.amount)}
        >
          Сохранить
        </button>
      </div>
    </Modal>
  )
}

export default function RecurringPage() {
  const query = useQuery({
    queryKey: ['fin', 'recurring'],
    queryFn: () => api.get<Recurring[]>('/api/fin/recurring'),
  })
  const [edit, setEdit] = useState<Recurring | 'new' | null>(null)
  const refresh = useRefreshFin()
  const toast = useToast()
  const act = async (item: Recurring, what: 'run' | 'skip') => {
    let params: Record<string, number> | undefined
    if (what === 'run') {
      const answer = prompt(`Сумма платежа «${item.name}»`, String(item.amount))
      if (answer === null) return
      params = { amount: parseNum(answer) }
    }
    try {
      await api.post(`/api/fin/recurring/${item.id}/${what}`, undefined, params)
      refresh()
      toast('ok', what === 'run' ? 'Платёж проведён' : 'Платёж пропущен')
    } catch (err) {
      toast('error', (err as Error).message)
    }
  }
  const remove = async (payment: Recurring) => {
    if (!confirm(`Удалить «${payment.name}»? Проведённые операции останутся.`)) return
    await api.del(`/api/fin/recurring/${payment.id}`)
    refresh()
  }
  const items = query.data ?? []
  const active = items.filter((r) => r.active)
  const monthlyOut = active.filter((r) => r.kind === 'expense').reduce((a, r) => a + r.monthly, 0)
  const monthlyIn = active.filter((r) => r.kind === 'income').reduce((a, r) => a + r.monthly, 0)
  return (
    <>
      <div className="page-head">
        <h1>Регулярные платежи</h1>
        <span className="sub">подписки, аренда, кредиты, зарплата</span>
        <div className="actions">
          <button className="btn btn-primary" onClick={() => setEdit('new')}>
            <Plus size={15} /> Платёж
          </button>
        </div>
      </div>
      {query.isLoading ? (
        <Loading />
      ) : items.length === 0 ? (
        <Empty>Регулярных платежей нет — добавьте аренду, подписки или зарплату.</Empty>
      ) : (
        <>
          <div className="stats-grid" style={{ marginBottom: 16 }}>
            <Stat
              big
              label="Обязательные расходы в месяц"
              value={money(monthlyOut)}
              foot="в пересчёте на месяц"
            />
            <Stat big label="Регулярные доходы в месяц" value={money(monthlyIn)} cls="pos" />
            <Stat
              big
              label="Просрочено"
              value={active.filter((r) => r.overdue).length}
              cls={active.some((r) => r.overdue) ? 'neg' : ''}
            />
          </div>
          <div className="card" style={{ padding: 0 }}>
            <table className="table">
              <thead>
                <tr>
                  <th>Платёж</th>
                  <th>Периодичность</th>
                  <th>Следующая дата</th>
                  <th>Кошелёк</th>
                  <th>Категория</th>
                  <th className="r">Сумма</th>
                  <th className="r">В месяц</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {items.map((r) => (
                  <tr key={r.id} style={{ opacity: r.active ? 1 : 0.5 }}>
                    <td>
                      <b>{r.name}</b> <span className="badge">{OP_KIND_RU[r.kind]}</span>
                      {r.auto_create && (
                        <span className="badge badge-blue" style={{ marginLeft: 4 }}>
                          авто
                        </span>
                      )}
                      {r.comment && <div className="small muted">{r.comment}</div>}
                    </td>
                    <td className="small">
                      каждые {r.every} {UNIT_RU[r.unit]}
                      {r.end_date ? ` · до ${fmtDate(r.end_date)}` : ''}
                    </td>
                    <td>
                      {r.active ? (
                        <span
                          className={`badge ${r.overdue ? 'badge-neg' : r.days_left <= 3 ? 'badge-warn' : ''}`}
                        >
                          {fmtDate(r.next_date)}
                          {r.overdue
                            ? ' · просрочен'
                            : r.days_left === 0
                              ? ' · сегодня'
                              : ` · через ${r.days_left} дн.`}
                        </span>
                      ) : (
                        <span className="muted small">не активен</span>
                      )}
                    </td>
                    <td className="small">
                      {r.wallet?.name}
                      {r.to_wallet ? ` → ${r.to_wallet.name}` : ''}
                    </td>
                    <td className="small">
                      {r.category?.name ?? (r.kind === 'transfer' ? '' : 'Прочее')}
                    </td>
                    <td className={`r op-amt ${r.kind === 'income' ? 'pos' : ''}`}>
                      {money(r.amount, r.currency)}
                    </td>
                    <td className="r num muted">{money(r.monthly, r.currency)}</td>
                    <td className="r nowrap">
                      {r.active && (
                        <>
                          <button
                            className="icon-btn"
                            title="Провести сейчас"
                            onClick={() => act(r, 'run')}
                          >
                            <Play size={13} />
                          </button>
                          <button
                            className="icon-btn"
                            title="Пропустить"
                            onClick={() => act(r, 'skip')}
                          >
                            <SkipForward size={13} />
                          </button>
                        </>
                      )}
                      <button className="icon-btn" title="Изменить" onClick={() => setEdit(r)}>
                        <Pencil size={13} />
                      </button>
                      <button className="icon-btn" title="Удалить" onClick={() => remove(r)}>
                        <Trash2 size={13} />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
      {edit && (
        <RecurringModal item={edit === 'new' ? undefined : edit} onClose={() => setEdit(null)} />
      )}
    </>
  )
}
