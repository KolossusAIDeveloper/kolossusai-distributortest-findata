import { useState, useEffect } from 'react'
import PaperBanner from './components/PaperBanner.jsx'
import HomeTab from './pages/HomeTab.jsx'
import TipsTab from './pages/TipsTab.jsx'
import MarketTab from './pages/MarketTab.jsx'
import TrackerTab from './pages/TrackerTab.jsx'
import ProfileTab from './pages/ProfileTab.jsx'

const TABS = [
  { id: 'home',    icon: '🏠', label: 'Home' },
  { id: 'tips',    icon: '🎯', label: 'Tips' },
  { id: 'market',  icon: '📈', label: 'Market' },
  { id: 'tracker', icon: '📊', label: 'Tracker' },
  { id: 'profile', icon: '👤', label: 'More' },
]

const THEME_KEY = 'findata-theme'

function getInitialTheme() {
  try {
    const saved = localStorage.getItem(THEME_KEY)
    if (saved) return saved
  } catch {}
  return window.matchMedia?.('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'
}

export default function App() {
  const [activeTab, setActiveTab] = useState('home')
  const [theme, setTheme] = useState(getInitialTheme)

  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme)
    document.body.style.background = theme === 'dark' ? '#0e1117' : '#f0f2f7'
    try { localStorage.setItem(THEME_KEY, theme) } catch {}
  }, [theme])

  const toggleTheme = () => setTheme(t => t === 'dark' ? 'light' : 'dark')

  const tabTitle = {
    home: 'FinData',
    tips: 'Ideas',
    market: 'Market',
    tracker: 'Tracker',
    profile: 'More',
  }

  return (
    <div className="app-shell">
      <PaperBanner />

      {/* Top bar */}
      <div className="top-bar">
        <div className="top-bar-title">
          {activeTab === 'home' && '📊 FinData'}
          {activeTab === 'tips' && '🎯 Today\'s Ideas'}
          {activeTab === 'market' && '📈 Markets'}
          {activeTab === 'tracker' && '📊 Tracker'}
          {activeTab === 'profile' && '👤 More'}
        </div>
        <div className="top-bar-actions">
          <button className="icon-btn badge-dot" title="Notifications">🔔</button>
          <button className="icon-btn" title="Search" onClick={() => {}}>🔍</button>
        </div>
      </div>

      {/* Tab content */}
      <div className="tab-content">
        {activeTab === 'home'    && <HomeTab />}
        {activeTab === 'tips'    && <TipsTab />}
        {activeTab === 'market'  && <MarketTab />}
        {activeTab === 'tracker' && <TrackerTab />}
        {activeTab === 'profile' && <ProfileTab theme={theme} onThemeToggle={toggleTheme} />}
      </div>

      {/* Bottom tab bar */}
      <nav className="bottom-tabs">
        {TABS.map(tab => (
          <button
            key={tab.id}
            className={`tab-btn ${activeTab === tab.id ? 'active' : ''}`}
            onClick={() => setActiveTab(tab.id)}
          >
            <span className="tab-icon">{tab.icon}</span>
            <span>{tab.label}</span>
          </button>
        ))}
      </nav>
    </div>
  )
}
