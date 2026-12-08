import React, {useState, useEffect} from 'react';
import {
  View, Text, ScrollView, TouchableOpacity,
  StyleSheet, ActivityIndicator, Modal,
} from 'react-native';
import {SafeAreaView} from 'react-native-safe-area-context';

const API = 'https://findata-6f355f.kolossusai.cloud';

type TipStatus = 'Watchlist' | 'Confirmed' | 'Active' | 'Triggered' | 'SL_Hit' | 'Target1_Hit' | 'Target2_Hit' | 'Expired' | 'Cancelled' | 'Squared_Off';
type Quality = 'Pass' | 'Caution' | 'Block';
type Confidence = 'High' | 'Medium' | 'Low';

interface Tip {
  symbol: string;
  bias: 'Bullish' | 'Bearish';
  reason: string;
  quality: Quality;
  confidence: Confidence;
  status: TipStatus;
  entry?: number;
  sl?: number;
  target1?: number;
  target2?: number;
  rr?: number;
  next_event?: string;
  invalid_if?: string;
}

const STATUS_COLOR: Record<TipStatus, string> = {
  Watchlist: '#58a6ff', Confirmed: '#58a6ff', Active: '#3fb950',
  Triggered: '#3fb950', SL_Hit: '#f85149', Target1_Hit: '#3fb950',
  Target2_Hit: '#1f6feb', Expired: '#6e7681', Cancelled: '#6e7681',
  Squared_Off: '#8b949e',
};

const QUALITY_COLOR: Record<Quality, string> = {
  Pass: '#3fb950', Caution: '#d29922', Block: '#f85149',
};

const MOCK_TIPS: Tip[] = [
  {symbol: 'RELIANCE', bias: 'Bullish', reason: 'Long buildup in F&O, sector tailwind from crude dip', quality: 'Pass', confidence: 'High', status: 'Confirmed', entry: 2850, sl: 2820, target1: 2900, target2: 2950, rr: 1.67, next_event: 'Results: Jan 15', invalid_if: 'Crude spikes above $82'},
  {symbol: 'INFY', bias: 'Bullish', reason: 'Nasdaq +1.4%, ADR up, IT sector momentum', quality: 'Pass', confidence: 'Medium', status: 'Triggered', entry: 1890, sl: 1865, target1: 1930, target2: 1970, rr: 1.60, next_event: 'Results: Jan 9', invalid_if: 'ADR reversal'},
  {symbol: 'HDFCBANK', bias: 'Bullish', reason: 'FII net buyer, PCR > 1.2, support at pivot', quality: 'Caution', confidence: 'Medium', status: 'Watchlist', next_event: 'Board: Jan 20', invalid_if: 'RBI action'},
];

const MOCK_AVOID = ['YESBANK', 'SUZLON', 'IRFC'];

