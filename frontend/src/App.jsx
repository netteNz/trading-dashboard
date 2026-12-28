import { useState, useEffect, useMemo, useRef } from "react";
import { useChartData }  from "./hooks/useChartData";
import { useWebSocket }  from "./hooks/useWebSocket";
import { useRLSignals }  from "./hooks/useRLSignals";
import { useRankings }   from "./hooks/useRankings";
import { useQuotes }     from "./hooks/useQuotes";
import TradingChart      from "./components/TradingChart";
import SymbolSearch      from "./components/SymbolSearch";
import IndicatorPanel    from "./components/IndicatorPanel";
import Toolbar, { TIMEFRAMES } from "./components/Toolbar";
import RLAgentMetrics    from "./components/RLAgentMetrics";
import MarketToggle      from "./components/MarketToggle";
import SignalScorecard   from "./components/SignalScorecard";
import { apiFetch }      from "./lib/api";
import { useAuth }       from "./auth/AuthContext";
import { sameSet }       from "./lib/indicators";
import { roundLevel }    from "./lib/bars";
import { marketOf, DEFAULT_MARKETS } from "./lib/markets";

const NO_SIGNALS    = [];
const SIGNALS_KEY   = "tv.showSignals";
const SYMBOL_KEY    = "tv.symbol";
const TF_KEY        = "tv.timeframe";
const SCALE_KEY     = "tv.priceScale";
const CHART_TYPE_KEY = "tv.chartType";
const HORIZON_KEY   = "tv.scorecardHorizon";
const COST_BPS_KEY  = "tv.scorecardCostBps";
const VALID_TFS     = new Set(TIMEFRAMES.map(t => t.value));
const VALID_SCALES  = new Set(["normal", "log", "pct"]);
const VALID_CHART_TYPES = new Set(["candles", "hollow", "heikin", "line"]);
const VALID_HORIZONS = new Set([5, 10, 20]);
const VALID_COSTS   = new Set([0, 10, 25]);
const MAX_LEVELS    = 20;

const indicatorsKey = (m) => `tv.indicators.${m}`;
const watchlistKey  = (m) => `tv.watchlist.${m}`;
const levelsKey     = (sym) => `tv.levels.${sym}`;

function readShowSignals() {
  try { return localStorage.getItem(SIGNALS_KEY) !== "0"; } catch { return true; }
}
function readSymbol() {
  try { return localStorage.getItem(SYMBOL_KEY) || "SPY"; } catch { return "SPY"; }
}
function readTimeframe() {
  try {
    const v = localStorage.getItem(TF_KEY);
    return v && VALID_TFS.has(v) ? v : "1Day";
  } catch { return "1Day"; }
}
function readScale() {
  try {
    const v = localStorage.getItem(SCALE_KEY);
    return v && VALID_SCALES.has(v) ? v : "normal";
  } catch { return "normal"; }
}
function readChartType() {
  try {
    const v = localStorage.getItem(CHART_TYPE_KEY);
    return v && VALID_CHART_TYPES.has(v) ? v : "candles";
  } catch { return "candles"; }
}
function readLevels(sym) {
  try {
    const raw = JSON.parse(localStorage.getItem(levelsKey(sym)));
    if (!Array.isArray(raw)) return [];
    return raw.filter(v => typeof v === "number" && Number.isFinite(v)).sort((a, b) => a - b);
  } catch { return []; }
}
function saveLevels(sym, levels) {
  try {
    if (levels.length) localStorage.setItem(levelsKey(sym), JSON.stringify(levels));
    else localStorage.removeItem(levelsKey(sym));
  } catch { /* storage blocked */ }
}
function readHorizon() {
  try {
    const v = Number(localStorage.getItem(HORIZON_KEY));
    return VALID_HORIZONS.has(v) ? v : 10;
  } catch { return 10; }
}
function readCostBps() {
  try {
    const raw = localStorage.getItem(COST_BPS_KEY);
    if (raw === null) return 10;
    const v = Number(raw);
    return VALID_COSTS.has(v) ? v : 10;
  } catch { return 10; }
}
function readJsonList(key) {
  try {
    const raw = JSON.parse(localStorage.getItem(key));
    return Array.isArray(raw) && raw.length ? raw : null;
  } catch { return null; }
}
function readSavedIndicators(market) {
  const list = readJsonList(indicatorsKey(market));
  if (!list) return null;
  return list.every(item => item && typeof item.fn === "string") ? list : null;
}
function readCustomWatchlists() {
  return {
    stocks: readJsonList(watchlistKey("stocks")),
    crypto: readJsonList(watchlistKey("crypto")),
  };
}

