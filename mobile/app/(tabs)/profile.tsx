import React, { useState, useEffect } from 'react';
import {
  ScrollView, View, Text, StyleSheet, Switch, TouchableOpacity,
  TextInput,
} from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import AsyncStorage from '@react-native-async-storage/async-storage';
import { COLORS } from '@/lib/mockData';

const ALERT_KEYS = [
  { id: 'alert_triggered', label: 'Tip Triggered', desc: 'When a tip\'s entry level is crossed' },
  { id: 'alert_sl_hit', label: 'SL Hit', desc: 'When stop-loss is triggered' },
  { id: 'alert_target', label: 'Target Hit', desc: 'T1 or T2 hit' },
  { id: 'alert_cancel', label: 'Tip Cancelled', desc: 'Emergency cancel or pre-open cancel' },
  { id: 'alert_squareoff', label: 'Square-off Reminder', desc: '3:15 PM — mandatory exit' },
];

const LEARN_TOPICS = [
  { title: 'What is an IEP?', body: 'The Indicative Equilibrium Price (IEP) is the price at which maximum orders match during the NSE pre-open session (9:00–9:08 AM). Our Stage 2 uses the final IEP at ~9:09 AM to lock entry/SL/target levels.' },
  { title: 'What is ATR?', body: 'Average True Range (ATR) measures volatility. We use ATR(14) to size stop-losses and reject tips where the ATR implies a risk:reward below 1:2.' },
  { title: 'What is R:R?', body: 'Risk:Reward ratio. A 1:2 R:R means you risk ₹1 to potentially make ₹2. We only publish tips with R:R ≥ 1.5. At a 35% win rate, a 1.5x R:R produces positive net expectancy.' },
  { title: 'What is Quality Score?', body: 'A 0–100 score based on fundamentals (ROE, ROCE, debt, promoter pledge, revenue trend). 70+ = Pass ✅, 40–70 = Caution ⚠️, below 40 = Block 🔴. Hard vetoes (ASM, results today, SEBI action) force a Block regardless of score.' },
  { title: 'Why no short tips?', body: 'FinData v1 is LONG-ONLY. Bearish signals feed the "Avoid Today" list instead of short tips. Shorts (Nifty F&O only) will be reconsidered after a clean 2–3 month paper-trading record.' },
];

function ToggleRow({ id, label, desc }: { id: string; label: string; desc: string }) {
  const [enabled, setEnabled] = useState(false);

  useEffect(() => {
    AsyncStorage.getItem(id).then(v => setEnabled(v === 'true'));
  }, [id]);

  const toggle = async (val: boolean) => {
    setEnabled(val);
    await AsyncStorage.setItem(id, String(val));
  };

  return (
    <View style={styles.toggleRow}>
      <View style={styles.toggleLeft}>
        <Text style={styles.toggleLabel}>{label}</Text>
        <Text style={styles.toggleDesc}>{desc}</Text>
      </View>
      <Switch
        value={enabled} onValueChange={toggle}
        trackColor={{ false: COLORS.border, true: COLORS.primary }}
        thumbColor={enabled ? COLORS.text : COLORS.muted}
      />
    </View>
  );
}

