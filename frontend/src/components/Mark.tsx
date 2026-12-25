/** Знак журнала: перо самописца чертит линию на ленте. Цвета - чернила и бумага текущего места. */
export function Mark({
  size = 28,
  ink = 'var(--text)',
  paper = 'var(--bg-elev)',
  pen = 'var(--critical)',
}: {
  size?: number
  ink?: string
  paper?: string
  pen?: string
}) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden>
      <rect width="32" height="32" fill={ink} />
      {[5, 12.33, 19.66, 27].map((y) => (
        <circle key={y} cx="4.5" cy={y} r="1.6" fill={paper} />
      ))}
      <path
        d="M9 21h4l3-9 4 13 3-9h3"
        fill="none"
        stroke={paper}
        strokeWidth="2.2"
        strokeLinejoin="miter"
      />
      <circle cx="27" cy="16" r="2.8" fill={pen} />
    </svg>
  )
}
