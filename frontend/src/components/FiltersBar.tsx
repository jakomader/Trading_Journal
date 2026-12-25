import { useQuery } from '@tanstack/react-query'
import { SlidersHorizontal, X } from 'lucide-react'
import { useState } from 'react'
import dayjs from 'dayjs'
import '../format'
import { api } from '../api'
import { EMPTY_FILTERS, filtersActive, useApp, useAccounts, useAttrs, type Filters } from '../store'
import type { DictItem, Instrument } from '../types'
import { MultiSelect } from './ui'

const PRESETS: { label: string; from: () => string; to?: () => string }[] = [
  // локаль ru: неделя начинается с понедельника
  { label: 'Неделя', from: () => dayjs().startOf('week').format('YYYY-MM-DD') },
  { label: 'Месяц', from: () => dayjs().startOf('month').format('YYYY-MM-DD') },
  {
    label: 'Квартал',
    from: () =>
      dayjs()
        .month(Math.floor(dayjs().month() / 3) * 3)
        .startOf('month')
        .format('YYYY-MM-DD'),
  },
  { label: 'Год', from: () => dayjs().startOf('year').format('YYYY-MM-DD') },
  { label: '90 дней', from: () => dayjs().subtract(90, 'day').format('YYYY-MM-DD') },
]

const OUTCOMES: Record<string, string> = {
  win: 'Прибыль',
  loss: 'Убыток',
  be: 'БУ',
  open: 'Открытые',
  missed: 'Пропущенные',
}

