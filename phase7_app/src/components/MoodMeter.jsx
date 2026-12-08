export default function MoodMeter({ mood }) {
  if (!mood) return null
  const { label, score, color } = mood

  // SVG arc gauge
  const r = 54, cx = 70, cy = 70
  const startAngle = -180
  const endAngle = 0
  const angle = startAngle + (score / 100) * 180
  const toRad = (a) => (a * Math.PI) / 180
  const needleX = cx + r * Math.cos(toRad(angle))
  const needleY = cy + r * Math.sin(toRad(angle))

  const arcPath = (a1, a2, col) => {
    const x1 = cx + r * Math.cos(toRad(a1))
    const y1 = cy + r * Math.sin(toRad(a1))
    const x2 = cx + r * Math.cos(toRad(a2))
    const y2 = cy + r * Math.sin(toRad(a2))
    return <path d={`M${x1},${y1} A${r},${r} 0 0,1 ${x2},${y2}`} stroke={col} strokeWidth="10" fill="none" strokeLinecap="round" />
  }

  return (
    <div className="mood-meter">
      <svg width="140" height="80" viewBox="0 0 140 80">
        {arcPath(-180, -120, '#ff4444')}
        {arcPath(-120, -60, '#ffaa00')}
        {arcPath(-60, 0, '#00c853')}
        <line
          x1={cx} y1={cy}
          x2={needleX} y2={needleY}
          stroke={color} strokeWidth="2.5" strokeLinecap="round"
        />
        <circle cx={cx} cy={cy} r="5" fill={color} />
      </svg>
      <div className="mood-label" style={{ color }}>{label}</div>
      <div className="mood-sub">Market Mood • Score {score}/100</div>
    </div>
  )
}
