const BASE = '/api/v1'

async function fetchJSON(path, opts = {}) {
  const url = `${BASE}${path}`
  const res = await fetch(url, { ...opts, headers: { 'Content-Type': 'application/json', ...opts.headers } })
  if (!res.ok) throw new Error(`HTTP ${res.status}: ${path}`)
  return res.json()
}

export async function getHomeSnapshot() {
  try { return await fetchJSON('/home/snapshot') }
  catch { return getMockHomeSnapshot() }
}

export async function getTips(date) {
  try { return await fetchJSON(`/tips/${date ?? 'today'}`) }
  catch { return getMockTips() }
}

export async function getMarketData() {
  try { return await fetchJSON('/market/snapshot') }
  catch { return getMockMarketData() }
}

export async function getTrackerData() {
  try { return await fetchJSON('/tracker/today') }
  catch { return getMockTracker() }
}

// ─── Mock data (used when backend is unavailable) ──────────────────────
function getMockHomeSnapshot() {
  const now = new Date()
  const h = now.getHours(), m = now.getMinutes()
  const isMarketHours = (h === 9 && m >= 15) || (h >= 10 && h < 15) || (h === 15 && m <= 30)
  return {
    last_updated: now.toISOString(),
    data_status: 'demo',
    is_market_open: isMarketHours,
    nifty: { value: 24387.65, change: 112.35, change_pct: 0.46 },
    bank_nifty: { value: 52183.40, change: -89.15, change_pct: -0.17 },
    india_vix: { value: 13.42, change: -0.38, change_pct: -2.75 },
    gift_nifty: { value: 24411.0, change: 23.35, label: 'delayed' },
    mood: { label: 'Cautiously Bullish', score: 62, color: '#00c853' },
    global_summary: 'S&P 500 +0.9% • Nasdaq +1.4% • Crude ▼0.8% • Gold ▲0.3%',
    asia_summary: 'Nikkei +0.6% • Hang Seng -0.3% • Shanghai +0.1%',
    expected_gap: '+0.3% gap-up',
    key_events: ['RBI Policy: Dec 11', 'TCS Results: Jan 9', 'Expiry: Dec 26'],
    alerts: [
      { severity: 'high', text: 'HDFC Bank: Block deal ₹2,400 Cr reported', time: '08:12' },
    ],
    no_trade_today: false,
  }
}

function getMockTips() {
  return {
    stage: 'locked',
    published_at: '09:11',
    watchlist: [
      {
        id: 'tip_001',
        symbol: 'RELIANCE',
        company: 'Reliance Industries',
        bias: 'BULLISH',
        entry: 2847.50,
        sl: 2819.00,
        t1: 2890.00,
        t2: 2940.00,
        rr: '2.3:1',
        confidence: 'High',
        confidence_pct: 82,
        quality: 'Pass',
        quality_score: 78,
        reason: 'Strong OI buildup with FII buying. R1 breakout on above-avg volume. Sector tailwinds from crude dip.',
        invalid_if: 'Closes below 2819 in first 30 min',
        next_event: 'Dec 20: Board meeting',
        status: 'Active',
        status_color: '#00d4aa',
        modules_agreed: 4,
      },
      {
        id: 'tip_002',
        symbol: 'INFY',
        company: 'Infosys Ltd',
        bias: 'BULLISH',
        entry: 1923.00,
        sl: 1905.00,
        t1: 1952.00,
        t2: 1985.00,
        rr: '2.1:1',
        confidence: 'Medium',
        confidence_pct: 65,
        quality: 'Pass',
        quality_score: 81,
        reason: 'ADR +1.6% overnight. Nasdaq strength. Short covering visible in OI data.',
        invalid_if: 'Opens below 1905',
        next_event: 'Jan 9: Q3 Results',
        status: 'Triggered',
        status_color: '#4f8ef7',
        modules_agreed: 3,
      },
      {
        id: 'tip_003',
        symbol: 'TATASTEEL',
        company: 'Tata Steel Ltd',
        bias: 'BULLISH',
        entry: 142.80,
        sl: 139.50,
        t1: 148.60,
        t2: 155.00,
        rr: '1.9:1',
        confidence: 'Medium',
        confidence_pct: 58,
        quality: 'Caution',
        quality_score: 62,
        reason: 'Metals sector positive on China data. Pivot support held. Volume pickup pre-open.',
        invalid_if: 'Breaks below 139.5 with volume',
        next_event: 'Dec 15: Board meeting',
        status: 'Watchlist',
        status_color: '#8b8fa8',
        modules_agreed: 3,
      },
    ],
    avoid_today: [
      { symbol: 'ZOMATO', reason: 'ASM Stage 1 — restricted trading', severity: 'hard' },
      { symbol: 'PAYTM', reason: 'RBI regulatory action pending', severity: 'hard' },
      { symbol: 'ADANIPORTS', reason: 'F&O ban — OI exceeded limit', severity: 'hard' },
      { symbol: 'YESBANK', reason: 'Falling promoter stake, credit caution', severity: 'soft' },
    ],
  }
}

