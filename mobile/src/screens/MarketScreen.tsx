import React, {useState, useEffect} from 'react';
import {View, Text, ScrollView, StyleSheet, ActivityIndicator} from 'react-native';
import {SafeAreaView} from 'react-native-safe-area-context';

const API = 'https://findata-6f355f.kolossusai.cloud';

const SECTORS = [
  {name: 'IT', score: 0.37}, {name: 'FMCG', score: 0.34}, {name: 'AVIATION', score: 0.33},
  {name: 'REALTY', score: 0.22}, {name: 'PAINTS', score: 0.20}, {name: 'AUTO', score: 0.20},
  {name: 'INFRA', score: 0.20}, {name: 'CHEMICALS', score: 0.19}, {name: 'PHARMA', score: 0.18},
  {name: 'FINANCIALS', score: 0.17}, {name: 'METALS', score: 0.11}, {name: 'ENERGY', score: -0.17},
];

const US_DATA = [
  {label: 'S&P 500', value: '4,890', change: '+0.9%', up: true},
  {label: 'Nasdaq', value: '17,420', change: '+1.4%', up: true},
  {label: 'Dow Jones', value: '38,654', change: '+0.6%', up: true},
  {label: 'US VIX', value: '13.8', change: '-0.4', up: false},
  {label: 'DXY', value: '104.2', change: '-0.2%', up: false},
  {label: 'US 10Y', value: '4.18%', change: '+2bps', up: true},
  {label: 'Crude WTI', value: '$78.4', change: '-0.8%', up: false},
  {label: 'Gold', value: '$2,045', change: '+0.3%', up: true},
];

function scoreColor(s: number) {
  if (s > 0.3) return '#3fb950';
  if (s > 0) return '#56d364';
  if (s > -0.3) return '#d29922';
  return '#f85149';
}

function HeatmapCell({name, score}: {name: string; score: number}) {
  const bg = scoreColor(score);
  return (
    <View style={[styles.heatCell, {backgroundColor: bg + '33', borderColor: bg}]}>
      <Text style={[styles.heatName, {color: bg}]}>{name}</Text>
      <Text style={[styles.heatScore, {color: bg}]}>{score > 0 ? '+' : ''}{(score * 100).toFixed(0)}</Text>
    </View>
  );
}