function TipCard({tip}: {tip: Tip}) {
  const [expanded, setExpanded] = useState(false);
  const levelsLocked = tip.entry !== undefined;
  const statusColor = STATUS_COLOR[tip.status] ?? '#8b949e';

  return (
    <TouchableOpacity onPress={() => setExpanded(!expanded)} style={styles.tipCard}>
      <View style={styles.tipHeader}>
        <View style={styles.tipLeft}>
          <Text style={styles.tipSymbol}>{tip.symbol}</Text>
          <View style={[styles.badge, {backgroundColor: '#1c2128', borderColor: statusColor}]}>
            <Text style={[styles.badgeText, {color: statusColor}]}>{tip.status}</Text>
          </View>
        </View>
        <View style={styles.tipRight}>
          <View style={[styles.badge, {backgroundColor: QUALITY_COLOR[tip.quality] + '22', borderColor: QUALITY_COLOR[tip.quality]}]}>
            <Text style={[styles.badgeText, {color: QUALITY_COLOR[tip.quality]}]}>{tip.quality}</Text>
          </View>
          <View style={[styles.badge, {backgroundColor: '#1c2128', borderColor: '#30363d', marginTop: 4}]}>
            <Text style={[styles.badgeText, {color: '#8b949e'}]}>{tip.confidence}</Text>
          </View>
        </View>
      </View>

      <Text style={styles.tipReason}>{tip.reason}</Text>

      {!levelsLocked && (
        <Text style={styles.pendingLevels}>⏳ Levels will be confirmed after pre-open (9:10 AM)</Text>
      )}

      {levelsLocked && (
        <View style={styles.levelsRow}>
          <View style={styles.levelItem}>
            <Text style={styles.levelLabel}>Entry</Text>
            <Text style={styles.levelValue}>₹{tip.entry}</Text>
          </View>
          <View style={styles.levelItem}>
            <Text style={styles.levelLabel}>SL</Text>
            <Text style={[styles.levelValue, {color: '#f85149'}]}>₹{tip.sl}</Text>
          </View>
          <View style={styles.levelItem}>
            <Text style={styles.levelLabel}>T1</Text>
            <Text style={[styles.levelValue, {color: '#3fb950'}]}>₹{tip.target1}</Text>
          </View>
          <View style={styles.levelItem}>
            <Text style={styles.levelLabel}>T2</Text>
            <Text style={[styles.levelValue, {color: '#3fb950'}]}>₹{tip.target2}</Text>
          </View>
          {tip.rr && (
            <View style={styles.levelItem}>
              <Text style={styles.levelLabel}>R:R</Text>
              <Text style={[styles.levelValue, {color: '#58a6ff'}]}>{tip.rr.toFixed(2)}x</Text>
            </View>
          )}
        </View>
      )}

      {expanded && (
        <View style={styles.expandedSection}>
          {tip.next_event && <Text style={styles.expandedText}>📅 Next event: {tip.next_event}</Text>}
          {tip.invalid_if && <Text style={styles.expandedText}>⚠️ Invalidated if: {tip.invalid_if}</Text>}
          <Text style={styles.disclaimer}>Intraday trading carries a high risk of loss.</Text>
        </View>
      )}
    </TouchableOpacity>
  );
}

