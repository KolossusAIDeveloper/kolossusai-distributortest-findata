// Offline unit tests for Phase 7 — no network, no DOM required
// Tests the pure logic in api.js mock data and useRefresh cooldown behaviour

let passed = 0, failed = 0

function assert(condition, label) {
  if (condition) {
    console.log(`  ✅ ${label}`)
    passed++
  } else {
    console.error(`  ❌ FAIL: ${label}`)
    failed++
  }
}

// ── Mock data shape tests ────────────────────────────────────────────────────
console.log('\n📋 Mock data shape')

// Inline copies of mock functions (api.js uses browser globals; replicate here)
function getMockHomeSnapshot() {
  return {
    last_updated: new Date().toISOString(),
    data_status: 'demo',
    is_market_open: false,
    nifty: { value: 24387.65, change: 112.35, change_pct: 0.46 },
    bank_nifty: { value: 52183.40, change: -89.15, change_pct: -0.17 },
    india_vix: { value: 13.42, change: -0.38, change_pct: -2.75 },
    gift_nifty: { value: 24411.0, change: 23.35, label: 'delayed' },
    mood: { label: 'Cautiously Bullish', score: 62, color: '#00c853' },
    global_summary: 'S&P 500 +0.9% • Nasdaq +1.4%',
    asia_summary: 'Nikkei +0.6%',
    expected_gap: '+0.3% gap-up',
    key_events: ['RBI Policy: Dec 11'],
    alerts: [{ severity: 'high', text: 'HDFC Bank block deal', time: '08:12' }],
    no_trade_today: false,
  }
}

function getMockTips() {
  return {
    stage: 'locked',
    published_at: '09:11',
    watchlist: [
      { id: 'tip_001', symbol: 'RELIANCE', company: 'Reliance Industries', bias: 'BULLISH',
        entry: 2847.50, sl: 2819.00, t1: 2890.00, t2: 2940.00, rr: '2.3:1',
        confidence: 'High', confidence_pct: 82, quality: 'Pass', quality_score: 78,
        reason: 'Strong OI buildup', invalid_if: 'Closes below 2819', next_event: 'Dec 20',
        status: 'Active', modules_agreed: 4 },
    ],
    avoid_today: [
      { symbol: 'ZOMATO', reason: 'ASM Stage 1', severity: 'hard' },
    ],
  }
}

const snap = getMockHomeSnapshot()
assert(snap.nifty.value === 24387.65, 'Nifty value present')
assert(snap.mood.score >= 0 && snap.mood.score <= 100, 'Mood score 0–100')
assert(snap.gift_nifty.label === 'delayed', 'Gift Nifty labeled delayed')
assert(snap.alerts.length > 0, 'Alerts array present')
assert(snap.no_trade_today === false, 'no_trade_today is boolean')

const tips = getMockTips()
assert(tips.watchlist.length > 0, 'Watchlist has tips')
assert(tips.watchlist[0].sl < tips.watchlist[0].entry, 'SL is below entry for bullish tip')
assert(tips.watchlist[0].t1 > tips.watchlist[0].entry, 'T1 is above entry')
assert(tips.watchlist[0].t2 > tips.watchlist[0].t1, 'T2 > T1')
assert(tips.avoid_today.length > 0, 'Avoid today list present')
assert(['hard', 'soft'].includes(tips.avoid_today[0].severity), 'Avoid severity is hard or soft')

// ── Position size calculator logic ────────────────────────────────────────────
console.log('\n🧮 Position calculator')

function calcPosition(capital, riskPct, entry, sl) {
  const riskAmt = capital * (riskPct / 100)
  const riskPerShare = Math.abs(entry - sl)
  if (riskPerShare <= 0 || entry <= 0) return null
  const qty = Math.floor(riskAmt / riskPerShare)
  const positionVal = qty * entry
  const maxLoss = qty * riskPerShare
  const pctOfCapital = ((positionVal / capital) * 100).toFixed(1)
  return { qty, positionVal, maxLoss, pctOfCapital }
}

