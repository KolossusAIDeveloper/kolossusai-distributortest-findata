import React, {useState} from 'react';
import {View, Text, ScrollView, TouchableOpacity, StyleSheet} from 'react-native';
import {SafeAreaView} from 'react-native-safe-area-context';

type ViewMode = 'status' | 'scorecard';

const MOCK_STATUS = [
  {symbol: 'RELIANCE', status: 'Triggered', entry: 2850, sl: 2820, t1: 2900, t2: 2950, pnl: 120, pnlPct: 0.42, timeline: ['Watchlist 8:45', 'Confirmed 9:11', 'Triggered 9:34']},
  {symbol: 'INFY', status: 'Target1_Hit', entry: 1890, sl: 1865, t1: 1930, t2: 1970, pnl: 1600, pnlPct: 0.85, timeline: ['Watchlist 8:45', 'Confirmed 9:10', 'Triggered 9:31', 'T1 Hit 10:14']},
  {symbol: 'HDFCBANK', status: 'Expired', entry: 1670, sl: 1650, t1: 1700, t2: 1730, pnl: 0, pnlPct: 0, timeline: ['Watchlist 8:45', 'Confirmed 9:11', 'Expired 11:00']},
];

const SCORECARD = {
  total: 48, wins: 29, losses: 17, expired: 2,
  winRate: 60.4, avgRR: 2.1, netExpect: 840,
  maxDD: -4200, profitFactor: 1.38,
};

const STATUS_COLOR: Record<string, string> = {
  Triggered: '#58a6ff', Target1_Hit: '#3fb950', Target2_Hit: '#1f6feb',
  SL_Hit: '#f85149', Expired: '#6e7681', Squared_Off: '#8b949e', Cancelled: '#6e7681',
};

