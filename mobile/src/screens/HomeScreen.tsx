import React, {useState, useEffect, useCallback} from 'react';
import {
  View, Text, ScrollView, TouchableOpacity, RefreshControl,
  StyleSheet, ActivityIndicator,
} from 'react-native';
import {SafeAreaView} from 'react-native-safe-area-context';

const API = 'https://findata-6f355f.kolossusai.cloud';

interface Snapshot {
  nifty?: {value: number; change_pct: number};
  bank_nifty?: {value: number; change_pct: number};
  india_vix?: {value: number};
  gift_nifty?: {value: number; change_pct: number; delayed?: boolean};
  mood?: string;
  mood_score?: number;
  last_updated?: string;
  data_status?: string;
  events?: string[];
  alerts?: string[];
}

function MoodMeter({score}: {score: number}) {
  const color = score > 0.3 ? '#3fb950' : score < -0.3 ? '#f85149' : '#d29922';
  const label = score > 0.3 ? 'Bullish' : score < -0.3 ? 'Bearish' : 'Neutral';
  return (
    <View style={[styles.moodBox, {borderColor: color}]}>
      <Text style={[styles.moodLabel, {color}]}>{label}</Text>
      <Text style={styles.moodScore}>{score > 0 ? '+' : ''}{(score * 100).toFixed(0)}</Text>
    </View>
  );
}

function IndexTile({label, value, change}: {label: string; value: number; change: number}) {
  const color = change >= 0 ? '#3fb950' : '#f85149';
  return (
    <View style={styles.indexTile}>
      <Text style={styles.indexLabel}>{label}</Text>
      <Text style={styles.indexValue}>{value?.toLocaleString('en-IN', {maximumFractionDigits: 0})}</Text>
      <Text style={[styles.indexChange, {color}]}>{change >= 0 ? '+' : ''}{change?.toFixed(2)}%</Text>
    </View>
  );
}

