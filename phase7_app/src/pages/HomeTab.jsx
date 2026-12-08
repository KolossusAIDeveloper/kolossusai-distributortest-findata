import { useCallback } from 'react'
import { getHomeSnapshot } from '../utils/api.js'
import { useRefresh, isMarketHours } from '../hooks/useRefresh.js'
import RefreshBar from '../components/RefreshBar.jsx'
import MoodMeter from '../components/MoodMeter.jsx'

function fmt(n, dec = 2) { return n?.toFixed(dec) ?? '—' }
function pctClass(v) { return v > 0 ? 'up' : v < 0 ? 'dn' : 'neu' }
function pctStr(v) { return `${v > 0 ? '+' : ''}${fmt(v)}%` }

function timeOfDayMessage(lastUpdated) {
  if (!lastUpdated) return ''
  const h = new Date().getHours()
  if (h < 6) return '🌙 Brief is still being prepared for today'
  if (h < 8) return '🌅 Morning data is loading — brief ready by 8:10 AM'
  if (h < 9) return '📋 Pre-market brief ready. Analyst approval window: 8:30–8:45 AM'
  if (h < 9.25) return '🔒 Levels will be confirmed after pre-open (~9:10 AM)'
  if (h < 15.5) return '📡 Markets open — live data updating'
  return '🔔 Market closed. Reviewing today\'s outcomes'
}

