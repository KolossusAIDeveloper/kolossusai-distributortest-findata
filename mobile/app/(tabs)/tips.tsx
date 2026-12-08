import React, { useState, useEffect, useCallback } from 'react';
import {
  ScrollView, View, Text, StyleSheet, TouchableOpacity,
  TextInput, ActivityIndicator, RefreshControl,
} from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import { COLORS } from '@/lib/mockData';
import { fetchTips, Tip, AvoidStock, TipsResponse } from '@/lib/api';

function statusColor(s: string): string {
  switch (s) {
    case 'Triggered': return COLORS.bullish;
    case 'Target1Hit': return COLORS.bullish;
    case 'Target2Hit': return COLORS.bullish;
    case 'SLHit': return COLORS.bearish;
    case 'Caution': return COLORS.warning;
    case 'EmergencyCancelled': return COLORS.danger;
    case 'Expired': return COLORS.muted;
    case 'SquaredOff': return COLORS.textDim;
    default: return COLORS.primary;
  }
}

function qualityColor(q: string): string {
  if (q === 'Pass') return COLORS.bullish;
  if (q === 'Caution') return COLORS.warning;
  return COLORS.bearish;
}

function ConfidenceBar({ level }: { level: string }) {
  const pct = level === 'High' ? 1 : level === 'Medium' ? 0.6 : 0.3;
  const color = level === 'High' ? COLORS.bullish : level === 'Medium' ? COLORS.warning : COLORS.muted;
  return (
    <View style={confStyles.wrap}>
      <View style={[confStyles.bar, { width: `${pct * 100}%` as any, backgroundColor: color }]} />
    </View>
  );
}
const confStyles = StyleSheet.create({
  wrap: { height: 4, backgroundColor: COLORS.border, borderRadius: 2, flex: 1, marginLeft: 8 },
  bar: { height: 4, borderRadius: 2 },
});

function TipCard({ tip }: { tip: Tip }) {
  const [expanded, setExpanded] = useState(false);
  return (
    <TouchableOpacity style={styles.tipCard} onPress={() => setExpanded(!expanded)} activeOpacity={0.8}>
      <View style={styles.tipHeader}>
        <View>
          <Text style={styles.symbol}>{tip.symbol}</Text>
          <Text style={styles.company}>{tip.company}</Text>
        </View>
        <View style={styles.tipHeaderRight}>
          <View style={[styles.badge, { backgroundColor: tip.bias === 'Bullish' ? '#14532D' : '#450A0A' }]}>
            <Text style={[styles.badgeText, { color: tip.bias === 'Bullish' ? COLORS.bullish : COLORS.bearish }]}>
              {tip.bias === 'Bullish' ? '▲ LONG' : '▼ AVOID'}
            </Text>
          </View>
          <View style={[styles.badge, { backgroundColor: COLORS.border }]}>
            <Text style={[styles.badgeText, { color: statusColor(tip.status) }]}>{tip.status}</Text>
          </View>
        </View>
      </View>

      <View style={styles.cmpRow}>
        <Text style={styles.cmpValue}>₹{tip.cmp.toFixed(1)}</Text>
        <Text style={[styles.cmpChange, { color: tip.change_pct >= 0 ? COLORS.bullish : COLORS.bearish }]}>
          {tip.change_pct >= 0 ? '+' : ''}{tip.change_pct.toFixed(2)}%
        </Text>
        <Text style={styles.lockedAt}>Locked {tip.locked_at}</Text>
      </View>

      <View style={styles.levelsGrid}>
        {[
          { label: 'Entry', value: tip.entry, color: COLORS.primary },
          { label: 'SL', value: tip.sl, color: COLORS.bearish },
          { label: 'T1', value: tip.target1, color: COLORS.bullish },
          { label: 'T2', value: tip.target2, color: COLORS.bullish },
        ].map(l => (
          <View key={l.label} style={styles.levelCell}>
            <Text style={styles.levelLabel}>{l.label}</Text>
            <Text style={[styles.levelValue, { color: l.color }]}>₹{l.value.toFixed(1)}</Text>
          </View>
        ))}
      </View>

      <View style={styles.rrRow}>
        <Text style={styles.rrText}>R:R {tip.rr.toFixed(1)}x</Text>
        <View style={[styles.qualityBadge, { borderColor: qualityColor(tip.quality_status) }]}>
          <Text style={[styles.qualityText, { color: qualityColor(tip.quality_status) }]}>
            {tip.quality_status} ({tip.quality_score})
          </Text>
        </View>
        <View style={styles.confRow}>
          <Text style={styles.confLabel}>{tip.confidence}</Text>
          <ConfidenceBar level={tip.confidence} />
        </View>
      </View>

      {expanded && (
        <View style={styles.detail}>
          <Text style={styles.detailLabel}>Reason</Text>
          <Text style={styles.detailText}>{tip.reason}</Text>
          <Text style={styles.detailLabel}>Invalid if</Text>
          <Text style={styles.detailText}>{tip.invalid_if}</Text>
          <Text style={styles.detailLabel}>Next event</Text>
          <Text style={styles.detailText}>{tip.next_event}</Text>
          <View style={styles.riskWarn}>
            <Ionicons name="warning-outline" size={12} color={COLORS.warning} />
            <Text style={styles.riskText}> Intraday trading carries a high risk of loss.</Text>
          </View>
        </View>
      )}

      <Ionicons
        name={expanded ? 'chevron-up' : 'chevron-down'}
        size={16} color={COLORS.muted} style={styles.chevron}
      />
    </TouchableOpacity>
  );
}

