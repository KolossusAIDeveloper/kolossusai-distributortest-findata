import AsyncStorage from '@react-native-async-storage/async-storage';

export const API_BASE = 'https://findata-6f355f.kolossusai.cloud/api';
const TIMEOUT_MS = 8000;
const CACHE_TTL_MS = 60 * 1000; // 1 min

// ─── Types ───────────────────────────────────────────────────────────────────

export type DataStatus = 'fresh' | 'delayed' | 'stale' | 'unavailable';

export interface HomeSnapshot {
  nifty: { value: number; change_pct: number };
  bank_nifty: { value: number; change_pct: number };
  india_vix: { value: number; change_pct: number };
  gift_nifty: { value: number; change_pct: number; is_delayed: boolean };
  mood: string;
  mood_score: number;
  expected_gap_pct: number;
  morning_brief: string;
  key_events: Array<{ time: string; label: string }>;
  alerts: Array<{ severity: string; text: string }>;
  market_status: 'open' | 'closed' | 'pre_open';
  data_status: DataStatus;
  last_updated: string;
  paper_mode: boolean;
  disclaimer: string;
}

export interface Tip {
  id: string;
  symbol: string;
  company: string;
  sector: string;
  bias: 'Bullish' | 'Bearish';
  confidence: 'High' | 'Medium' | 'Low';
  quality_status: 'Pass' | 'Caution' | 'Block';
  quality_score: number;
  status: string;
  entry: number;
  sl: number;
  target1: number;
  target2: number;
  rr: number;
  reason: string;
  invalid_if: string;
  next_event: string;
  cmp: number;
  change_pct: number;
  locked_at: string;
}

export interface AvoidStock {
  symbol: string;
  company: string;
  reason: string;
  veto_type: 'Hard' | 'Soft';
}

export interface TipsResponse {
  watchlist: Tip[];
  avoid_today: AvoidStock[];
  stage: 'pre_market' | 'levels_locked' | 'live' | 'closed';
  tip_count: number;
  paper_mode: boolean;
  disclaimer: string;
  risk_warning: string;
  last_updated: string;
  data_status: DataStatus;
}

export interface SectorItem {
  name: string;
  score: number;
  mood: string;
}

export interface MarketSnapshot {
  sectors: SectorItem[];
  us_markets: Record<string, { value: number; change_pct: number; source: string }>;
  asia_markets: Record<string, { value: number; change_pct: number }>;
  fii_dii: {
    fii_net: number;
    dii_net: number;
    fii_buy: number;
    fii_sell: number;
    dii_buy: number;
    dii_sell: number;
    block_deal_flag: boolean;
  };
  commodities: Record<string, { value: number; change_pct: number }>;
  forex: Record<string, { value: number; change_pct: number }>;
  last_updated: string;
  data_status: DataStatus;
}

// ─── Fetch with timeout ───────────────────────────────────────────────────────

async function fetchWithTimeout(url: string, ms = TIMEOUT_MS): Promise<Response> {
  const controller = new AbortController();
  const id = setTimeout(() => controller.abort(), ms);
  try {
    const res = await fetch(url, { signal: controller.signal });
    return res;
  } finally {
    clearTimeout(id);
  }
}

// ─── Cache helpers ────────────────────────────────────────────────────────────

async function getCached<T>(key: string): Promise<{ data: T; ts: number } | null> {
  try {
    const raw = await AsyncStorage.getItem(key);
    if (!raw) return null;
    return JSON.parse(raw);
  } catch {
    return null;
  }
}

async function setCache<T>(key: string, data: T): Promise<void> {
  try {
    await AsyncStorage.setItem(key, JSON.stringify({ data, ts: Date.now() }));
  } catch {}
}

// ─── API calls with cache + mock fallback ────────────────────────────────────