function getMockMarketData() {
  return {
    last_updated: new Date().toISOString(),
    indices: [
      { name: 'Nifty 50', value: 24387.65, change_pct: 0.46 },
      { name: 'Bank Nifty', value: 52183.40, change_pct: -0.17 },
      { name: 'Nifty IT', value: 43812.10, change_pct: 1.24 },
      { name: 'Nifty Auto', value: 23541.80, change_pct: 0.33 },
      { name: 'Nifty Pharma', value: 22107.55, change_pct: 0.08 },
      { name: 'India VIX', value: 13.42, change_pct: -2.75 },
    ],
    global: [
      { name: 'S&P 500', value: 6032.38, change_pct: 0.91 },
      { name: 'Nasdaq', value: 19764.88, change_pct: 1.43 },
      { name: 'Dow Jones', value: 44782.00, change_pct: 0.62 },
      { name: 'US 10Y Yield', value: 4.18, change_pct: -0.9, suffix: '%' },
      { name: 'DXY', value: 105.82, change_pct: -0.21 },
      { name: 'Nikkei 225', value: 39367.00, change_pct: 0.63 },
      { name: 'Hang Seng', value: 19741.00, change_pct: -0.31 },
    ],
    commodities: [
      { name: 'Crude (WTI)', value: 68.42, change_pct: -0.84, suffix: '$' },
      { name: 'Gold', value: 2663.50, change_pct: 0.31, suffix: '$' },
      { name: 'USD/INR', value: 84.63, change_pct: 0.08 },
    ],
    gift_nifty: { value: 24411.0, change_pct: 0.33, label: 'delayed' },
    fii_dii: {
      fii_cash_net: 1842.3,
      dii_cash_net: -423.7,
      fii_index_futures_net: 2341.0,
      block_deal_flag: true,
      block_deal_note: 'Large block deal detected — cash signal reduced',
    },
    sectors: [
      { name: 'IT', score: 0.37, label: 'Bullish' },
      { name: 'FMCG', score: 0.34, label: 'Bullish' },
      { name: 'Aviation', score: 0.33, label: 'Bullish' },
      { name: 'Auto', score: 0.20, label: 'Neutral' },
      { name: 'Pharma', score: 0.18, label: 'Neutral' },
      { name: 'Realty', score: 0.22, label: 'Neutral' },
      { name: 'Banks', score: 0.17, label: 'Neutral' },
      { name: 'Metals', score: 0.11, label: 'Neutral' },
      { name: 'Infra', score: 0.20, label: 'Neutral' },
      { name: 'Energy', score: -0.17, label: 'Weak' },
      { name: 'PSU Banks', score: 0.09, label: 'Neutral' },
      { name: 'Chemicals', score: 0.19, label: 'Neutral' },
    ],
    news: [
      { title: 'RBI holds rates for 11th time; CRR cut by 50bps', time: '10:15', source: 'NSE', tags: ['macro'] },
      { title: 'Infosys Q3 PAT ₹6,806 Cr, +11% YoY; interim dividend ₹11', time: '09:42', source: 'BSE', tags: ['results'] },
      { title: 'HDFC Bank block deal ₹2,400 Cr on NSE', time: '09:28', source: 'NSE', tags: ['block_deal'] },
      { title: 'Crude drops on demand concerns; OMCs rally', time: '08:55', source: 'Bloomberg', tags: ['global'] },
    ],
    earnings_calendar: [
      { symbol: 'TCS', date: 'Jan 9', event: 'Q3 Results' },
      { symbol: 'HDFC Bank', date: 'Jan 15', event: 'Q3 Results' },
      { symbol: 'Wipro', date: 'Jan 12', event: 'Q3 Results' },
    ],
  }
}

function getMockTracker() {
  return {
    today_tips: [
      {
        id: 'tip_001',
        symbol: 'RELIANCE',
        bias: 'BULLISH',
        entry: 2847.50,
        sl: 2819.00,
        t1: 2890.00,
        status: 'Active',
        pnl_pts: null,
        pnl_inr: null,
        timeline: [
          { time: '08:45', event: 'Added to Watchlist', color: '#8b8fa8' },
          { time: '09:11', event: 'Levels locked — Entry ₹2847.50', color: '#4f8ef7' },
          { time: '09:30', event: 'Entry triggered on volume confirmation', color: '#00d4aa' },
        ],
      },
      {
        id: 'tip_002',
        symbol: 'INFY',
        bias: 'BULLISH',
        entry: 1923.00,
        sl: 1905.00,
        t1: 1952.00,
        status: 'Target1_Hit',
        pnl_pts: 29.0,
        pnl_inr: 580,
        timeline: [
          { time: '08:45', event: 'Added to Watchlist', color: '#8b8fa8' },
          { time: '09:11', event: 'Levels locked', color: '#4f8ef7' },
          { time: '09:35', event: 'Entry triggered', color: '#00d4aa' },
          { time: '10:12', event: 'Target 1 ₹1952 hit — SL moved to entry', color: '#00c853' },
        ],
      },
      {
        id: 'tip_prev_1',
        symbol: 'BHARTIARTL',
        bias: 'BULLISH',
        entry: 1680.00,
        sl: 1660.00,
        t1: 1712.00,
        status: 'SL_Hit',
        pnl_pts: -20.0,
        pnl_inr: -400,
        timeline: [
          { time: '08:45', event: 'Watchlist', color: '#8b8fa8' },
          { time: '09:11', event: 'Levels locked', color: '#4f8ef7' },
          { time: '09:33', event: 'Entry triggered', color: '#00d4aa' },
          { time: '10:45', event: 'SL ₹1660 hit', color: '#ff4444' },
        ],
      },
    ],
    scorecard: {
      total: 47,
      wins: 28,
      losses: 19,
      win_rate: 59.6,
      avg_rr: 2.14,
      net_expectancy: 843,
      max_drawdown: -6240,
      profit_factor: 1.52,
      period_days: 30,
    },
  }
}