function PositionCalc() {
  const [capital, setCapital] = useState('500000');
  const [entry, setEntry] = useState('2847');
  const [sl, setSl] = useState('2822');
  const [riskPct, setRiskPct] = useState('1');

  const cap = parseFloat(capital) || 0;
  const e = parseFloat(entry) || 0;
  const s = parseFloat(sl) || 0;
  const r = parseFloat(riskPct) || 1;
  const riskAmt = cap * (r / 100);
  const riskPerShare = Math.abs(e - s);
  const qty = riskPerShare > 0 ? Math.floor(riskAmt / riskPerShare) : 0;
  const totalInvested = qty * e;

  return (
    <View style={styles.calcCard}>
      <Text style={styles.cardTitle}>Position Size Calculator</Text>
      {[
        { label: 'Capital (₹)', val: capital, set: setCapital },
        { label: 'Entry (₹)', val: entry, set: setEntry },
        { label: 'Stop-Loss (₹)', val: sl, set: setSl },
        { label: 'Risk %', val: riskPct, set: setRiskPct },
      ].map(f => (
        <View key={f.label} style={styles.calcRow}>
          <Text style={styles.calcLabel}>{f.label}</Text>
          <TextInput
            style={styles.calcInput} value={f.val} onChangeText={f.set}
            keyboardType="numeric" placeholderTextColor={COLORS.muted}
          />
        </View>
      ))}
      <View style={styles.calcResult}>
        <View style={styles.resultItem}>
          <Text style={styles.resultLabel}>Quantity</Text>
          <Text style={styles.resultValue}>{qty} shares</Text>
        </View>
        <View style={styles.resultItem}>
          <Text style={styles.resultLabel}>Risk Amount</Text>
          <Text style={[styles.resultValue, { color: COLORS.warning }]}>₹{riskAmt.toFixed(0)}</Text>
        </View>
        <View style={styles.resultItem}>
          <Text style={styles.resultLabel}>Total Invested</Text>
          <Text style={styles.resultValue}>₹{totalInvested.toLocaleString('en-IN', { maximumFractionDigits: 0 })}</Text>
        </View>
      </View>
    </View>
  );
}

