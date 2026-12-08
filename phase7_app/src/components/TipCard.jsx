import { useState } from 'react'

function qualityClass(q) {
  if (q === 'Pass') return 'badge-pass'
  if (q === 'Caution') return 'badge-caution'
  return 'badge-block'
}

function confidenceClass(c) {
  return c === 'High' ? 'badge-high' : 'badge-med'
}

function statusStyle(status) {
  const map = {
    'Active': { color: '#00d4aa', bg: 'rgba(0,212,170,0.1)' },
    'Triggered': { color: '#4f8ef7', bg: 'rgba(79,142,247,0.1)' },
    'Watchlist': { color: '#8b8fa8', bg: 'rgba(139,143,168,0.1)' },
    'Target1_Hit': { color: '#00c853', bg: 'rgba(0,200,83,0.1)' },
    'Target2_Hit': { color: '#00e5ff', bg: 'rgba(0,229,255,0.1)' },
    'SL_Hit': { color: '#ff4444', bg: 'rgba(255,68,68,0.1)' },
    'Expired': { color: '#8b8fa8', bg: 'rgba(139,143,168,0.1)' },
    'Squared_Off': { color: '#ffaa00', bg: 'rgba(255,170,0,0.1)' },
    'Emergency_Cancelled': { color: '#ff6b35', bg: 'rgba(255,107,53,0.1)' },
  }
  return map[status] || { color: '#8b8fa8', bg: 'rgba(139,143,168,0.1)' }
}

export default function TipCard({ tip, locked = true }) {
  const [expanded, setExpanded] = useState(false)
  const ss = statusStyle(tip.status)

  return (
    <div className="tip-card" onClick={() => setExpanded(e => !e)}>
      <div className="tip-card-header">
        <div>
          <div className="tip-symbol">{tip.symbol}</div>
          <div className="tip-company">{tip.company}</div>
        </div>
        <div className="tip-badges">
          <span className={`badge ${tip.bias === 'BULLISH' ? 'badge-bull' : 'badge-bear'}`}>
            {tip.bias === 'BULLISH' ? '▲' : '▼'} {tip.bias}
          </span>
          <span className={`badge ${confidenceClass(tip.confidence)}`}>
            {tip.confidence}
          </span>
          <span
            className="badge"
            style={{ background: ss.bg, color: ss.color, border: `1px solid ${ss.color}44` }}
          >
            {tip.status?.replace(/_/g, ' ')}
          </span>
        </div>
      </div>

      {locked ? (
        <div className="tip-levels">
          <div className="level-cell">
            <div className="level-label">Entry</div>
            <div className="level-value level-entry">₹{tip.entry?.toFixed(2)}</div>
          </div>
          <div className="level-cell">
            <div className="level-label">Stop Loss</div>
            <div className="level-value level-sl">₹{tip.sl?.toFixed(2)}</div>
          </div>
          <div className="level-cell">
            <div className="level-label">Target 1</div>
            <div className="level-value level-t1">₹{tip.t1?.toFixed(2)}</div>
          </div>
          <div className="level-cell">
            <div className="level-label">Target 2</div>
            <div className="level-value level-t2">₹{tip.t2?.toFixed(2)}</div>
          </div>
        </div>
      ) : (
        <div className="tip-pending-levels">
          🔒 Levels will be confirmed after pre-open (~9:10 AM)
        </div>
      )}

      <div className="tip-body">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 6 }}>
          <span className={`badge ${qualityClass(tip.quality)}`}>
            Quality: {tip.quality} {tip.quality_score}/100
          </span>
          {locked && <span className="tip-rr">R:R {tip.rr}</span>}
        </div>

        <div className="confidence-bar">
          <div className="confidence-fill" style={{ width: `${tip.confidence_pct}%` }} />
        </div>
        <div style={{ fontSize: 10, color: 'var(--muted)', marginTop: 3, marginBottom: 8 }}>
          {tip.modules_agreed}/4 modules agree • {tip.confidence_pct}% confidence
        </div>

        <div className="tip-reason">{tip.reason}</div>

        {expanded && (
          <div className="tip-meta" style={{ flexDirection: 'column', gap: 4, marginTop: 6 }}>
            <div style={{ fontSize: 11, color: 'var(--fail)', background: 'rgba(255,68,68,0.05)', borderRadius: 6, padding: '6px 8px' }}>
              ⚠ Invalid if: {tip.invalid_if}
            </div>
            <div style={{ fontSize: 11, color: 'var(--accent2)', background: 'rgba(79,142,247,0.05)', borderRadius: 6, padding: '6px 8px' }}>
              📅 Next event: {tip.next_event}
            </div>
          </div>
        )}

        <div className="tip-meta" style={{ marginTop: 8 }}>
          <span style={{ fontSize: 10, color: 'var(--muted)' }}>
            {expanded ? '▲ Less' : '▼ More details'}
          </span>
        </div>

        <div className="risk-warning">
          ⚠ Intraday trading carries a high risk of loss. Paper / Internal mode only.
        </div>
      </div>
    </div>
  )
}
