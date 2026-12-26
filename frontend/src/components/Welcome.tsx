import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { emit, EVENTS, useSaveProfile } from '../profile'
import type { HeroColor, HeroId, Sections } from '../profile'
import { useToast } from '../store'
import Buddy from './Buddy'
import HeroPicker from './HeroPicker'

export const SECTION_CHOICES: { id: Sections; title: string; text: string }[] = [
  { id: 'both', title: 'Деньги и трейдинг', text: 'Капитал, расходы, цели и журнал сделок' },
  { id: 'money', title: 'Только деньги', text: 'Доходы, расходы, бюджеты и накопления' },
  { id: 'trade', title: 'Только трейдинг', text: 'Сделки, лимиты, статистика и разборы' },
]

/** Знакомство при первом запуске: персонаж, имя и нужные разделы. */
export default function Welcome() {
  const nav = useNavigate()
  const toast = useToast()
  const save = useSaveProfile()
  const [step, setStep] = useState(0)
  const [name, setName] = useState('')
  const [hero, setHero] = useState<HeroId>('fox')
  const [color, setColor] = useState<HeroColor>('red')
  const [sections, setSections] = useState<Sections>('both')

  const finish = async (tour: boolean) => {
    try {
      await save.mutateAsync({ name: name.trim(), hero, color, sections, tour_done: !tour })
      nav(sections === 'trade' ? '/trading' : '/')
      if (tour) setTimeout(() => emit(EVENTS.tour), 400)
    } catch (err) {
      toast('error', (err as Error).message)
    }
  }

  return (
    <div className="welcome" role="dialog" aria-modal="true" aria-label="Знакомство с журналом">
      <div className="welcome-box">
        <div className="welcome-scene">
          <Buddy key={hero} size={230} wave look={{ hero, color, item: null }} />
        </div>
        {step === 0 ? (
          <form
            className="welcome-form"
            onSubmit={(e) => {
              e.preventDefault()
              setStep(1)
            }}
          >
            <h1>Здравствуйте!</h1>
            <p>Это журнал для денег и сделок. Выберите, кто будет вести его вместе с вами.</p>
            <HeroPicker hero={hero} color={color} onHero={setHero} onColor={setColor} />
            <div className="field">
              <label htmlFor="welcome-name">Как к вам обращаться</label>
              <input
                id="welcome-name"
                value={name}
                maxLength={40}
                placeholder="Можно оставить пустым"
                onChange={(e) => setName(e.target.value)}
                autoFocus
              />
            </div>
            <div className="welcome-foot">
              <span className="muted small">Шаг 1 из 2</span>
              <button className="btn btn-primary btn-lg">Дальше</button>
            </div>
          </form>
        ) : (
          <div className="welcome-form">
            <h1>Что будете вести?</h1>
            <p>Лишний раздел спрячем из меню. Вернуть его можно в профиле.</p>
            <div className="choices">
              {SECTION_CHOICES.map((c) => (
                <button
                  key={c.id}
                  className={`choice ${sections === c.id ? 'on' : ''}`}
                  aria-pressed={sections === c.id}
                  onClick={() => setSections(c.id)}
                >
                  <b>{c.title}</b>
                  <span>{c.text}</span>
                </button>
              ))}
            </div>
            <div className="welcome-foot">
              <button className="btn btn-ghost" onClick={() => setStep(0)}>
                Назад
              </button>
              <span className="grow" />
              <button className="btn" disabled={save.isPending} onClick={() => finish(false)}>
                Разберусь сам
              </button>
              <button
                className="btn btn-primary btn-lg"
                disabled={save.isPending}
                onClick={() => finish(true)}
              >
                Показать, что где
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