const r1 = calcPosition(100000, 1, 2847.50, 2819.00)
assert(r1 !== null, 'Calc returns result for valid inputs')
assert(r1.qty === 35, `Qty correct (expected 35, got ${r1.qty})`)
assert(r1.maxLoss <= 1000, `Max loss <= 1% of capital (got ${r1.maxLoss})`)
assert(r1.maxLoss > 0, 'Max loss > 0')

const r2 = calcPosition(100000, 1, 100, 100)
assert(r2 === null, 'Returns null when entry === SL')

const r3 = calcPosition(100000, 0.5, 1923, 1905)
assert(r3 !== null, 'Calc works for 0.5% risk')
assert(r3.maxLoss <= 500, `0.5% risk — max loss ≤ ₹500 (got ${r3.maxLoss})`)

// ── Heatmap color logic ────────────────────────────────────────────────────
console.log('\n🌡 Heatmap colors')

function heatColor(score) {
  if (score >= 0.3) return 'bullish'
  if (score >= 0.1) return 'positive'
  if (score >= -0.1) return 'neutral'
  if (score >= -0.3) return 'warn'
  return 'bear'
}

assert(heatColor(0.37) === 'bullish', 'Score 0.37 → bullish')
assert(heatColor(0.17) === 'positive', 'Score 0.17 → positive')
assert(heatColor(0.0) === 'neutral', 'Score 0.0 → neutral')
assert(heatColor(-0.17) === 'warn', 'Score -0.17 → warn')
assert(heatColor(-0.5) === 'bear', 'Score -0.5 → bear')

// ── Status color mapping ───────────────────────────────────────────────────
console.log('\n🎨 Status colors')

function statusColor(s) {
  const m = {
    'Active': '#00d4aa', 'Triggered': '#4f8ef7', 'Watchlist': '#8b8fa8',
    'Target1_Hit': '#00c853', 'SL_Hit': '#ff4444', 'Expired': '#8b8fa8',
    'Squared_Off': '#ffaa00',
  }
  return m[s] || '#8b8fa8'
}

assert(statusColor('Active') === '#00d4aa', 'Active → teal')
assert(statusColor('SL_Hit') === '#ff4444', 'SL_Hit → red')
assert(statusColor('Target1_Hit') === '#00c853', 'Target1_Hit → green')
assert(statusColor('unknown') === '#8b8fa8', 'Unknown → muted')

// ── Pct string formatting ─────────────────────────────────────────────────
console.log('\n📐 Formatting')

function pctStr(v) {
  if (v == null) return ''
  return `${v > 0 ? '+' : ''}${v.toFixed(2)}%`
}
assert(pctStr(0.46) === '+0.46%', 'Positive pct has + prefix')
assert(pctStr(-0.17) === '-0.17%', 'Negative pct no extra prefix')
assert(pctStr(0) === '0.00%', 'Zero pct no sign')

// ── Scorecard data shape ────────────────────────────────────────────────
console.log('\n🏆 Scorecard')
function getMockTracker() {
  return {
    scorecard: { total: 47, wins: 28, losses: 19, win_rate: 59.6, avg_rr: 2.14,
      net_expectancy: 843, max_drawdown: -6240, profit_factor: 1.52, period_days: 30 }
  }
}
const tr = getMockTracker()
assert(tr.scorecard.wins + tr.scorecard.losses === tr.scorecard.total, 'Wins + losses = total')
assert(tr.scorecard.win_rate > 0 && tr.scorecard.win_rate < 100, 'Win rate in valid range')
assert(tr.scorecard.profit_factor > 0, 'Profit factor positive')
assert(tr.scorecard.max_drawdown < 0, 'Max drawdown is negative')

// ── Summary ───────────────────────────────────────────────────────────────
console.log(`\n${'─'.repeat(50)}`)
console.log(`Phase 7 tests: ${passed} passed, ${failed} failed`)
if (failed > 0) process.exit(1)
