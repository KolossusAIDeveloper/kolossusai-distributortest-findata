/**
 * nse-bse-service — minimal Express HTTP bridge for nse-bse-api (v0.1.x).
 * Exposes REST endpoints that the Python findata app calls as a fallback.
 * Port: NSE_BSE_SERVICE_PORT (default 3100).
 *
 * nse-bse-api is an ESM package; we load it via dynamic import() so this
 * CommonJS server file can require it at runtime.
 *
 * Endpoints:
 *   GET /health
 *   GET /nse/quote?symbol=RELIANCE
 *   GET /nse/market_status
 *   GET /nse/preopen?key=NIFTY
 *   GET /nse/option_chain?symbol=NIFTY
 *   GET /nse/historical?symbol=RELIANCE&from=YYYY-MM-DD&to=YYYY-MM-DD
 *   GET /nse/announcements?symbol=RELIANCE
 *   GET /nse/corporate_actions?symbol=RELIANCE&from=YYYY-MM-DD&to=YYYY-MM-DD
 *   GET /nse/bhavcopy?date=YYYY-MM-DD
 *   GET /bse/quote?scripcode=500325
 *   GET /bse/gainers
 *   GET /bse/losers
 *   GET /bse/announcements?symbol=RELIANCE
 */

const express = require('express');

const PORT = parseInt(process.env.NSE_BSE_SERVICE_PORT || '3100', 10);
const app = express();
app.use(express.json());

// Clients (populated after dynamic import resolves)
let nse = null;
let bse = null;
let initError = null;
let initDone = false;

// nse-bse-api is ESM — load with dynamic import()
async function initClients() {
  if (initDone) return;
  try {
    const mod = await import('nse-bse-api');
    const NSE = mod.NSE || (mod.default && mod.default.NSE);
    const BSE = mod.BSE || (mod.default && mod.default.BSE);
    if (!NSE || !BSE) throw new Error('NSE/BSE not found in nse-bse-api exports');
    nse = new NSE('./downloads');
    bse = new BSE();
    initDone = true;
    console.log('[nse-bse-service] NSE+BSE clients initialised');
  } catch (e) {
    initError = e.message;
    initDone = true;
    console.error('[nse-bse-service] init error:', e.message);
  }
}

function wrap(fn) {
  return async (req, res) => {
    if (!initDone) await initClients();
    if (initError || !nse || !bse) {
      return res.status(503).json({
        ok: false,
        error: `nse-bse-api init failed: ${initError || 'clients not ready'}`,
        ts: new Date().toISOString(),
      });
    }
    try {
      const result = await fn(req, nse, bse);
      res.json({ ok: true, data: result, ts: new Date().toISOString() });
    } catch (e) {
      res.status(500).json({ ok: false, error: e.message, ts: new Date().toISOString() });
    }
  };
}

// ── Health ────────────────────────────────────────────────────────────────────
app.get('/health', (req, res) => {
  res.json({ ok: true, service: 'nse-bse-service', port: PORT, initDone, initError });
});

// ── NSE endpoints ─────────────────────────────────────────────────────────────
app.get('/nse/quote', wrap(async (req, nse) => {
  const symbol = (req.query.symbol || '').toUpperCase();
  if (!symbol) throw new Error('symbol param required');
  return await nse.equityQuote(symbol);
}));

app.get('/nse/market_status', wrap(async (req, nse) => {
  return await nse.market.getStatus();
}));

app.get('/nse/preopen', wrap(async (req, nse) => {
  const key = req.query.key || 'NIFTY';
  return await nse.getPreOpenMarket(key);
}));

app.get('/nse/option_chain', wrap(async (req, nse) => {
  const symbol = (req.query.symbol || 'NIFTY').toUpperCase();
  return await nse.options.getOptionChain(symbol);
}));

app.get('/nse/historical', wrap(async (req, nse) => {
  const symbol = (req.query.symbol || '').toUpperCase();
  if (!symbol) throw new Error('symbol param required');
  const from = req.query.from ? new Date(req.query.from) : new Date(Date.now() - 30 * 86400000);
  const to = req.query.to ? new Date(req.query.to) : new Date();
  return await nse.historical.fetchEquityHistoricalData({ symbol, from_date: from, to_date: to });
}));

app.get('/nse/announcements', wrap(async (req, nse) => {
  const symbol = req.query.symbol ? req.query.symbol.toUpperCase() : undefined;
  return await nse.corporate.getAnnouncements(symbol ? { symbol } : {});
}));

app.get('/nse/corporate_actions', wrap(async (req, nse) => {
  const symbol = req.query.symbol ? req.query.symbol.toUpperCase() : undefined;
  const from = req.query.from ? new Date(req.query.from) : new Date(Date.now() - 30 * 86400000);
  const to = req.query.to ? new Date(req.query.to) : new Date();
  return await nse.corporate.getActions({ symbol, from_date: from, to_date: to });
}));

app.get('/nse/bhavcopy', wrap(async (req, nse) => {
  const d = req.query.date ? new Date(req.query.date) : new Date();
  return await nse.getBhavCopy(d);
}));

// ── BSE endpoints ─────────────────────────────────────────────────────────────
app.get('/bse/quote', wrap(async (req, nse, bse) => {
  const scripcode = req.query.scripcode || '';
  if (!scripcode) throw new Error('scripcode param required');
  return await bse.quote(scripcode);
}));

app.get('/bse/gainers', wrap(async (req, nse, bse) => {
  return await bse.gainers();
}));

app.get('/bse/losers', wrap(async (req, nse, bse) => {
  return await bse.losers();
}));

app.get('/bse/announcements', wrap(async (req, nse, bse) => {
  const symbol = req.query.symbol ? req.query.symbol.toUpperCase() : undefined;
  return await bse.announcements(symbol ? { symbol } : {});
}));

// ── Start ─────────────────────────────────────────────────────────────────────
app.listen(PORT, '0.0.0.0', () => {
  console.log(`[nse-bse-service] listening on port ${PORT}`);
  initClients();
});
