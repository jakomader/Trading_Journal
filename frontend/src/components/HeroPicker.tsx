import { HERO_COLORS, HEROES, type HeroColor, type HeroId } from '../profile'
import Buddy from './Buddy'

/** Выбор зверя и цвета: в знакомстве и в профиле. */
export default function HeroPicker({
  hero,
  color,
  onHero,
  onColor,
}: {
  hero: HeroId
  color: HeroColor
  onHero: (h: HeroId) => void
  onColor: (c: HeroColor) => void
}) {
  return (
    <>
      <div className="heroes" role="radiogroup" aria-label="Персонаж">
        {HEROES.map((h) => (
          <button
            key={h.id}
            type="button"
            role="radio"
            aria-checked={hero === h.id}
            className={`hero ${hero === h.id ? 'on' : ''}`}
            onClick={() => onHero(h.id)}
          >
            <Buddy face size={64} look={{ hero: h.id, color, item: null }} />
            {h.name}
          </button>
        ))}
      </div>
      <div className="paints" role="radiogroup" aria-label="Цвет">
        {HERO_COLORS.map((c) => (
          <button
            key={c.id}
            type="button"
            role="radio"
            aria-checked={color === c.id}
            aria-label={c.name}
            title={c.name}
            className={`paint ${color === c.id ? 'on' : ''}`}
            style={{ background: c.value }}
            onClick={() => onColor(c.id)}
          />
        ))}
      </div>
    </>
  )
}