/** Фильтры страницы: период всегда на виду, остальное - по кнопке; выбранное показано плашками. */
export default function FiltersBar() {
  const { filters, setFilters } = useApp()
  const [open, setOpen] = useState(false)
  const instruments = useQuery({
    queryKey: ['instruments'],
    queryFn: () => api.get<Instrument[]>('/api/instruments'),
  })
  const setups = useQuery({
    queryKey: ['setups'],
    queryFn: () => api.get<DictItem[]>('/api/setups'),
  })
  const tags = useQuery({ queryKey: ['tags'], queryFn: () => api.get<DictItem[]>('/api/tags') })
  const attrs = useAttrs()
  const accounts = useAccounts()
  const multiAccount = (accounts.data ?? []).filter((a) => !a.archived).length > 1
  const set = (patch: Partial<Filters>) => setFilters({ ...filters, ...patch })

  // Сколько условий выбрано, кроме периода: период виден в строке всегда
  const chosen: { text: string; clear: Partial<Filters> }[] = [
    ...(
      [
        'instruments',
        'setups',
        'grades',
        'currencies',
        'timeframes',
        'styles',
        'executions',
      ] as const
    )
      .filter((k) => filters[k].length)
      .map((k) => ({ text: filters[k].join(', '), clear: { [k]: [] } as Partial<Filters> })),
    ...(filters.directions.length
      ? [
          {
            text: filters.directions.map((d) => (d === 'long' ? 'Лонг' : 'Шорт')).join(', '),
            clear: { directions: [] },
          },
        ]
      : []),
    ...(filters.tags.length
      ? [{ text: filters.tags.map((x) => `#${x}`).join(', '), clear: { tags: [] } }]
      : []),
    ...(filters.outcome
      ? [{ text: OUTCOMES[filters.outcome] ?? filters.outcome, clear: { outcome: '' } }]
      : []),
    ...(filters.plan
      ? [{ text: filters.plan === 'yes' ? 'План соблюдён' : 'План нарушен', clear: { plan: '' } }]
      : []),
    ...(filters.last ? [{ text: `Последние ${filters.last}`, clear: { last: '' } }] : []),
    ...(filters.copies ? [{ text: 'Без копий', clear: { copies: '' } }] : []),
  ]
  const allTime = !filters.date_from && !filters.date_to
  const custom =
    !allTime && !PRESETS.some((p) => filters.date_from === p.from() && !filters.date_to)

  return (
    <div className="filters-wrap" aria-label="Фильтры">
      <div className="filters">
        <div className="seg">
          <button
            className={allTime ? 'on' : ''}
            onClick={() => set({ date_from: '', date_to: '' })}
          >
            Всё время
          </button>
          {PRESETS.map((p) => {
            const from = p.from()
            const on = filters.date_from === from && !filters.date_to
            return (
              <button
                key={p.label}
                className={on ? 'on' : ''}
                onClick={() => set({ date_from: from, date_to: '' })}
              >
                {p.label}
              </button>
            )
          })}
        </div>
        <button
          className={`btn btn-sm ${open ? 'active' : ''}`}
          onClick={() => setOpen((o) => !o)}
          aria-expanded={open}
        >
          <SlidersHorizontal size={15} /> Фильтры{chosen.length ? ` · ${chosen.length}` : ''}
        </button>
        {custom && (
          <Picked
            text={`${filters.date_from ? dayjs(filters.date_from).format('DD.MM.YYYY') : '…'} — ${filters.date_to ? dayjs(filters.date_to).format('DD.MM.YYYY') : 'сегодня'}`}
            onClear={() => set({ date_from: '', date_to: '' })}
          />
        )}
        {chosen.map((c) => (
          <Picked key={c.text} text={c.text} onClear={() => set(c.clear)} />
        ))}
        {filtersActive(filters) && (
          <button className="btn btn-sm btn-ghost" onClick={() => setFilters(EMPTY_FILTERS)}>
            Сбросить всё
          </button>
        )}
      </div>
      {open && (
        <div className="filters-panel">
          <div className="fp-row">
            <span className="fp-l">Период</span>
            <input
              type="date"
              value={filters.date_from}
              onChange={(e) => set({ date_from: e.target.value })}
              aria-label="С даты"
            />
            <span className="muted">—</span>
            <input
              type="date"
              value={filters.date_to}
              onChange={(e) => set({ date_to: e.target.value })}
              aria-label="По дату"
            />
            <button
              className={`chip ${filters.last ? 'on' : ''}`}
              onClick={() => set({ last: filters.last ? '' : '20' })}
              title="Последние 20 закрытых сделок"
            >
              Последние 20
            </button>
          </div>
          <div className="fp-row">
            <span className="fp-l">Что торговал</span>
            <MultiSelect
              label="Инструмент"
              value={filters.instruments}
              onChange={(v) => set({ instruments: v })}
              options={(instruments.data ?? [])
                .filter((i) => i.trades)
                .map((i) => ({ value: i.symbol, label: i.symbol }))}
            />
            <MultiSelect
              label="Направление"
              value={filters.directions}
              onChange={(v) => set({ directions: v })}
              options={[
                { value: 'long', label: 'Лонг' },
                { value: 'short', label: 'Шорт' },
              ]}
            />
            <MultiSelect
              label="Валюта"
              value={filters.currencies}
              onChange={(v) => set({ currencies: v })}
              options={['RUB', 'USD', 'USDT'].map((c) => ({ value: c, label: c }))}
            />
          </div>
          <div className="fp-row">
            <span className="fp-l">Как входил</span>
            <MultiSelect
              label="Сетап"
              value={filters.setups}
              onChange={(v) => set({ setups: v })}
              options={(setups.data ?? []).map((s) => ({ value: s.name, label: s.name }))}
            />
            <MultiSelect
              label="Оценка"
              value={filters.grades}
              onChange={(v) => set({ grades: v })}
              options={['A+', 'A', 'B+', 'B', '—'].map((g) => ({
                value: g,
                label: g === '—' ? 'Без оценки' : g,
              }))}
            />
            <MultiSelect
              label="ТФ"
              value={filters.timeframes}
              onChange={(v) => set({ timeframes: v })}
              options={(attrs.data?.timeframe ?? []).map((t) => ({ value: t.name, label: t.name }))}
            />
            <MultiSelect
              label="Стиль"
              value={filters.styles}
              onChange={(v) => set({ styles: v })}
              options={(attrs.data?.style ?? []).map((t) => ({ value: t.name, label: t.name }))}
            />
            <MultiSelect
              label="Модель входа"
              value={filters.executions}
              onChange={(v) => set({ executions: v })}
              options={(attrs.data?.execution ?? []).map((t) => ({ value: t.name, label: t.name }))}
            />
            <MultiSelect
              label="Теги"
              value={filters.tags}
              onChange={(v) => set({ tags: v })}
              options={(tags.data ?? []).map((t) => ({ value: t.name, label: `#${t.name}` }))}
            />
          </div>
          <div className="fp-row">
            <span className="fp-l">Итог</span>
            <select
              value={filters.outcome}
              onChange={(e) => set({ outcome: e.target.value })}
              aria-label="Итог"
            >
              <option value="">Любой итог</option>
              <option value="win">Прибыль</option>
              <option value="loss">Убыток</option>
              <option value="be">БУ</option>
              <option value="open">Открытые</option>
              <option value="missed">Пропущенные</option>
            </select>
            <select
              value={filters.plan}
              onChange={(e) => set({ plan: e.target.value })}
              aria-label="План"
            >
              <option value="">План: любой</option>
              <option value="yes">План соблюдён</option>
              <option value="no">План нарушен</option>
            </select>
            {multiAccount && (
              <button
                className={`chip ${filters.copies ? 'on' : ''}`}
                onClick={() => set({ copies: filters.copies ? '' : 'exclude' })}
                title="Не учитывать копии сделок на других счетах (Copy Trade)"
              >
                Без копий
              </button>
            )}
          </div>
        </div>
      )}
    </div>
  )
}

function Picked({ text, onClear }: { text: string; onClear: () => void }) {
  return (
    <span className="chip on">
      {text}
      <button onClick={onClear} aria-label={`Убрать: ${text}`}>
        <X size={13} />
      </button>
    </span>
  )
}
