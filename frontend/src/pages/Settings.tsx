import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Pencil, Plus, RotateCcw, Save, Trash2 } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api'
import RichEditor from '../components/RichEditor'
import { InstrumentLabel, Loading } from '../components/ui'
import { useApp, useSettings, useToast } from '../store'
import { THEMES } from '../themes'
import type { Currency, DictItem, Instrument, NoteType } from '../types'

function General() {
  const settings = useSettings()
  const queryClient = useQueryClient()
  const toast = useToast()
  const [rate, setRate] = useState('')
  const [win, setWin] = useState('')
  const [ccy, setCcy] = useState<Currency>('RUB')
  useEffect(() => {
    if (settings.data) {
      setRate(String(settings.data.default_usd_rate))
      setWin(String(settings.data.rolling_window))
      setCcy(settings.data.display_currency)
    }
  }, [settings.data])
  const save = async () => {
    try {
      await api.put('/api/settings', {
        default_usd_rate: Number(rate.replace(',', '.')),
        rolling_window: Number(win),
        display_currency: ccy,
      })
      queryClient.invalidateQueries()
      toast('ok', 'Настройки сохранены')
    } catch (err) {
      toast('error', (err as Error).message)
    }
  }
  const refresh = async () => {
    const result = await api.post<{ updated: number; remaining: number; warning: string | null }>(
      '/api/fx/refresh',
    )
    toast(
      result.warning ? 'warn' : 'ok',
      result.warning ??
        `Курсы ЦБ обновлены у ${result.updated} сделок (осталось ${result.remaining})`,
    )
    queryClient.invalidateQueries()
  }
  if (!settings.data) return <Loading />
  return (
    <div className="card">
      <div className="card-head">
        <h3>Общие</h3>
        <span className="hint">
          депозит, лимиты, риск по оценкам и цели задаются у каждого счёта
        </span>
        <div className="right">
          <Link className="btn btn-sm" to="/portfolio">
            Настройки счетов →
          </Link>
        </div>
      </div>
      <div className="form-grid">
        <div className="field">
          <label>Курс USD/RUB по умолчанию</label>
          <input inputMode="decimal" value={rate} onChange={(e) => setRate(e.target.value)} />
          <span className="help">когда курс ЦБ недоступен</span>
        </div>
        <div className="field">
          <label>Валюта «Все счета»</label>
          <div className="seg">
            {(['RUB', 'USD', 'USDT'] as Currency[]).map((c) => (
              <button key={c} className={ccy === c ? 'on' : ''} onClick={() => setCcy(c)}>
                {c}
              </button>
            ))}
          </div>
        </div>
        <div className="field">
          <label>Окно скользящих метрик</label>
          <input inputMode="numeric" value={win} onChange={(e) => setWin(e.target.value)} />
          <span className="help">сделок для win rate / R во времени</span>
        </div>
      </div>
      <div className="row" style={{ marginTop: 12 }}>
        <button className="btn btn-primary" onClick={save}>
          <Save size={15} /> Сохранить
        </button>
      </div>
      <div className="sep" />
      <div className="row">
        <button className="btn btn-sm" onClick={refresh}>
          Перезапросить курс ЦБ
        </button>
        <span className="small muted">
          для сделок, где из-за недоступности ЦБ был взят курс по умолчанию
        </span>
      </div>
    </div>
  )
}

const KIND_RU = { mistake: 'ошибка', emotion: 'эмоция' } as const

