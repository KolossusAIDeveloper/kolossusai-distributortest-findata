# FinData — React Native Android App

5-tab mobile app for NSE pre-market and intraday stock ideas.
Connects to the live backend at https://findata-6f355f.kolossusai.cloud

## Prerequisites

| Tool | Version | Install |
|------|---------|---------|
| Node.js | ≥ 18 | https://nodejs.org |
| JDK | 17 | Android Studio bundles it |
| Android Studio | Hedgehog+ | https://developer.android.com/studio |
| Android SDK | API 34 | Via Android Studio SDK Manager |
| React Native CLI | latest | `npm install -g react-native-cli` |

---

## Quick start — Debug APK (fastest)

```bash
# 1. Clone the repo
git clone https://github.com/KolossusAIDeveloper/kolossusai-distributortest-findata.git
cd kolossusai-distributortest-findata/mobile

# 2. Install JS dependencies
npm install

# 3. Connect Android phone via USB (enable Developer Options + USB Debugging)
#    OR start an Android emulator in Android Studio

# 4. Run
npx react-native run-android
```

The debug APK installs automatically on the connected device/emulator.

---

## Build a release APK in Android Studio

1. Open Android Studio → **Open** → select `mobile/android/`
2. Wait for Gradle sync to finish (first time downloads ~500 MB)
3. Menu: **Build → Generate Signed Bundle / APK**
4. Choose **APK** → Next
5. Create a new keystore (first time) or use an existing one
6. Select **release** build variant → Finish
7. APK saved to: `mobile/android/app/release/app-release.apk`

Install on your phone:
```bash
adb install mobile/android/app/release/app-release.apk
```

---

## Project structure

```
mobile/
├── App.tsx                 # Root — NavigationContainer + 5 bottom tabs
├── index.js                # AppRegistry entry point
├── package.json            # Dependencies
├── babel.config.js
├── app.json                # App name
├── src/
│   └── screens/
│       ├── HomeScreen.tsx      # Tab 1: Morning Brief, indices, mood meter
│       ├── TipsScreen.tsx      # Tab 2: Tip cards, Avoid Today, position calc
│       ├── MarketScreen.tsx    # Tab 3: Sector heatmap, US/global, FII/DII
│       ├── TrackerScreen.tsx   # Tab 4: Live status, scorecard
│       └── ProfileScreen.tsx   # Tab 5: Alerts, learning corner, disclaimers
└── android/
    ├── build.gradle            # Root Gradle (minSdk 24, targetSdk 34)
    ├── settings.gradle
    ├── gradle.properties
    └── app/
        ├── build.gradle        # App module Gradle
        ├── proguard-rules.pro
        └── src/main/
            ├── AndroidManifest.xml     # INTERNET permission
            ├── java/com/findata/
            │   ├── MainActivity.kt
            │   └── MainApplication.kt
            └── res/values/
                ├── strings.xml
                └── styles.xml
```

---

## API endpoints used

| Tab | Endpoint | Fallback |
|-----|----------|---------|
| Home | `GET /api/home/snapshot` | Mock data |
| Tips | `GET /api/tips/today` | Mock tips |
| Market | `GET /api/market/snapshot` | Mock data |
| Tracker | `GET /api/tracker/today` | Mock scorecard |

All endpoints time out after 8–10 seconds. The app always shows the last known data on network failure — it never shows a blank screen.

---

## Compliance

- **Paper / Internal mode** banner on every screen
- **"Intraday trading carries a high risk of loss"** on every tip card
- No order placement, funds, or portfolio features
- SEBI RA registration required before public distribution