function PositionCalc() {
  const [capital, setCapital] = useState('500000');
  const [entry, setEntry] = useState('');
  const [sl, setSl] = useState('');
  const [riskPct, setRiskPct] = useState('1');

  const cap = parseFloat(capital) || 0;
  const e = parseFloat(entry) || 0;
  const s = parseFloat(sl) || 0;
  const r = parseFloat(riskPct) || 1;
  const riskAmt = cap * (r / 100);
  const riskPerShare = Math.abs(e - s);
  const qty = riskPerShare > 0 ? Math.floor(riskAmt / riskPerShare) : 0;
  const totalInvested = qty * e;
  const warn2Loss = riskAmt * 2;

  return (
    <View style={styles.calcCard}>
      <Text style={styles.cardTitle}>Risk Calculator</Text>
      {[
        { label: 'Capital (₹)', val: capital, set: setCapital, placeholder: '500000' },
        { label: 'Entry (₹)', val: entry, set: setEntry, placeholder: 'e.g. 2847' },
        { label: 'Stop-Loss (₹)', val: sl, set: setSl, placeholder: 'e.g. 2822' },
        { label: 'Risk per trade %', val: riskPct, set: setRiskPct, placeholder: '1' },
      ].map(f => (
        <View key={f.label} style={styles.calcRow}>
          <Text style={styles.calcLabel}>{f.label}</Text>
          <TextInput
            style={styles.calcInput} value={f.val} onChangeText={f.set}
            keyboardType="numeric" placeholder={f.placeholder}
            placeholderTextColor={COLORS.muted}
          />
        </View>
      ))}
      <View style={styles.calcResult}>
        <View style={styles.resultRow}>
          <Text style={styles.resultLabel}>Quantity</Text>
          <Text style={styles.resultValue}>{qty > 0 ? `${qty} shares` : '—'}</Text>
        </View>
        <View style={styles.resultRow}>
          <Text style={styles.resultLabel}>Risk Amount</Text>
          <Text style={[styles.resultValue, { color: COLORS.warning }]}>
            {riskAmt > 0 ? `₹${riskAmt.toFixed(0)}` : '—'}
          </Text>
        </View>
        <View style={styles.resultRow}>
          <Text style={styles.resultLabel}>Total Invested</Text>
          <Text style={styles.resultValue}>
            {totalInvested > 0 ? `₹${totalInvested.toLocaleString('en-IN', { maximumFractionDigits: 0 })}` : '—'}
          </Text>
        </View>
        {riskAmt > 0 && (
          <View style={[styles.warnRow, { borderColor: COLORS.warning }]}>
            <Ionicons name="warning-outline" size={12} color={COLORS.warning} />
            <Text style={styles.warnText}> Stop after 2 losses (₹{warn2Loss.toFixed(0)} daily limit at {r}% risk/trade)</Text>
          </View>
        )}
      </View>
    </View>
  );
}

function LearnTopic({ title, body }: { title: string; body: string }) {
  const [open, setOpen] = useState(false);
  return (
    <TouchableOpacity style={styles.learnRow} onPress={() => setOpen(!open)} activeOpacity={0.8}>
      <View style={styles.learnHeader}>
        <Text style={styles.learnTitle}>{title}</Text>
        <Ionicons name={open ? 'chevron-up' : 'chevron-down'} size={16} color={COLORS.muted} />
      </View>
      {open && <Text style={styles.learnBody}>{body}</Text>}
    </TouchableOpacity>
  );
}