export default function HomeTab() {
  const fetchFn = useCallback(() => getHomeSnapshot(), [])
  const { data, loading, error, lastUpdated, isStale, cooldown, manualRefresh } = useRefresh(fetchFn)

  if (loading && !data) return (
    <div className="empty-state">
      <div className="spin" style={{ fontSize: 32 }}>⟳</div>
      <div style={{ marginTop: 12, color: 'var(--muted)', fontSize: 13 }}>Loading morning brief…</div>
    </div>
  )

  const d = data || {}
  const isWeekend = [0, 6].includes(new Date().getDay())
  const marketOpen = !isWeekend && isMarketHours()

  return (
    <div>
      <RefreshBar lastUpdated={lastUpdated} loading={loading} cooldown={cooldown} isStale={isStale} onRefresh={manualRefresh} />

      {d.data_status === 'demo' && (
        <div className="stale-warning">
          📡 Demo data — backend not reachable. Connect to live backend for real data.
        </div>
      )}

      {/* Time-of-day message */}
      {lastUpdated && (
        <div style={{ padding: '8px 12px', fontSize: 12, color: 'var(--accent2)', background: 'rgba(79,142,247,0.06)', borderBottom: '1px solid var(--border)' }}>
          {timeOfDayMessage(lastUpdated)}
        </div>
      )}

      {/* Market Closed */}
      {isWeekend && (
        <div className="market-closed">
          <div className="market-closed-icon">📅</div>
          <div className="market-closed-title">Market Closed</div>
          <div className="market-closed-sub">NSE is closed on weekends. Next session Monday 9:15 AM IST.</div>
        </div>
      )}

      {/* No Trade Today */}
      {d.no_trade_today && (
        <div className="card" style={{ background: 'rgba(255,68,68,0.06)', borderColor: 'rgba(255,68,68,0.3)' }}>
          <div style={{ color: 'var(--fail)', fontWeight: 700, fontSize: 15 }}>🚫 No Trade Today</div>
          <div style={{ fontSize: 12, color: 'var(--muted)', marginTop: 4 }}>{d.no_trade_reason}</div>
        </div>
      )}

      {/* Key Indices */}
      <div className="card">
        <div className="card-title">Key Indices</div>
        <div className="market-row">
          <div>
            <div className="market-name">Nifty 50</div>
          </div>
          <div style={{ textAlign: 'right' }}>
            <div className="market-price">{d.nifty?.value?.toLocaleString('en-IN')}</div>
            <div className={`market-change ${pctClass(d.nifty?.change_pct)}`}>{pctStr(d.nifty?.change_pct)}</div>
          </div>
        </div>
        <div className="market-row">
          <div className="market-name">Bank Nifty</div>
          <div style={{ textAlign: 'right' }}>
            <div className="market-price">{d.bank_nifty?.value?.toLocaleString('en-IN')}</div>
            <div className={`market-change ${pctClass(d.bank_nifty?.change_pct)}`}>{pctStr(d.bank_nifty?.change_pct)}</div>
          </div>
        </div>
        <div className="market-row">
          <div className="market-name">India VIX</div>
          <div style={{ textAlign: 'right' }}>
            <div className="market-price">{d.india_vix?.value?.toFixed(2)}</div>
            <div className={`market-change ${pctClass(d.india_vix?.change_pct)}`}>{pctStr(d.india_vix?.change_pct)}</div>
          </div>
        </div>
        <div className="market-row">
          <div>
            <div className="market-name">Gift Nifty</div>
            {d.gift_nifty?.label && <div style={{ fontSize: 10, color: 'var(--warn)' }}>⚠ {d.gift_nifty.label}</div>}
          </div>
          <div style={{ textAlign: 'right' }}>
            <div className="market-price">{d.gift_nifty?.value?.toLocaleString('en-IN')}</div>
            <div className={`market-change ${pctClass(d.gift_nifty?.change_pct)}`}>{pctStr(d.gift_nifty?.change_pct)}</div>
          </div>
        </div>
      </div>

      {/* Expected Gap */}
      {d.expected_gap && (
        <div className="card card-sm" style={{ background: 'rgba(0,212,170,0.05)', borderColor: 'rgba(0,212,170,0.2)' }}>
          <span style={{ fontSize: 13, fontWeight: 600, color: 'var(--accent)' }}>Expected gap: </span>
          <span style={{ fontSize: 13 }}>{d.expected_gap}</span>
        </div>
      )}

      {/* Market Mood Meter */}
      <div className="card">
        <div className="card-title">Market Mood</div>
        <MoodMeter mood={d.mood} />
      </div>

      {/* Global Summary */}
      <div className="card">
        <div className="card-title">60-Second Brief</div>
        {d.global_summary && (
          <div style={{ fontSize: 13, lineHeight: 1.6, marginBottom: 8, padding: '8px 10px', background: 'var(--surface2)', borderRadius: 8 }}>
            🌍 {d.global_summary}
          </div>
        )}
        {d.asia_summary && (
          <div style={{ fontSize: 13, lineHeight: 1.6, padding: '8px 10px', background: 'var(--surface2)', borderRadius: 8 }}>
            🌏 {d.asia_summary}
          </div>
        )}
      </div>

      {/* Key Events */}
      {d.key_events?.length > 0 && (
        <div className="card">
          <div className="card-title">Key Events</div>
          {d.key_events.map((ev, i) => (
            <div key={i} style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '6px 0', borderBottom: i < d.key_events.length - 1 ? '1px solid var(--border)' : 'none' }}>
              <span style={{ fontSize: 14 }}>📅</span>
              <span style={{ fontSize: 12 }}>{ev}</span>
            </div>
          ))}
        </div>
      )}

      {/* High-Severity Alerts */}
      {d.alerts?.length > 0 && (
        <div className="card" style={{ borderColor: 'rgba(255,68,68,0.3)', background: 'rgba(255,68,68,0.04)' }}>
          <div className="card-title" style={{ color: 'var(--fail)' }}>🚨 Alerts</div>
          {d.alerts.map((a, i) => (
            <div key={i} style={{ display: 'flex', gap: 10, padding: '8px 0', borderBottom: i < d.alerts.length - 1 ? '1px solid var(--border)' : 'none' }}>
              <span style={{ fontSize: 11, color: 'var(--muted)', flexShrink: 0, marginTop: 1 }}>{a.time}</span>
              <span style={{ fontSize: 12, lineHeight: 1.5 }}>{a.text}</span>
            </div>
          ))}
        </div>
      )}

      <div style={{ height: 16 }} />
    </div>
  )
}
