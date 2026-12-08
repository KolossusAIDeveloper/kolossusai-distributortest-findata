import { useCallback } from 'react'
import { getMarketData } from '../utils/api.js'
import { useRefresh } from '../hooks/useRefresh.js'
import RefreshBar from '../components/RefreshBar.jsx'

function pctClass(v) { return v > 0 ? 'up' : v < 0 ? 'dn' : 'neu' }
function pctStr(v) { if (v == null) return ''; return `${v > 0 ? '+' : ''}${v.toFixed(2)}%` }

function heatColor(score) {
  if (score >= 0.3) return { bg: 'rgba(0,200,83,0.25)', text: '#00c853', border: 'rgba(0,200,83,0.4)' }
  if (score >= 0.1) return { bg: 'rgba(0,212,170,0.12)', text: '#00d4aa', border: 'rgba(0,212,170,0.3)' }
  if (score >= -0.1) return { bg: 'rgba(139,143,168,0.1)', text: '#8b8fa8', border: 'rgba(139,143,168,0.2)' }
  if (score >= -0.3) return { bg: 'rgba(255,170,0,0.12)', text: '#ffaa00', border: 'rgba(255,170,0,0.3)' }
  return { bg: 'rgba(255,68,68,0.15)', text: '#ff4444', border: 'rgba(255,68,68,0.3)' }
}

