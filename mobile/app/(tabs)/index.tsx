import React, { useState, useEffect, useCallback } from 'react';
import {
  ScrollView, View, Text, StyleSheet, TouchableOpacity,
  RefreshControl, ActivityIndicator,
} from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import { COLORS } from '@/lib/mockData';
import { fetchHome, HomeSnapshot } from '@/lib/api';

function getTimeOfDayMessage(): string {
  const h = new Date().getHours();
  if (h < 6) return 'Morning brief is still being prepared...';
  if (h < 9) return 'Pre-market brief is ready. Markets open at 9:15 AM IST.';
  if (h < 15) return 'Markets are live. Nifty is trading now.';
  if (h < 16) return 'Market closed. Reviewing today\'s outcomes.';
  return 'Market closed. Evening data ingest running.';
}

function MarketChip({ name, value, changePct }: { name: string; value: number; changePct: number }) {
  const isPos = changePct >= 0;
  return (
    <View style={[styles.chip, { borderColor: isPos ? COLORS.bullish : COLORS.bearish }]}>
      <Text style={styles.chipName}>{name}</Text>
      <Text style={styles.chipValue}>{value.toLocaleString('en-IN', { maximumFractionDigits: 2 })}</Text>
      <Text style={[styles.chipChange, { color: isPos ? COLORS.bullish : COLORS.bearish }]}>
        {isPos ? '▲' : '▼'} {Math.abs(changePct).toFixed(2)}%
      </Text>
    </View>
  );
}

function SectionHeader({ title }: { title: string }) {
  return <Text style={styles.sectionHeader}>{title}</Text>;
}

function DataStatusBadge({ status }: { status: string }) {
  if (status === 'fresh') return null;
  const color = status === 'stale' ? COLORS.bearish : COLORS.warning;
  const label = status === 'stale' ? '⚠ Stale data' : '⏳ Delayed data';
  return (
    <View style={[styles.statusBadge, { borderColor: color }]}>
      <Text style={[styles.statusText, { color }]}>{label}</Text>
    </View>
  );
}

