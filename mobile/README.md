# FinData Mobile App — Expo React Native

5-tab intraday ideas app for NSE (Indian markets). Connects to the live backend at
`https://findata-6f355f.kolossusai.cloud/api/`.

**Internal / Paper mode only. Not investment advice.**

---

## Prerequisites

- Node.js ≥ 18
- Expo CLI: `npm install -g expo-cli`
- EAS CLI: `npm install -g eas-cli`
- An Expo account: `eas login`

---

## Install dependencies

```bash
cd mobile
npm install
```

---

## Run on a device / emulator (development)

```bash
# Start Expo dev server
npx expo start

# Then press:
#   a  → Android emulator
#   i  → iOS simulator
#   s  → Expo Go on your phone (scan QR)
```

---

## Build APK with EAS (recommended — no Android Studio needed)

### 1. Preview APK (debug-signed, install directly on Android)

```bash
eas build --platform android --profile preview
```

EAS will build in the cloud and email you a download link. Install the `.apk` on your
phone by opening the link in Chrome on Android and tapping Install.
Enable "Install from unknown sources" in Android Settings → Security if prompted.

### 2. Development build (includes dev menu)

```bash
eas build --platform android --profile development
```

### 3. Production AAB (for Play Store)

```bash
eas build --platform android --profile production
```

---

## Build APK locally with Android Studio

If you prefer a local build (no Expo account needed):

```bash
cd mobile/android
./gradlew assembleDebug
# APK → mobile/android/app/build/outputs/apk/debug/app-debug.apk
```

Or open `mobile/android/` in Android Studio → Build → Build APK(s).

---

## Live API endpoints

| Endpoint | Used by |
|---|---|
| `GET /api/home/snapshot` | Home tab |
| `GET /api/tips/today` | Tips tab + Tracker tab |
| `GET /api/market/snapshot` | Market tab |

All screens fall back to cached data (AsyncStorage) if the API is unreachable, then
to built-in mock data if no cache exists. A `data_status` badge shows `fresh / delayed / stale`.

---

## Project structure

```
mobile/
  app/
    _layout.tsx          Root tab navigator
    (tabs)/
      index.tsx          Tab 1 — Home (morning brief, mood, indices)
      tips.tsx           Tab 2 — Tips (locked cards, Avoid Today, calc)
      market.tsx         Tab 3 — Market (heatmap, FII/DII, US/Asia)
      tracker.tsx        Tab 4 — Tracker (status cards, scorecard)
      profile.tsx        Tab 5 — Profile (alerts, risk calc, disclaimers)
  lib/
    api.ts               Live API client + AsyncStorage cache + mock fallbacks
    mockData.ts          Type definitions + colour constants
  app.json               Expo config (package: com.findata.app)
  eas.json               EAS build profiles (preview = APK, production = AAB)
```

---

## Compliance

- Every screen: **Paper / Internal mode — Not investment advice**
- Tips tab: **Intraday trading carries a high risk of loss**
- Scorecard shows all tips including losses
- No order placement, funds, or portfolio features