export default function TipsScreen() {
  const [tips, setTips] = useState<Tip[]>(MOCK_TIPS);
  const [avoidList, setAvoidList] = useState<string[]>(MOCK_AVOID);
  const [loading, setLoading] = useState(false);
  const [calcModal, setCalcModal] = useState(false);
  const [calcCapital, setCalcCapital] = useState(100000);
  const [calcRisk, setCalcRisk] = useState(0.01);

  useEffect(() => {
    setLoading(true);
    fetch(`${API}/api/tips/today`, {signal: AbortSignal.timeout(8000)})
      .then(r => r.json())
      .then(d => {if (d.tips) setTips(d.tips); if (d.avoid) setAvoidList(d.avoid);})
      .catch(() => {/* keep mock */})
      .finally(() => setLoading(false));
  }, []);

  return (
    <SafeAreaView style={styles.container} edges={['bottom']}>
      <ScrollView contentContainerStyle={styles.scroll}>
        <View style={styles.banner}>
          <Text style={styles.bannerText}>📋 Paper / Internal mode — Not investment advice</Text>
        </View>

        {loading && <ActivityIndicator color="#58a6ff" style={{marginTop: 20}} />}

        <Text style={styles.sectionTitle}>Today's Ideas ({tips.length})</Text>
        {tips.map(tip => <TipCard key={tip.symbol} tip={tip} />)}

        {avoidList.length > 0 && (
          <>
            <Text style={styles.sectionTitle}>Avoid Today 🚫</Text>
            <View style={styles.avoidCard}>
              {avoidList.map(sym => (
                <View key={sym} style={styles.avoidChip}>
                  <Text style={styles.avoidText}>{sym}</Text>
                </View>
              ))}
            </View>
          </>
        )}

        <TouchableOpacity style={styles.calcButton} onPress={() => setCalcModal(true)}>
          <Text style={styles.calcButtonText}>📐 Position Size Calculator</Text>
        </TouchableOpacity>

        <Modal visible={calcModal} transparent animationType="slide" onRequestClose={() => setCalcModal(false)}>
          <View style={styles.modalOverlay}>
            <View style={styles.modalBox}>
              <Text style={styles.modalTitle}>Position Size Calculator</Text>
              <Text style={styles.modalLabel}>Capital: ₹{calcCapital.toLocaleString('en-IN')}</Text>
              <Text style={styles.modalLabel}>Risk per trade: {(calcRisk * 100).toFixed(1)}%</Text>
              <Text style={styles.modalResult}>
                Max risk per trade: ₹{(calcCapital * calcRisk).toLocaleString('en-IN', {maximumFractionDigits: 0})}
              </Text>
              <Text style={styles.modalDisclaimer}>Risk 0.5–1% of capital per trade. After 2 consecutive losses, pause for the day.</Text>
              <TouchableOpacity style={styles.closeButton} onPress={() => setCalcModal(false)}>
                <Text style={styles.closeButtonText}>Close</Text>
              </TouchableOpacity>
            </View>
          </View>
        </Modal>
      </ScrollView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  container: {flex: 1, backgroundColor: '#0d1117'},
  scroll: {padding: 16, paddingBottom: 32},
  banner: {backgroundColor: '#1c2128', borderRadius: 8, padding: 10, marginBottom: 16, borderLeftWidth: 3, borderLeftColor: '#58a6ff'},
  bannerText: {color: '#8b949e', fontSize: 12},
  sectionTitle: {color: '#8b949e', fontSize: 12, fontWeight: '700', letterSpacing: 1, textTransform: 'uppercase', marginTop: 16, marginBottom: 8},
  tipCard: {backgroundColor: '#161b22', borderRadius: 12, padding: 16, marginBottom: 12, borderWidth: 1, borderColor: '#30363d'},
  tipHeader: {flexDirection: 'row', justifyContent: 'space-between', marginBottom: 8},
  tipLeft: {flex: 1},
  tipRight: {alignItems: 'flex-end'},
  tipSymbol: {color: '#c9d1d9', fontSize: 18, fontWeight: 'bold', marginBottom: 4},
  badge: {borderRadius: 4, borderWidth: 1, paddingHorizontal: 6, paddingVertical: 2, alignSelf: 'flex-start'},
  badgeText: {fontSize: 11, fontWeight: '600'},
  tipReason: {color: '#8b949e', fontSize: 13, lineHeight: 18, marginBottom: 8},
  pendingLevels: {color: '#d29922', fontSize: 12, fontStyle: 'italic'},
  levelsRow: {flexDirection: 'row', flexWrap: 'wrap', gap: 8, marginTop: 4},
  levelItem: {backgroundColor: '#1c2128', borderRadius: 6, padding: 8, alignItems: 'center', minWidth: 56},
  levelLabel: {color: '#6e7681', fontSize: 10, marginBottom: 2},
  levelValue: {color: '#c9d1d9', fontSize: 13, fontWeight: '700'},
  expandedSection: {marginTop: 12, borderTopWidth: 1, borderTopColor: '#21262d', paddingTop: 12},
  expandedText: {color: '#8b949e', fontSize: 12, marginBottom: 4},
  disclaimer: {color: '#484f58', fontSize: 11, marginTop: 8, fontStyle: 'italic'},
  avoidCard: {backgroundColor: '#161b22', borderRadius: 10, padding: 12, flexDirection: 'row', flexWrap: 'wrap', gap: 8},
  avoidChip: {backgroundColor: '#3d1f1f', borderRadius: 6, paddingHorizontal: 10, paddingVertical: 4},
  avoidText: {color: '#f85149', fontSize: 12, fontWeight: '600'},
  calcButton: {backgroundColor: '#1c2128', borderRadius: 10, padding: 14, alignItems: 'center', marginTop: 20, borderWidth: 1, borderColor: '#30363d'},
  calcButtonText: {color: '#58a6ff', fontSize: 15, fontWeight: '600'},
  modalOverlay: {flex: 1, backgroundColor: '#000000aa', justifyContent: 'flex-end'},
  modalBox: {backgroundColor: '#161b22', borderTopLeftRadius: 20, borderTopRightRadius: 20, padding: 24},
  modalTitle: {color: '#c9d1d9', fontSize: 18, fontWeight: 'bold', marginBottom: 16},
  modalLabel: {color: '#8b949e', fontSize: 14, marginBottom: 6},
  modalResult: {color: '#3fb950', fontSize: 20, fontWeight: 'bold', marginVertical: 12},
  modalDisclaimer: {color: '#484f58', fontSize: 11, fontStyle: 'italic', marginBottom: 16},
  closeButton: {backgroundColor: '#21262d', borderRadius: 8, padding: 12, alignItems: 'center'},
  closeButtonText: {color: '#c9d1d9', fontSize: 15},
});
