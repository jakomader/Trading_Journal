import { useEffect, useState } from 'react'
import { EVENTS, HERO_COLORS, useProfile } from '../profile'
import type { HeroColor, HeroId, ItemId } from '../profile'

export type Mood = 'calm' | 'happy' | 'worried' | 'sleep'

const INK = '#17221c'
const MINT = '#f0f4ec'
const OCHRE = '#e0a21a'
const LEG = '#46574d'
const BROWN = '#7a4a2e'
const RED = '#d0321e'
const BLUE = '#2340b8'

interface Look {
  hero: HeroId
  color: HeroColor
  item: ItemId | null
}

function Ears({ hero, main, dark }: { hero: HeroId; main: string; dark: string }) {
  if (hero === 'fox')
    return (
      <>
        <path d="M31 40 L30 7 L55 26 Z" fill={main} />
        <path d="M89 40 L90 7 L65 26 Z" fill={main} />
        <path d="M36 28 L35.5 16 L45 24 Z" fill={INK} />
        <path d="M84 28 L84.5 16 L75 24 Z" fill={INK} />
      </>
    )
  if (hero === 'bear')
    return (
      <>
        <circle cx="35" cy="24" r="11" fill={main} />
        <circle cx="85" cy="24" r="11" fill={main} />
        <circle cx="35" cy="24" r="5" fill={dark} />
        <circle cx="85" cy="24" r="5" fill={dark} />
      </>
    )
  if (hero === 'bull')
    return (
      <>
        <path d="M37 28 C22 27 16 17 19 5 C24 14 32 17 44 18 Z" fill={MINT} />
        <path d="M83 28 C98 27 104 17 101 5 C96 14 88 17 76 18 Z" fill={MINT} />
        <ellipse cx="27" cy="38" rx="10" ry="6" fill={dark} transform="rotate(14 27 38)" />
        <ellipse cx="93" cy="38" rx="10" ry="6" fill={dark} transform="rotate(-14 93 38)" />
      </>
    )
  return (
    <>
      <path d="M31 38 L28 11 L54 23 Z" fill={main} />
      <path d="M89 38 L92 11 L66 23 Z" fill={main} />
    </>
  )
}

function Face({ hero, main, dark }: { hero: HeroId; main: string; dark: string }) {
  if (hero === 'fox')
    return (
      <>
        <path
          d="M60 19 C80 19 93 30 93 46 C93 60 74 71 60 78 C46 71 27 60 27 46 C27 30 40 19 60 19 Z"
          fill={main}
        />
        <path d="M27.5 50 C40 50 52 56 60 78 C46 71 29 62 27.5 50 Z" fill={MINT} />
        <path d="M92.5 50 C80 50 68 56 60 78 C74 71 91 62 92.5 50 Z" fill={MINT} />
        <ellipse cx="60" cy="73" rx="6" ry="4.6" fill={INK} />
      </>
    )
  if (hero === 'bear')
    return (
      <>
        <circle cx="60" cy="47" r="32" fill={main} />
        <ellipse cx="60" cy="61" rx="15" ry="11.5" fill={MINT} />
        <ellipse cx="60" cy="56" rx="6" ry="4.4" fill={INK} />
        <path d="M60 60 V64 M54 65 Q57 68.5 60 65 Q63 68.5 66 65" className="buddy-line" />
      </>
    )
  if (hero === 'bull')
    return (
      <>
        <path
          d="M60 17 C80 17 89 27 88 43 C87 58 82 74 60 74 C38 74 33 58 32 43 C31 27 40 17 60 17 Z"
          fill={main}
        />
        <path d="M46 19 Q50 33 56 25 Q60 36 64 25 Q70 33 74 19 Q60 11 46 19 Z" fill={dark} />
        <rect x="38" y="55" width="44" height="22" rx="11" fill={MINT} />
        <circle cx="51" cy="65" r="2.7" fill={INK} />
        <circle cx="69" cy="65" r="2.7" fill={INK} />
      </>
    )
  return (
    <>
      <ellipse cx="60" cy="48" rx="33" ry="31" fill={main} />
      <circle cx="46" cy="46" r="14.5" fill={MINT} />
      <circle cx="74" cy="46" r="14.5" fill={MINT} />
      <path d="M54 55 H66 L60 66 Z" fill={hero === 'owl' && main === OCHRE ? RED : OCHRE} />
    </>
  )
}

