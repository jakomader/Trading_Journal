import { Check, Lock, Play } from 'lucide-react'
import { useEffect, useState } from 'react'
import Buddy from '../components/Buddy'
import HeroPicker from '../components/HeroPicker'
import { Loading } from '../components/ui'
import { SECTION_CHOICES } from '../components/Welcome'
import { emit, EVENTS, useProfile, useSaveProfile, type ProfileEdit } from '../profile'
import { useApp, useToast } from '../store'
import { THEMES } from '../themes'

export default function ProfilePage() {
  const { data: profile } = useProfile()
  const save = useSaveProfile()
  const toast = useToast()
  const { theme, setTheme } = useApp()
  const [name, setName] = useState('')
  useEffect(() => setName(profile?.name ?? ''), [profile?.name])
  if (!profile) return <Loading />

  const set = (data: ProfileEdit, cheer = false) =>
    save.mutate(data, {
      onSuccess: () => cheer && emit(EVENTS.cheer),
      onError: (err) => toast('error', err.message),
    })
  const saveName = () => name.trim() !== profile.name && set({ name: name.trim() })

  return (
    <div className="profile">
      <section className="profile-scene">
        <Buddy size={250} />
        <div className="profile-ground" />
      </section>
      <div className="stack">
        <section className="card">
          <input
            className="profile-name"
            value={name}
            maxLength={40}
            placeholder="Ваше имя"
            aria-label="Имя"
            onChange={(e) => setName(e.target.value)}
            onBlur={saveName}
            onKeyDown={(e) => e.key === 'Enter' && e.currentTarget.blur()}
          />
          <HeroPicker
            hero={profile.hero}
            color={profile.color}
            onHero={(hero) => set({ hero }, true)}
            onColor={(color) => set({ color })}
          />
        </section>
        <section className="card">
          <div className="card-head">
            <h3>Вещи</h3>
            <span className="hint">
              открыто {profile.items.filter((i) => i.open).length} из {profile.items.length}
            </span>
          </div>
          <div className="wardrobe">
            {profile.items.map((item) => {
              const on = profile.item === item.id
              return (
                <button
                  key={item.id}
                  className={`thing ${item.open ? '' : 'locked'} ${on ? 'on' : ''}`}
                  disabled={!item.open}
                  aria-pressed={on}
                  onClick={() => set({ item: on ? null : item.id }, !on)}
                >
                  <Buddy
                    face={item.id !== 'scarf' && item.id !== 'backpack'}
                    size={76}
                    look={{ item: item.id }}
                  />
                  <b>
                    {on ? <Check size={14} /> : !item.open && <Lock size={13} />} {item.name}
                  </b>
                  <span className="small muted">
                    {on ? 'Надето' : item.open ? 'Надеть' : item.how}
                  </span>
                  {!item.open && (
                    <span className="thing-bar">
                      <span className="progress">
                        <span style={{ width: `${(item.done / item.total) * 100}%` }} />
                      </span>
                      <span className="small num">
                        {item.done} / {item.total}
                      </span>
                    </span>
                  )}
                </button>
              )
            })}
          </div>
          <p className="small muted profile-note">
            Вещи даются за ведение журнала. За прибыль их нет: она зависит и от рынка.
          </p>
        </section>
        <section className="card">
          <div className="card-head">
            <h3>Разделы в меню</h3>
          </div>
          <div className="choices row3">
            {SECTION_CHOICES.map((c) => (
              <button
                key={c.id}
                className={`choice ${profile.sections === c.id ? 'on' : ''}`}
                aria-pressed={profile.sections === c.id}
                onClick={() => set({ sections: c.id })}
              >
                <b>{c.title}</b>
                <span>{c.text}</span>
              </button>
            ))}
          </div>
        </section>
        <section className="card">
          <div className="card-head">
            <h3>Тема</h3>
          </div>
          <div className="themes">
            {THEMES.map((t) => (
              <button
                key={t.id}
                className={`theme-card ${theme === t.id ? 'on' : ''}`}
                aria-pressed={theme === t.id}
                onClick={() => setTheme(t.id)}
              >
                <span style={{ background: t.swatch[0] }}>
                  <i style={{ background: t.swatch[1] }} />
                  <i style={{ background: t.swatch[2] }} />
                  <i style={{ background: t.swatch[3] }} />
                </span>
                {t.name}
              </button>
            ))}
          </div>
        </section>
        <div>
          <button className="btn" onClick={() => emit(EVENTS.tour)}>
            <Play size={15} /> Пройти обучение ещё раз
          </button>
        </div>
      </div>
    </div>
  )
}
