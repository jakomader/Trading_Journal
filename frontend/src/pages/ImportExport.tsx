import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Archive, Download, FileSpreadsheet, Upload, Trash2 } from 'lucide-react'
import { Fragment, useState } from 'react'
import { api, downloadUrl } from '../api'
import { fmtDateTime, num, pct } from '../format'
import { useAccounts, useApp, useScopeParams, useToast } from '../store'

interface RowPreview {
  row: number
  data: Record<string, unknown>
  errors: string[]
  warnings?: string[]
  duplicate: boolean
}
interface ExcelPreview {
  token: string
  sheet: string
  columns: Record<string, string>
  ignored_columns: string[]
  params: Record<string, number | string>
  total: number
  valid: number
  duplicates: number
  errors: number
  images: number
  rows: RowPreview[]
}
interface Report {
  account_id: number
  account_name?: string
  imported: number
  duplicates_skipped: number
  errors: { row: number; errors: string[] }[]
  warnings: string[]
  media?: number
}
interface CsvPreview {
  token: string
  headers: string[]
  delimiter: string
  total: number
  sample: string[][]
  fields: Record<string, string>
  required: string[]
  suggested: Record<string, string | null>
  mappings: {
    id: number
    name: string
    mapping: { columns?: Record<string, string | null>; options?: Record<string, unknown> }
  }[]
  matched_mapping: CsvPreview['mappings'][number] | null
}

const PARAM_RU: Record<string, string> = {
  initial_deposit: 'Начальный депозит',
  default_usd_rate: 'Курс USD/RUB по умолчанию',
  limit_day: 'Лимит дня',
  limit_week: 'Лимит недели',
  limit_quarter: 'Лимит квартала',
  goal_week: 'Цель в неделю',
  goal_year: 'Цель в год',
  base_currency: 'Валюта счёта',
  account_name: 'Счёт',
}

function ReportView({ report }: { report: Report }) {
  return (
    <div className="stack" style={{ marginTop: 12 }}>
      <div className="ok-box">
        Импортировано сделок: {report.imported}
        {report.account_name ? ` → счёт «${report.account_name}»` : ''} · пропущено дублей:{' '}
        {report.duplicates_skipped}
        {report.media ? ` · скриншотов/ссылок: ${report.media}` : ''} · строк с ошибками:{' '}
        {report.errors.length}
      </div>
      {report.warnings.length > 0 && (
        <div className="warn-box">
          {report.warnings.slice(0, 10).map((w) => (
            <div key={w}>{w}</div>
          ))}
          {report.warnings.length > 10 && <div>… и ещё {report.warnings.length - 10}</div>}
        </div>
      )}
      {report.errors.length > 0 && <ErrorsTable errors={report.errors} />}
    </div>
  )
}