function Eyes({ hero, mood }: { hero: HeroId; mood: Mood }) {
  const r = hero === 'owl' ? 6 : 4.2
  if (mood === 'happy')
    return (
      <path
        d="M40 47 Q46 39.5 52 47 M68 47 Q74 39.5 80 47"
        className="buddy-line"
        strokeWidth="3.4"
      />
    )
  if (mood === 'sleep')
    return (
      <path d="M40 45 Q46 50 52 45 M68 45 Q74 50 80 45" className="buddy-line" strokeWidth="3" />
    )
  return (
    <>
      <g className="buddy-eyes">
        <circle cx="46" cy="46" r={r} fill={INK} />
        <circle cx="74" cy="46" r={r} fill={INK} />
        <circle cx="47.4" cy="44.4" r={r * 0.32} fill={MINT} />
        <circle cx="75.4" cy="44.4" r={r * 0.32} fill={MINT} />
      </g>
      {mood === 'worried' && (
        <path d="M38 37 L50 33 M82 37 L70 33" className="buddy-line" strokeWidth="3" />
      )}
    </>
  )
}

function Worn({ item }: { item: ItemId | null }) {
  if (item === 'glasses')
    return (
      <g fill="none" stroke={INK} strokeWidth="3">
        <circle cx="46" cy="46" r="10.5" fill="#fff" fillOpacity="0.35" />
        <circle cx="74" cy="46" r="10.5" fill="#fff" fillOpacity="0.35" />
        <path d="M56.5 45 Q60 42 63.5 45" />
      </g>
    )
  if (item === 'cap')
    return (
      <>
        <path d="M33 30 C33 6 87 6 87 30 Z" fill={BLUE} />
        <path d="M60 25 H104 Q107 33 98 33 H60 Z" fill={INK} />
        <circle cx="60" cy="11.5" r="3.2" fill={MINT} />
      </>
    )
  if (item === 'hat')
    return (
      <>
        <path d="M40 27 L44 2 Q60 -4 76 2 L80 27 Z" fill={BROWN} />
        <path d="M41 19 H79 L80 27 H40 Z" fill={OCHRE} />
        <ellipse cx="60" cy="28" rx="39" ry="6" fill={BROWN} />
      </>
    )
  if (item === 'headphones')
    return (
      <>
        <path d="M27 48 C22 2 98 2 93 48" fill="none" stroke={BLUE} strokeWidth="6" />
        <rect x="19" y="38" width="14" height="24" rx="7" fill={OCHRE} />
        <rect x="87" y="38" width="14" height="24" rx="7" fill={OCHRE} />
      </>
    )
  return null
}

function Head({ look, mood }: { look: Look; mood: Mood }) {
  const main = HERO_COLORS.find((c) => c.id === look.color)?.value ?? HERO_COLORS[0].value
  const dark = `color-mix(in srgb, ${main} 72%, ${INK})`
  return (
    <g className="buddy-head">
      <Ears hero={look.hero} main={main} dark={dark} />
      <Face hero={look.hero} main={main} dark={dark} />
      <Eyes hero={look.hero} mood={mood} />
      <Worn item={look.item} />
    </g>
  )
}

