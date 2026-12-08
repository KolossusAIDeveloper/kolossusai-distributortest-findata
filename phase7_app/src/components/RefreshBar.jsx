export default function RefreshBar({ lastUpdated, loading, cooldown, isStale, onRefresh }) {
  const fmt = (d) => {
    if (!d) return '—'
    return d.toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit', second: '2-digit' })
  }

  return (
    <>
      <div className="refresh-bar">
        <span>
          {loading
            ? <><span className="spin">⟳</span> Updating…</>
            : <>Updated {fmt(lastUpdated)}</>
          }
          {isStale && !loading && <span style={{ color: 'var(--warn)', marginLeft: 6 }}>⚠ Stale</span>}
        </span>
        <button
          className="icon-btn"
          onClick={onRefresh}
          disabled={cooldown || loading}
          style={{ width: 28, height: 28, fontSize: 14, opacity: cooldown ? 0.4 : 1 }}
          title={cooldown ? 'Wait 60s between refreshes' : 'Refresh'}
        >
          <span className={loading ? 'spin' : ''}>⟳</span>
        </button>
      </div>
      {isStale && !loading && (
        <div className="stale-warning">
          ⚠ Live data may be delayed — showing last known snapshot
        </div>
      )}
    </>
  )
}
