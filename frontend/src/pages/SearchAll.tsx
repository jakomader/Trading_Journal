import { useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { api } from '../api'
import { Empty, Loading } from '../components/ui'
import { fmtDate } from '../format'

interface Hit { type: string; url: string; date: string; title: string; where: string; snippet: string }

function Mark({ text, q }: { text: string; q: string }) {
  const i = text.toLowerCase().indexOf(q.toLowerCase())
  if (i < 0 || !q) return <>{text}</>
  return <>{text.slice(0, i)}<mark>{text.slice(i, i + q.length)}</mark>{text.slice(i + q.length)}</>
}

/** Поиск по всему, что написано: комментарии и разборы сделок, обновления, причины, заметки, карточки, выводы отчётов. */
export default function SearchAll() {
  const [sp, setSp] = useSearchParams()
  const [text, setText] = useState(sp.get('q') ?? '')
  const q = sp.get('q') ?? ''
  useEffect(() => {
    const t = setTimeout(() => text !== q && setSp(text ? { q: text } : {}), 300)
    return () => clearTimeout(t)
  }, [text, q, setSp])
  const r = useQuery({ queryKey: ['search-all', q], queryFn: () => api.get<{ items: Hit[] }>('/api/search/all', { q }), enabled: q.trim().length >= 2 })
  return (
    <>
      <div className="page-head"><h1>Поиск</h1><span className="sub">во всём, что вы написали: сделки, обновления, заметки, планы, карточки, выводы отчётов</span></div>
      <input autoFocus className="grow" style={{ width: '100%', marginBottom: 16 }} placeholder="Например: «передвинул стоп»" value={text} onChange={(e) => setText(e.target.value)} />
      {q.trim().length < 2 ? null : r.isLoading ? <Loading /> : !r.data?.items.length ? <Empty>Ничего не найдено.</Empty> : (
        <div className="card">
          <div className="small muted" style={{ marginBottom: 6 }}>Найдено: {r.data.items.length}</div>
          {r.data.items.map((h, i) => (
            <div key={i} className="search-hit">
              <div className="row"><Link to={h.url}><b>{h.title}</b></Link><span className="badge">{h.where}</span><span className="grow" /><span className="small muted">{fmtDate(h.date)}</span></div>
              <div className="small" style={{ marginTop: 4 }}><Mark text={h.snippet} q={q} /></div>
            </div>
          ))}
        </div>
      )}
    </>
  )
}
