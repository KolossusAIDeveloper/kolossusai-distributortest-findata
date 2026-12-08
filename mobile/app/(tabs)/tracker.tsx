import React, { useState, useEffect, useCallback } from 'react';
import {
  ScrollView, View, Text, StyleSheet, TouchableOpacity,
  ActivityIndicator, RefreshControl,
} from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import { COLORS } from '@/lib/mockData';
import { fetchTips, Tip } from '@/lib/api';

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

function statusIcon(s: string): string {
  switch (s) {
    case 'Triggered': return '🔔';
    case 'Target1Hit': return '✅';
    case 'Target2Hit': return '✅';
    case 'SLHit': return '🔴';
    case 'Caution': return '⚠️';
    case 'Active': return '🟢';
    case 'Watchlist': return '👁';
    case 'Expired': return '⏱';
    case 'SquaredOff': return '🏁';
    case 'EmergencyCancelled': return '❌';
    default: return '•';
  }
}

function TipStatusCard({ tip }: { tip: Tip }) {
  const pnlPct = ((tip.cmp - tip.entry) / tip.entry) * 100;
  const isWin = ['Target1Hit', 'Target2Hit'].includes(tip.status);
  const isLoss = tip.status === 'SLHit';

  return (
    <View style={styles.statusCard}>
      <View style={styles.statusHeader}>
        <View>
          <Text style={styles.symbol}>{tip.symbol}</Text>
          <Text style={styles.company}>{tip.company}</Text>
        </View>
        <View style={styles.statusRight}>
          <Text style={styles.statusIcon}>{statusIcon(tip.status)}</Text>
          <Text style={[styles.statusLabel, { color: statusColor(tip.status) }]}>{tip.status}</Text>
        </View>
      </View>

      <View style={styles.levelsRow}>
        {[
          { label: 'Entry', value: tip.entry },
          { label: 'SL', value: tip.sl },
          { label: 'T1', value: tip.target1 },
          { label: 'CMP', value: tip.cmp },
        ].map(l => (
          <View key={l.label} style={styles.levelItem}>
            <Text style={styles.levelLabel}>{l.label}</Text>
            <Text style={styles.levelValue}>₹{l.value.toFixed(1)}</Text>
          </View>
        ))}
      </View>

      <View style={styles.pnlRow}>
        <Text style={styles.pnlLabel}>Paper P&L</Text>
        <Text style={[styles.pnlValue, {
          color: isWin ? COLORS.bullish : isLoss ? COLORS.bearish : COLORS.textDim,
        }]}>
          {pnlPct >= 0 ? '+' : ''}{pnlPct.toFixed(2)}%
        </Text>
        <Text style={styles.riskWarn}>Intraday trading carries a high risk of loss.</Text>
      </View>
    </View>
  );
}

function Scorecard({ tips }: { tips: Tip[] }) {
  const terminal = tips.filter(t =>
    ['Target1Hit', 'Target2Hit', 'SLHit', 'SquaredOff', 'Expired'].includes(t.status)
  );
  const wins = terminal.filter(t => ['Target1Hit', 'Target2Hit'].includes(t.status));
  const winRate = terminal.length > 0 ? (wins.length / terminal.length) * 100 : 0;

  const totalPnl = terminal.reduce((acc, t) => {
    return acc + (t.cmp - t.entry);
  }, 0);

  const avgRR = tips.reduce((acc, t) => acc + t.rr, 0) / (tips.length || 1);

  return (
    <View style={styles.scorecardCard}>
      <Text style={styles.scorecardTitle}>Scorecard</Text>
      <View style={styles.statsBanner}>
        <Ionicons name="flask" size={12} color={COLORS.warning} />
        <Text style={styles.statsBannerText}> Paper / Internal mode — Not investment advice</Text>
      </View>

      <View style={styles.statsGrid}>
        {[
          { label: 'Win Rate', value: `${winRate.toFixed(0)}%`, color: winRate >= 50 ? COLORS.bullish : COLORS.warning },
          { label: 'Avg R:R', value: `${avgRR.toFixed(1)}x`, color: COLORS.text },
          { label: 'Total Tips', value: `${tips.length}`, color: COLORS.text },
          { label: 'Triggered', value: `${terminal.length}`, color: COLORS.text },
          { label: 'Wins', value: `${wins.length}`, color: COLORS.bullish },
          { label: 'Losses', value: `${terminal.length - wins.length}`, color: COLORS.bearish },
        ].map(s => (
          <View key={s.label} style={styles.statCell}>
            <Text style={styles.statLabel}>{s.label}</Text>
            <Text style={[styles.statValue, { color: s.color }]}>{s.value}</Text>
          </View>
        ))}
      </View>

      <View style={styles.expectancyRow}>
        <Text style={styles.expectancyLabel}>Net Expectancy (paper, before full cost model)</Text>
        <Text style={[styles.expectancyValue, { color: totalPnl >= 0 ? COLORS.bullish : COLORS.bearish }]}>
          {totalPnl >= 0 ? '+' : ''}₹{totalPnl.toFixed(0)} pts (sample)
        </Text>
      </View>

      <Text style={styles.disclaimerText}>
        Results shown are paper trades only. All wins AND losses published. Net of costs and slippage
        shown only once full cost model is wired. 35–40% loss rate is expected at best on filtered tips.
        Not investment advice.
      </Text>
    </View>
  );
}