export async function fetchHome(force = false): Promise<HomeSnapshot> {
  const cacheKey = 'api:home';
  if (!force) {
    const cached = await getCached<HomeSnapshot>(cacheKey);
    if (cached && Date.now() - cached.ts < CACHE_TTL_MS) return cached.data;
  }
  try {
    const res = await fetchWithTimeout(`${API_BASE}/home/snapshot`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data: HomeSnapshot = await res.json();
    await setCache(cacheKey, data);
    return data;
  } catch {
    const cached = await getCached<HomeSnapshot>(cacheKey);
    if (cached) return cached.data;
    return MOCK_HOME;
  }
}

export async function fetchTips(force = false): Promise<TipsResponse> {
  const cacheKey = 'api:tips';
  if (!force) {
    const cached = await getCached<TipsResponse>(cacheKey);
    if (cached && Date.now() - cached.ts < CACHE_TTL_MS) return cached.data;
  }
  try {
    const res = await fetchWithTimeout(`${API_BASE}/tips/today`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data: TipsResponse = await res.json();
    await setCache(cacheKey, data);
    return data;
  } catch {
    const cached = await getCached<TipsResponse>(cacheKey);
    if (cached) return cached.data;
    return MOCK_TIPS_RESPONSE;
  }
}

export async function fetchMarket(force = false): Promise<MarketSnapshot> {
  const cacheKey = 'api:market';
  if (!force) {
    const cached = await getCached<MarketSnapshot>(cacheKey);
    if (cached && Date.now() - cached.ts < CACHE_TTL_MS) return cached.data;
  }
  try {
    const res = await fetchWithTimeout(`${API_BASE}/market/snapshot`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data: MarketSnapshot = await res.json();
    await setCache(cacheKey, data);
    return data;
  } catch {
    const cached = await getCached<MarketSnapshot>(cacheKey);
    if (cached) return cached.data;
    return MOCK_MARKET;
  }
}

// ─── Mock fallbacks ───────────────────────────────────────────────────────────

const MOCK_HOME: HomeSnapshot = {
  nifty: { value: 24523.45, change_pct: 0.42 },
  bank_nifty: { value: 52140.80, change_pct: 0.65 },
  india_vix: { value: 13.42, change_pct: -2.1 },
  gift_nifty: { value: 24618.0, change_pct: 0.59, is_delayed: true },
  mood: 'Bullish',
  mood_score: 0.62,
  expected_gap_pct: 0.39,
  morning_brief: 'US markets closed higher. Nasdaq +1.4%, S&P 500 +0.9%. FII net buyers ₹1,240 Cr. Gift Nifty pointing to a gap-up open.',
  key_events: [
    { time: '10:00 AM', label: 'RBI MPC Minutes' },
    { time: 'After mkt', label: 'INFY Q3 Results' },
    { time: '7:00 PM', label: 'US CPI (Dec) — Tonight' },
  ],
  alerts: [],
  market_status: 'closed',
  data_status: 'stale',
  last_updated: new Date().toISOString(),
  paper_mode: true,
  disclaimer: 'Paper / Internal mode. Not investment advice.',
};

const MOCK_TIPS_RESPONSE: TipsResponse = {
  watchlist: [
    {
      id: 'T001', symbol: 'RELIANCE', company: 'Reliance Industries Ltd',
      sector: 'Energy', bias: 'Bullish', confidence: 'High',
      quality_status: 'Pass', quality_score: 82, status: 'Triggered',
      entry: 2847.5, sl: 2822.0, target1: 2898.0, target2: 2950.0,
      rr: 1.96, reason: 'Long buildup + Nifty Energy sector outperforming. Nasdaq strength supporting.',
      invalid_if: 'Breaks below 2820 on volume', next_event: 'Q3 Results: Jan 20',
      cmp: 2863.2, change_pct: 0.55, locked_at: '9:10 AM',
    },
    {
      id: 'T002', symbol: 'INFY', company: 'Infosys Ltd',
      sector: 'IT', bias: 'Bullish', confidence: 'Medium',
      quality_status: 'Pass', quality_score: 76, status: 'Active',
      entry: 1842.0, sl: 1818.0, target1: 1890.0, target2: 1935.0,
      rr: 2.0, reason: 'Nasdaq +1.4% overnight. ADR up 1.6%. IT sector strong.',
      invalid_if: 'Nifty IT turns red', next_event: 'Q3 Results: Jan 16 (today!)',
      cmp: 1855.0, change_pct: 0.71, locked_at: '9:10 AM',
    },
    {
      id: 'T003', symbol: 'HDFCBANK', company: 'HDFC Bank Ltd',
      sector: 'Financials', bias: 'Bullish', confidence: 'Medium',
      quality_status: 'Caution', quality_score: 65, status: 'Watchlist',
      entry: 1732.0, sl: 1710.0, target1: 1776.0, target2: 1820.0,
      rr: 2.0, reason: 'Short covering + PCR improving.',
      invalid_if: 'Bank Nifty loses 51800', next_event: 'None in 30 days',
      cmp: 1718.5, change_pct: -0.22, locked_at: '9:10 AM',
    },
  ],
  avoid_today: [
    { symbol: 'YESBANK', company: 'Yes Bank Ltd', reason: 'ASM Stage 2', veto_type: 'Hard' },
    { symbol: 'SUZLON', company: 'Suzlon Energy', reason: 'F&O ban list', veto_type: 'Hard' },
    { symbol: 'ZOMATO', company: 'Zomato Ltd', reason: 'Results tomorrow', veto_type: 'Soft' },
  ],
  stage: 'live',
  tip_count: 3,
  paper_mode: true,
  disclaimer: 'Paper / Internal mode. Not investment advice.',
  risk_warning: 'Intraday trading carries a high risk of loss.',
  last_updated: new Date().toISOString(),
  data_status: 'stale',
};

const MOCK_MARKET: MarketSnapshot = {
  sectors: [
    { name: 'IT', score: 0.37, mood: 'Bullish' },
    { name: 'Financials', score: 0.17, mood: 'Neutral' },
    { name: 'Energy', score: 0.28, mood: 'Neutral' },
    { name: 'FMCG', score: 0.34, mood: 'Bullish' },
    { name: 'Pharma', score: 0.18, mood: 'Neutral' },
    { name: 'Auto', score: 0.20, mood: 'Neutral' },
    { name: 'Metals', score: 0.11, mood: 'Neutral' },
    { name: 'Realty', score: 0.22, mood: 'Neutral' },
    { name: 'Aviation', score: 0.34, mood: 'Bullish' },
    { name: 'Infra', score: 0.20, mood: 'Neutral' },
    { name: 'Chemicals', score: 0.19, mood: 'Neutral' },
    { name: 'Paints', score: 0.20, mood: 'Neutral' },
  ],
  us_markets: {
    'S&P 500': { value: 4891.2, change_pct: 0.92, source: 'yfinance' },
    'Nasdaq': { value: 17432.6, change_pct: 1.43, source: 'yfinance' },
    'Dow Jones': { value: 38765.4, change_pct: 0.51, source: 'yfinance' },
    'VIX': { value: 13.21, change_pct: -4.2, source: 'yfinance' },
  },
  asia_markets: {
    'Nikkei 225': { value: 38640.1, change_pct: 0.33 },
    'Hang Seng': { value: 16820.5, change_pct: -0.41 },
    'Shanghai': { value: 3012.4, change_pct: 0.18 },
    'KOSPI': { value: 2612.3, change_pct: 0.22 },
  },
  fii_dii: {
    fii_net: 1240.5, dii_net: -320.1,
    fii_buy: 8420.3, fii_sell: 7179.8,
    dii_buy: 5630.2, dii_sell: 5950.3,
    block_deal_flag: false,
  },
  commodities: {
    'Crude Oil': { value: 78.42, change_pct: -0.82 },
    'Gold': { value: 2032.1, change_pct: 0.21 },
    'Silver': { value: 23.41, change_pct: 0.33 },
  },
  forex: {
    'USD/INR': { value: 83.24, change_pct: 0.08 },
    'EUR/INR': { value: 90.12, change_pct: -0.12 },
  },
  last_updated: new Date().toISOString(),
  data_status: 'stale',
};