function Body({ look, left, right }: { look: Look; left?: boolean; right?: boolean }) {
  const main = HERO_COLORS.find((c) => c.id === look.color)?.value ?? HERO_COLORS[0].value
  const dark = `color-mix(in srgb, ${main} 72%, ${INK})`
  const scarf = look.color === 'ochre' ? RED : OCHRE
  return (
    <>
      {look.hero === 'fox' && (
        <g className="buddy-tail">
          <path d="M80 128 C104 134 118 116 112 88 C100 94 88 106 78 112 Z" fill={main} />
          <path d="M112 88 C115 101 113 110 109 117 C102 112 99 104 100 97 Z" fill={MINT} />
        </g>
      )}
      {look.item === 'backpack' && (
        <rect x="24" y="80" width="72" height="44" rx="14" fill={BLUE} />
      )}
      <g className="buddy-leg l">
        <path d="M49 126 V143" stroke={LEG} strokeWidth="9" />
        <path d="M41 146.5 H53" stroke={LEG} strokeWidth="7" strokeLinecap="round" />
      </g>
      <g className="buddy-leg r">
        <path d="M71 126 V143" stroke={LEG} strokeWidth="9" />
        <path d="M67 146.5 H79" stroke={LEG} strokeWidth="7" strokeLinecap="round" />
      </g>
      <path
        d="M60 68 C79 68 87 90 87 110 C87 126 77 133 60 133 C43 133 33 126 33 110 C33 90 41 68 60 68 Z"
        fill={main}
      />
      <path
        d="M60 84 C70 84 76 96 76 110 C76 121 70 126 60 126 C50 126 44 121 44 110 C44 96 50 84 60 84 Z"
        fill={MINT}
      />
      {look.item === 'backpack' && (
        <path d="M43 78 V112 M77 78 V112" stroke={BLUE} strokeWidth="6" strokeLinecap="round" />
      )}
      <path
        d={left ? 'M39 90 Q20 86 16 66' : 'M39 88 Q27 98 30 113'}
        className="buddy-arm l"
        fill="none"
        stroke={dark}
        strokeWidth="11"
        strokeLinecap="round"
      />
      <path
        d={right ? 'M81 90 Q100 86 104 66' : 'M81 88 Q93 98 90 113'}
        className="buddy-arm r"
        fill="none"
        stroke={dark}
        strokeWidth="11"
        strokeLinecap="round"
      />
      {look.item === 'scarf' && (
        <>
          <path d="M70 82 L82 108 L70 111 L62 84 Z" fill={scarf} />
          <path
            d="M37 79 Q60 95 83 79"
            stroke={scarf}
            strokeWidth="11"
            strokeLinecap="round"
            fill="none"
          />
        </>
      )}
    </>
  )
}

/** Персонаж из профиля. Можно передать другой вид - так сделан выбор в профиле и знакомстве. */
export default function Buddy({
  size = 120,
  mood = 'calm',
  face,
  wave,
  look,
  walking,
  x,
  y,
}: {
  size?: number
  mood?: Mood
  /** Только голова: для меню и уведомлений */
  face?: boolean
  wave?: boolean
  look?: Partial<Look>
  walking?: boolean
  /** Положение внутри другого рисунка */
  x?: number
  y?: number
}) {
  const { data } = useProfile()
  const [cheer, setCheer] = useState(false)
  useEffect(() => {
    let timer = 0
    const onCheer = () => {
      setCheer(true)
      window.clearTimeout(timer)
      timer = window.setTimeout(() => setCheer(false), 1400)
    }
    window.addEventListener(EVENTS.cheer, onCheer)
    return () => {
      window.removeEventListener(EVENTS.cheer, onCheer)
      window.clearTimeout(timer)
    }
  }, [])

  const current: Look = {
    hero: look?.hero ?? data?.hero ?? 'fox',
    color: look?.color ?? data?.color ?? 'red',
    item: look?.item !== undefined ? look.item : (data?.item ?? null),
  }
  const state = [cheer && 'cheer', wave && 'wave', walking && 'walking', mood].filter(Boolean)
  return (
    <svg
      className={`buddy ${state.join(' ')}`}
      viewBox={face ? '12 -4 96 88' : '0 -4 120 156'}
      width={face ? size * (96 / 88) : size * (120 / 156)}
      height={size}
      x={x}
      y={y}
      aria-hidden="true"
    >
      <g className="buddy-all">
        {!face && <Body look={current} left={cheer} right={cheer || wave} />}
        <Head look={current} mood={cheer ? 'happy' : mood} />
      </g>
    </svg>
  )
}