function ErrorsTable({ errors }: { errors: { row: number; errors: string[] }[] }) {
  return (
    <div className="table-wrap" style={{ maxHeight: 260 }}>
      <table className="table">
        <thead>
          <tr>
            <th>Строка</th>
            <th>Ошибки</th>
          </tr>
        </thead>
        <tbody>
          {errors.map((e) => (
            <tr key={e.row}>
              <td className="num">{e.row}</td>
              <td className="neg small">{e.errors.join('; ')}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function PreviewRows({ rows }: { rows: RowPreview[] }) {
  const v = (x: unknown) =>
    x === null || x === undefined || x === ''
      ? '—'
      : typeof x === 'number'
        ? num(x)
        : Array.isArray(x)
          ? x.join(', ')
          : String(x)
  return (
    <div className="table-wrap" style={{ maxHeight: 340 }}>
      <table className="table">
        <thead>
          <tr>
            <th>Стр.</th>
            <th>Дата</th>
            <th>Инструмент</th>
            <th>Напр.</th>
            <th>Валюта</th>
            <th className="r">Риск</th>
            <th className="r">P&L</th>
            <th className="r">Комиссия</th>
            <th>Статус</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.row}>
              <td className="num muted">{r.row}</td>
              <td className="nowrap">
                {r.data.entry_at ? fmtDateTime(String(r.data.entry_at)) : '—'}
              </td>
              <td>{v(r.data.instrument)}</td>
              <td>
                {r.data.direction === 'long' ? 'Лонг' : r.data.direction === 'short' ? 'Шорт' : '—'}
              </td>
              <td>{v(r.data.currency)}</td>
              <td className="r num">
                {typeof r.data.risk_pct === 'number' ? pct(r.data.risk_pct as number, 1) : '—'}
              </td>
              <td className="r num">{v(r.data.pnl)}</td>
              <td className="r num">{v(r.data.commission)}</td>
              <td>
                {r.errors.length ? (
                  <span className="neg small">{r.errors.join('; ')}</span>
                ) : r.duplicate ? (
                  <span className="badge badge-warn">дубль</span>
                ) : (
                  <span className="badge badge-pos">OK</span>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function ExcelImport() {
  const accounts = useAccounts()
  const queryClient = useQueryClient()
  const toast = useToast()
  const { setAccountId } = useApp()
  const [prev, setPrev] = useState<ExcelPreview | null>(null)
  const [busy, setBusy] = useState(false)
  const [target, setTarget] = useState<string>('new')
  const [name, setName] = useState('')
  const [applySettings, setApplySettings] = useState(true)
  const [blankRate, setBlankRate] = useState<'default' | 'cbr'>('default')
  const [fetchPreviews, setFetchPreviews] = useState(false)
  const [report, setReport] = useState<Report | null>(null)

  const upload = async (file: File, acc = target) => {
    setBusy(true)
    setReport(null)
    try {
      const formData = new FormData()
      formData.append('file', file)
      setPrev(
        await api.post<ExcelPreview>('/api/import/excel/preview', formData, {
          account_id: acc === 'new' ? undefined : acc,
        }),
      )
    } catch (err) {
      toast('error', (err as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const commit = async () => {
    if (!prev) return
    setBusy(true)
    try {
      const result = await api.post<Report>('/api/import/excel/commit', {
        token: prev.token,
        account_id: target === 'new' ? null : Number(target),
        account_name: name || null,
        apply_settings: applySettings,
        blank_rate: blankRate,
        fetch_previews: fetchPreviews,
        skip_duplicates: true,
      })
      setReport(result)
      setPrev(null)
      setAccountId(result.account_id)
      queryClient.invalidateQueries()
    } catch (error) {
      toast('error', (error as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="card">
      <div className="card-head">
        <FileSpreadsheet size={18} />
        <h3>Импорт из Excel-журнала</h3>
        <span className="hint">
          лист «Журнал сделок», заголовки в строке 1 — столбцы сопоставляются по названиям, формулы
          пересчитываются
        </span>
      </div>
      <label className="drop" style={{ display: 'block' }}>
        {busy ? (
          <div className="spinner" style={{ margin: '0 auto' }} />
        ) : (
          <>
            <Upload size={18} /> Выберите файл .xlsx
          </>
        )}
        <input
          type="file"
          accept=".xlsx,.xlsm"
          hidden
          onChange={(e) => {
            const file = e.target.files?.[0]
            if (file) upload(file)
            e.target.value = ''
          }}
        />
      </label>
      {prev && (
        <div className="stack" style={{ marginTop: 14 }}>
          <div className="stats-grid">
            <div className="stat">
              <div className="label">Строк</div>
              <div className="value">{prev.total}</div>
            </div>
            <div className="stat">
              <div className="label">Корректных</div>
              <div className="value pos">{prev.valid}</div>
            </div>
            <div className="stat">
              <div className="label">Дублей</div>
              <div className={`value ${prev.duplicates ? 'neg' : ''}`}>{prev.duplicates}</div>
            </div>
            <div className="stat">
              <div className="label">С ошибками</div>
              <div className={`value ${prev.errors ? 'neg' : ''}`}>{prev.errors}</div>
            </div>
            <div className="stat">
              <div className="label">Картинок</div>
              <div className="value">{prev.images}</div>
            </div>
          </div>
          <div className="grid grid-2">
            <div>
              <div className="small muted" style={{ marginBottom: 6 }}>
                Сопоставленные столбцы (лист «{prev.sheet}»)
              </div>
              <div className="row wrap">
                {Object.values(prev.columns).map((c) => (
                  <span key={c} className="badge badge-pos">
                    {c}
                  </span>
                ))}
              </div>
              <div className="small muted" style={{ margin: '10px 0 6px' }}>
                Пропущены (формулы/служебные — пересчитываются в приложении)
              </div>
              <div className="row wrap">
                {prev.ignored_columns.map((c) => (
                  <span key={c} className="badge">
                    {c}
                  </span>
                ))}
              </div>
            </div>
            <div>
              <div className="small muted" style={{ marginBottom: 6 }}>
                Параметры из файла
              </div>
              <div className="kv">
                {Object.entries(prev.params).map(([k, v]) => (
                  <Fragment key={k}>
                    <span>{PARAM_RU[k] ?? k}</span>
                    <span>
                      {typeof v !== 'number'
                        ? String(v)
                        : k.startsWith('limit') || k.startsWith('goal')
                          ? pct(v, 1)
                          : num(v)}
                    </span>
                  </Fragment>
                ))}
              </div>
            </div>
          </div>
          <PreviewRows rows={prev.rows.slice(0, 200)} />
          <div className="form-grid">
            <div className="field span-2">
              <label>Куда импортировать</label>
              <select value={target} onChange={(e) => setTarget(e.target.value)}>
                <option value="new">Новый рублёвый счёт (параметры из файла)</option>
                {(accounts.data ?? []).map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.name} · {a.base_currency}
                  </option>
                ))}
              </select>
              {target !== 'new' && (
                <span className="help">
                  Дубли проверяются по выбранному счёту.{' '}
                  <button className="btn btn-sm btn-ghost" onClick={() => setPrev(null)}>
                    Загрузить файл заново
                  </button>
                </span>
              )}
            </div>
            {target === 'new' && (
              <div className="field span-2">
                <label>Название счёта</label>
                <input
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="Excel-журнал"
                />
              </div>
            )}
            <div className="field span-2">
              <label>Пустой курс USD/RUB</label>
              <select
                value={blankRate}
                onChange={(e) => setBlankRate(e.target.value as 'default' | 'cbr')}
              >
                <option value="default">Курс по умолчанию из файла — как считает Excel</option>
                <option value="cbr">Курс ЦБ на дату сделки</option>
              </select>
            </div>
            <div className="field span-2">
              <label className="row">
                <input
                  type="checkbox"
                  checked={applySettings}
                  onChange={(e) => setApplySettings(e.target.checked)}
                />{' '}
                Применить параметры файла (депозит, лимиты, цели, курс по умолчанию)
              </label>
              <label className="row">
                <input
                  type="checkbox"
                  checked={fetchPreviews}
                  onChange={(e) => setFetchPreviews(e.target.checked)}
                />{' '}
                Скачать превью для ссылок TradingView
              </label>
            </div>
          </div>
          <div className="row">
            <button
              className="btn btn-primary"
              onClick={commit}
              disabled={busy || prev.valid === 0}
            >
              Импортировать {prev.valid - (target === 'new' ? 0 : prev.duplicates)} сделок
            </button>
            <button className="btn" onClick={() => setPrev(null)}>
              Отмена
            </button>
          </div>
        </div>
      )}
      {report && <ReportView report={report} />}
    </div>
  )
}

function CsvImport() {
  const accounts = useAccounts()
  const queryClient = useQueryClient()
  const toast = useToast()
  const [prev, setPrev] = useState<CsvPreview | null>(null)
  const [mapping, setMapping] = useState<Record<string, string | null>>({})
  const [accountId, setAccountId] = useState<string>('')
  const [opts, setOpts] = useState({
    default_currency: 'RUB',
    default_risk: '',
    skip_duplicates: true,
  })
  const [saveAs, setSaveAs] = useState('')
  const [dry, setDry] = useState<{
    total: number
    valid: number
    duplicates: number
    errors: { row: number; errors: string[] }[]
    rows: RowPreview[]
  } | null>(null)
  const [report, setReport] = useState<Report | null>(null)
  const [busy, setBusy] = useState(false)

  const upload = async (file: File) => {
    setReport(null)
    setDry(null)
    try {
      const formData = new FormData()
      formData.append('file', file)
      const preview = await api.post<CsvPreview>('/api/import/csv/preview', formData)
      setPrev(preview)
      const mapping = preview.matched_mapping
      setMapping(mapping?.mapping.columns ?? preview.suggested)
      if (mapping?.mapping.options)
        setOpts((o) => ({ ...o, ...(mapping.mapping.options as object) }))
      if (!accountId && accounts.data?.[0]) setAccountId(String(accounts.data[0].id))
    } catch (err) {
      toast('error', (err as Error).message)
    }
  }

  const body = () => ({
    token: prev!.token,
    account_id: Number(accountId),
    mapping,
    options: {
      ...opts,
      default_risk: opts.default_risk ? Number(opts.default_risk.replace(',', '.')) / 100 : null,
    },
    save_as: saveAs || null,
  })

  const runDry = async () => {
    setBusy(true)
    try {
      setDry(await api.post('/api/import/csv/dry-run', body()))
    } catch (error) {
      toast('error', (error as Error).message)
    } finally {
      setBusy(false)
    }
  }
  const commit = async () => {
    setBusy(true)
    try {
      setReport(await api.post<Report>('/api/import/csv/commit', body()))
      setPrev(null)
      setDry(null)
      queryClient.invalidateQueries()
    } catch (err) {
      toast('error', (err as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="card">
      <div className="card-head">
        <FileSpreadsheet size={18} />
        <h3>Импорт CSV (в т.ч. экспорт базы Notion)</h3>
        <span className="hint">
          Notion: ⋯ → Export → Markdown & CSV. Сопоставление столбцов сохраняется как шаблон.
        </span>
      </div>
      <label className="drop" style={{ display: 'block' }}>
        <Upload size={18} /> Выберите файл .csv
        <input
          type="file"
          accept=".csv,text/csv"
          hidden
          onChange={(e) => {
            const file = e.target.files?.[0]
            if (file) upload(file)
            e.target.value = ''
          }}
        />
      </label>
      {prev && (
        <div className="stack" style={{ marginTop: 14 }}>
          <div className="row wrap">
            <span className="muted small">
              {prev.total} строк · разделитель «{prev.delimiter === '\t' ? 'TAB' : prev.delimiter}»
            </span>
            {prev.mappings.length > 0 && (
              <select
                style={{ width: 240, marginLeft: 'auto' }}
                onChange={(e) => {
                  const mapping = prev.mappings.find((x) => x.id === Number(e.target.value))
                  if (mapping) {
                    setMapping(mapping.mapping.columns ?? {})
                    if (mapping.mapping.options)
                      setOpts((o) => ({ ...o, ...(mapping.mapping.options as object) }))
                  }
                }}
                defaultValue={prev.matched_mapping?.id ?? ''}
              >
                <option value="">Шаблон сопоставления…</option>
                {prev.mappings.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.name}
                  </option>
                ))}
              </select>
            )}
          </div>
          {prev.matched_mapping && (
            <div className="ok-box">Применён сохранённый шаблон «{prev.matched_mapping.name}»</div>
          )}
          <div className="form-grid">
            {Object.entries(prev.fields).map(([f, label]) => (
              <div className="field" key={f}>
                <label>
                  {label}
                  {prev.required.includes(f) ? ' *' : ''}
                </label>
                <select
                  value={mapping[f] ?? ''}
                  onChange={(e) => setMapping({ ...mapping, [f]: e.target.value || null })}
                >
                  <option value="">— не импортировать —</option>
                  {prev.headers.map((h) => (
                    <option key={h} value={h}>
                      {h}
                    </option>
                  ))}
                </select>
              </div>
            ))}
          </div>
          <div className="form-grid">
            <div className="field">
              <label>Счёт</label>
              <select value={accountId} onChange={(e) => setAccountId(e.target.value)}>
                {(accounts.data ?? []).map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.name} · {a.base_currency}
                  </option>
                ))}
              </select>
            </div>
            <div className="field">
              <label>Валюта, если столбца нет</label>
              <select
                value={opts.default_currency}
                onChange={(e) => setOpts({ ...opts, default_currency: e.target.value })}
              >
                {['RUB', 'USD', 'USDT'].map((c) => (
                  <option key={c}>{c}</option>
                ))}
              </select>
            </div>
            <div className="field">
              <label>Риск %, если столбца нет</label>
              <div className="input-suffix">
                <input
                  value={opts.default_risk}
                  onChange={(e) => setOpts({ ...opts, default_risk: e.target.value })}
                  placeholder="напр. 1"
                />
                <span>%</span>
              </div>
            </div>
            <div className="field">
              <label>Сохранить шаблон как</label>
              <input
                value={saveAs}
                onChange={(e) => setSaveAs(e.target.value)}
                placeholder="Notion"
              />
            </div>
          </div>
          <div className="small muted">Образец данных:</div>
          <div className="table-wrap" style={{ maxHeight: 220 }}>
            <table className="table">
              <thead>
                <tr>
                  {prev.headers.map((h) => (
                    <th key={h}>{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {prev.sample.slice(0, 6).map((r, i) => (
                  <tr key={i}>
                    {r.map((c, j) => (
                      <td key={j} className="small">
                        {c.slice(0, 60)}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="row">
            <button className="btn" onClick={runDry} disabled={busy || !accountId}>
              Проверить
            </button>
            <button
              className="btn btn-primary"
              onClick={commit}
              disabled={busy || !accountId || !dry}
            >
              Импортировать
              {dry ? ` ${dry.valid - (opts.skip_duplicates ? dry.duplicates : 0)} сделок` : ''}
            </button>
          </div>
          {dry && (
            <>
              <div className={dry.errors.length ? 'warn-box' : 'ok-box'}>
                Строк: {dry.total} · корректных: {dry.valid} · дублей: {dry.duplicates} · с
                ошибками: {dry.errors.length}
              </div>
              <PreviewRows rows={dry.rows} />
              {dry.errors.length > 0 && <ErrorsTable errors={dry.errors} />}
            </>
          )}
        </div>
      )}
      {report && <ReportView report={report} />}
    </div>
  )
}

interface FinImportReport {
  added: number
  duplicates: number
  wallets: string[]
  categories: string[]
  goals: number
  initial: number
  start: string
  errors: string[]
  skipped_sheets: string[]
}

/** Личные финансы: импорт книги «Личные финансы» и отчёт по её шаблону. */
function FinanceIO() {
  const queryClient = useQueryClient()
  const toast = useToast()
  const [range, setRange] = useState({ from: '', to: '' })
  const [wallet, setWallet] = useState('Карта')
  const [busy, setBusy] = useState(false)
  const [rep, setRep] = useState<FinImportReport | null>(null)
  const upload = async (file: File) => {
    setBusy(true)
    setRep(null)
    try {
      const formData = new FormData()
      formData.append('file', file)
      const result = await api.post<FinImportReport>('/api/fin/import/xlsx', formData, {
        initial_wallet: wallet,
      })
      setRep(result)
      queryClient.invalidateQueries()
    } catch (err) {
      toast('error', (err as Error).message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="card">
      <div className="card-head">
        <FileSpreadsheet size={18} />
        <h3>Личные финансы</h3>
        <span className="hint">книга «Личные финансы» (.xlsx)</span>
      </div>
      <div className="grid grid-2">
        <div className="stack">
          <b className="small">Экспорт отчёта</b>
          <div className="row wrap">
            <input
              type="date"
              style={{ width: 150 }}
              value={range.from}
              onChange={(e) => setRange({ ...range, from: e.target.value })}
              aria-label="С даты"
            />
            <input
              type="date"
              style={{ width: 150 }}
              value={range.to}
              onChange={(e) => setRange({ ...range, to: e.target.value })}
              aria-label="По дату"
            />
            <a
              className="btn btn-primary"
              href={downloadUrl('/api/fin/export/xlsx', {
                date_from: range.from,
                date_to: range.to,
              })}
            >
              <Download size={15} /> Отчёт Excel
            </a>
          </div>
          <div className="small muted">
            Листы как в книге: Дашборд, Цели, Операции, Неделя, Квартал, Год — плюс Месяц, кошельки,
            торговые счета, бюджеты, регулярные платежи и инвестиции. Трейдинг — по журналу сделок.
            Пустые даты — весь период.
          </div>
        </div>
        <div className="stack">
          <b className="small">Импорт книги</b>
          <div className="row wrap">
            <div className="field" style={{ width: 200 }}>
              <label>Начальный капитал → кошелёк</label>
              <input value={wallet} onChange={(e) => setWallet(e.target.value)} />
            </div>
            <label className="btn" style={{ alignSelf: 'flex-end' }}>
              {busy ? <div className="spinner" /> : <Upload size={15} />} Выбрать файл
              <input
                type="file"
                accept=".xlsx"
                hidden
                onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])}
              />
            </label>
          </div>
          <div className="small muted">
            Операции → кошельки по столбцу «Способ», категории, цели периодов и цели по умолчанию.
            Повторный импорт пропускает уже загруженные строки. Лист «Фьючерсы» не импортируется.
          </div>
        </div>
      </div>
      {rep && (
        <div className="stack" style={{ marginTop: 12 }}>
          <div className="ok-box">
            Операций: {rep.added} · пропущено дублей: {rep.duplicates} · целей периодов: {rep.goals}
            {rep.initial ? ` · начальный капитал ${num(rep.initial, 2)} ₽ на ${rep.start}` : ''}
            {rep.wallets.length ? ` · новые кошельки: ${rep.wallets.join(', ')}` : ''}
            {rep.categories.length ? ` · новые категории: ${rep.categories.join(', ')}` : ''}
          </div>
          {rep.errors.length > 0 && (
            <div className="warn-box">
              {rep.errors.slice(0, 10).map((x) => (
                <div key={x}>{x}</div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  )
}

function Backups() {
  const toast = useToast()
  const query = useQuery({
    queryKey: ['backups'],
    queryFn: () => api.get<{ name: string; size: number; created: string }[]>('/api/backup'),
  })
  const [busy, setBusy] = useState(false)
  const make = async () => {
    setBusy(true)
    try {
      const backup = await api.post<{ name: string }>('/api/backup')
      toast('ok', `Бэкап создан: ${backup.name}`)
      query.refetch()
      window.location.href = `/api/backup/${backup.name}`
    } finally {
      setBusy(false)
    }
  }
  const remove = async (name: string) => {
    if (!confirm(`Удалить бэкап ${name}? Восстановить его будет нельзя.`)) return
    try {
      await api.del(`/api/backup/${name}`)
      query.refetch()
    } catch (err) {
      toast('error', (err as Error).message)
    }
  }
  return (
    <div className="card">
      <div className="card-head">
        <Archive size={18} />
        <h3>Бэкапы</h3>
        <span className="hint">zip папки data/ (база + скриншоты), хранятся в data/backups</span>
        <div className="right">
          <button className="btn btn-primary" onClick={make} disabled={busy}>
            {busy ? <div className="spinner" /> : <Archive size={15} />} Создать бэкап
          </button>
        </div>
      </div>
      {(query.data ?? []).length === 0 ? (
        <div className="muted small">Бэкапов пока нет</div>
      ) : (
        <table className="table">
          <tbody>
            {query.data!.map((b) => (
              <tr key={b.name}>
                <td>{b.name}</td>
                <td className="muted">{fmtDateTime(b.created)}</td>
                <td className="r num">{num(b.size / 1024 / 1024, 1)} МБ</td>
                <td className="r nowrap">
                  <a className="btn btn-sm" href={`/api/backup/${b.name}`}>
                    <Download size={13} /> Скачать
                  </a>{' '}
                  <button className="icon-btn" title="Удалить бэкап" onClick={() => remove(b.name)}>
                    <Trash2 size={13} />
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <div className="small muted" style={{ marginTop: 8 }}>
        Восстановление: остановите приложение, распакуйте архив в корень проекта с заменой папки
        data/ и запустите снова (см. README).
      </div>
    </div>
  )
}

export default function ImportExport() {
  const params = useScopeParams()
  return (
    <>
      <div className="page-head">
        <h1>Импорт и экспорт</h1>
      </div>
      <div className="stack">
        <div className="card">
          <div className="card-head">
            <Download size={18} />
            <h3>Экспорт журнала сделок</h3>
            <span className="hint">текущий счёт, валюта и фильтры</span>
          </div>
          <div className="row wrap">
            <a className="btn btn-primary" href={downloadUrl('/api/export/xlsx', params)}>
              <FileSpreadsheet size={15} /> Полная книга Excel (.xlsx) со скриншотами
            </a>
            <a
              className="btn"
              href={downloadUrl('/api/export/xlsx', { ...params, images: 'false' })}
            >
              <FileSpreadsheet size={15} /> Excel без картинок (лёгкий)
            </a>
            <a className="btn" href={downloadUrl('/api/export/csv', params)}>
              <Download size={15} /> CSV журнала (UTF-8, «;»)
            </a>
          </div>
          <div className="small muted" style={{ marginTop: 10 }}>
            Листы как в вашей книге (Дашборд, Лимиты, Цели, Журнал сделок с теми же 42 колонками,
            Скрины с картинками, День/Неделя/Месяц/Квартал/Год) + все поля приложения, разбивки,
            данные графиков, счета, движения средств, заметки, справочники и курсы ЦБ. Файл можно
            импортировать обратно — сделки, скриншоты, параметры счёта и выплаты восстановятся.
          </div>
        </div>
        <ExcelImport />
        <CsvImport />
        <FinanceIO />
        <Backups />
      </div>
    </>
  )
}
