import { useState, useCallback } from 'react'
import { getTrackerData } from '../utils/api.js'
import { useRefresh } from '../hooks/useRefresh.js'

function statusColor(s) {
  const m = {
    'Active': '#00d4aa', 'Triggered': '#4f8ef7', 'Watchlist': '#8b8fa8',
    'Target1_Hit': '#00c853', 'Target2_Hit': '#00e5ff', 'SL_Hit': '#ff4444',
    'Expired': '#8b8fa8', 'Squared_Off': '#ffaa00', 'Emergency_Cancelled': '#ff6b35',
  }
  return m[s] || '#8b8fa8'
}

function statusEmoji(s) {
  const m = {
    'Active': '🟢', 'Triggered': '🔵', 'Watchlist': '⚪',
    'Target1_Hit': '✅', 'Target2_Hit': '🎯', 'SL_Hit': '🔴',
    'Expired': '⏱', 'Squared_Off': '🟡', 'Emergency_Cancelled': '🚫',
  }
  return m[s] || '⚪'
}

export default function TrackerTab() {
  const [view, setView] = useState('tips')
  const fetchFn = useCallback(() => getTrackerData(), [])
  const { data, loading } = useRefresh(fetchFn)

  if (loading && !data) return (
    <div className="empty-state"><div className="spin" style={{ fontSize: 28 }}>⟳</div></div>
  )

  const d = data || {}
  const sc = d.scorecard || {}

  return (
    <div>
      <div style={{ padding: '8px 12px' }}>
        <div style={{ display: 'flex', background: 'var(--surface2)', borderRadius: 'var(--radius-sm)', padding: 3, border: '1px solid var(--border)' }}>
          {['tips', 'scorecard'].map(v => (
            <button
              key={v}
              onClick={() => setView(v)}
              style={{
                flex: 1, padding: '7px', borderRadius: 6, fontSize: 12, fontWeight: 600,
                background: view === v ? 'var(--accent)' : 'transparent',
                color: view === v ? '#000' : 'var(--muted)',
                transition: 'all 0.15s',
              }}
            >
              {v === 'tips' ? '📊 Tip Status' : '🏆 Scorecard'}
            </button>
          ))}
        </div>
      </div>

      <div style={{ padding: '4px 12px 6px', background: 'rgba(255,170,0,0.07)', borderBottom: '1px solid var(--border)', margin: '0 0 0 0' }}>
        <span style={{ fontSize: 11, color: 'var(--warn)' }}>
          📋 Paper / Internal mode — Not investment advice. All results are paper trades only.
        </span>
      </div>

      {view === 'tips' && (
        <>
          <div className="section-header">Today's Tips <span className="section-count">{d.today_tips?.length || 0}</span></div>
          {(d.today_tips || []).map(tip => (
            <div key={tip.id} className="card" style={{ borderLeft: `3px solid ${statusColor(tip.status)}` }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: 10 }}>
                <div>
                  <div style={{ fontWeight: 800, fontSize: 16 }}>
                    {statusEmoji(tip.status)} {tip.symbol}
                  </div>
                  <div style={{ fontSize: 11, color: 'var(--muted)', marginTop: 2 }}>
                    {tip.bias} · Entry ₹{tip.entry}
                  </div>
                </div>
                <div style={{ textAlign: 'right' }}>
                  <div style={{ fontSize: 12, fontWeight: 700, color: statusColor(tip.status) }}>
                    {tip.status?.replace(/_/g, ' ')}
                  </div>
                  {tip.pnl_inr != null && (
                    <div style={{ fontSize: 15, fontWeight: 800, color: tip.pnl_inr >= 0 ? 'var(--pass)' : 'var(--fail)', marginTop: 2 }}>
                      {tip.pnl_inr >= 0 ? '+' : ''}₹{tip.pnl_inr?.toLocaleString('en-IN')}
                    </div>
                  )}
                </div>
              </div>

              {/* Timeline */}
              <div className="timeline">
                {(tip.timeline || []).map((ev, i) => (
                  <div key={i} className="timeline-item">
                    <div className="timeline-dot" style={{ background: ev.color || 'var(--accent)' }} />
                    <div className="timeline-time">{ev.time}</div>
                    <div className="timeline-text">{ev.event}</div>
                  </div>
                ))}
              </div>

              <div style={{ marginTop: 10, display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 6 }}>
                {[['SL', tip.sl, 'var(--fail)'], ['T1', tip.t1, 'var(--pass)']].map(([lbl, val, col]) => (
                  <div key={lbl} style={{ background: 'var(--surface2)', borderRadius: 6, padding: '6px 8px', textAlign: 'center' }}>
                    <div style={{ fontSize: 9, color: 'var(--muted)', textTransform: 'uppercase', letterSpacing: '0.3px' }}>{lbl}</div>
                    <div style={{ fontSize: 12, fontWeight: 700, color: col, marginTop: 2 }}>₹{val}</div>
                  </div>
                ))}
                <div style={{ background: 'var(--surface2)', borderRadius: 6, padding: '6px 8px', textAlign: 'center' }}>
                  <div style={{ fontSize: 9, color: 'var(--muted)', textTransform: 'uppercase', letterSpacing: '0.3px' }}>P&L pts</div>
                  <div style={{ fontSize: 12, fontWeight: 700, color: (tip.pnl_pts || 0) >= 0 ? 'var(--pass)' : 'var(--fail)', marginTop: 2 }}>
                    {tip.pnl_pts != null ? `${tip.pnl_pts >= 0 ? '+' : ''}${tip.pnl_pts}` : '—'}
                  </div>
                </div>
              </div>
            </div>
          ))}
        </>
      )}

      {view === 'scorecard' && sc && (
        <>
          <div style={{ padding: '12px 12px 4px', fontSize: 11, color: 'var(--muted)' }}>
            Rolling {sc.period_days}-day scorecard — {sc.total} paper trades · NET of costs and slippage
          </div>

          <div style={{ padding: '0 12px', display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8, marginBottom: 8 }}>
            {[
              ['Win Rate', `${sc.win_rate?.toFixed(1)}%`, sc.win_rate >= 50 ? 'var(--pass)' : 'var(--warn)'],
              ['Avg R:R', `${sc.avg_rr?.toFixed(2)}x`, 'var(--accent2)'],
              ['Net Expect / trade', `₹${sc.net_expectancy?.toLocaleString('en-IN')}`, sc.net_expectancy >= 0 ? 'var(--pass)' : 'var(--fail)'],
              ['Max Drawdown', `₹${sc.max_drawdown?.toLocaleString('en-IN')}`, 'var(--fail)'],
              ['Profit Factor', sc.profit_factor?.toFixed(2), sc.profit_factor >= 1 ? 'var(--pass)' : 'var(--fail)'],
              ['Total Trades', sc.total, 'var(--muted)'],
            ].map(([lbl, val, col]) => (
              <div key={lbl} className="stat-tile">
                <div className="stat-label">{lbl}</div>
                <div className="stat-value" style={{ color: col, fontSize: 18 }}>{val}</div>
              </div>
            ))}
          </div>

          {/* Win/Loss bar */}
          <div className="card">
            <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 12, marginBottom: 8 }}>
              <span style={{ color: 'var(--pass)', fontWeight: 700 }}>✅ {sc.wins} Wins</span>
              <span style={{ color: 'var(--fail)', fontWeight: 700 }}>{sc.losses} Losses 🔴</span>
            </div>
            <div style={{ height: 10, borderRadius: 5, background: 'var(--border)', overflow: 'hidden' }}>
              <div style={{ width: `${(sc.wins / sc.total) * 100}%`, height: '100%', background: 'var(--pass)', borderRadius: 5 }} />
            </div>
            <div style={{ fontSize: 10, color: 'var(--muted)', textAlign: 'center', marginTop: 6 }}>
              All tips published — wins and losses included. Net expectancy shown after costs.
            </div>
          </div>

          <div className="card card-sm" style={{ background: 'rgba(255,170,0,0.07)', borderColor: 'rgba(255,170,0,0.3)' }}>
            <div style={{ fontSize: 11, color: 'var(--warn)', lineHeight: 1.6 }}>
              ⚠ Realistic expectation: 35–40% losing trades on filtered tips. No zero-loss claims. All results are paper trades only.
            </div>
          </div>
        </>
      )}

      <div style={{ height: 16 }} />
    </div>
  )
}
