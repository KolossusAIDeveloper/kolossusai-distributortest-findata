import React, { useState, useEffect, useCallback } from 'react';
import {
  ScrollView, View, Text, StyleSheet, ActivityIndicator, RefreshControl,
} from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import { COLORS } from '@/lib/mockData';
import { fetchMarket, MarketSnapshot } from '@/lib/api';

function sectorColor(score: number): string {
  if (score > 0.3) return COLORS.bullish;
  if (score < -0.1) return COLORS.bearish;
  return COLORS.warning;
}

function SectionHeader({ title }: { title: string }) {
  return <Text style={styles.sectionHeader}>{title}</Text>;
}

function HeatmapCell({ name, score }: { name: string; score: number }) {
  const bg = score > 0.3 ? '#14532D' : score < -0.1 ? '#450A0A' : '#3B2F00';
  const textColor = sectorColor(score);
  return (
    <View style={[styles.heatCell, { backgroundColor: bg }]}>
      <Text style={styles.heatName}>{name}</Text>
      <Text style={[styles.heatScore, { color: textColor }]}>
        {score >= 0 ? '+' : ''}{(score * 100).toFixed(0)}
      </Text>
    </View>
  );
}

function MarketRow({ name, value, changePct, source }: {
  name: string; value: number; changePct: number; source?: string;
}) {
  const isPos = changePct >= 0;
  return (
    <View style={styles.listRow}>
      <View>
        <Text style={styles.listName}>{name}</Text>
        {source && source !== 'yfinance' && (
          <Text style={styles.sourceTag}>{source}</Text>
        )}
      </View>
      <View style={styles.listRight}>
        <Text style={styles.listValue}>
          {value > 1000
            ? value.toLocaleString('en-IN', { maximumFractionDigits: 1 })
            : value.toFixed(2)}
        </Text>
        <Text style={[styles.listChange, { color: isPos ? COLORS.bullish : COLORS.bearish }]}>
          {isPos ? '+' : ''}{changePct.toFixed(2)}%
        </Text>
      </View>
    </View>
  );
}

export default function MarketScreen() {
  const [data, setData] = useState<MarketSnapshot | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);

  const load = useCallback(async (force = false) => {
    try {
      const d = await fetchMarket(force);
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
      {/* Sector heatmap */}
      <SectionHeader title="Sector Heatmap" />
      <View style={styles.heatmap}>
        {d.sectors.map(s => (
          <HeatmapCell key={s.name} name={s.name} score={s.score} />
        ))}
      </View>

      {/* FII / DII */}
      <SectionHeader title="FII / DII — Cash Segment" />
      <View style={styles.fiiCard}>
        {d.fii_dii.block_deal_flag && (
          <View style={styles.blockDealBanner}>
            <Ionicons name="warning-outline" size={13} color={COLORS.warning} />
            <Text style={styles.blockDealText}> Block deal detected — cash flow signal weight reduced</Text>
          </View>
        )}
        <View style={styles.fiiGrid}>
          {[
            { label: 'FII Net', value: d.fii_dii.fii_net, isMoney: true },
            { label: 'DII Net', value: d.fii_dii.dii_net, isMoney: true },
            { label: 'FII Buy', value: d.fii_dii.fii_buy, isMoney: true },
            { label: 'FII Sell', value: d.fii_dii.fii_sell, isMoney: true },
          ].map(item => (
            <View key={item.label} style={styles.fiiCell}>
              <Text style={styles.fiiLabel}>{item.label}</Text>
              <Text style={[styles.fiiValue, {
                color: item.value >= 0 ? COLORS.bullish : COLORS.bearish,
              }]}>
                ₹{Math.abs(item.value).toFixed(0)} Cr
              </Text>
            </View>
          ))}
        </View>
      </View>

      {/* US markets */}
      <SectionHeader title="US Markets (Yesterday's Close)" />
      {Object.entries(d.us_markets).map(([name, m]) => (
        <MarketRow key={name} name={name} value={m.value} changePct={m.change_pct} source={m.source} />
      ))}

      {/* Asia markets */}
      <SectionHeader title="Asian Markets" />
      {Object.entries(d.asia_markets).map(([name, m]) => (
        <MarketRow key={name} name={name} value={m.value} changePct={m.change_pct} />
      ))}

      {/* Commodities */}
      <SectionHeader title="Commodities" />
      {Object.entries(d.commodities).map(([name, m]) => (
        <MarketRow key={name} name={name} value={m.value} changePct={m.change_pct} />
      ))}

      {/* Forex */}
      <SectionHeader title="Forex" />
      {Object.entries(d.forex).map(([name, m]) => (
        <MarketRow key={name} name={name} value={m.value} changePct={m.change_pct} />
      ))}

      {/* Data status */}
      {d.data_status !== 'fresh' && (
        <View style={styles.staleNote}>
          <Ionicons name="time-outline" size={12} color={COLORS.muted} />
          <Text style={styles.staleText}> {d.data_status === 'stale' ? 'Stale' : 'Delayed'} data — last updated {new Date(d.last_updated).toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' })}</Text>
        </View>
      )}
      <View style={{ height: 24 }} />
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: COLORS.bg },
  center: { flex: 1, backgroundColor: COLORS.bg, justifyContent: 'center', alignItems: 'center' },
  sectionHeader: {
    color: COLORS.textDim, fontSize: 12, fontWeight: '700',
    textTransform: 'uppercase', letterSpacing: 1,
    marginHorizontal: 16, marginTop: 16, marginBottom: 8,
  },
  heatmap: {
    flexDirection: 'row', flexWrap: 'wrap',
    paddingHorizontal: 12, gap: 8,
  },
  heatCell: {
    width: '30%', borderRadius: 10, padding: 10, alignItems: 'center',
  },
  heatName: { color: COLORS.text, fontSize: 11, fontWeight: '600', textAlign: 'center' },
  heatScore: { fontSize: 15, fontWeight: '700', marginTop: 4 },
  fiiCard: { margin: 12, backgroundColor: COLORS.card, borderRadius: 12, padding: 14 },
  blockDealBanner: {
    flexDirection: 'row', alignItems: 'center',
    backgroundColor: '#3B2F00', borderRadius: 8, padding: 8, marginBottom: 10,
  },
  blockDealText: { color: COLORS.warning, fontSize: 11, flex: 1 },
  fiiGrid: { flexDirection: 'row', flexWrap: 'wrap', gap: 12 },
  fiiCell: { width: '45%' },
  fiiLabel: { color: COLORS.muted, fontSize: 11 },
  fiiValue: { fontSize: 15, fontWeight: '700', marginTop: 2 },
  listRow: {
    flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center',
    paddingHorizontal: 16, paddingVertical: 10,
    borderBottomWidth: 1, borderBottomColor: COLORS.border,
  },
  listName: { color: COLORS.text, fontSize: 14 },
  sourceTag: { color: COLORS.muted, fontSize: 10, marginTop: 2 },
  listRight: { alignItems: 'flex-end' },
  listValue: { color: COLORS.text, fontSize: 14, fontWeight: '600' },
  listChange: { fontSize: 12 },
  staleNote: {
    flexDirection: 'row', alignItems: 'center',
    marginHorizontal: 16, marginTop: 12,
  },
  staleText: { color: COLORS.muted, fontSize: 11 },
});