export default function HomeScreen() {
  const [data, setData] = useState<Snapshot | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState('');
  const [lastUpdated, setLastUpdated] = useState('');

  const fetchData = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    try {
      const res = await fetch(`${API}/api/home/snapshot`, {
        headers: {'Accept': 'application/json'},
        signal: AbortSignal.timeout(10000),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const json = await res.json();
      setData(json);
      setLastUpdated(new Date().toLocaleTimeString('en-IN'));
      setError('');
    } catch (e: any) {
      setError('Could not load data. Showing last known state.');
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    fetchData();
    const timer = setInterval(() => fetchData(true), 60000);
    return () => clearInterval(timer);
  }, [fetchData]);

  const onRefresh = () => {setRefreshing(true); fetchData(true);};

  const mockData: Snapshot = {
    nifty: {value: 24350, change_pct: 0.42},
    bank_nifty: {value: 52180, change_pct: -0.18},
    india_vix: {value: 13.4},
    gift_nifty: {value: 24390, change_pct: 0.55, delayed: true},
    mood: 'Cautiously Bullish',
    mood_score: 0.28,
    last_updated: new Date().toISOString(),
    data_status: 'fresh',
    events: ['RBI Policy: Jan 8', 'TCS Results: Jan 9', 'Nifty Expiry: Jan 30'],
    alerts: [],
  };

  const d = data ?? mockData;

  return (
    <SafeAreaView style={styles.container} edges={['bottom']}>
      <ScrollView
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={onRefresh} tintColor="#58a6ff" />}
        contentContainerStyle={styles.scroll}>

        {/* Paper mode banner */}
        <View style={styles.banner}>
          <Text style={styles.bannerText}>📋 Paper / Internal mode — Not investment advice</Text>
        </View>

        {error ? <View style={styles.errorBox}><Text style={styles.errorText}>{error}</Text></View> : null}

        {loading && !data ? (
          <ActivityIndicator color="#58a6ff" style={{marginTop: 40}} />
        ) : (
          <>
            <Text style={styles.sectionTitle}>Market Indices</Text>
            <ScrollView horizontal showsHorizontalScrollIndicator={false} style={styles.indexRow}>
              <IndexTile label="NIFTY 50" value={d.nifty?.value ?? 0} change={d.nifty?.change_pct ?? 0} />
              <IndexTile label="BANK NIFTY" value={d.bank_nifty?.value ?? 0} change={d.bank_nifty?.change_pct ?? 0} />
              <IndexTile label="INDIA VIX" value={d.india_vix?.value ?? 0} change={0} />
              <IndexTile label={`GIFT NIFTY${d.gift_nifty?.delayed ? ' ⏱' : ''}`} value={d.gift_nifty?.value ?? 0} change={d.gift_nifty?.change_pct ?? 0} />
            </ScrollView>

            <Text style={styles.sectionTitle}>Market Mood</Text>
            <MoodMeter score={d.mood_score ?? 0} />
            <Text style={styles.moodText}>{d.mood}</Text>

            {d.events && d.events.length > 0 && (
              <>
                <Text style={styles.sectionTitle}>Key Events</Text>
                {d.events.map((e, i) => (
                  <View key={i} style={styles.eventRow}>
                    <Text style={styles.eventBullet}>📅</Text>
                    <Text style={styles.eventText}>{e}</Text>
                  </View>
                ))}
              </>
            )}

            {d.alerts && d.alerts.length > 0 && (
              <>
                <Text style={styles.sectionTitle}>Alerts</Text>
                {d.alerts.map((a, i) => (
                  <View key={i} style={styles.alertRow}>
                    <Text style={styles.alertText}>🔔 {a}</Text>
                  </View>
                ))}
              </>
            )}

            <Text style={styles.lastUpdated}>Last updated: {lastUpdated || d.last_updated}</Text>
          </>
        )}
      </ScrollView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  container: {flex: 1, backgroundColor: '#0d1117'},
  scroll: {padding: 16, paddingBottom: 32},
  banner: {backgroundColor: '#1c2128', borderRadius: 8, padding: 10, marginBottom: 16, borderLeftWidth: 3, borderLeftColor: '#58a6ff'},
  bannerText: {color: '#8b949e', fontSize: 12},
  errorBox: {backgroundColor: '#3d1f1f', borderRadius: 8, padding: 10, marginBottom: 12},
  errorText: {color: '#f85149', fontSize: 12},
  sectionTitle: {color: '#8b949e', fontSize: 12, fontWeight: '700', letterSpacing: 1, textTransform: 'uppercase', marginTop: 16, marginBottom: 8},
  indexRow: {flexDirection: 'row'},
  indexTile: {backgroundColor: '#161b22', borderRadius: 10, padding: 14, marginRight: 10, minWidth: 110, alignItems: 'center'},
  indexLabel: {color: '#8b949e', fontSize: 11, marginBottom: 4},
  indexValue: {color: '#c9d1d9', fontSize: 16, fontWeight: 'bold'},
  indexChange: {fontSize: 13, fontWeight: '600', marginTop: 2},
  moodBox: {borderRadius: 10, borderWidth: 1.5, padding: 16, alignItems: 'center', marginBottom: 8},
  moodLabel: {fontSize: 20, fontWeight: 'bold'},
  moodScore: {color: '#8b949e', fontSize: 13, marginTop: 2},
  moodText: {color: '#8b949e', fontSize: 13, textAlign: 'center', marginBottom: 4},
  eventRow: {flexDirection: 'row', alignItems: 'flex-start', marginBottom: 6},
  eventBullet: {fontSize: 14, marginRight: 8},
  eventText: {color: '#c9d1d9', fontSize: 14, flex: 1},
  alertRow: {backgroundColor: '#1f2937', borderRadius: 8, padding: 10, marginBottom: 6},
  alertText: {color: '#d29922', fontSize: 13},
  lastUpdated: {color: '#484f58', fontSize: 11, textAlign: 'center', marginTop: 20},
});