export default function HomeScreen() {
  const [data, setData] = useState<HomeSnapshot | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const [loading, setLoading] = useState(true);
  const [lastUpdated, setLastUpdated] = useState(new Date());
  const [cooldown, setCooldown] = useState(false);
  const [error, setError] = useState(false);

  const load = useCallback(async (force = false) => {
    try {
      const snapshot = await fetchHome(force);
      setData(snapshot);
      setLastUpdated(new Date());
      setError(false);
    } catch {
      setError(true);
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, []);

  const refresh = useCallback(() => {
    if (cooldown) return;
    setRefreshing(true);
    setCooldown(true);
    load(true);
    setTimeout(() => setCooldown(false), 15000);
  }, [cooldown, load]);

  useEffect(() => { load(); }, [load]);

  useEffect(() => {
    const timer = setInterval(() => load(true), 60000);
    return () => clearInterval(timer);
  }, [load]);

  if (loading) {
    return (
      <View style={styles.center}>
        <ActivityIndicator size="large" color={COLORS.primary} />
        <Text style={styles.loadingText}>Loading brief...</Text>
      </View>
    );
  }

  const d = data!;
  const moodColor = d.mood_score > 0.4 ? COLORS.bullish : d.mood_score < -0.2 ? COLORS.bearish : COLORS.warning;

  const indices = [
    { name: 'Nifty 50', value: d.nifty.value, changePct: d.nifty.change_pct },
    { name: 'Bank Nifty', value: d.bank_nifty.value, changePct: d.bank_nifty.change_pct },
    { name: 'India VIX', value: d.india_vix.value, changePct: d.india_vix.change_pct },
    {
      name: `Gift Nifty${d.gift_nifty.is_delayed ? '*' : ''}`,
      value: d.gift_nifty.value, changePct: d.gift_nifty.change_pct,
    },
  ];

  return (
    <ScrollView
      style={styles.container}
      refreshControl={<RefreshControl refreshing={refreshing} onRefresh={refresh} tintColor={COLORS.primary} />}
    >
      {/* Internal mode banner */}
      <View style={styles.banner}>
        <Ionicons name="flask" size={14} color={COLORS.warning} />
        <Text style={styles.bannerText}> Paper / Internal mode — Not investment advice</Text>
      </View>

      {/* Status bar */}
      <View style={styles.statusBar}>
        <Text style={styles.lastUpdated}>
          Updated: {lastUpdated.toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' })}
        </Text>
        {refreshing && <ActivityIndicator size="small" color={COLORS.primary} />}
        {cooldown && !refreshing && <Text style={styles.cooldown}>Cooldown 15s</Text>}
        <DataStatusBadge status={d.data_status} />
      </View>

      {/* Time of day message */}
      <View style={styles.messageCard}>
        <Ionicons name="time-outline" size={16} color={COLORS.primary} />
        <Text style={styles.messageText}>{getTimeOfDayMessage()}</Text>
      </View>

      {/* Error banner */}
      {error && (
        <View style={styles.errorBanner}>
          <Ionicons name="wifi-outline" size={14} color={COLORS.warning} />
          <Text style={styles.errorText}> Live data unavailable — showing cached data</Text>
        </View>
      )}

      {/* Morning brief */}
      {d.morning_brief ? (
        <View style={styles.briefCard}>
          <Text style={styles.briefTitle}>Morning Brief</Text>
          <Text style={styles.briefText}>{d.morning_brief}</Text>
          {d.expected_gap_pct !== 0 && (
            <Text style={[styles.gapText, { color: d.expected_gap_pct >= 0 ? COLORS.bullish : COLORS.bearish }]}>
              Expected gap: {d.expected_gap_pct >= 0 ? '+' : ''}{d.expected_gap_pct.toFixed(2)}%
            </Text>
          )}
        </View>
      ) : null}

      {/* Market mood */}
      <View style={styles.moodCard}>
        <Text style={styles.moodLabel}>Market Mood</Text>
        <View style={styles.moodRow}>
          <View style={[styles.moodDot, { backgroundColor: moodColor }]} />
          <Text style={[styles.moodValue, { color: moodColor }]}>{d.mood}</Text>
          <Text style={styles.moodScore}>  ({(d.mood_score * 100).toFixed(0)}/100)</Text>
        </View>
      </View>

      {/* Alerts */}
      {d.alerts.map((a, i) => (
        <View key={i} style={[styles.alertCard, { borderLeftColor: a.severity === 'high' ? COLORS.danger : COLORS.warning }]}>
          <Ionicons name="alert-circle-outline" size={14} color={a.severity === 'high' ? COLORS.danger : COLORS.warning} />
          <Text style={styles.alertText}> {a.text}</Text>
        </View>
      ))}

      {/* Indian indices */}
      <SectionHeader title="Indian Markets" />
      <ScrollView horizontal showsHorizontalScrollIndicator={false} style={styles.chipRow}>
        {indices.map(i => (
          <MarketChip key={i.name} name={i.name} value={i.value} changePct={i.changePct} />
        ))}
      </ScrollView>
      {d.gift_nifty.is_delayed && (
        <Text style={styles.delayedNote}>* Gift Nifty — delayed data</Text>
      )}

      {/* Key events */}
      {d.key_events.length > 0 && (
        <>
          <SectionHeader title="Key Events Today" />
          <View style={styles.eventCard}>
            {d.key_events.map((e, i) => (
              <Text key={i} style={styles.eventText}>📅  {e.time} — {e.label}</Text>
            ))}
          </View>
        </>
      )}

      <View style={{ height: 24 }} />
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: COLORS.bg },
  center: { flex: 1, backgroundColor: COLORS.bg, justifyContent: 'center', alignItems: 'center', gap: 12 },
  loadingText: { color: COLORS.textDim, fontSize: 14 },
  banner: {
    flexDirection: 'row', alignItems: 'center',
    backgroundColor: '#422006', paddingVertical: 8, paddingHorizontal: 16,
  },
  bannerText: { color: COLORS.warning, fontSize: 12, fontWeight: '600' },
  statusBar: {
    flexDirection: 'row', alignItems: 'center', paddingHorizontal: 16,
    paddingTop: 10, gap: 8, flexWrap: 'wrap',
  },
  lastUpdated: { color: COLORS.muted, fontSize: 12 },
  cooldown: { color: COLORS.muted, fontSize: 11 },
  statusBadge: { borderWidth: 1, borderRadius: 6, paddingHorizontal: 6, paddingVertical: 2 },
  statusText: { fontSize: 11, fontWeight: '600' },
  messageCard: {
    flexDirection: 'row', alignItems: 'center', gap: 8,
    margin: 12, backgroundColor: COLORS.card, borderRadius: 10,
    padding: 12, borderLeftWidth: 3, borderLeftColor: COLORS.primary,
  },
  messageText: { color: COLORS.text, fontSize: 13, flex: 1 },
  errorBanner: {
    flexDirection: 'row', alignItems: 'center',
    marginHorizontal: 12, marginBottom: 4,
    backgroundColor: '#422006', borderRadius: 8, padding: 10,
  },
  errorText: { color: COLORS.warning, fontSize: 12 },
  briefCard: {
    margin: 12, backgroundColor: COLORS.card, borderRadius: 12, padding: 14,
    borderLeftWidth: 3, borderLeftColor: COLORS.primary,
  },
  briefTitle: { color: COLORS.textDim, fontSize: 11, fontWeight: '700', textTransform: 'uppercase', marginBottom: 6 },
  briefText: { color: COLORS.text, fontSize: 13, lineHeight: 20 },
  gapText: { fontSize: 13, fontWeight: '700', marginTop: 8 },
  moodCard: { margin: 12, backgroundColor: COLORS.card, borderRadius: 12, padding: 14 },
  moodLabel: { color: COLORS.textDim, fontSize: 12, marginBottom: 6 },
  moodRow: { flexDirection: 'row', alignItems: 'center' },
  moodDot: { width: 10, height: 10, borderRadius: 5, marginRight: 8 },
  moodValue: { fontSize: 20, fontWeight: '700' },
  moodScore: { color: COLORS.textDim, fontSize: 14 },
  alertCard: {
    flexDirection: 'row', alignItems: 'center',
    marginHorizontal: 12, marginBottom: 4,
    backgroundColor: COLORS.card, borderRadius: 8, padding: 10,
    borderLeftWidth: 3,
  },
  alertText: { color: COLORS.text, fontSize: 13, flex: 1 },
  sectionHeader: {
    color: COLORS.textDim, fontSize: 12, fontWeight: '700',
    textTransform: 'uppercase', letterSpacing: 1,
    marginHorizontal: 16, marginTop: 16, marginBottom: 8,
  },
  chipRow: { paddingLeft: 12 },
  chip: {
    backgroundColor: COLORS.card, borderRadius: 10, padding: 12,
    marginRight: 8, borderWidth: 1, minWidth: 110,
  },
  chipName: { color: COLORS.textDim, fontSize: 11, marginBottom: 4 },
  chipValue: { color: COLORS.text, fontSize: 15, fontWeight: '700' },
  chipChange: { fontSize: 12, marginTop: 2 },
  delayedNote: { color: COLORS.muted, fontSize: 11, marginHorizontal: 16, marginTop: 4 },
  eventCard: { margin: 12, backgroundColor: COLORS.card, borderRadius: 12, padding: 14, gap: 8 },
  eventText: { color: COLORS.text, fontSize: 13 },
});
