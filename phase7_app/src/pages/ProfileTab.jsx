import { useState } from 'react'
import PositionCalc from '../components/PositionCalc.jsx'

export default function ProfileTab({ theme, onThemeToggle }) {
  const [showCalc, setShowCalc] = useState(false)
  const [alertSettings, setAlertSettings] = useState({
    trigger: true, target: true, sl: true, squareoff: true, cancel: true,
  })

  const toggle = (key) => setAlertSettings(s => ({ ...s, [key]: !s[key] }))

  return (
    <div>
      {/* Profile Header */}
      <div className="card" style={{ display: 'flex', alignItems: 'center', gap: 14, padding: '16px 14px' }}>
        <div style={{ width: 52, height: 52, borderRadius: '50%', background: 'var(--accent)', display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 22, fontWeight: 800, color: '#000', flexShrink: 0 }}>
          A
        </div>
        <div>
          <div style={{ fontWeight: 700, fontSize: 16 }}>Analyst</div>
          <div style={{ fontSize: 12, color: 'var(--muted)' }}>Internal Paper Trading Mode</div>
          <div style={{ marginTop: 6 }}>
            <span className="badge badge-caution" style={{ fontSize: 9 }}>Paper / Internal</span>
          </div>
        </div>
      </div>

      {/* Alert Settings */}
      <div className="section-header">Alert Settings</div>
      <div className="card">
        {[
          ['trigger', '🔵 Entry triggered'],
          ['target', '✅ Target hit'],
          ['sl', '🔴 Stop-loss hit'],
          ['squareoff', '🟡 Square-off reminder'],
          ['cancel', '🚫 Tip cancelled'],
        ].map(([key, label]) => (
          <div key={key} className="toggle-row">
            <span className="toggle-label">{label}</span>
            <label className="toggle">
              <input type="checkbox" checked={alertSettings[key]} onChange={() => toggle(key)} />
              <span className="toggle-slider" />
            </label>
          </div>
        ))}
        <div style={{ fontSize: 10, color: 'var(--muted)', marginTop: 8 }}>
          Only for tips you follow. Non-critical alerts capped at 3/tip/day. Quiet 3:15–3:30 PM.
        </div>
      </div>

      {/* Theme toggle */}
      <div className="section-header">Display</div>
      <div className="card">
        <div className="toggle-row">
          <span className="toggle-label">🌙 Dark mode</span>
          <label className="toggle">
            <input type="checkbox" checked={theme === 'dark'} onChange={onThemeToggle} />
            <span className="toggle-slider" />
          </label>
        </div>
      </div>

      {/* Risk Calculator */}
      <div className="section-header">Risk Calculator</div>
      <div style={{ padding: '0 12px' }}>
        <button
          onClick={() => setShowCalc(c => !c)}
          style={{
            width: '100%', padding: 12, borderRadius: 'var(--radius)',
            background: 'var(--surface)', border: '1px solid var(--border)',
            fontSize: 13, fontWeight: 600, color: 'var(--accent)',
          }}
        >
          🧮 {showCalc ? 'Hide' : 'Open'} Position Size Calculator
        </button>
      </div>
      {showCalc && (
        <div className="card"><div className="card-title">Position Size Calculator</div><PositionCalc /></div>
      )}

      {/* Learning Corner */}
      <div className="section-header">Learning Corner</div>
      <div className="card" style={{ padding: 0, overflow: 'hidden' }}>
        {[
          { icon: '📐', title: 'How levels are calculated', sub: 'Deterministic rules from IEP and pivots' },
          { icon: '🔒', title: 'Why levels are locked at 9:11', sub: 'Prevents post-hoc adjustment bias' },
          { icon: '📊', title: 'Understanding R:R ratios', sub: 'Why 1:2 minimum is the threshold' },
          { icon: '⏱', title: 'Why tips expire at 11:00 AM', sub: 'Intraday momentum fades by mid-morning' },
          { icon: '🔍', title: 'What is the Quality Gate?', sub: 'Hard vetoes, ASM/GSM, fundamentals scoring' },
        ].map((item, i, arr) => (
          <div key={i} className="profile-item">
            <div className="profile-item-left">
              <span className="profile-icon">{item.icon}</span>
              <div>
                <div className="profile-label">{item.title}</div>
                <div className="profile-sub">{item.sub}</div>
              </div>
            </div>
            <span className="profile-arrow">›</span>
          </div>
        ))}
      </div>

      {/* Disclaimers */}
      <div className="section-header">Disclaimers & Compliance</div>
      <div className="card" style={{ background: 'rgba(255,170,0,0.05)', borderColor: 'rgba(255,170,0,0.2)' }}>
        <div style={{ fontSize: 11, color: 'var(--muted)', lineHeight: 1.7 }}>
          <div style={{ fontWeight: 700, color: 'var(--warn)', marginBottom: 6 }}>⚠ Important Disclosures</div>
          <div>• This app is in <strong>PAPER / INTERNAL mode only</strong>. No SEBI Research Analyst registration yet.</div>
          <div>• All tips are for private internal testing. Not for distribution to friends, family, or public groups.</div>
          <div>• <strong>Intraday trading carries a high risk of loss.</strong> You may lose your entire invested capital.</div>
          <div>• Ideas are not guaranteed, sure-shot, or zero-loss. Win rates are honestly reported including all losses.</div>
          <div>• Realistic expectation: 35–40% losing trades on filtered signals.</div>
          <div>• Levels are locked after the pre-open. No post-hoc changes.</div>
          <div>• All paper trade outcomes are published transparently, including losses.</div>
          <div style={{ marginTop: 8, color: 'var(--muted)', fontSize: 10 }}>SEBI RA registration will be obtained before any public launch. Record retention complies with applicable regulations.</div>
        </div>
      </div>

      {/* SEBI Details placeholder */}
      <div className="card card-sm">
        <div style={{ fontSize: 12, color: 'var(--muted)' }}>
          <div style={{ fontWeight: 600, color: 'var(--text)', marginBottom: 4 }}>SEBI Registration</div>
          <div>Status: Pending — Internal testing phase only</div>
          <div>SEBI RA registration will be obtained before public launch.</div>
        </div>
      </div>

      {/* Support */}
      <div className="section-header">Support</div>
      <div className="card" style={{ padding: 0, overflow: 'hidden' }}>
        {[
          { icon: '📧', title: 'Contact Support', sub: 'Report issues or give feedback' },
          { icon: '📋', title: 'Audit Log', sub: 'Hash-chained tamper-evident record' },
          { icon: 'ℹ️', title: 'App Version', sub: 'Phase 7 — Build 2026-12-08' },
        ].map((item, i) => (
          <div key={i} className="profile-item">
            <div className="profile-item-left">
              <span className="profile-icon">{item.icon}</span>
              <div>
                <div className="profile-label">{item.title}</div>
                <div className="profile-sub">{item.sub}</div>
              </div>
            </div>
            <span className="profile-arrow">›</span>
          </div>
        ))}
      </div>

      <div style={{ height: 24 }} />
    </div>
  )
}