function DictEditor({
  path,
  title,
  withColor,
  withDescription,
  withRules,
  withKind,
}: {
  path: string
  title: string
  withColor?: boolean
  withDescription?: boolean
  withRules?: boolean
  withKind?: boolean
}) {
  const queryClient = useQueryClient()
  const toast = useToast()
  const query = useQuery({ queryKey: [path], queryFn: () => api.get<DictItem[]>(`/api/${path}`) })
  const [name, setName] = useState('')
  const [editing, setEditing] = useState<DictItem | null>(null)
  const call = async (action: () => Promise<unknown>) => {
    try {
      await action()
      queryClient.invalidateQueries()
    } catch (err) {
      toast('error', (err as Error).message)
    }
  }
  return (
    <div className="card">
      <div className="card-head">
        <h3>{title}</h3>
        <span className="hint">{query.data?.length ?? 0}</span>
      </div>
      <div className="row" style={{ marginBottom: 10 }}>
        <input
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="Новое значение"
          onKeyDown={(e) => {
            if (e.key === 'Enter' && name.trim())
              call(() => api.post(`/api/${path}`, { name })).then(() => setName(''))
          }}
        />
        <button
          className="btn"
          disabled={!name.trim()}
          onClick={() => call(() => api.post(`/api/${path}`, { name })).then(() => setName(''))}
        >
          <Plus size={15} />
        </button>
      </div>
      <div style={{ maxHeight: 360, overflow: 'auto' }}>
        {(query.data ?? []).map((x) => (
          <div
            key={x.id}
            className="row"
            style={{ padding: '6px 0', borderBottom: '1px solid var(--border)' }}
          >
            {editing?.id === x.id ? (
              <>
                {withColor && (
                  <input
                    type="color"
                    value={editing.color ?? '#2340b8'}
                    onChange={(e) => setEditing({ ...editing, color: e.target.value })}
                    style={{ width: 40, padding: 2 }}
                  />
                )}
                <div className="stack grow" style={{ gap: 6 }}>
                  <input
                    value={editing.name}
                    onChange={(e) => setEditing({ ...editing, name: e.target.value })}
                  />
                  {withDescription && (
                    <input
                      value={editing.description ?? ''}
                      placeholder="Описание"
                      onChange={(e) => setEditing({ ...editing, description: e.target.value })}
                    />
                  )}
                  {withRules && (
                    <textarea
                      rows={2}
                      value={(editing.manage_rules ?? []).join('\n')}
                      placeholder={
                        'Правила сопровождения — отмечаются при закрытии\nНапр.: Не двигать стоп против позиции'
                      }
                      onChange={(e) =>
                        setEditing({ ...editing, manage_rules: e.target.value.split('\n') })
                      }
                    />
                  )}
                  {withRules && (
                    <textarea
                      rows={3}
                      value={(editing.rules ?? []).join('\n')}
                      placeholder={
                        'Правила чек-листа — по одному в строке\nНапр.: Пробой на объёме'
                      }
                      onChange={(e) =>
                        setEditing({ ...editing, rules: e.target.value.split('\n') })
                      }
                    />
                  )}
                  {withKind && (
                    <div className="seg" style={{ alignSelf: 'flex-start' }}>
                      <button
                        className={!editing.kind ? 'on' : ''}
                        onClick={() => setEditing({ ...editing, kind: null })}
                      >
                        Обычный
                      </button>
                      <button
                        className={editing.kind === 'mistake' ? 'on neg' : ''}
                        onClick={() => setEditing({ ...editing, kind: 'mistake' })}
                      >
                        Ошибка
                      </button>
                      <button
                        className={editing.kind === 'emotion' ? 'on' : ''}
                        onClick={() => setEditing({ ...editing, kind: 'emotion' })}
                      >
                        Эмоция
                      </button>
                    </div>
                  )}
                </div>
                <button
                  className="btn btn-sm btn-primary"
                  onClick={() =>
                    call(() =>
                      api.put(`/api/${path}/${x.id}`, {
                        ...editing,
                        rules: editing.rules?.filter((v) => v.trim()),
                        manage_rules: editing.manage_rules?.filter((v) => v.trim()),
                      }),
                    ).then(() => setEditing(null))
                  }
                >
                  OK
                </button>
              </>
            ) : (
              <>
                {withColor && x.color && <i className="dot" style={{ background: x.color }} />}
                <div style={{ flex: 1 }}>
                  <div>
                    {withColor ? `#${x.name}` : x.name}
                    {withKind && x.kind && (
                      <span
                        className={`badge ${x.kind === 'mistake' ? 'badge-neg' : 'badge-warn'}`}
                        style={{ marginLeft: 6 }}
                      >
                        {KIND_RU[x.kind]}
                      </span>
                    )}
                  </div>
                  {x.description && <div className="small muted">{x.description}</div>}
                  {withRules && (x.rules ?? []).length > 0 && (
                    <div className="small muted">✓ {x.rules!.join(' · ')}</div>
                  )}
                  {withRules && (x.manage_rules ?? []).length > 0 && (
                    <div className="small muted">↻ {x.manage_rules!.join(' · ')}</div>
                  )}
                  {withRules && (x.version ?? 1) > 1 && (
                    <div
                      className="small muted"
                      title={(x.history ?? [])
                        .map(
                          (h) => `v${h.version} до ${h.until.slice(0, 10)}: ${h.rules.join(', ')}`,
                        )
                        .join('\n')}
                    >
                      правила v{x.version} · прежних версий {x.history?.length}
                    </div>
                  )}
                </div>
                <span className="small muted">{x.usage}</span>
                <button className="icon-btn" onClick={() => setEditing(x)} title="Изменить">
                  <Pencil size={13} />
                </button>
                <button
                  className="icon-btn"
                  title="Удалить"
                  onClick={() =>
                    confirm(
                      `Удалить «${x.name}»?${x.usage ? ' Он используется — связь будет снята.' : ''}`,
                    ) && call(() => api.del(`/api/${path}/${x.id}`))
                  }
                >
                  <Trash2 size={13} />
                </button>
              </>
            )}
          </div>
        ))}
      </div>
    </div>
  )
}