export default function MarketTab() {
  const fetchFn = useCallback(() => getMarketData(), [])
  const { data, loading, lastUpdated, isStale, cooldown, manualRefresh } = useRefresh(fetchFn)

  if (loading && !data) return (
    <div className="empty-state">
      <div className="spin" style={{ fontSize: 28 }}>⟳</div>
    </div>
  )

  const d = data || {}

  return (
    <div>
      <RefreshBar lastUpdated={lastUpdated} loading={loading} cooldown={cooldown} isStale={isStale} onRefresh={manualRefresh} />

      {/* Sector Heatmap */}
      <div className="card">
        <div className="card-title">Sector Heatmap</div>
        <div className="heatmap-grid">
          {(d.sectors || []).map((s, i) => {
            const c = heatColor(s.score)
            return (
              <div key={i} className="heatmap-cell" style={{ background: c.bg, border: `1px solid ${c.border}` }}>
                <div className="heatmap-name" style={{ color: c.text }}>{s.name}</div>
                <div className="heatmap-score" style={{ color: c.text }}>
                  {s.score >= 0 ? '+' : ''}{(s.score * 100).toFixed(0)}
                </div>
                <div style={{ fontSize: 9, color: c.text, opacity: 0.8 }}>{s.label}</div>
              </div>
            )
          })}
        </div>
        <div style={{ fontSize: 10, color: 'var(--muted)', textAlign: 'center', marginTop: 8 }}>
          Scores based on US close, ADRs, commodities, and FII/DII data
        </div>
      </div>

      {/* Indian Indices */}
      <div className="card">
        <div className="card-title">Indian Indices</div>
        {(d.indices || []).map((idx, i) => (
          <div key={i} className="market-row">
            <div className="market-name">{idx.name}</div>
            <div style={{ textAlign: 'right' }}>
              <div className="market-price">{idx.value?.toLocaleString('en-IN')}{idx.suffix || ''}</div>
              <div className={`market-change ${pctClass(idx.change_pct)}`}>{pctStr(idx.change_pct)}</div>
            </div>
          </div>
        ))}
      </div>

      {/* Gift Nifty */}
      {d.gift_nifty && (
        <div className="card card-sm" style={{ background: 'rgba(79,142,247,0.05)', borderColor: 'rgba(79,142,247,0.2)' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <div>
              <div style={{ fontWeight: 700, fontSize: 13 }}>Gift Nifty</div>
              {d.gift_nifty.label && <div style={{ fontSize: 10, color: 'var(--warn)' }}>⚠ {d.gift_nifty.label}</div>}
            </div>
            <div style={{ textAlign: 'right' }}>
              <div style={{ fontWeight: 700, fontSize: 15 }}>{d.gift_nifty.value?.toLocaleString('en-IN')}</div>
              <div className={`market-change ${pctClass(d.gift_nifty.change_pct)}`}>{pctStr(d.gift_nifty.change_pct)}</div>
            </div>
          </div>
        </div>
      )}

      {/* US & Global */}
      <div className="card">
        <div className="card-title">US & Global Markets</div>
        {(d.global || []).map((g, i) => (
          <div key={i} className="market-row">
            <div className="market-name">{g.name}</div>
            <div style={{ textAlign: 'right' }}>
              <div className="market-price">{g.value?.toLocaleString('en-US')}{g.suffix || ''}</div>
              <div className={`market-change ${pctClass(g.change_pct)}`}>{pctStr(g.change_pct)}</div>
            </div>
          </div>
        ))}
      </div>

      {/* Commodities */}
      <div className="card">
        <div className="card-title">Commodities & Currencies</div>
        {(d.commodities || []).map((c, i) => (
          <div key={i} className="market-row">
            <div className="market-name">{c.name}</div>
            <div style={{ textAlign: 'right' }}>
              <div className="market-price">{c.suffix || ''}{c.value?.toFixed(2)}</div>
              <div className={`market-change ${pctClass(c.change_pct)}`}>{pctStr(c.change_pct)}</div>
            </div>
          </div>
        ))}
      </div>

      {/* FII/DII */}
      {d.fii_dii && (
        <div className="card">
          <div className="card-title">FII / DII Data</div>
          {d.fii_dii.block_deal_flag && (
            <div className="stale-warning" style={{ margin: '0 0 10px 0' }}>
              ⚠ Large block deal detected — FII cash signal reduced today
            </div>
          )}
          <div className="market-row">
            <div className="market-name">FII Cash Net</div>
            <div className={`market-price ${d.fii_dii.fii_cash_net >= 0 ? 'up' : 'dn'}`}>
              ₹{Math.abs(d.fii_dii.fii_cash_net).toFixed(0)} Cr {d.fii_dii.fii_cash_net >= 0 ? '▲ Buy' : '▼ Sell'}
            </div>
          </div>
          <div className="market-row">
            <div className="market-name">DII Cash Net</div>
            <div className={`market-price ${d.fii_dii.dii_cash_net >= 0 ? 'up' : 'dn'}`}>
              ₹{Math.abs(d.fii_dii.dii_cash_net).toFixed(0)} Cr {d.fii_dii.dii_cash_net >= 0 ? '▲ Buy' : '▼ Sell'}
            </div>
          </div>
          <div className="market-row">
            <div className="market-name">FII Index Fut Net</div>
            <div className={`market-price ${d.fii_dii.fii_index_futures_net >= 0 ? 'up' : 'dn'}`}>
              ₹{Math.abs(d.fii_dii.fii_index_futures_net).toFixed(0)} Cr {d.fii_dii.fii_index_futures_net >= 0 ? '▲ Long' : '▼ Short'}
            </div>
          </div>
          <div style={{ marginTop: 8 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 10, color: 'var(--muted)', marginBottom: 4 }}>
              <span>FII Buy pressure</span><span>DII Buy pressure</span>
            </div>
            <div className="fii-bar">
              {d.fii_dii.fii_cash_net > 0
                ? <div className="fii-fill-buy" style={{ width: `${Math.min(100, Math.abs(d.fii_dii.fii_cash_net) / 50)}%` }} />
                : <div className="fii-fill-sell" style={{ width: `${Math.min(100, Math.abs(d.fii_dii.fii_cash_net) / 50)}%`, marginLeft: 'auto' }} />
              }
            </div>
          </div>
        </div>
      )}

      {/* News Feed */}
      {d.news?.length > 0 && (
        <div className="card" style={{ padding: 0, overflow: 'hidden' }}>
          <div className="card-title" style={{ padding: '12px 14px 6px' }}>News & Sentiment</div>
          {d.news.map((n, i) => (
            <div key={i} className="news-item">
              <div className="news-dot" />
              <div>
                <div className="news-title">{n.title}</div>
                <div className="news-meta">{n.time} · {n.source} · {n.tags?.join(', ')}</div>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Earnings Calendar */}
      {d.earnings_calendar?.length > 0 && (
        <div className="card">
          <div className="card-title">Earnings Calendar</div>
          {d.earnings_calendar.map((e, i) => (
            <div key={i} className="market-row">
              <div>
                <div className="market-name">{e.symbol}</div>
                <div style={{ fontSize: 10, color: 'var(--muted)' }}>{e.event}</div>
              </div>
              <div style={{ fontSize: 12, color: 'var(--accent2)', fontWeight: 600 }}>{e.date}</div>
            </div>
          ))}
        </div>
      )}

      <div style={{ height: 16 }} />
    </div>
  )
}
