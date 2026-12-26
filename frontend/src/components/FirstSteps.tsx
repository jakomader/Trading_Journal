import { Check, ChevronRight, X } from 'lucide-react'
import { useNavigate } from 'react-router-dom'
import { emit, EVENTS, useProfile, useSaveProfile } from '../profile'

/** Первые шаги: отмечаются сами по записям журнала, исчезают, когда всё сделано. */
export default function FirstSteps() {
  const { data } = useProfile()
  const save = useSaveProfile()
  const nav = useNavigate()
  if (!data || !data.created || data.steps_hidden || data.steps.every((s) => s.done)) return null
  const done = data.steps.filter((s) => s.done).length
  return (
    <section className="card first-steps">
      <div className="card-head">
        <h3>С чего начать</h3>
        <span className="hint">
          {done} из {data.steps.length}
        </span>
        <div className="right">
          <button
            className="icon-btn quiet"
            title="Больше не показывать"
            aria-label="Больше не показывать"
            onClick={() => save.mutate({ steps_hidden: true })}
          >
            <X size={16} />
          </button>
        </div>
      </div>
      <ol>
        {data.steps.map((s, i) => (
          <li key={s.id} className={s.done ? 'done' : ''}>
            <button
              disabled={s.done}
              onClick={() => {
                nav(s.to)
                if (s.id === 'operation') emit(EVENTS.addOperation)
              }}
            >
              <i>{s.done ? <Check size={15} /> : i + 1}</i>
              {s.title}
              {!s.done && <ChevronRight size={16} />}
            </button>
          </li>
        ))}
      </ol>
    </section>
  )
}