function CommonRules() {
  const settings = useSettings()
  const queryClient = useQueryClient()
  const toast = useToast()
  const [text, setText] = useState('')
  useEffect(() => {
    if (settings.data) setText((settings.data.common_rules ?? []).join('\n'))
  }, [settings.data])
  const save = async () => {
    try {
      await api.put('/api/settings', {
        common_rules: text
          .split('\n')
          .map((x) => x.trim())
          .filter(Boolean),
      })
      queryClient.invalidateQueries()
      toast('ok', 'Правила сохранены')
    } catch (err) {
      toast('error', (err as Error).message)
    }
  }
  return (
    <div className="card">
      <div className="card-head">
        <h3>Чек-лист входа</h3>
        <span className="hint">
          общие правила — в каждой сделке; правила сетапа добавляются к ним (сетапы ниже, карандаш)
        </span>
      </div>
      <div className="row" style={{ alignItems: 'flex-start' }}>
        <textarea
          className="grow"
          rows={4}
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder="По одному правилу в строке"
        />
        <button className="btn btn-primary" onClick={save}>
          <Save size={15} /> Сохранить
        </button>
      </div>
      <p className="small muted" style={{ marginBottom: 0 }}>
        В форме сделки правила отмечаются галочками; все отмечены — «план соблюдён». В статистике
        видно, какие правила нарушаете чаще и сколько это стоит. Теги можно пометить как «ошибка»
        или «эмоция» — тогда они попадут в «Цену ошибок».
      </p>
    </div>
  )
}

function Instruments() {
  const queryClient = useQueryClient()
  const toast = useToast()
  const query = useQuery({
    queryKey: ['instruments'],
    queryFn: () => api.get<Instrument[]>('/api/instruments'),
  })
  return (
    <div className="card">
      <div className="card-head">
        <h3>Инструменты</h3>
        <span className="hint">добавляются из поиска TradingView при вводе сделки</span>
      </div>
      <div style={{ maxHeight: 360, overflow: 'auto' }}>
        {(query.data ?? []).map((i) => (
          <div
            key={i.id}
            className="row"
            style={{ padding: '6px 0', borderBottom: '1px solid var(--border)' }}
          >
            <div style={{ flex: 1, minWidth: 0 }}>
              <InstrumentLabel instrument={i} />
            </div>
            {i.currency && <span className="badge">{i.currency}</span>}
            <span className="small muted">{i.trades}</span>
            <button
              className="icon-btn"
              title="Удалить"
              disabled={Boolean(i.trades)}
              style={{ opacity: i.trades ? 0.3 : 1 }}
              onClick={async () => {
                try {
                  await api.del(`/api/instruments/${i.id}`)
                  queryClient.invalidateQueries({ queryKey: ['instruments'] })
                } catch (err) {
                  toast('error', (err as Error).message)
                }
              }}
            >
              <Trash2 size={13} />
            </button>
          </div>
        ))}
      </div>
    </div>
  )
}

function Templates() {
  const settings = useSettings()
  const toast = useToast()
  const queryClient = useQueryClient()
  const query = useQuery({
    queryKey: ['templates'],
    queryFn: () => api.get<Record<NoteType, string>>('/api/templates'),
  })
  const [type, setType] = useState<NoteType>('plan_day')
  const [html, setHtml] = useState('')
  useEffect(() => {
    if (query.data) setHtml(query.data[type] ?? '')
  }, [query.data, type])
  const save = async () => {
    await api.put(`/api/templates/${type}`, { content_html: html })
    queryClient.invalidateQueries({ queryKey: ['templates'] })
    toast('ok', 'Шаблон сохранён')
  }
  const reset = async () => {
    if (!confirm('Вернуть шаблон по умолчанию?')) return
    const result = await api.del<{ content_html: string }>(`/api/templates/${type}`)
    setHtml(result.content_html)
    queryClient.invalidateQueries({ queryKey: ['templates'] })
  }
  const types = (settings.data?.template_types ?? {}) as Record<NoteType, string>
  return (
    <div className="card">
      <div className="card-head">
        <h3>Шаблоны заметок и разбора сделки</h3>
        <span className="hint">подставляются в новую заметку соответствующего типа</span>
      </div>
      <div className="row wrap" style={{ marginBottom: 10 }}>
        <div className="seg">
          {(Object.entries(types) as [NoteType, string][]).map(([k, v]) => (
            <button key={k} className={type === k ? 'on' : ''} onClick={() => setType(k)}>
              {v}
            </button>
          ))}
        </div>
        <div style={{ marginLeft: 'auto' }} className="row">
          <button className="btn btn-sm" onClick={reset}>
            <RotateCcw size={13} /> По умолчанию
          </button>
          <button className="btn btn-sm btn-primary" onClick={save}>
            <Save size={13} /> Сохранить шаблон
          </button>
        </div>
      </div>
      {query.data && (
        <RichEditor
          key={type}
          value={html}
          onChange={setHtml}
          noteId={null}
          placeholder="Разделы шаблона…"
        />
      )}
    </div>
  )
}

