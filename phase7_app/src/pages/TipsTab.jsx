import { useState, useCallback } from 'react'
import { getTips } from '../utils/api.js'
import { useRefresh } from '../hooks/useRefresh.js'
import TipCard from '../components/TipCard.jsx'
import PositionCalc from '../components/PositionCalc.jsx'

const DEMO_TIMES = ['8:45 AM', '9:10 AM', '10:15 AM', '3:15 PM']

export default function TipsTab() {
  const [demoTime, setDemoTime] = useState('10:15 AM')
  const [showCalc, setShowCalc] = useState(false)
  const fetchFn = useCallback(() => getTips(), [])
  const { data, loading } = useRefresh(fetchFn)

  const d = data || {}
  const isPreLock = demoTime === '8:45 AM'
  const isLocked = ['9:10 AM', '10:15 AM', '3:15 PM'].includes(demoTime)
  const isSquareOff = demoTime === '3:15 PM'

  return (
    <div>
      {/* Demo time switcher */}
      <div className="demo-switcher">
        {DEMO_TIMES.map(t => (
          <button key={t} className={`demo-btn ${demoTime === t ? 'active' : ''}`} onClick={() => setDemoTime(t)}>
            {t}
          </button>
        ))}
      </div>

      {isSquareOff && (
        <div className="card card-sm" style={{ background: 'rgba(255,170,0,0.07)', borderColor: 'rgba(255,170,0,0.3)' }}>
          <span style={{ color: 'var(--warn)', fontWeight: 700, fontSize: 12 }}>
            🔔 3:15 PM — Square off reminder. All positions close by 3:30 PM.
          </span>
        </div>
      )}

      {loading && !d.watchlist && (
        <div className="empty-state"><div className="spin" style={{ fontSize: 28 }}>⟳</div></div>
      )}

      {/* Tips section */}
      {d.watchlist?.length > 0 && (
        <>
          <div className="section-header">
            {isPreLock ? '📋 Pre-Market Watchlist' : '🎯 Today\'s Tips'}
            <span className="section-count">{d.watchlist.length}</span>
          </div>

          {isPreLock && (
            <div className="card card-sm" style={{ background: 'rgba(79,142,247,0.06)', borderColor: 'rgba(79,142,247,0.2)' }}>
              <span style={{ fontSize: 11, color: 'var(--accent2)' }}>
                🔒 Levels will be confirmed after pre-open (~9:10 AM). Analyst has approved this watchlist.
              </span>
            </div>
          )}

          {d.watchlist.map(tip => (
            <TipCard key={tip.id} tip={tip} locked={isLocked} />
          ))}
        </>
      )}

      {/* Avoid Today */}
      {d.avoid_today?.length > 0 && (
        <>
          <div className="section-header" style={{ color: 'var(--fail)' }}>
            🚫 Avoid Today
            <span className="section-count">{d.avoid_today.length}</span>
          </div>
          {d.avoid_today.map((s, i) => (
            <div key={i} className="avoid-card">
              <div>
                <div className="avoid-symbol">{s.symbol}</div>
                <div className="avoid-reason">{s.reason}</div>
              </div>
              <span className="badge" style={{ background: 'rgba(255,68,68,0.1)', color: 'var(--fail)', border: '1px solid rgba(255,68,68,0.25)', fontSize: 9 }}>
                {s.severity === 'hard' ? 'HARD VETO' : 'CAUTION'}
              </span>
            </div>
          ))}
        </>
      )}

      {/* Position Size Calculator */}
      <div style={{ padding: '8px 12px' }}>
        <button
          onClick={() => setShowCalc(c => !c)}
          style={{
            width: '100%', padding: '12px', borderRadius: 'var(--radius)',
            background: 'var(--surface)', border: '1px solid var(--border)',
            fontSize: 13, fontWeight: 600, color: 'var(--accent)',
            display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 8
          }}
        >
          🧮 {showCalc ? 'Hide' : 'Show'} Position Size Calculator
        </button>
      </div>

      {showCalc && (
        <div className="card">
          <div className="card-title">Position Size Calculator</div>
          <PositionCalc
            defaultEntry={d.watchlist?.[0]?.entry}
            defaultSL={d.watchlist?.[0]?.sl}
          />
        </div>
      )}

      {(!d.watchlist || d.watchlist.length === 0) && !loading && (
        <div className="empty-state">
          <div className="empty-icon">📋</div>
          <div className="empty-title">No tips yet</div>
          <div className="empty-sub">Analyst approval window is 8:30–8:45 AM IST. Check back then.</div>
        </div>
      )}

      <div style={{ height: 16 }} />
    </div>
  )
}
