import { useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { api } from '../api'
import { Empty, Loading } from '../components/ui'
import { fmtDate } from '../format'

interface Hit {
  type: string
  url: string
  date: string
  title: string
  where: string
  snippet: string
}

function Mark({ text, search }: { text: string; search: string }) {
  const start = text.toLowerCase().indexOf(search.toLowerCase())
  if (start < 0 || !search) return <>{text}</>
  return (
    <>
      {text.slice(0, start)}
      <mark>{text.slice(start, start + search.length)}</mark>
      {text.slice(start + search.length)}
    </>
  )
}

/** Поиск по всему, что написано: комментарии и разборы сделок, обновления, причины, заметки, карточки, выводы отчётов. */
export default function SearchAll() {
  const [searchParams, setSearchParams] = useSearchParams()
  const [text, setText] = useState(searchParams.get('q') ?? '')
  const search = searchParams.get('q') ?? ''
  useEffect(() => {
    const timer = setTimeout(() => text !== search && setSearchParams(text ? { q: text } : {}), 300)
    return () => clearTimeout(timer)
  }, [text, search, setSearchParams])
  const r = useQuery({
    queryKey: ['search-all', search],
    queryFn: () => api.get<{ items: Hit[] }>('/api/search/all', { q: search }),
    enabled: search.trim().length >= 2,
  })
  return (
    <>
      <div className="page-head">
        <h1>Поиск</h1>
        <span className="sub">
          во всём, что вы написали: сделки, обновления, заметки, планы, карточки, выводы отчётов
        </span>
      </div>
      <input
        autoFocus
        className="grow"
        style={{ width: '100%', marginBottom: 16 }}
        placeholder="Например: «передвинул стоп»"
        value={text}
        onChange={(e) => setText(e.target.value)}
      />
      {search.trim().length < 2 ? null : r.isLoading ? (
        <Loading />
      ) : !r.data?.items.length ? (
        <Empty>Ничего не найдено.</Empty>
      ) : (
        <div className="card">
          <div className="small muted" style={{ marginBottom: 6 }}>
            Найдено: {r.data.items.length}
          </div>
          {r.data.items.map((h, i) => (
            <div key={i} className="search-hit">
              <div className="row">
                <Link to={h.url}>
                  <b>{h.title}</b>
                </Link>
                <span className="badge">{h.where}</span>
                <span className="grow" />
                <span className="small muted">{fmtDate(h.date)}</span>
              </div>
              <div className="small" style={{ marginTop: 4 }}>
                <Mark text={h.snippet} search={search} />
              </div>
            </div>
          ))}
        </div>
      )}
    </>
  )
}
