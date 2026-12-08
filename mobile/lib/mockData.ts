export const COLORS = {
  bg: '#0F172A',
  card: '#1E293B',
  border: '#334155',
  primary: '#3B82F6',
  success: '#22C55E',
  danger: '#EF4444',
  warning: '#F59E0B',
  muted: '#64748B',
  text: '#F1F5F9',
  textDim: '#94A3B8',
  bullish: '#22C55E',
  bearish: '#EF4444',
  neutral: '#F59E0B',
};

export type TipStatus =
  | 'Watchlist'
  | 'Confirmed'
  | 'Active'
  | 'Triggered'
  | 'Caution'
  | 'Target1Hit'
  | 'SLHit'
  | 'SquaredOff'
  | 'Expired'
  | 'EmergencyCancelled';

export type QualityStatus = 'Pass' | 'Caution' | 'Block';
export type Confidence = 'High' | 'Medium' | 'Low';
export type Bias = 'Bullish' | 'Bearish';

export interface Tip {
  id: string;
  symbol: string;
  company: string;
  sector: string;
  bias: Bias;
  confidence: Confidence;
  qualityStatus: QualityStatus;
  qualityScore: number;
  status: TipStatus;
  entry: number;
  sl: number;
  target1: number;
  target2: number;
  rr: number;
  reason: string;
  invalidIf: string;
  nextEvent: string;
  cmp: number;
  change: number;
  changePct: number;
  lockedAt: string;
}

export interface AvoidStock {
  symbol: string;
  company: string;
  reason: string;
  vetoType: 'Hard' | 'Soft';
}

export const MOCK_TIPS: Tip[] = [
  {
    id: '1',
    symbol: 'RELIANCE',
    company: 'Reliance Industries',
    sector: 'Energy',
    bias: 'Bullish',
    confidence: 'High',
    qualityStatus: 'Pass',
    qualityScore: 82,
    status: 'Triggered',
    entry: 2847.5,
    sl: 2822.0,
    target1: 2898.0,
    target2: 2960.0,
    rr: 2.1,
    reason: 'Long buildup in F&O, breakout above R1, strong FII inflows, Nasdaq +1.4%',
    invalidIf: 'Closes below 2820 or Nifty falls 1%+ intraday',
    nextEvent: 'Q3 Results: Jan 17',
    cmp: 2861.3,
    change: 13.8,
    changePct: 0.49,
    lockedAt: '09:11 AM',
  },
  {
    id: '2',
    symbol: 'INFY',
    company: 'Infosys',
    sector: 'IT',
    bias: 'Bullish',
    confidence: 'High',
    qualityStatus: 'Pass',
    qualityScore: 88,
    status: 'Active',
    entry: 1923.0,
    sl: 1898.0,
    target1: 1972.0,
    target2: 2030.0,
    rr: 2.4,
    reason: 'ADR +1.6%, Nasdaq strength, short covering in derivatives, delivery % above avg',
    invalidIf: 'ADR loses gains or Nasdaq reverses',
    nextEvent: 'Q3 Results: Jan 16',
    cmp: 1935.6,
    change: 12.6,
    changePct: 0.66,
    lockedAt: '09:11 AM',
  },
  {
    id: '3',
    symbol: 'HDFCBANK',
    company: 'HDFC Bank',
    sector: 'Financials',
    bias: 'Bullish',
    confidence: 'Medium',
    qualityStatus: 'Pass',
    qualityScore: 76,
    status: 'Watchlist',
    entry: 1748.0,
    sl: 1726.0,
    target1: 1792.0,
    target2: 1840.0,
    rr: 2.0,
    reason: 'PCR above 1.2, FII net buyers, pivot support holding, volume buildup',
    invalidIf: 'Bank Nifty drops below key support 48200',
    nextEvent: 'No events in 7 days',
    cmp: 1741.2,
    change: -6.8,
    changePct: -0.39,
    lockedAt: '09:10 AM',
  },
  {
    id: '4',
    symbol: 'TATAMOTORS',
    company: 'Tata Motors',
    sector: 'Auto',
    bias: 'Bullish',
    confidence: 'Medium',
    qualityStatus: 'Caution',
    qualityScore: 58,
    status: 'Caution',
    entry: 812.5,
    sl: 798.0,
    target1: 836.0,
    target2: 865.0,
    rr: 1.9,
    reason: 'JLR ADR positive, crude down (cost benefit), short covering trend',
    invalidIf: 'Crude reverses up >1% or JLR news turns negative',
    nextEvent: 'Sales Data: Jan 1',
    cmp: 807.3,
    change: -5.2,
    changePct: -0.64,
    lockedAt: '09:11 AM',
  },
];

