import { useCallback, useEffect, useLayoutEffect, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { emit, EVENTS, useProfile, useSaveProfile } from '../profile'
import Buddy from './Buddy'

interface Stop {
  target: string
  path: string
  title: string
  text: string
}

const PAD = 8
const CARD = 330

/** Обучение: персонаж по очереди показывает основные места журнала. */
export default function Tour() {
  const { data: profile } = useProfile()
  const save = useSaveProfile()
  const nav = useNavigate()
  const { pathname } = useLocation()
  const [index, setIndex] = useState<number | null>(null)
  const [box, setBox] = useState<DOMRect | null>(null)
  const sections = profile?.sections ?? 'both'
  const trade = sections === 'trade'
  const home = trade ? '/trading' : '/'

  const stops: Stop[] = [
    ...(sections === 'both'
      ? [
          {
            target: 'sections',
            path: home,
            title: 'Два раздела',
            text: 'Личные деньги и сделки живут отдельно, у каждого раздела своё меню.',
          },
        ]
      : []),
    {
      target: 'add',
      path: home,
      title: trade ? 'Записать сделку' : 'Записать трату или доход',
      text: trade
        ? 'Самая нужная кнопка. На клавиатуре это клавиша N.'
        : 'Самая нужная кнопка, на клавиатуре это O. В трейдинге на её месте «Сделка», клавиша N.',
    },
    {
      target: 'tabs',
      path: trade ? '/stats' : '/fin/operations',
      title: 'Вкладки',
      text: trade
        ? 'Похожие страницы собраны вместе. В «Анализе» лежат статистика, графики, отчёты и бэктесты.'
        : 'Похожие страницы собраны вместе. В «Операциях» лежат бюджеты и регулярные платежи.',
    },
    {
      target: 'me',
      path: home,
      title: 'Профиль',
      text: 'Здесь вещи для персонажа, темы оформления, настройки и импорт. Обучение можно включить ещё раз.',
    },
  ]
  const stop = index === null ? undefined : stops[index]

  useEffect(() => {
    const start = () => setIndex(0)
    window.addEventListener(EVENTS.tour, start)
    return () => window.removeEventListener(EVENTS.tour, start)
  }, [])

  useEffect(() => {
    if (stop && pathname !== stop.path) nav(stop.path)
  }, [stop?.path, index]) // eslint-disable-line react-hooks/exhaustive-deps

  // Место на странице может появиться не сразу и сдвинуться при загрузке данных
  useLayoutEffect(() => {
    if (!stop) return
    let frame = 0
    const measure = () => {
      const el = document.querySelector(`[data-tour="${stop.target}"]`)
      const next = el?.getBoundingClientRect() ?? null
      setBox((prev) =>
        prev && next && prev.x === next.x && prev.y === next.y && prev.width === next.width
          ? prev
          : next,
      )
      frame = requestAnimationFrame(measure)
    }
    measure()
    return () => cancelAnimationFrame(frame)
  }, [stop?.target, pathname]) // eslint-disable-line react-hooks/exhaustive-deps

  const { mutate } = save
  const finish = useCallback(() => {
    setIndex(null)
    mutate({ tour_done: true })
  }, [mutate])
  const last = index === stops.length - 1
  const next = useCallback(() => {
    if (!last) setIndex((i) => (i ?? 0) + 1)
    else {
      finish()
      nav(home)
      emit(EVENTS.cheer)
    }
  }, [last, finish, nav, home])

  useEffect(() => {
    if (index === null) return
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') finish()
      if (e.key === 'ArrowRight') next()
      if (e.key === 'ArrowLeft') setIndex((i) => Math.max(0, (i ?? 0) - 1))
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [index, finish, next])

  if (!stop || index === null) return null
  const width = window.innerWidth
  const height = window.innerHeight
  const area = box ?? new DOMRect(width / 2, height / 2, 0, 0)
  // Подсказка справа от узкого места в меню, под местом в шапке
  const side = area.right < 260
  const left = side ? area.right + 28 : Math.max(16, Math.min(area.left, width - CARD - 24))
  const top = side
    ? Math.max(16, Math.min(area.top - 20, height - 250))
    : Math.min(area.bottom + 24, height - 250)
  return (
    <div className="tour" role="dialog" aria-modal="true" aria-label="Обучение">
      <div
        className="tour-hole"
        style={{
          transform: `translate(${area.left - PAD}px, ${area.top - PAD}px)`,
          width: area.width + PAD * 2,
          height: area.height + PAD * 2,
        }}
      />
      <div
        className="tour-card"
        style={{ transform: `translate(${left}px, ${top}px)`, width: CARD }}
      >
        <div className="tour-buddy">
          <Buddy size={96} wave />
        </div>
        <div key={index} className="tour-text">
          <h3>{stop.title}</h3>
          <p>{stop.text}</p>
        </div>
        <div className="row">
          <span className="tour-dots" aria-label={`Шаг ${index + 1} из ${stops.length}`}>
            {stops.map((s, i) => (
              <i key={s.target} className={i === index ? 'on' : ''} />
            ))}
          </span>
          <span className="grow" />
          {!last && (
            <button className="btn btn-ghost btn-sm" onClick={finish}>
              Пропустить
            </button>
          )}
          <button className="btn btn-primary btn-sm" onClick={next} autoFocus>
            {last ? 'Готово' : 'Дальше'}
          </button>
        </div>
      </div>
    </div>
  )
}
