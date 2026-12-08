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

const SHADOW_SAMPLE = [
  { symbol: 'RELIANCE', iep_proxy: 3555.5, open_915: 3555.5, gap_pct: 0.000, entry: 3559.06, sl: 3541.28, t1: 3585.73, t2: 3603.51, rr: '1.50x', source: 'mock' },
  { symbol: 'TCS',      iep_proxy: 3213.0, open_915: 3213.0, gap_pct: 0.000, entry: 3216.21, sl: 3200.15, t1: 3240.3,  t2: 3256.36, rr: '1.50x', source: 'mock' },
  { symbol: 'INFY',     iep_proxy: 3277.0, open_915: 3277.0, gap_pct: 0.000, entry: 3280.28, sl: 3263.89, t1: 3304.87, t2: 3321.26, rr: '1.50x', source: 'mock' },
  { symbol: 'HDFCBANK', iep_proxy: 3528.5, open_915: 3528.5, gap_pct: 0.000, entry: 3532.03, sl: 3514.39, t1: 3558.49, t2: 3576.13, rr: '1.50x', source: 'mock' },
  { symbol: 'ICICIBANK',iep_proxy: 3617.5, open_915: 3617.5, gap_pct: 0.000, entry: 3621.12, sl: 3603.03, t1: 3648.26, t2: 3666.34, rr: '1.50x', source: 'mock' },
]

function IepProxyTable({ rows }) {
  return (
    <div style={{ overflowX: 'auto', margin: '0 12px' }}>
      <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 12 }}>
        <thead>
          <tr style={{ borderBottom: '1px solid var(--border)', color: 'var(--muted)', textAlign: 'left' }}>
            {['Symbol','IEP Proxy','9:15 Open','Gap %','Entry','SL','T1','T2','R:R','Source'].map(h => (
              <th key={h} style={{ padding: '6px 8px', fontWeight: 600, whiteSpace: 'nowrap' }}>{h}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={r.symbol} style={{ borderBottom: '1px solid var(--border)', background: i % 2 === 0 ? 'transparent' : 'rgba(255,255,255,0.02)' }}>
              <td style={{ padding: '6px 8px', fontWeight: 700 }}>{r.symbol}</td>
              <td style={{ padding: '6px 8px' }}>₹{r.iep_proxy?.toFixed(2)}</td>
              <td style={{ padding: '6px 8px' }}>₹{r.open_915?.toFixed(2)}</td>
              <td style={{ padding: '6px 8px', color: Math.abs(r.gap_pct) > 0.5 ? 'var(--warn)' : 'var(--muted)' }}>
                {r.gap_pct?.toFixed(3)}%
              </td>
              <td style={{ padding: '6px 8px', color: 'var(--accent2)' }}>₹{r.entry?.toFixed(2)}</td>
              <td style={{ padding: '6px 8px', color: 'var(--fail)' }}>₹{r.sl?.toFixed(2)}</td>
              <td style={{ padding: '6px 8px', color: 'var(--pass)' }}>₹{r.t1?.toFixed(2)}</td>
              <td style={{ padding: '6px 8px', color: 'var(--pass)' }}>₹{r.t2?.toFixed(2)}</td>
              <td style={{ padding: '6px 8px' }}>{r.rr}</td>
              <td style={{ padding: '6px 8px', color: 'var(--muted)', fontSize: 10 }}>{r.source}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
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
          {['tips', 'scorecard', 'iep'].map(v => (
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
              {v === 'tips' ? '📊 Tip Status' : v === 'scorecard' ? '🏆 Scorecard' : '🌅 IEP Log'}
            </button>
          ))}
        </div>
      </div>

      <div style={{ padding: '4px 12px 6px', background: 'rgba(255,170,0,0.07)', borderBottom: '1px solid var(--border)', margin: '0 0 0 0', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <span style={{ fontSize: 11, color: 'var(--warn)' }}>
          📋 Paper / Internal mode — Not investment advice. All results are paper trades only.
        </span>
        <span style={{ fontSize: 10, background: 'rgba(79,142,247,0.15)', color: '#4f8ef7', padding: '2px 7px', borderRadius: 10, border: '1px solid rgba(79,142,247,0.3)', fontWeight: 700 }}>
          🌅 Shadow Morning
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

      {view === 'iep' && (
        <>
          <div style={{ padding: '12px 12px 4px' }}>
            <div style={{ fontWeight: 700, fontSize: 14, marginBottom: 4 }}>🌅 IEP Proxy Recording — Today (2026-12-08)</div>
            <div style={{ fontSize: 11, color: 'var(--muted)', marginBottom: 10, lineHeight: 1.5 }}>
              IEP proxy = 9:15 AM open price (broker pre-open IEP not yet wired).
              Gap % = 0 by definition in proxy mode. When a broker adapter is connected,
              this column will show the real IEP vs open divergence — the key shadow morning metric.
            </div>
          </div>
          <IepProxyTable rows={SHADOW_SAMPLE} />
          <div style={{ padding: '10px 12px' }}>
            <div style={{ background: 'rgba(79,142,247,0.07)', border: '1px solid rgba(79,142,247,0.2)', borderRadius: 8, padding: '10px 14px', fontSize: 11, color: 'var(--muted)', lineHeight: 1.6 }}>
              <b style={{ color: '#4f8ef7' }}>📌 Key metric to track over 2–4 weeks:</b><br />
              How often does the IEP differ from the 9:15 open by more than 0.5%?
              A large gap means entry levels computed at 9:10 may already be invalid at 9:30.
              Full historical log and pipeline controls are in the <b>🌅 Shadow Morning</b> Streamlit page.
            </div>
          </div>
        </>
      )}

      <div style={{ height: 16 }} />
    </div>
  )
}