export default function ProfileScreen() {
  return (
    <ScrollView style={styles.container}>
      {/* Alert settings */}
      <Text style={styles.sectionHeader}>Alert Settings</Text>
      <View style={styles.card}>
        {ALERT_KEYS.map(a => <ToggleRow key={a.id} {...a} />)}
      </View>

      {/* Risk calculator */}
      <Text style={styles.sectionHeader}>Risk Calculator</Text>
      <PositionCalc />

      {/* Learning corner */}
      <Text style={styles.sectionHeader}>Learning Corner</Text>
      <View style={styles.card}>
        {LEARN_TOPICS.map(t => <LearnTopic key={t.title} {...t} />)}
      </View>

      {/* Disclaimers */}
      <Text style={styles.sectionHeader}>Disclaimers & Compliance</Text>
      <View style={styles.disclaimerCard}>
        <View style={styles.disclaimerBanner}>
          <Ionicons name="flask" size={14} color={COLORS.warning} />
          <Text style={styles.disclaimerBannerText}> Paper / Internal mode — Not investment advice</Text>
        </View>
        <Text style={styles.disclaimerText}>
          FinData is currently in INTERNAL / PAPER mode only. SEBI Research Analyst (RA) registration is
          pending. No tips or data are shared publicly. All ideas are for internal paper trading and
          educational purposes only.
        </Text>
        <Text style={styles.disclaimerText}>
          Intraday trading carries a high risk of loss. Past performance does not guarantee future results.
          A realistic expectation is 35–40% losing trades even on a well-filtered system. Never trade
          with money you cannot afford to lose.
        </Text>
        <Text style={styles.disclaimerText}>
          FinData does not: place orders, manage funds, or hold portfolios. It only shows ideas.
        </Text>
        <Text style={styles.disclaimerText}>
          Words like "guaranteed", "sure-shot", or "no loss" are NEVER used here. If you see them
          attributed to FinData anywhere, it is not from us.
        </Text>
      </View>

      {/* Support */}
      <Text style={styles.sectionHeader}>Support</Text>
      <View style={styles.card}>
        <View style={styles.supportRow}>
          <Ionicons name="mail-outline" size={18} color={COLORS.primary} />
          <Text style={styles.supportText}>Internal testing — contact the analyst directly</Text>
        </View>
        <View style={styles.supportRow}>
          <Ionicons name="shield-checkmark-outline" size={18} color={COLORS.primary} />
          <Text style={styles.supportText}>Audit log verified daily. Hash chain intact.</Text>
        </View>
        <View style={styles.supportRow}>
          <Ionicons name="server-outline" size={18} color={COLORS.primary} />
          <Text style={styles.supportText}>API: findata-6f355f.kolossusai.cloud</Text>
        </View>
      </View>

      <View style={{ height: 32 }} />
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: COLORS.bg },
  sectionHeader: {
    color: COLORS.textDim, fontSize: 12, fontWeight: '700',
    textTransform: 'uppercase', letterSpacing: 1,
    marginHorizontal: 16, marginTop: 20, marginBottom: 8,
  },
  card: {
    backgroundColor: COLORS.card, borderRadius: 14, marginHorizontal: 12,
    borderWidth: 1, borderColor: COLORS.border, overflow: 'hidden',
  },
  toggleRow: {
    flexDirection: 'row', alignItems: 'center', paddingHorizontal: 14, paddingVertical: 12,
    borderBottomWidth: 1, borderBottomColor: COLORS.border,
  },
  toggleLeft: { flex: 1, marginRight: 8 },
  toggleLabel: { color: COLORS.text, fontSize: 14, fontWeight: '600' },
  toggleDesc: { color: COLORS.muted, fontSize: 12, marginTop: 2 },
  calcCard: {
    backgroundColor: COLORS.card, borderRadius: 14, marginHorizontal: 12,
    padding: 14, borderWidth: 1, borderColor: COLORS.border,
  },
  cardTitle: { color: COLORS.text, fontSize: 15, fontWeight: '700', marginBottom: 12 },
  calcRow: { flexDirection: 'row', alignItems: 'center', marginBottom: 8 },
  calcLabel: { color: COLORS.textDim, fontSize: 13, flex: 1 },
  calcInput: {
    backgroundColor: COLORS.bg, color: COLORS.text, fontSize: 14,
    borderRadius: 8, paddingHorizontal: 10, paddingVertical: 6,
    borderWidth: 1, borderColor: COLORS.border, width: 120, textAlign: 'right',
  },
  calcResult: { backgroundColor: COLORS.bg, borderRadius: 10, padding: 12, marginTop: 8 },
  resultRow: { flexDirection: 'row', justifyContent: 'space-between', paddingVertical: 4 },
  resultLabel: { color: COLORS.muted, fontSize: 12 },
  resultValue: { color: COLORS.text, fontSize: 14, fontWeight: '700' },
  warnRow: {
    flexDirection: 'row', alignItems: 'center',
    marginTop: 8, borderWidth: 1, borderRadius: 8, padding: 8,
  },
  warnText: { color: COLORS.warning, fontSize: 11, flex: 1 },
  learnRow: {
    paddingHorizontal: 14, paddingVertical: 12,
    borderBottomWidth: 1, borderBottomColor: COLORS.border,
  },
  learnHeader: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' },
  learnTitle: { color: COLORS.text, fontSize: 14, fontWeight: '600', flex: 1 },
  learnBody: { color: COLORS.textDim, fontSize: 13, lineHeight: 20, marginTop: 8 },
  disclaimerCard: {
    backgroundColor: COLORS.card, borderRadius: 14, marginHorizontal: 12,
    padding: 14, borderWidth: 1, borderColor: COLORS.border, gap: 10,
  },
  disclaimerBanner: {
    flexDirection: 'row', alignItems: 'center',
    backgroundColor: '#422006', borderRadius: 8, padding: 8,
  },
  disclaimerBannerText: { color: COLORS.warning, fontSize: 12, fontWeight: '600' },
  disclaimerText: { color: COLORS.muted, fontSize: 12, lineHeight: 18 },
  supportRow: {
    flexDirection: 'row', alignItems: 'center', gap: 10,
    paddingHorizontal: 14, paddingVertical: 12,
    borderBottomWidth: 1, borderBottomColor: COLORS.border,
  },
  supportText: { color: COLORS.text, fontSize: 13, flex: 1 },
});