function ThemeSection() {
  const { theme, setTheme } = useApp()
  return (
    <div className="card">
      <div className="card-head">
        <h3>Тема оформления</h3>
        <span className="hint">хранится в этом браузере; также кнопка с палитрой в левом меню</span>
      </div>
      <div className="row wrap">
        {THEMES.map((t) => (
          <button
            key={t.id}
            className={`theme-opt theme-card ${theme === t.id ? 'on' : ''}`}
            onClick={() => setTheme(t.id)}
            aria-pressed={theme === t.id}
          >
            <span className="theme-sw" style={{ background: t.swatch[0] }}>
              <i style={{ background: t.swatch[1] }} />
              <i style={{ background: t.swatch[2] }} />
              <i style={{ background: t.swatch[3] }} />
            </span>
            {t.name}
          </button>
        ))}
      </div>
    </div>
  )
}

export default function SettingsPage() {
  return (
    <>
      <div className="page-head">
        <h1>Настройки</h1>
      </div>
      <div className="stack">
        <ThemeSection />
        <General />
        <CommonRules />
        <div className="grid grid-3">
          <DictEditor path="setups" title="Сетапы" withDescription withRules />
          <DictEditor path="tags" title="Теги" withColor withKind />
          <Instruments />
        </div>
        <div className="grid grid-3">
          <DictEditor path="attrs/timeframe" title="Таймфреймы входа" />
          <DictEditor path="attrs/style" title="Стили торговли" />
          <DictEditor path="attrs/execution" title="Модели входа (Execution)" />
        </div>
        <Templates />
        <div className="card small">
          <div className="card-head">
            <h3>Горячие клавиши</h3>
          </div>
          <div className="kv" style={{ maxWidth: 520 }}>
            <span>Новая операция (финансы)</span>
            <span>
              <kbd>O</kbd>
            </span>
            <span>Новая сделка</span>
            <span>
              <kbd>N</kbd>
            </span>
            <span>Сохранить сделку / заметку</span>
            <span>
              <kbd>⌘/Ctrl</kbd> + <kbd>Enter</kbd>
            </span>
            <span>Сохранить и добавить ещё</span>
            <span>
              <kbd>⌘/Ctrl</kbd> + <kbd>Shift</kbd> + <kbd>Enter</kbd>
            </span>
            <span>Вставить скриншот</span>
            <span>
              <kbd>Ctrl</kbd> + <kbd>V</kbd>
            </span>
            <span>Поиск</span>
            <span>
              <kbd>/</kbd>
            </span>
            <span>Переход: капитал / операции / кошельки / бюджеты / периоды</span>
            <span>
              <kbd>g</kbd> затем <kbd>k</kbd> <kbd>o</kbd> <kbd>w</kbd> <kbd>b</kbd> <kbd>p</kbd>
            </span>
            <span>
              Переход: дашборд трейдинга / сделки / статистика / графики / лимиты / заметки
            </span>
            <span>
              <kbd>g</kbd> затем <kbd>d</kbd> <kbd>t</kbd> <kbd>s</kbd> <kbd>c</kbd> <kbd>l</kbd>{' '}
              <kbd>n</kbd>
            </span>
            <span>Журнал: выбор строки / открыть / скриншоты</span>
            <span>
              <kbd>↑↓</kbd> <kbd>Enter</kbd> <kbd>Пробел</kbd>
            </span>
            <span>Лайтбокс: картинки / сделки / закрыть</span>
            <span>
              <kbd>←→</kbd> <kbd>↑↓</kbd> <kbd>Esc</kbd>
            </span>
          </div>
        </div>
      </div>
    </>
  )
}
