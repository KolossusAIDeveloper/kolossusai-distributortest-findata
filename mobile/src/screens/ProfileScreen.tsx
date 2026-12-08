import React, {useState} from 'react';
import {View, Text, ScrollView, Switch, TouchableOpacity, StyleSheet, Linking} from 'react-native';
import {SafeAreaView} from 'react-native-safe-area-context';

export default function ProfileScreen() {
  const [alerts, setAlerts] = useState({triggered: true, slHit: true, t1Hit: true, cancel: true, squareOff: true});
  const [capital, setCapital] = useState(100000);
  const [riskPct] = useState(1.0);

  const toggle = (key: keyof typeof alerts) => setAlerts(prev => ({...prev, [key]: !prev[key]}));

  const ALERT_SETTINGS = [
    {key: 'triggered' as const, label: 'Tip Triggered', desc: 'When entry price is crossed'},
    {key: 'slHit' as const, label: 'Stop Loss Hit', desc: 'SL breach alert'},
    {key: 't1Hit' as const, label: 'Target 1 Hit', desc: 'First target reached'},
    {key: 'cancel' as const, label: 'Tip Cancelled', desc: 'Emergency cancel or pre-open cancel'},
    {key: 'squareOff' as const, label: '3:15 Square-off Reminder', desc: 'Daily mandatory exit reminder'},
  ];

  const LEARN_TOPICS = [
    {icon: '📐', title: 'How levels are calculated', body: 'Entry is set above the previous day\'s high or R1 pivot. Stop-loss is 0.5–1 ATR below the pivot. Targets are at R1/R2 or 1.5×/2.5× the risk.'},
    {icon: '🔒', title: 'Why levels lock at 9:10 AM', body: 'The final pre-open IEP determines the gap. Levels are computed once and locked — this prevents second-guessing and ensures the R:R was calculated at a known price.'},
    {icon: '📊', title: 'What is R:R (Risk-Reward)?', body: 'R:R = distance to Target 1 ÷ distance to Stop-loss. A 1:2 R:R means you risk ₹1 to potentially make ₹2. We only publish tips with R:R ≥ 1.5.'},
    {icon: '⏰', title: 'Entry confirmation rules', body: 'Tips only trigger from 9:30 AM with volume above the same-time-of-day average. Tips not triggered by 11:00 AM expire automatically.'},
    {icon: '📋', title: 'Paper / Internal mode', body: 'All tips are for internal paper trading only. SEBI Research Analyst registration is required before any public launch. No real money should be deployed based on these ideas.'},
  ];

  return (
    <SafeAreaView style={styles.container} edges={['bottom']}>
      <ScrollView contentContainerStyle={styles.scroll}>
        <Text style={styles.sectionTitle}>Alert Settings</Text>
        <View style={styles.card}>
          {ALERT_SETTINGS.map(item => (
            <View key={item.key} style={styles.switchRow}>
              <View style={styles.switchLabel}>
                <Text style={styles.switchTitle}>{item.label}</Text>
                <Text style={styles.switchDesc}>{item.desc}</Text>
              </View>
              <Switch
                value={alerts[item.key]}
                onValueChange={() => toggle(item.key)}
                trackColor={{false: '#30363d', true: '#1f6feb'}}
                thumbColor={alerts[item.key] ? '#58a6ff' : '#6e7681'}
              />
            </View>
          ))}
        </View>

        <Text style={styles.sectionTitle}>Risk Calculator</Text>
        <View style={styles.card}>
          <View style={styles.calcRow}>
            <Text style={styles.calcLabel}>Capital</Text>
            <Text style={styles.calcValue}>₹{capital.toLocaleString('en-IN')}</Text>
          </View>
          <View style={styles.calcRow}>
            <Text style={styles.calcLabel}>Risk per trade</Text>
            <Text style={styles.calcValue}>{riskPct}%</Text>
          </View>
          <View style={[styles.calcRow, {borderBottomWidth: 0}]}>
            <Text style={styles.calcLabel}>Max loss per trade</Text>
            <Text style={[styles.calcValue, {color: '#3fb950', fontWeight: 'bold'}]}>
              ₹{(capital * riskPct / 100).toLocaleString('en-IN', {maximumFractionDigits: 0})}
            </Text>
          </View>
          <Text style={styles.calcNote}>Risk 0.5–1% of capital per trade. Pause after 2 consecutive losses or 2% loss in a day.</Text>
        </View>

        <Text style={styles.sectionTitle}>Learning Corner</Text>
        {LEARN_TOPICS.map((t, i) => (
          <View key={i} style={styles.learnCard}>
            <Text style={styles.learnTitle}>{t.icon} {t.title}</Text>
            <Text style={styles.learnBody}>{t.body}</Text>
          </View>
        ))}

        <Text style={styles.sectionTitle}>Disclaimers</Text>
        <View style={styles.disclaimerCard}>
          <Text style={styles.disclaimerText}>
            {'•'} Paper / Internal mode only. Not investment advice.{'\n'}
            {'•'} Intraday trading carries a high risk of loss.{'\n'}
            {'•'} SEBI Research Analyst (RA) registration is pending. No tips should be shared publicly or acted upon with real money until registration is complete.{'\n'}
            {'•'} All scorecard results are net of costs and slippage. Past performance does not guarantee future results.{'\n'}
            {'•'} The product never claims "guaranteed", "sure-shot", or "no loss" results.
          </Text>
        </View>

        <Text style={styles.sectionTitle}>Support</Text>
        <View style={styles.card}>
          <Text style={styles.supportText}>For questions or issues, contact the team internally. This is a private internal tool — do not share access with anyone outside the named team.</Text>
          <Text style={styles.versionText}>FinData v1.0.0 — Phase 7 / Internal</Text>
        </View>
      </ScrollView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  container: {flex: 1, backgroundColor: '#0d1117'},
  scroll: {padding: 16, paddingBottom: 40},
  sectionTitle: {color: '#8b949e', fontSize: 12, fontWeight: '700', letterSpacing: 1, textTransform: 'uppercase', marginTop: 20, marginBottom: 8},
  card: {backgroundColor: '#161b22', borderRadius: 10, borderWidth: 1, borderColor: '#30363d', overflow: 'hidden'},
  switchRow: {flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', padding: 14, borderBottomWidth: 1, borderBottomColor: '#21262d'},
  switchLabel: {flex: 1, marginRight: 12},
  switchTitle: {color: '#c9d1d9', fontSize: 14, fontWeight: '600'},
  switchDesc: {color: '#6e7681', fontSize: 12, marginTop: 2},
  calcRow: {flexDirection: 'row', justifyContent: 'space-between', padding: 14, borderBottomWidth: 1, borderBottomColor: '#21262d'},
  calcLabel: {color: '#8b949e', fontSize: 14},
  calcValue: {color: '#c9d1d9', fontSize: 14},
  calcNote: {color: '#484f58', fontSize: 11, padding: 14, fontStyle: 'italic'},
  learnCard: {backgroundColor: '#161b22', borderRadius: 10, padding: 14, marginBottom: 8, borderWidth: 1, borderColor: '#30363d'},
  learnTitle: {color: '#c9d1d9', fontSize: 14, fontWeight: '700', marginBottom: 6},
  learnBody: {color: '#8b949e', fontSize: 13, lineHeight: 18},
  disclaimerCard: {backgroundColor: '#1c2128', borderRadius: 10, padding: 14, borderWidth: 1, borderColor: '#30363d'},
  disclaimerText: {color: '#6e7681', fontSize: 12, lineHeight: 20},
  supportText: {color: '#8b949e', fontSize: 13, padding: 14, lineHeight: 18},
  versionText: {color: '#484f58', fontSize: 11, padding: 14, paddingTop: 0},
});