export default function TrackerScreen() {
  const [mode, setMode] = useState<ViewMode>('status');

  return (
    <SafeAreaView style={styles.container} edges={['bottom']}>
      <View style={styles.toggle}>
        {(['status', 'scorecard'] as ViewMode[]).map(m => (
          <TouchableOpacity key={m} style={[styles.toggleBtn, mode === m && styles.toggleActive]} onPress={() => setMode(m)}>
            <Text style={[styles.toggleText, mode === m && styles.toggleTextActive]}>
              {m === 'status' ? '📡 Live Status' : '📊 Scorecard'}
            </Text>
          </TouchableOpacity>
        ))}
      </View>

      <View style={styles.banner}>
        <Text style={styles.bannerText}>📋 Paper / Internal mode — Not investment advice</Text>
      </View>

      <ScrollView contentContainerStyle={styles.scroll}>
        {mode === 'status' && (
          <>
            {MOCK_STATUS.map(tip => {
              const color = STATUS_COLOR[tip.status] ?? '#8b949e';
              return (
                <View key={tip.symbol} style={styles.statusCard}>
                  <View style={styles.statusHeader}>
                    <Text style={styles.statusSymbol}>{tip.symbol}</Text>
                    <View style={[styles.badge, {borderColor: color}]}>
                      <Text style={[styles.badgeText, {color}]}>{tip.status.replace('_', ' ')}</Text>
                    </View>
                  </View>
                  <View style={styles.levelsRow}>
                    <Text style={styles.levelItem}>E: ₹{tip.entry}</Text>
                    <Text style={[styles.levelItem, {color: '#f85149'}]}>SL: ₹{tip.sl}</Text>
                    <Text style={[styles.levelItem, {color: '#3fb950'}]}>T1: ₹{tip.t1}</Text>
                    <Text style={[styles.levelItem, {color: '#3fb950'}]}>T2: ₹{tip.t2}</Text>
                  </View>
                  {tip.pnl !== 0 && (
                    <Text style={[styles.pnl, {color: tip.pnl > 0 ? '#3fb950' : '#f85149'}]}>
                      {tip.pnl > 0 ? '+' : ''}₹{tip.pnl.toLocaleString('en-IN')} ({tip.pnlPct > 0 ? '+' : ''}{tip.pnlPct.toFixed(2)}%)
                    </Text>
                  )}
                  <View style={styles.timeline}>
                    {tip.timeline.map((t, i) => (
                      <View key={i} style={styles.timelineItem}>
                        <View style={[styles.dot, {backgroundColor: i === tip.timeline.length - 1 ? color : '#484f58'}]} />
                        <Text style={styles.timelineText}>{t}</Text>
                      </View>
                    ))}
                  </View>
                </View>
              );
            })}
          </>
        )}

        {mode === 'scorecard' && (
          <>
            <View style={styles.statsGrid}>
              <View style={styles.statCard}>
                <Text style={styles.statLabel}>Win Rate</Text>
                <Text style={[styles.statValue, {color: '#3fb950'}]}>{SCORECARD.winRate.toFixed(1)}%</Text>
                <Text style={styles.statSub}>{SCORECARD.wins}W / {SCORECARD.losses}L</Text>
              </View>
              <View style={styles.statCard}>
                <Text style={styles.statLabel}>Avg R:R</Text>
                <Text style={[styles.statValue, {color: '#58a6ff'}]}>{SCORECARD.avgRR}x</Text>
              </View>
              <View style={styles.statCard}>
                <Text style={styles.statLabel}>Net Expect</Text>
                <Text style={[styles.statValue, {color: '#3fb950'}]}>₹{SCORECARD.netExpect}</Text>
                <Text style={styles.statSub}>per trade</Text>
              </View>
              <View style={styles.statCard}>
                <Text style={styles.statLabel}>Max DD</Text>
                <Text style={[styles.statValue, {color: '#f85149'}]}>₹{SCORECARD.maxDD.toLocaleString('en-IN')}</Text>
              </View>
              <View style={styles.statCard}>
                <Text style={styles.statLabel}>Profit Factor</Text>
                <Text style={[styles.statValue, {color: '#3fb950'}]}>{SCORECARD.profitFactor}</Text>
              </View>
              <View style={styles.statCard}>
                <Text style={styles.statLabel}>Total Tips</Text>
                <Text style={[styles.statValue, {color: '#c9d1d9'}]}>{SCORECARD.total}</Text>
              </View>
            </View>
            <View style={styles.disclaimerBox}>
              <Text style={styles.disclaimerText}>All results are gross of costs and slippage. Net results (after brokerage, STT, exchange charges) will be lower. Realistic target: 35–40% loss rate on filtered tips. Net zero-loss results are not claimed or expected.</Text>
            </View>
          </>
        )}
      </ScrollView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  container: {flex: 1, backgroundColor: '#0d1117'},
  toggle: {flexDirection: 'row', backgroundColor: '#161b22', margin: 16, borderRadius: 10, padding: 4},
  toggleBtn: {flex: 1, padding: 10, borderRadius: 8, alignItems: 'center'},
  toggleActive: {backgroundColor: '#1f6feb'},
  toggleText: {color: '#8b949e', fontSize: 13, fontWeight: '600'},
  toggleTextActive: {color: '#ffffff'},
  banner: {backgroundColor: '#1c2128', borderRadius: 8, padding: 10, marginHorizontal: 16, marginBottom: 8, borderLeftWidth: 3, borderLeftColor: '#58a6ff'},
  bannerText: {color: '#8b949e', fontSize: 12},
  scroll: {padding: 16, paddingTop: 4, paddingBottom: 32},
  statusCard: {backgroundColor: '#161b22', borderRadius: 12, padding: 16, marginBottom: 10, borderWidth: 1, borderColor: '#30363d'},
  statusHeader: {flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', marginBottom: 10},
  statusSymbol: {color: '#c9d1d9', fontSize: 17, fontWeight: 'bold'},
  badge: {borderRadius: 4, borderWidth: 1, paddingHorizontal: 8, paddingVertical: 3},
  badgeText: {fontSize: 11, fontWeight: '600'},
  levelsRow: {flexDirection: 'row', gap: 12, marginBottom: 8},
  levelItem: {color: '#8b949e', fontSize: 12},
  pnl: {fontSize: 16, fontWeight: 'bold', marginBottom: 8},
  timeline: {borderTopWidth: 1, borderTopColor: '#21262d', paddingTop: 10},
  timelineItem: {flexDirection: 'row', alignItems: 'center', marginBottom: 4},
  dot: {width: 8, height: 8, borderRadius: 4, marginRight: 8},
  timelineText: {color: '#6e7681', fontSize: 12},
  statsGrid: {flexDirection: 'row', flexWrap: 'wrap', gap: 10},
  statCard: {backgroundColor: '#161b22', borderRadius: 10, padding: 14, width: '47%', borderWidth: 1, borderColor: '#30363d'},
  statLabel: {color: '#6e7681', fontSize: 11, marginBottom: 4},
  statValue: {fontSize: 22, fontWeight: 'bold'},
  statSub: {color: '#484f58', fontSize: 11, marginTop: 2},
  disclaimerBox: {backgroundColor: '#1c2128', borderRadius: 8, padding: 12, marginTop: 16},
  disclaimerText: {color: '#484f58', fontSize: 11, lineHeight: 16},
});
