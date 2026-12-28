// Pure helpers for the candlestick chart (no React / chart-library imports,
// so they can be exercised directly with node).

// Bar length in seconds per toolbar timeframe.
export const TF_SECONDS = {
  "1Min":  60,
  "5Min":  5 * 60,
  "15Min": 15 * 60,
  "30Min": 30 * 60,
  "1Hour": 60 * 60,
  "1Day":  24 * 60 * 60,
  "1Week": 7 * 24 * 60 * 60,
};

/**
 * Fold a live 1-minute bar from the stream into the chart's current bar.
 *
 * Buckets are measured from the last bar's own timestamp rather than the
 * epoch, so they line up with however the data source anchors its bars
 * (yfinance hourly bars start at :30, daily bars at New York midnight).
 *
 * Returns the bar to pass to series.update(), or null to ignore the tick
 * (older than the current bar).
 */
export function mergeTick(current, tick, tfSeconds) {
  if (!current || !tick || tick.close == null || !tfSeconds) return null;
  if (tick.time < current.time) return null;

  if (tick.time < current.time + tfSeconds) {
    // 1-minute chart and the tick *is* the current (partial) bar: replace it
    // rather than adding its volume twice.
    if (tfSeconds === 60 && tick.time === current.time) {
      return { time: current.time, open: current.open, high: Math.max(current.high, tick.high),
               low: Math.min(current.low, tick.low), close: tick.close, volume: tick.volume };
    }
    return {
      time:   current.time,
      open:   current.open,
      high:   Math.max(current.high, tick.high),
      low:    Math.min(current.low, tick.low),
      close:  tick.close,
      volume: (current.volume ?? 0) + (tick.volume ?? 0),
    };
  }

  // A new bucket has started.
  const periods = Math.floor((tick.time - current.time) / tfSeconds);
  return {
    time:   current.time + periods * tfSeconds,
    open:   tick.open,
    high:   tick.high,
    low:    tick.low,
    close:  tick.close,
    volume: tick.volume ?? 0,
  };
}

/**
 * RL ensemble signals are one row per bar (action 1 = in position, 0 = flat).
 * Plotting every row buried the chart under thousands of arrows and showed
 * "hold" as a sell; only the *changes* are trades. Signals outside the loaded
 * candle range are dropped (the chart library would snap them onto the first
 * or last bar).
 */
export function rlTradeMarkers(signals, firstTime, lastTime) {
  if (!signals?.length || firstTime == null || lastTime == null) return [];
  const slack = 24 * 60 * 60;   // signal dates are UTC midnight; daily bars sit a few hours later
  const sorted = [...signals].sort((a, b) => a.date - b.date);
  const markers = [];
  let prev = 0;
  for (const s of sorted) {
    if (s.action !== prev && s.date >= firstTime - slack && s.date <= lastTime + slack) {
      const hasWeight = typeof s.target_weight === "number" && Number.isFinite(s.target_weight);
      const wPct = hasWeight ? `${s.target_weight >= 0 ? "+" : ""}${(s.target_weight * 100).toFixed(1)}%` : "";
      const isHedge = s.reason === "beta_hedge_overlay";
      if (s.action === 1) {
        markers.push({
          time:     s.date,
          position: "belowBar",
          color:    "#3fb950",
          shape:    "arrowUp",
          text:     hasWeight
            ? `${isHedge ? "Hedge" : "Long"} ${wPct}`
            : `RL buy ${Math.round((s.confidence ?? 0) * 100)}%`,
        });
      } else if (s.action === -1) {
        markers.push({
          time:     s.date,
          position: "aboveBar",
          color:    "#f85149",
          shape:    "arrowDown",
          text:     hasWeight
            ? `${isHedge ? "Hedge" : "Short"} ${wPct}`
            : `RL short ${Math.round((1 - (s.confidence ?? 0.5)) * 100)}%`,
        });
      } else if (hasWeight || prev === -1) {
        markers.push({
          time:     s.date,
          position: prev > 0 ? "aboveBar" : "belowBar",
          color:    "#8b949e",
          shape:    "circle",
          text:     "Exit",
        });
      } else {
        markers.push({
          time:     s.date,
          position: "aboveBar",
          color:    "#f85149",
          shape:    "arrowDown",
          text:     "RL exit",
        });
      }
    }
    prev = s.action;
  }
  return markers;
}

/**
 * Compute one Heikin-Ashi bar from a raw OHLC bar and the previous HA bar.
 */
export function heikinAshiBar(bar, prevHa = null) {
  const haClose = (bar.open + bar.high + bar.low + bar.close) / 4;
  const haOpen = prevHa
    ? (prevHa.open + prevHa.close) / 2
    : (bar.open + bar.close) / 2;
  return {
    time:  bar.time,
    open:  haOpen,
    high:  Math.max(bar.high, haOpen, haClose),
    low:   Math.min(bar.low, haOpen, haClose),
    close: haClose,
  };
}

/**
 * Transform an OHLC candle array into canonical Heikin-Ashi candles.
 */
export function heikinAshi(candles) {
  if (!candles?.length) return [];
  const out = [];
  let prev = null;
  for (const bar of candles) {
    const ha = heikinAshiBar(bar, prev);
    out.push(ha);
    prev = ha;
  }
  return out;
}

/**
 * Round a horizontal S/R price level for display & deduplication.
 */
export function roundLevel(price) {
  const decimals = Math.abs(price) >= 1000 ? 1 : 2;
  return Number(price.toFixed(decimals));
}