export default function App() {
  const [symbol,    setSymbol]    = useState(readSymbol);
  const [timeframe, setTimeframe] = useState(readTimeframe);
  const [priceScaleMode, setPriceScaleMode] = useState(readScale);
  const [chartType, setChartType] = useState(readChartType);
  const [priceLevels, setPriceLevels] = useState(() => readLevels(readSymbol()));
  const [drawLevelMode, setDrawLevelMode] = useState(false);
  const [horizon,   setHorizon]   = useState(readHorizon);
  const [costBps,   setCostBps]   = useState(readCostBps);
  const [resetZoomNonce, setResetZoomNonce] = useState(0);
  const [markets,   setMarkets]   = useState(DEFAULT_MARKETS);
  const [customWatchlists, setCustomWatchlists] = useState(readCustomWatchlists);
  const [allPresets, setPresets]  = useState([]);
  const [indicatorSchemas, setIndicatorSchemas] = useState({});
  const [presetsReady, setPresetsReady] = useState(false);
  const [indicators, setIndicators] = useState([]);
  const [rlEnabled, setRlEnabled] = useState(false);
  const [showSignals, setShowSignals] = useState(readShowSignals);
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [rlMetricsCollapsed, setRlMetricsCollapsed] = useState(false);
  const [dismissedWarningsKey, setDismissedWarningsKey] = useState("");
  const searchRef = useRef(null);
  const { user, logout } = useAuth();

  const market = marketOf(symbol);

  // Presets, markets, and indicator param schemas come from the backend once.
  useEffect(() => {
    const initialMarket = marketOf(readSymbol());
    apiFetch("/api/presets")
      .then(res => (res.ok ? res.json() : Promise.reject(new Error(`HTTP ${res.status}`))))
      .then(list => {
        setPresets(list);
        const saved = readSavedIndicators(initialMarket);
        if (saved) {
          setIndicators(saved);
        } else {
          const full = list.find(p => p.name === "full");
          if (full) setIndicators(full.indicators);
        }
      })
      .catch(e => console.warn("[presets] failed to load:", e))
      .finally(() => setPresetsReady(true));
    apiFetch("/api/markets")
      .then(res => (res.ok ? res.json() : Promise.reject(new Error(`HTTP ${res.status}`))))
      .then(setMarkets)
      .catch(e => console.warn("[markets] failed to load:", e));
    apiFetch("/api/indicators")
      .then(res => (res.ok ? res.json() : Promise.reject(new Error(`HTTP ${res.status}`))))
      .then(body => setIndicatorSchemas(body?.params ?? {}))
      .catch(e => console.warn("[indicators] failed to load:", e));
  }, []);

  // Persist user preferences.
  useEffect(() => {
    try { localStorage.setItem(SYMBOL_KEY, symbol); } catch { /* storage blocked */ }
  }, [symbol]);
  useEffect(() => {
    try { localStorage.setItem(TF_KEY, timeframe); } catch { /* storage blocked */ }
  }, [timeframe]);
  useEffect(() => {
    try { localStorage.setItem(SCALE_KEY, priceScaleMode); } catch { /* storage blocked */ }
  }, [priceScaleMode]);
  useEffect(() => {
    try { localStorage.setItem(CHART_TYPE_KEY, chartType); } catch { /* storage blocked */ }
  }, [chartType]);
  useEffect(() => {
    setPriceLevels(readLevels(symbol));
    setDrawLevelMode(false);
  }, [symbol]);
  useEffect(() => {
    try { localStorage.setItem(HORIZON_KEY, String(horizon)); } catch { /* storage blocked */ }
  }, [horizon]);
  useEffect(() => {
    try { localStorage.setItem(COST_BPS_KEY, String(costBps)); } catch { /* storage blocked */ }
  }, [costBps]);
  useEffect(() => {
    if (!presetsReady) return;
    try { localStorage.setItem(indicatorsKey(market), JSON.stringify(indicators)); } catch { /* storage blocked */ }
  }, [indicators, market, presetsReady]);

  // Global keyboard shortcuts (ignored when typing inside inputs/selects).
  useEffect(() => {
    const onKeyDown = (e) => {
      const tag = e.target?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || e.target?.isContentEditable) return;
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        searchRef.current?.focus();
        return;
      }
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      if (e.key === "/") {
        e.preventDefault();
        searchRef.current?.focus();
      } else if (e.key >= "1" && e.key <= "7") {
        const tf = TIMEFRAMES[Number(e.key) - 1];
        if (tf) setTimeframe(tf.value);
      } else if (e.key.toLowerCase() === "l") {
        setPriceScaleMode(m => (m === "log" ? "normal" : "log"));
      } else if (e.key.toLowerCase() === "h") {
        setDrawLevelMode(m => !m);
      } else if (e.key === "Escape") {
        setDrawLevelMode(false);
      } else if (e.key.toLowerCase() === "s") {
        setShowSignals(on => {
          const next = !on;
          try { localStorage.setItem(SIGNALS_KEY, next ? "1" : "0"); } catch { /* storage blocked */ }
          return next;
        });
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const defaultWatchlist = markets[market]?.watchlist ?? [];
  const watchlist = customWatchlists[market] ?? defaultWatchlist;
  const isCustomWatchlist = !!customWatchlists[market];

  const handleAddSymbol = (sym) => {
    if (!sym || watchlist.includes(sym)) return;
    const next = [...watchlist, sym];
    setCustomWatchlists(prev => ({ ...prev, [market]: next }));
    try { localStorage.setItem(watchlistKey(market), JSON.stringify(next)); } catch { /* storage blocked */ }
  };

  const handleRemoveSymbol = (sym) => {
    const next = watchlist.filter(s => s !== sym);
    if (!next.length) return;
    setCustomWatchlists(prev => ({ ...prev, [market]: next }));
    try { localStorage.setItem(watchlistKey(market), JSON.stringify(next)); } catch { /* storage blocked */ }
  };

  const handleResetWatchlist = () => {
    setCustomWatchlists(prev => ({ ...prev, [market]: null }));
    try { localStorage.removeItem(watchlistKey(market)); } catch { /* storage blocked */ }
  };

  const handleAddLevel = (rawPrice) => {
    if (!Number.isFinite(rawPrice)) return;
    const rounded = roundLevel(rawPrice);
    setPriceLevels(prev => {
      if (prev.length >= MAX_LEVELS || prev.some(p => Math.abs(p - rounded) < 1e-6)) return prev;
      const next = [...prev, rounded].sort((a, b) => a - b);
      saveLevels(symbol, next);
      return next;
    });
    setDrawLevelMode(false);
  };

  const handleRemoveLevel = (price) => {
    setPriceLevels(prev => {
      const next = prev.filter(p => p !== price);
      saveLevels(symbol, next);
      return next;
    });
  };

  const handleClearLevels = () => {
    setPriceLevels([]);
    saveLevels(symbol, []);
  };

  const presets = useMemo(
    () => allPresets.filter(p => !p.markets || p.markets.includes(market)),
    [allPresets, market],
  );

  const handleSelectSymbol = (nextSym) => {
    if (!nextSym) return;
    const nextMarket = marketOf(nextSym);
    if (nextMarket !== market) {
      const saved = readSavedIndicators(nextMarket);
      if (saved) {
        setIndicators(saved);
      } else {
        const current = allPresets.find(p => sameSet(p.indicators, indicators));
        const full = allPresets.find(p => p.name === "full");
        if (current?.markets && !current.markets.includes(nextMarket) && full) {
          setIndicators(full.indicators);
        }
      }
    }
    setSymbol(nextSym);
  };

  const handleMarketChange = (m) => {
    handleSelectSymbol(markets[m]?.default ?? DEFAULT_MARKETS[m].default);
  };

  const activePreset = useMemo(
    () => presets.find(p => sameSet(p.indicators, indicators))?.name ?? null,
    [presets, indicators],
  );
  const combos = useMemo(() => presets.filter(p => p.kind === "combo"), [presets]);

  const handlePresetChange = (name) => {
    const p = presets.find(x => x.name === name);
    if (p) setIndicators(p.indicators);
  };

  const handleToggleSignals = (on) => {
    setShowSignals(on);
    try { localStorage.setItem(SIGNALS_KEY, on ? "1" : "0"); } catch { /* storage blocked */ }
  };

  const rl = useRLSignals(symbol);
  const rankings = useRankings();
  const rlSignals = useMemo(
    () => (rlEnabled && rl.data?.signals) || NO_SIGNALS,
    [rlEnabled, rl.data],
  );

  const { data, loading, error, refetch } = useChartData(symbol, timeframe, indicators, presetsReady, horizon, costBps);
  const { lastTick, streamStatus }        = useWebSocket(symbol, market);
  const rawQuotes                         = useQuotes(watchlist);
  const warnings = data?.warnings?.length ? data.warnings : null;
  const warningsKey = warnings ? JSON.stringify(warnings) : "";
  const showWarnings = !!warnings && warningsKey !== dismissedWarningsKey;

  const latestCandle = useMemo(() => {
    if (!data?.candles?.length) return null;
    return data.candles[data.candles.length - 1];
  }, [data]);

  const quotes = useMemo(() => {
    if (!lastTick?.close || lastTick.symbol !== symbol) return rawQuotes;
    const base = rawQuotes[symbol];
    const prev = base?.prevClose ?? latestCandle?.close ?? null;
    const changePct = prev ? Number((((lastTick.close - prev) / prev) * 100).toFixed(2)) : (base?.changePct ?? 0);
    return { ...rawQuotes, [symbol]: { price: lastTick.close, prevClose: prev, changePct } };
  }, [rawQuotes, lastTick, symbol, latestCandle]);

  const prevClose = latestCandle?.close ?? null;
  const hasScorecard = !!(data && showSignals && Object.keys(data.stats ?? {}).length > 0);

  return (
    <div
      className="flex flex-col h-screen overflow-hidden bg-surface-0"
      style={{ fontFamily: "'JetBrains Mono', monospace" }}
    >
      {/* ── Top bar ── */}
      <header className="flex items-center gap-3 px-3 py-2 bg-surface-1 border-b border-surface-2 shrink-0">
        <div className="flex items-center gap-2 mr-2">
          <span className="text-accent-cyan text-base font-bold tracking-tighter">⬡ TRADEVIEW</span>
          <span className="text-[10px] text-muted uppercase tracking-widest hidden sm:block">Personal</span>
        </div>

        <div className="h-4 w-px bg-surface-3" />

        <MarketToggle market={market} markets={markets} onChange={handleMarketChange} />
        <SymbolSearch ref={searchRef} value={symbol} onChange={handleSelectSymbol} popular={watchlist} />

        <div className="ml-auto flex items-center gap-2">
          <button
            onClick={() => setSidebarOpen(o => !o)}
            className="text-[11px] font-mono text-muted hover:text-accent-cyan px-2 py-1 rounded hover:bg-surface-2 transition-colors"
          >
            {sidebarOpen ? "« Hide" : "Panel »"}
          </button>

          <div className="h-4 w-px bg-surface-3" />

          <div className="flex items-center gap-2">
            {user?.avatar_url && (
              <img src={user.avatar_url} alt="" className="w-5 h-5 rounded-full border border-surface-3" />
            )}
            <span className="text-[11px] font-mono text-muted hidden sm:block">{user?.login}</span>
            {!user?.auth_disabled && (
              <button
                onClick={logout}
                className="text-[11px] font-mono text-muted hover:text-accent-red px-2 py-1 rounded hover:bg-surface-2 transition-colors"
              >
                Sign out
              </button>
            )}
          </div>
        </div>
      </header>

      {/* ── Toolbar (timeframe / scale / preset / controls) ── */}
      <Toolbar
        symbol={symbol}
        timeframe={timeframe}
        presets={presets}
        activePreset={activePreset}
        lastTick={lastTick}
        streamStatus={streamStatus}
        market={market}
        prevClose={prevClose}
        latestCandle={latestCandle}
        quote={quotes[symbol]}
        priceScaleMode={priceScaleMode}
        onPriceScaleChange={setPriceScaleMode}
        chartType={chartType}
        onChartTypeChange={setChartType}
        drawLevelMode={drawLevelMode}
        onToggleDrawLevel={() => setDrawLevelMode(m => !m)}
        priceLevels={priceLevels}
        onRemoveLevel={handleRemoveLevel}
        onClearLevels={handleClearLevels}
        onResetZoom={() => setResetZoomNonce(n => n + 1)}
        onTimeframeChange={setTimeframe}
        onPresetChange={handlePresetChange}
        rl={{ enabled: rlEnabled, onToggle: setRlEnabled, loading: rl.loading, available: !!rl.data }}
        showSignals={showSignals}
        onToggleSignals={handleToggleSignals}
      />

      {/* ── Main body ── */}
      <div className="flex flex-1 overflow-hidden">
        <main className="flex-1 overflow-auto relative bg-surface-0">
          {loading && !data && (
            <div className="absolute inset-0 flex items-center justify-center z-10 bg-surface-0/80">
              <div className="flex flex-col items-center gap-3">
                <div className="w-5 h-5 border-2 border-accent-cyan border-t-transparent rounded-full animate-spin" />
                <span className="text-[11px] font-mono text-muted">Fetching {symbol}…</span>
              </div>
            </div>
          )}

          {loading && data && (
            <div className="absolute bottom-3 left-3 z-20 flex items-center gap-1.5 px-2 py-0.5 rounded bg-surface-1/90 border border-surface-3 text-[10px] font-mono text-muted pointer-events-none">
              <span className="w-2.5 h-2.5 border border-accent-cyan border-t-transparent rounded-full animate-spin" />
              <span>Updating…</span>
            </div>
          )}

          {error && !loading && (
            <div className="absolute inset-0 flex items-center justify-center">
              <div className="text-center">
                <p className="text-accent-red text-sm font-mono mb-2">⚠ {error}</p>
                <button
                  onClick={refetch}
                  className="text-[11px] font-mono text-accent-cyan hover:underline"
                >
                  Retry
                </button>
              </div>
            </div>
          )}

          {showWarnings && (
            <div className="relative z-20 flex items-start gap-2 px-3 py-1.5 bg-amber-500/10 border-b border-amber-500/30 text-[11px] font-mono text-amber-300">
              <div className="flex-1 flex flex-wrap gap-x-4 gap-y-0.5">
                {warnings.map((w, i) => (
                  <span key={i}>⚠ {w}</span>
                ))}
              </div>
              <button
                onClick={() => setDismissedWarningsKey(warningsKey)}
                title="Dismiss warnings"
                className="text-amber-300/80 hover:text-amber-100 shrink-0 px-1"
              >
                ✕
              </button>
            </div>
          )}

          {data && (
            <div style={{ height: "100%", display: "flex", flexDirection: "column" }}>
              <TradingChart
                data={data}
                lastTick={data.symbol === symbol ? lastTick : null}
                rlSignals={rlSignals}
                showSignals={showSignals}
                timeframe={data.timeframe}
                viewKey={`${data.symbol}|${data.timeframe}`}
                priceScaleMode={priceScaleMode}
                chartType={chartType}
                priceLevels={priceLevels}
                drawLevelMode={drawLevelMode}
                onAddLevel={handleAddLevel}
                resetZoomNonce={resetZoomNonce}
                hasScorecard={hasScorecard}
                onNewBar={refetch}
              />
            </div>
          )}
          {data && showSignals && (
            <SignalScorecard
              stats={data.stats}
              horizon={horizon}
              onHorizonChange={setHorizon}
              costBps={costBps}
              onCostBpsChange={setCostBps}
            />
          )}
        </main>

        {sidebarOpen && (
          <div className="flex" style={{ transition: "width 0.2s ease" }}>
            <aside className="w-52 bg-surface-1 border-l border-surface-2 overflow-y-auto shrink-0">
              <IndicatorPanel
                active={indicators}
                onChange={setIndicators}
                combos={combos}
                symbol={symbol}
                watchlist={watchlist}
                quotes={quotes}
                onSymbolChange={handleSelectSymbol}
                indicatorSchemas={indicatorSchemas}
                isCustomWatchlist={isCustomWatchlist}
                onAddSymbol={handleAddSymbol}
                onRemoveSymbol={handleRemoveSymbol}
                onResetWatchlist={handleResetWatchlist}
              />
            </aside>

            <RLAgentMetrics
              metrics={rl.data}
              rankings={rankings.data}
              activeSymbol={symbol}
              onSelectSymbol={handleSelectSymbol}
              rlEnabled={rlEnabled}
              onEnableRl={() => {
                setRlEnabled(true);
                if (timeframe !== "1Day") setTimeframe("1Day");
              }}
              isCollapsed={rlMetricsCollapsed}
              onToggleCollapse={() => setRlMetricsCollapsed(!rlMetricsCollapsed)}
            />
          </div>
        )}
      </div>

      {/* ── Bottom ticker ── */}
      <footer className="h-6 bg-surface-1 border-t border-surface-2 overflow-hidden flex items-center shrink-0">
        <div className="ticker-tape flex items-center gap-8 text-[10px] font-mono text-muted whitespace-nowrap">
          {["", "_2"].flatMap(suffix =>
            watchlist.map(sym => {
              const q = quotes[sym];
              const pctColor = q ? (q.changePct >= 0 ? "text-accent-green" : "text-accent-red") : "text-muted";
              return (
                <button
                  key={`${sym}${suffix}`}
                  onClick={() => handleSelectSymbol(sym)}
                  className="hover:text-accent-cyan transition-colors flex items-center gap-1.5"
                >
                  <span className="text-white/90">{sym}</span>
                  {q ? (
                    <>
                      <span>{q.price.toFixed(q.price >= 1000 ? 0 : 2)}</span>
                      <span className={pctColor}>{q.changePct >= 0 ? "+" : ""}{q.changePct.toFixed(2)}%</span>
                    </>
                  ) : (
                    <span>—</span>
                  )}
                </button>
              );
            })
          )}
        </div>
      </footer>
    </div>
  );
}