export const MOCK_AVOID: AvoidStock[] = [
  {
    symbol: 'YESBANK',
    company: 'Yes Bank',
    reason: 'ASM Stage 2 listed',
    vetoType: 'Hard',
  },
  {
    symbol: 'ZOMATO',
    company: 'Zomato',
    reason: 'Board meeting today',
    vetoType: 'Hard',
  },
  {
    symbol: 'ADANIPORTS',
    company: 'Adani Ports',
    reason: 'SEBI inquiry ongoing, promoter pledge >50%',
    vetoType: 'Hard',
  },
  {
    symbol: 'BHEL',
    company: 'BHEL',
    reason: 'Falling revenue 4Q, low ROE vs peers',
    vetoType: 'Soft',
  },
];

export interface MarketIndex {
  name: string;
  value: number;
  change: number;
  changePct: number;
}

export interface SectorData {
  name: string;
  score: number;
}

export const MOCK_INDICES: MarketIndex[] = [
  { name: 'Nifty 50', value: 24523.4, change: 112.3, changePct: 0.46 },
  { name: 'Bank Nifty', value: 51847.6, change: 234.8, changePct: 0.46 },
  { name: 'India VIX', value: 13.42, change: -0.38, changePct: -2.75 },
  { name: 'Gift Nifty', value: 24580.0, change: 145.0, changePct: 0.59 },
];

export const MOCK_US: MarketIndex[] = [
  { name: 'S&P 500', value: 5892.3, change: 28.4, changePct: 0.48 },
  { name: 'Nasdaq', value: 19234.7, change: 142.1, changePct: 0.74 },
  { name: 'Dow Jones', value: 44823.1, change: 183.2, changePct: 0.41 },
  { name: 'US VIX', value: 14.21, change: -0.62, changePct: -4.18 },
  { name: 'Crude (WTI)', value: 69.84, change: -0.92, changePct: -1.30 },
  { name: 'Gold', value: 2648.3, change: 12.4, changePct: 0.47 },
  { name: 'DXY', value: 106.12, change: 0.34, changePct: 0.32 },
  { name: 'US 10Y', value: 4.23, change: 0.04, changePct: 0.95 },
];

export const MOCK_ASIA: MarketIndex[] = [
  { name: 'Nikkei 225', value: 39421.2, change: 312.4, changePct: 0.80 },
  { name: 'Hang Seng', value: 19842.6, change: -124.3, changePct: -0.62 },
  { name: 'Shanghai', value: 3362.1, change: 18.4, changePct: 0.55 },
  { name: 'USD/INR', value: 84.52, change: -0.08, changePct: -0.09 },
];

export const MOCK_SECTORS: SectorData[] = [
  { name: 'IT', score: 0.72 },
  { name: 'FMCG', score: 0.54 },
  { name: 'Aviation', score: 0.48 },
  { name: 'Realty', score: 0.32 },
  { name: 'Pharma', score: 0.28 },
  { name: 'Auto', score: 0.18 },
  { name: 'Infra', score: 0.12 },
  { name: 'Chemicals', score: 0.08 },
  { name: 'Financials', score: -0.04 },
  { name: 'Metals', score: -0.18 },
  { name: 'Energy', score: -0.22 },
  { name: 'PSU Banks', score: -0.38 },
];

export const MOCK_FII = {
  cashNet: 1247.3,
  cashBuy: 8423.1,
  cashSell: 7175.8,
  futuresLong: 182340,
  futuresShort: 164820,
  futureLSRatio: 1.11,
  blockDealFlag: false,
};

export const MOCK_DII = {
  cashNet: 892.4,
  cashBuy: 5234.6,
  cashSell: 4342.2,
};

export const MOCK_SCORECARD = {
  totalTips: 47,
  triggered: 38,
  wins: 22,
  losses: 14,
  expired: 2,
  winRate: 61.1,
  avgRR: 2.18,
  netExpectancy: 1842,
  maxDrawdown: 8.4,
  profitFactor: 1.38,
  totalNetPnL: 69996,
};