export default function TrackerScreen() {
  const [tips, setTips] = useState<Tip[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [tab, setTab] = useState<'status' | 'scorecard'>('status');

  const load = useCallback(async (force = false) => {
    try {
      const d = await fetchTips(force);
      setTips(d.watchlist);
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

  return (
    <ScrollView
      style={styles.container}
      refreshControl={<RefreshControl refreshing={refreshing} onRefresh={refresh} tintColor={COLORS.primary} />}
    >
      {/* Tab toggle */}
      <View style={styles.tabRow}>
        {(['status', 'scorecard'] as const).map(t => (
          <TouchableOpacity
            key={t} style={[styles.tabBtn, tab === t && styles.tabBtnActive]}
            onPress={() => setTab(t)}
          >
            <Text style={[styles.tabLabel, tab === t && styles.tabLabelActive]}>
              {t === 'status' ? 'Tip Status' : 'Scorecard'}
            </Text>
          </TouchableOpacity>
        ))}
      </View>

      {tab === 'status' ? (
        tips.length === 0 ? (
          <View style={styles.emptyCard}>
            <Text style={styles.emptyText}>No tips for today yet.</Text>
          </View>
        ) : (
          tips.map(t => <TipStatusCard key={t.id} tip={t} />)
        )
      ) : (
        <Scorecard tips={tips} />
      )}

      <View style={{ height: 24 }} />
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: COLORS.bg },
  center: { flex: 1, backgroundColor: COLORS.bg, justifyContent: 'center', alignItems: 'center' },
  tabRow: {
    flexDirection: 'row', margin: 12, backgroundColor: COLORS.card,
    borderRadius: 10, padding: 4,
  },
  tabBtn: { flex: 1, paddingVertical: 8, borderRadius: 8, alignItems: 'center' },
  tabBtnActive: { backgroundColor: COLORS.primary },
  tabLabel: { color: COLORS.muted, fontSize: 13, fontWeight: '600' },
  tabLabelActive: { color: COLORS.text },
  emptyCard: {
    margin: 12, backgroundColor: COLORS.card, borderRadius: 12, padding: 24, alignItems: 'center',
  },
  emptyText: { color: COLORS.textDim, fontSize: 14 },
  statusCard: {
    backgroundColor: COLORS.card, borderRadius: 14, margin: 12,
    marginVertical: 6, padding: 14, borderWidth: 1, borderColor: COLORS.border,
  },
  statusHeader: { flexDirection: 'row', justifyContent: 'space-between', marginBottom: 10 },
  symbol: { color: COLORS.text, fontSize: 17, fontWeight: '700' },
  company: { color: COLORS.textDim, fontSize: 12 },
  statusRight: { alignItems: 'flex-end', gap: 2 },
  statusIcon: { fontSize: 18 },
  statusLabel: { fontSize: 12, fontWeight: '700' },
  levelsRow: { flexDirection: 'row', backgroundColor: COLORS.bg, borderRadius: 10, padding: 10, marginBottom: 8 },
  levelItem: { flex: 1, alignItems: 'center' },
  levelLabel: { color: COLORS.muted, fontSize: 11 },
  levelValue: { color: COLORS.text, fontSize: 13, fontWeight: '600' },
  pnlRow: { flexDirection: 'row', alignItems: 'center', gap: 8, flexWrap: 'wrap' },
  pnlLabel: { color: COLORS.muted, fontSize: 12 },
  pnlValue: { fontSize: 16, fontWeight: '700' },
  riskWarn: { color: COLORS.muted, fontSize: 10, marginLeft: 'auto', textAlign: 'right', flex: 1 },
  scorecardCard: {
    backgroundColor: COLORS.card, borderRadius: 14, margin: 12,
    padding: 16, borderWidth: 1, borderColor: COLORS.border,
  },
  scorecardTitle: { color: COLORS.text, fontSize: 17, fontWeight: '700', marginBottom: 10 },
  statsBanner: {
    flexDirection: 'row', alignItems: 'center',
    backgroundColor: '#422006', borderRadius: 8, padding: 8, marginBottom: 12,
  },
  statsBannerText: { color: COLORS.warning, fontSize: 11 },
  statsGrid: { flexDirection: 'row', flexWrap: 'wrap', gap: 8, marginBottom: 12 },
  statCell: { width: '30%', backgroundColor: COLORS.bg, borderRadius: 8, padding: 10, alignItems: 'center' },
  statLabel: { color: COLORS.muted, fontSize: 11 },
  statValue: { fontSize: 18, fontWeight: '700', marginTop: 4 },
  expectancyRow: { backgroundColor: COLORS.bg, borderRadius: 8, padding: 12, marginBottom: 10 },
  expectancyLabel: { color: COLORS.muted, fontSize: 11, marginBottom: 4 },
  expectancyValue: { fontSize: 16, fontWeight: '700' },
  disclaimerText: { color: COLORS.muted, fontSize: 11, lineHeight: 16 },
});
