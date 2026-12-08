import { useState, useEffect, useCallback, useRef } from 'react'

const COOLDOWN_MS = 60_000
const AUTO_REFRESH_MS = 60_000

function isMarketHours() {
  const now = new Date()
  // IST = UTC+5:30
  const utc = now.getTime() + now.getTimezoneOffset() * 60000
  const ist = new Date(utc + 5.5 * 3600000)
  const h = ist.getHours(), m = ist.getMinutes()
  const minsSinceMidnight = h * 60 + m
  // 6:00 to 15:30 IST
  return minsSinceMidnight >= 360 && minsSinceMidnight <= 930
}

export function useRefresh(fetchFn) {
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [lastUpdated, setLastUpdated] = useState(null)
  const [isStale, setIsStale] = useState(false)
  const [cooldown, setCooldown] = useState(false)
  const cooldownTimer = useRef(null)
  const staleTimer = useRef(null)
  const autoTimer = useRef(null)

  const doFetch = useCallback(async (force = false) => {
    if (cooldown && !force) return
    setLoading(true)
    setError(null)
    try {
      const result = await fetchFn()
      setData(result)
      setLastUpdated(new Date())
      setIsStale(false)
      // mark stale after 5 min
      clearTimeout(staleTimer.current)
      staleTimer.current = setTimeout(() => setIsStale(true), 5 * 60_000)
    } catch (e) {
      setError(e.message)
    } finally {
      setLoading(false)
      setCooldown(true)
      clearTimeout(cooldownTimer.current)
      cooldownTimer.current = setTimeout(() => setCooldown(false), COOLDOWN_MS)
    }
  }, [fetchFn, cooldown])

  const manualRefresh = useCallback(() => doFetch(false), [doFetch])

  // initial fetch
  useEffect(() => { doFetch(true) }, [])

  // auto-refresh during relevant hours
  useEffect(() => {
    const schedule = () => {
      clearInterval(autoTimer.current)
      if (isMarketHours()) {
        autoTimer.current = setInterval(() => doFetch(true), AUTO_REFRESH_MS)
      }
    }
    schedule()
    // re-check every 5 min
    const checker = setInterval(schedule, 5 * 60_000)
    return () => { clearInterval(autoTimer.current); clearInterval(checker) }
  }, [doFetch])

  useEffect(() => () => {
    clearTimeout(cooldownTimer.current)
    clearTimeout(staleTimer.current)
    clearInterval(autoTimer.current)
  }, [])

  return { data, loading, error, lastUpdated, isStale, cooldown, manualRefresh }
}

export { isMarketHours }
