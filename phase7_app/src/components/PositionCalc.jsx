import { useState, useMemo } from 'react'

export default function PositionCalc({ defaultEntry, defaultSL }) {
  const [capital, setCapital] = useState(100000)
  const [riskPct, setRiskPct] = useState(1)
  const [entry, setEntry] = useState(defaultEntry || 0)
  const [sl, setSL] = useState(defaultSL || 0)

  const calc = useMemo(() => {
    const riskAmt = capital * (riskPct / 100)
    const riskPerShare = Math.abs(entry - sl)
    if (riskPerShare <= 0 || entry <= 0) return null
    const qty = Math.floor(riskAmt / riskPerShare)
    const positionVal = qty * entry
    const maxLoss = qty * riskPerShare
    const pctOfCapital = ((positionVal / capital) * 100).toFixed(1)
    return { qty, positionVal, maxLoss, pctOfCapital, riskPerShare }
  }, [capital, riskPct, entry, sl])

  const fmt = (n) => n?.toLocaleString('en-IN', { maximumFractionDigits: 0 }) ?? '—'

  return (
    <div>
      <div className="calc-row">
        <span className="calc-label">Capital (₹)</span>
        <input className="calc-input" type="number" value={capital} onChange={e => setCapital(+e.target.value)} min={1000} step={1000} />
      </div>
      <div className="calc-row">
        <span className="calc-label">Risk per trade %</span>
        <input className="calc-input" type="number" value={riskPct} onChange={e => setRiskPct(+e.target.value)} min={0.1} max={5} step={0.1} />
      </div>
      <div className="calc-row">
        <span className="calc-label">Entry price (₹)</span>
        <input className="calc-input" type="number" value={entry} onChange={e => setEntry(+e.target.value)} min={0} step={0.05} />
      </div>
      <div className="calc-row">
        <span className="calc-label">Stop-loss (₹)</span>
        <input className="calc-input" type="number" value={sl} onChange={e => setSL(+e.target.value)} min={0} step={0.05} />
      </div>

      {calc ? (
        <div className="calc-result">
          <div className="calc-result-row">
            <span className="calc-result-label">Quantity</span>
            <span className="calc-result-val">{fmt(calc.qty)} shares</span>
          </div>
          <div className="calc-result-row">
            <span className="calc-result-label">Position value</span>
            <span className="calc-result-val">₹{fmt(calc.positionVal)}</span>
          </div>
          <div className="calc-result-row">
            <span className="calc-result-label">% of capital</span>
            <span className="calc-result-val" style={{ color: calc.pctOfCapital > 50 ? 'var(--warn)' : 'var(--accent)' }}>
              {calc.pctOfCapital}%
            </span>
          </div>
          <div className="calc-result-row">
            <span className="calc-result-label">Max loss if SL hit</span>
            <span className="calc-result-val" style={{ color: 'var(--fail)' }}>₹{fmt(calc.maxLoss)}</span>
          </div>
          {calc.pctOfCapital > 50 && (
            <div style={{ fontSize: 10, color: 'var(--warn)', marginTop: 6 }}>
              ⚠ Position is {calc.pctOfCapital}% of capital — consider reducing size
            </div>
          )}
        </div>
      ) : (
        <div style={{ textAlign: 'center', padding: 12, color: 'var(--muted)', fontSize: 12 }}>
          Enter entry and stop-loss prices to calculate position size
        </div>
      )}

      <div style={{ fontSize: 10, color: 'var(--muted)', marginTop: 8, textAlign: 'center' }}>
        Risk 0.5–1% of capital per trade. This is for sizing reference only.
      </div>
    </div>
  )
}