export default function TipsScreen() {
  const [data, setData] = useState<TipsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);

  const load = useCallback(async (force = false) => {
    try {
      const d = await fetchTips(force);
      setData(d);
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, []);

  const refresh = useCallback(() => { setRefreshing(true); load(true); }, [load]);
  useEffect(() => { load(); }, [load]);

  if (loading) {
    return <View style={styles.center}><ActivityIndicator size="large" color={COLORS.primary} /></View>;
  }

  const d = data!;

  return (
    <ScrollView
      style={styles.container}
      refreshControl={<RefreshControl refreshing={refreshing} onRefresh={refresh} tintColor={COLORS.primary} />}
    >
      <View style={styles.banner}>
        <Ionicons name="flask" size={14} color={COLORS.warning} />
        <Text style={styles.bannerText}> Paper / Internal mode — Not investment advice</Text>
      </View>

      {/* Stage badge */}
      <View style={styles.stageRow}>
        <View style={[styles.stageBadge, { backgroundColor: d.stage === 'live' ? '#14532D' : COLORS.border }]}>
          <Text style={[styles.stageText, { color: d.stage === 'live' ? COLORS.bullish : COLORS.textDim }]}>
            {d.stage === 'pre_market' ? '🕗 Pre-market — levels pending'
              : d.stage === 'levels_locked' ? '🔒 Levels locked'
              : d.stage === 'live' ? '🟢 Live'
              : '🔴 Market closed'}
          </Text>
        </View>
        <Text style={styles.tipCount}>{d.tip_count} tips today</Text>
      </View>

      <Text style={styles.sectionHeader}>Today's Tips ({d.watchlist.length})</Text>
      {d.watchlist.length === 0 ? (
        <View style={styles.emptyCard}>
          <Text style={styles.emptyText}>No tips published yet today.</Text>
        </View>
      ) : (
        d.watchlist.map(t => <TipCard key={t.id} tip={t} />)
      )}

      <Text style={styles.sectionHeader}>Avoid Today ({d.avoid_today.length})</Text>
      {d.avoid_today.map((a: AvoidStock) => (
        <View key={a.symbol} style={styles.avoidCard}>
          <View style={styles.avoidLeft}>
            <Text style={styles.avoidSymbol}>{a.symbol}</Text>
            <Text style={styles.avoidCompany}>{a.company}</Text>
          </View>
          <View style={styles.avoidRight}>
            <View style={[styles.vetoBadge, { borderColor: a.veto_type === 'Hard' ? COLORS.danger : COLORS.warning }]}>
              <Text style={[styles.vetoText, { color: a.veto_type === 'Hard' ? COLORS.danger : COLORS.warning }]}>
                {a.veto_type}
              </Text>
            </View>
            <Text style={styles.avoidReason}>{a.reason}</Text>
          </View>
        </View>
      ))}

      <PositionCalc />
      <View style={{ height: 24 }} />
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: COLORS.bg },
  center: { flex: 1, backgroundColor: COLORS.bg, justifyContent: 'center', alignItems: 'center' },
  banner: {
    flexDirection: 'row', alignItems: 'center',
    backgroundColor: '#422006', paddingVertical: 8, paddingHorizontal: 16,
  },
  bannerText: { color: COLORS.warning, fontSize: 12, fontWeight: '600' },
  stageRow: {
    flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between',
    paddingHorizontal: 12, paddingTop: 10,
  },
  stageBadge: { borderRadius: 8, paddingHorizontal: 10, paddingVertical: 5 },
  stageText: { fontSize: 12, fontWeight: '700' },
  tipCount: { color: COLORS.muted, fontSize: 12 },
  sectionHeader: {
    color: COLORS.textDim, fontSize: 12, fontWeight: '700',
    textTransform: 'uppercase', letterSpacing: 1,
    marginHorizontal: 16, marginTop: 16, marginBottom: 8,
  },
  emptyCard: {
    margin: 12, backgroundColor: COLORS.card, borderRadius: 12, padding: 24, alignItems: 'center',
  },
  emptyText: { color: COLORS.textDim, fontSize: 14 },
  tipCard: {
    backgroundColor: COLORS.card, borderRadius: 14, margin: 12,
    marginVertical: 6, padding: 14, borderWidth: 1, borderColor: COLORS.border,
  },
  tipHeader: { flexDirection: 'row', justifyContent: 'space-between', marginBottom: 8 },
  symbol: { color: COLORS.text, fontSize: 17, fontWeight: '700' },
  company: { color: COLORS.textDim, fontSize: 12 },
  tipHeaderRight: { gap: 4, alignItems: 'flex-end' },
  badge: { borderRadius: 6, paddingHorizontal: 8, paddingVertical: 3 },
  badgeText: { fontSize: 11, fontWeight: '700' },
  cmpRow: { flexDirection: 'row', alignItems: 'center', gap: 8, marginBottom: 10 },
  cmpValue: { color: COLORS.text, fontSize: 20, fontWeight: '700' },
  cmpChange: { fontSize: 14, fontWeight: '600' },
  lockedAt: { color: COLORS.muted, fontSize: 11, marginLeft: 'auto' },
  levelsGrid: {
    flexDirection: 'row', backgroundColor: COLORS.bg,
    borderRadius: 10, padding: 10, marginBottom: 10,
  },
  levelCell: { flex: 1, alignItems: 'center' },
  levelLabel: { color: COLORS.muted, fontSize: 11, marginBottom: 2 },
  levelValue: { fontSize: 13, fontWeight: '700' },
  rrRow: { flexDirection: 'row', alignItems: 'center', gap: 8 },
  rrText: { color: COLORS.text, fontSize: 13, fontWeight: '600' },
  qualityBadge: { borderWidth: 1, borderRadius: 6, paddingHorizontal: 6, paddingVertical: 2 },
  qualityText: { fontSize: 11, fontWeight: '600' },
  confRow: { flexDirection: 'row', alignItems: 'center', flex: 1 },
  confLabel: { color: COLORS.textDim, fontSize: 11 },
  detail: { marginTop: 12, gap: 6 },
  detailLabel: { color: COLORS.muted, fontSize: 11, fontWeight: '700', textTransform: 'uppercase', marginTop: 6 },
  detailText: { color: COLORS.text, fontSize: 13 },
  riskWarn: {
    flexDirection: 'row', alignItems: 'center',
    backgroundColor: '#422006', borderRadius: 6, padding: 8, marginTop: 4,
  },
  riskText: { color: COLORS.warning, fontSize: 11 },
  chevron: { textAlign: 'center', marginTop: 8 },
  avoidCard: {
    flexDirection: 'row', backgroundColor: COLORS.card, borderRadius: 12,
    marginHorizontal: 12, marginVertical: 4, padding: 12,
    borderWidth: 1, borderColor: COLORS.border,
  },
  avoidLeft: { flex: 1 },
  avoidSymbol: { color: COLORS.text, fontSize: 15, fontWeight: '700' },
  avoidCompany: { color: COLORS.textDim, fontSize: 12 },
  avoidRight: { flex: 2, alignItems: 'flex-end', gap: 4 },
  vetoBadge: { borderWidth: 1, borderRadius: 6, paddingHorizontal: 6, paddingVertical: 2 },
  vetoText: { fontSize: 11, fontWeight: '700' },
  avoidReason: { color: COLORS.muted, fontSize: 12, textAlign: 'right' },
  calcCard: {
    backgroundColor: COLORS.card, borderRadius: 14, margin: 12,
    marginTop: 16, padding: 14, borderWidth: 1, borderColor: COLORS.border,
  },
  cardTitle: { color: COLORS.text, fontSize: 15, fontWeight: '700', marginBottom: 12 },
  calcRow: { flexDirection: 'row', alignItems: 'center', marginBottom: 8 },
  calcLabel: { color: COLORS.textDim, fontSize: 13, flex: 1 },
  calcInput: {
    backgroundColor: COLORS.bg, color: COLORS.text, fontSize: 14,
    borderRadius: 8, paddingHorizontal: 10, paddingVertical: 6,
    borderWidth: 1, borderColor: COLORS.border, width: 120, textAlign: 'right',
  },
  calcResult: {
    backgroundColor: COLORS.bg, borderRadius: 10, padding: 12, marginTop: 8,
    flexDirection: 'row', flexWrap: 'wrap', gap: 8,
  },
  resultItem: { flex: 1, minWidth: 100 },
  resultLabel: { color: COLORS.muted, fontSize: 11 },
  resultValue: { color: COLORS.text, fontSize: 16, fontWeight: '700' },
});