export default function MarketScreen() {
  const [loading, setLoading] = useState(false);

  return (
    <SafeAreaView style={styles.container} edges={['bottom']}>
      <ScrollView contentContainerStyle={styles.scroll}>
        <Text style={styles.sectionTitle}>Sector Heatmap (US Close → NSE Impact)</Text>
        <View style={styles.heatmap}>
          {SECTORS.map(s => <HeatmapCell key={s.name} name={s.name} score={s.score} />)}
        </View>

        <Text style={styles.sectionTitle}>US & Global Markets</Text>
        <View style={styles.globalGrid}>
          {US_DATA.map(item => (
            <View key={item.label} style={styles.globalTile}>
              <Text style={styles.globalLabel}>{item.label}</Text>
              <Text style={styles.globalValue}>{item.value}</Text>
              <Text style={[styles.globalChange, {color: item.up ? '#3fb950' : '#f85149'}]}>{item.change}</Text>
            </View>
          ))}
        </View>

        <Text style={styles.sectionTitle}>FII / DII Activity</Text>
        <View style={styles.fiiCard}>
          <View style={styles.fiiRow}>
            <Text style={styles.fiiLabel}>FII Net</Text>
            <Text style={[styles.fiiValue, {color: '#3fb950'}]}>+₹1,240 Cr</Text>
          </View>
          <View style={styles.fiiRow}>
            <Text style={styles.fiiLabel}>DII Net</Text>
            <Text style={[styles.fiiValue, {color: '#f85149'}]}>-₹480 Cr</Text>
          </View>
          <View style={styles.fiiRow}>
            <Text style={styles.fiiLabel}>FII Futures</Text>
            <Text style={[styles.fiiValue, {color: '#3fb950'}]}>Net Long 68%</Text>
          </View>
          <View style={styles.fiiRow}>
            <Text style={styles.fiiLabel}>Index PCR</Text>
            <Text style={[styles.fiiValue, {color: '#3fb950'}]}>1.24 (Bullish)</Text>
          </View>
          <Text style={styles.fiiDisclaimer}>⚠️ No large block deals detected today</Text>
        </View>

        <Text style={styles.sectionTitle}>News Feed</Text>
        {[
          {tag: 'RESULTS', text: 'Infosys Q3 FY26 PAT +11% YoY — in line with estimates', time: '7:30 AM'},
          {tag: 'MACRO', text: 'RBI holds repo rate at 6.5% — neutral stance maintained', time: '5:45 PM (prev)'},
          {tag: 'F&O', text: 'Nifty PCR rises to 1.24 — Put writing seen at 24,000 strike', time: '4:00 PM (prev)'},
        ].map((item, i) => (
          <View key={i} style={styles.newsItem}>
            <View style={styles.newsTagRow}>
              <View style={styles.newsTag}><Text style={styles.newsTagText}>{item.tag}</Text></View>
              <Text style={styles.newsTime}>{item.time}</Text>
            </View>
            <Text style={styles.newsText}>{item.text}</Text>
          </View>
        ))}
      </ScrollView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  container: {flex: 1, backgroundColor: '#0d1117'},
  scroll: {padding: 16, paddingBottom: 32},
  sectionTitle: {color: '#8b949e', fontSize: 12, fontWeight: '700', letterSpacing: 1, textTransform: 'uppercase', marginTop: 16, marginBottom: 10},
  heatmap: {flexDirection: 'row', flexWrap: 'wrap', gap: 8},
  heatCell: {borderRadius: 8, borderWidth: 1, padding: 10, width: '30%', alignItems: 'center'},
  heatName: {fontSize: 11, fontWeight: '700'},
  heatScore: {fontSize: 13, fontWeight: 'bold', marginTop: 2},
  globalGrid: {flexDirection: 'row', flexWrap: 'wrap', gap: 8},
  globalTile: {backgroundColor: '#161b22', borderRadius: 10, padding: 12, width: '47%', borderWidth: 1, borderColor: '#30363d'},
  globalLabel: {color: '#6e7681', fontSize: 11, marginBottom: 2},
  globalValue: {color: '#c9d1d9', fontSize: 15, fontWeight: 'bold'},
  globalChange: {fontSize: 12, fontWeight: '600', marginTop: 2},
  fiiCard: {backgroundColor: '#161b22', borderRadius: 10, padding: 16, borderWidth: 1, borderColor: '#30363d'},
  fiiRow: {flexDirection: 'row', justifyContent: 'space-between', paddingVertical: 6, borderBottomWidth: 1, borderBottomColor: '#21262d'},
  fiiLabel: {color: '#8b949e', fontSize: 14},
  fiiValue: {fontSize: 14, fontWeight: '600'},
  fiiDisclaimer: {color: '#484f58', fontSize: 11, marginTop: 8, fontStyle: 'italic'},
  newsItem: {backgroundColor: '#161b22', borderRadius: 10, padding: 12, marginBottom: 8, borderWidth: 1, borderColor: '#30363d'},
  newsTagRow: {flexDirection: 'row', alignItems: 'center', marginBottom: 6},
  newsTag: {backgroundColor: '#1f6feb33', borderRadius: 4, paddingHorizontal: 6, paddingVertical: 2, marginRight: 8},
  newsTagText: {color: '#58a6ff', fontSize: 10, fontWeight: '700'},
  newsTime: {color: '#484f58', fontSize: 11},
  newsText: {color: '#c9d1d9', fontSize: 13, lineHeight: 18},
});
