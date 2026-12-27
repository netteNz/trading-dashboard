import { useEffect, useRef, useCallback } from "react";
import {
  createChart,
  CrosshairMode,
  LineStyle,
  PriceScaleMode,
  LineType,
} from "lightweight-charts";
import { mergeTick, rlTradeMarkers, heikinAshi, heikinAshiBar, TF_SECONDS } from "../lib/bars";
import { BandFillPrimitive } from "../lib/bandFillPrimitive";

const CHART_THEME = {
  layout: {
    background: { color: "#0d1117" },
    textColor:  "#8b949e",
    fontSize:   11,
    fontFamily: "'JetBrains Mono', monospace",
  },
  grid: {
    vertLines: { color: "#161b22" },
    horzLines: { color: "#161b22" },
  },
  crosshair: {
    mode:      CrosshairMode.Normal,
    vertLine:  { color: "#30363d", labelBackgroundColor: "#21262d" },
    horzLine:  { color: "#30363d", labelBackgroundColor: "#21262d" },
  },
  timeScale: {
    borderColor:             "#21262d",
    timeVisible:             true,
    secondsVisible:          false,
    rightOffset:             10,
    fixLeftEdge:             false,
    lockVisibleTimeRangeOnResize: true,
  },
  // Same axis width on every stacked chart, otherwise a pane with wider labels
  // (e.g. volume) gets a narrower plot area and its bars drift out of line.
  rightPriceScale: { borderColor: "#21262d", mode: PriceScaleMode.Normal, minimumWidth: 80 },
};

const isVolumeKey = (key) => key === "volume" || key.startsWith("VOL_MA");

// Bars shown on first load of a symbol/timeframe (fitContent squeezed 600 bars
// into slivers).
const DEFAULT_VISIBLE_BARS = 150;

function lineStyleFromStr(s) {
  if (s === "dashed") return LineStyle.Dashed;
  if (s === "dotted") return LineStyle.Dotted;
  return LineStyle.Solid;
}

function toPriceScaleMode(mode) {
  if (mode === "log") return PriceScaleMode.Logarithmic;
  if (mode === "pct") return PriceScaleMode.Percentage;
  return PriceScaleMode.Normal;
}

// One point per candle, using whitespace ({ time } only) where the indicator is
// still warming up. Every series then has the same bar indices as the candles,
// which keeps the stacked panes aligned when their logical ranges are synced.
// Supports static `colorMap` ({ "<value>": "#hex" }) and dynamic `colorMode`
// ("momentum4" | "sign" | "candle").
function seriesData(candles, key, colorMap, colorMode) {
  let prev = null;
  return candles.map(d => {
    const v = d[key];
    if (v == null) return { time: d.time };
    let color = colorMap?.[String(v)];
    if (!color && colorMode === "momentum4") {
      if (v >= 0) color = (prev != null && v < prev) ? "#15803d" : "#22c55e";
      else        color = (prev != null && v > prev) ? "#991b1b" : "#ef4444";
      prev = v;
    } else if (!color && colorMode === "sign") {
      color = v >= 0 ? "#22c55e99" : "#ef444499";
    } else if (!color && colorMode === "candle") {
      color = d.close >= d.open ? "#22c55e55" : "#ef444455";
    }
    return color ? { time: d.time, value: v, color } : { time: d.time, value: v };
  });
}

// ── Sub-pane layout (resize + hide), persisted per pane number ──────────────
// Heights are weights: visible panes share the space in proportion to them.
// Pane numbers are fixed per indicator type (RSI → 1, MACD → 2, …), so a
// layout carries over between symbols, timeframes and presets.

const LAYOUT_KEY    = "tv.paneLayout";
const MIN_PANE_H    = 48;   // px, for any visible pane
const HIDDEN_PANE_H = 20;   // px, the collapsed strip with label + eye
const MAIN_SHARE    = 0.55; // main chart's default share of the height

function loadLayout() {
  try {
    const raw = JSON.parse(localStorage.getItem(LAYOUT_KEY));
    if (raw && typeof raw === "object") return { weights: raw.weights ?? {}, hidden: raw.hidden ?? {} };
  } catch { /* storage blocked or bad JSON */ }
  return { weights: {}, hidden: {} };
}

function saveLayout(layout) {
  try { localStorage.setItem(LAYOUT_KEY, JSON.stringify(layout)); } catch { /* storage blocked */ }
}

const EYE_SVG = `<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/></svg>`;
const EYE_OFF_SVG = `<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M17.94 17.94A10.07 10.07 0 0 1 12 19c-6.5 0-10-7-10-7a18.5 18.5 0 0 1 5.06-5.94"/><path d="M9.9 4.24A9.12 9.12 0 0 1 12 4c6.5 0 10 7 10 7a18.5 18.5 0 0 1-2.16 3.19"/><path d="M14.12 14.12a3 3 0 1 1-4.24-4.24"/><line x1="2" y1="2" x2="22" y2="22"/></svg>`;

export default function TradingChart({
  data, lastTick, rlSignals = [], showSignals = true, timeframe, viewKey,
  priceScaleMode = "normal", chartType = "candles", priceLevels = [],
  drawLevelMode = false, onAddLevel, resetZoomNonce = 0, hasScorecard = false, onNewBar,
}) {
  const containerRef = useRef(null);
  const chartRef     = useRef(null);
  const seriesMap    = useRef({});
  const panesRef     = useRef({});   // pane index → { chart, el } (sub-charts)
  const primitivesRef = useRef([]);  // attached series primitives (band fills)
  const levelLinesRef = useRef([]);  // persistent horizontal S/R price line handles
  const prevHaRef    = useRef(null); // previous completed Heikin-Ashi bar for live ticks
  const candlesRef   = useRef([]);   // filtered candles for decoupled marker effect
  const legendElRef  = useRef(null);
  const liveBarRef   = useRef(null); // the bar live ticks are merged into
  const viewRef      = useRef({ key: null, range: null });
  const layoutRef    = useRef(null);
  const candleCountRef = useRef(0);
  const scaleModeRef = useRef(priceScaleMode);
  scaleModeRef.current = priceScaleMode;
  const chartTypeRef = useRef(chartType);
  chartTypeRef.current = chartType;
  const drawLevelModeRef = useRef(drawLevelMode);
  drawLevelModeRef.current = drawLevelMode;
  const onAddLevelRef = useRef(onAddLevel);
  onAddLevelRef.current = onAddLevel;
  const hasScorecardRef = useRef(hasScorecard);
  hasScorecardRef.current = hasScorecard;
  const onNewBarRef = useRef(onNewBar);
  onNewBarRef.current = onNewBar;
  if (layoutRef.current === null) layoutRef.current = loadLayout();

  const buildChart = useCallback(() => {
    if (!containerRef.current || !data) return;

    const { indicators } = data;
    const candles = data.candles.filter(d => d.time && d.open != null);

    // ── Main chart ──────────────────────────────────────────────────────────
    containerRef.current.style.position = "relative";
    const frame  = containerRef.current.parentNode;
    const totalH = () => (frame?.clientHeight || 500);
    const mainH  = Math.round(totalH() * MAIN_SHARE);   // provisional; applyLayout() sets the real one

    const chart = createChart(containerRef.current, {
      ...CHART_THEME,
      rightPriceScale: { ...CHART_THEME.rightPriceScale, mode: toPriceScaleMode(scaleModeRef.current) },
      width:  containerRef.current.clientWidth,
      height: mainH,
    });
    chartRef.current = chart;
    candleCountRef.current = candles.length;
    candlesRef.current = candles;

    levelLinesRef.current = [];
    let candleSeries;
    if (chartType === "line") {
      candleSeries = chart.addLineSeries({
        color: "#38bdf8",
        lineWidth: 2,
        priceLineVisible: true,
        lastValueVisible: true,
      });
      candleSeries.setData(candles.map(d => ({ time: d.time, value: d.close })));
      prevHaRef.current = null;
    } else {
      const hollow = chartType === "hollow";
      candleSeries = chart.addCandlestickSeries({
        upColor:         hollow ? "#0d1117" : "#22c55e",
        downColor:       "#ef4444",
        borderUpColor:   "#22c55e",
        borderDownColor: "#ef4444",
        wickUpColor:     "#22c55e",
        wickDownColor:   "#ef4444",
      });
      if (chartType === "heikin") {
        const ha = heikinAshi(candles);
        candleSeries.setData(ha);
        prevHaRef.current = ha.length >= 2 ? ha[ha.length - 2] : null;
      } else {
        candleSeries.setData(candles.map(d => ({ time: d.time, open: d.open, high: d.high, low: d.low, close: d.close })));
        prevHaRef.current = null;
      }
    }
    seriesMap.current["__candles__"] = candleSeries;

    chart.subscribeClick(param => {
      if ((drawLevelModeRef.current || param.sourceEvent?.shiftKey) && param.point?.y != null) {
        const price = candleSeries.coordinateToPrice(param.point.y);
        if (price != null && Number.isFinite(price)) onAddLevelRef.current?.(price);
      }
    });

    const last = candles[candles.length - 1];
    liveBarRef.current = last
      ? { time: last.time, open: last.open, high: last.high, low: last.low, close: last.close, volume: last.volume }
      : null;

    // ── Pane 0 overlays (main chart) + markers ──────────────────────────────
    primitivesRef.current = [];
    const pane0 = indicators.filter(i => i.pane === 0);
    // Use straight segments for every series in a filled band group so the canvas
    // fill polygon aligns pixel-for-pixel with the outer lines at any zoom level.
    const bandGroups = new Set(pane0.filter(i => i.fillTo && i.group).map(i => i.group));
    const bandKeys = new Set();
    for (const ind of pane0) {
      if (ind.fillTo) {
        bandKeys.add(ind.key);
        bandKeys.add(ind.fillTo);
      }
      if (ind.group && bandGroups.has(ind.group)) bandKeys.add(ind.key);
    }

    for (const ind of pane0) {
      if (ind.type === "scatter") continue; // Rendered by the decoupled marker effect.
      const lastValVis = ind.lastValueVisible ?? true;
      const series = chart.addLineSeries({
        color:     ind.color,
        lineWidth: ind.lineWidth ?? 1.5,
        lineStyle: lineStyleFromStr(ind.lineStyle),
        lineType:  bandKeys.has(ind.key) ? LineType.Simple : LineType.Curved,
        // Lightweight Charts renders `title` on the right axis even when lastValueVisible is false.
        title:     lastValVis ? (ind.groupLabel ?? ind.label) : "",
        priceLineVisible: false,
        lastValueVisible: lastValVis,
      });
      series.setData(seriesData(candles, ind.key));
      seriesMap.current[ind.key] = series;
    }

    // Attach band fill primitives after every pane-0 series exists so upper/lower
    // pairs can each convert prices against their own series baseline (% mode).
    for (const ind of pane0) {
      if (ind.fillTo && ind.fillColor) {
        const upperSeries = seriesMap.current[ind.key];
        const lowerSeries = seriesMap.current[ind.fillTo];
        if (upperSeries && lowerSeries) {
          const prim = new BandFillPrimitive(candles, ind.key, ind.fillTo, ind.fillColor, lowerSeries);
          upperSeries.attachPrimitive(prim);
          primitivesRef.current.push(prim);
        }
      }
    }

    // ── Sub-pane charts (pane > 0), stacked in ascending pane order ─────────
    const subPaneIndices = [...new Set(indicators.filter(i => i.pane > 0).map(i => i.pane))]
      .sort((a, b) => a - b);
    const layout = layoutRef.current;
    // Main first, then sub-panes top to bottom.
    const panes = [{ id: "main", chart, primarySeries: candleSeries, primaryKey: "close" }];
    const weightOf = (p) => layout.weights[p.id]
      ?? (p.id === "main" ? Math.max(1, subPaneIndices.length) * MAIN_SHARE / (1 - MAIN_SHARE) : 1);
    const isHidden = (p) => p.id !== "main" && !!layout.hidden[p.id];
    const availH = () => {
      const subs = panes.slice(1);
      return totalH() - subs.length /* borders */ - subs.filter(isHidden).length * HIDDEN_PANE_H;
    };

    // Size every pane from the weights; no chart rebuild, so zoom is untouched.
    const applyLayout = () => {
      const visible = panes.filter(p => !isHidden(p));
      const avail   = Math.max(availH(), visible.length * MIN_PANE_H);
      const wSum    = visible.reduce((a, p) => a + weightOf(p), 0);
      const width   = containerRef.current?.clientWidth ?? 0;
      for (const p of panes) {
        if (isHidden(p)) {
          p.wrap.style.height = `${HIDDEN_PANE_H}px`;
          p.chartEl.style.display = "none";
          continue;
        }
        const h = Math.max(MIN_PANE_H, Math.floor(avail * weightOf(p) / wSum));
        if (p.wrap) {
          p.wrap.style.height = `${h}px`;
          p.chartEl.style.display = "block";
        }
        p.chart.applyOptions({ width, height: h });
      }
      for (const p of panes.slice(1)) {
        const hidden = isHidden(p);
        p.eye.innerHTML        = hidden ? EYE_OFF_SVG : EYE_SVG;
        p.eye.title            = hidden ? "Show pane" : "Hide pane";
        p.label.style.color    = hidden ? "#6e7681" : "#8b949e";
        p.handle.style.display = hidden ? "none" : "block";
      }
    };

    // Drag a pane's top edge: trade height with the nearest visible pane above.
    const startResize = (pane, e) => {
      e.preventDefault();
      const idx   = panes.indexOf(pane);
      const above = panes.slice(0, idx).reverse().find(p => !isHidden(p));
      if (!above) return;
      const visible = panes.filter(p => !isHidden(p));
      const pxPerW  = availH() / visible.reduce((a, p) => a + weightOf(p), 0);
      const minW    = MIN_PANE_H / pxPerW;
      const y0 = e.clientY, wa = weightOf(above), wb = weightOf(pane);
      const handle = e.currentTarget;
      handle.setPointerCapture(e.pointerId);

      const onMove = (ev) => {
        let dw = (ev.clientY - y0) / pxPerW;            // drag down: the pane above grows
        dw = Math.min(dw, wb - minW);
        dw = Math.max(dw, minW - wa);
        layout.weights[above.id] = wa + dw;
        layout.weights[pane.id]  = wb - dw;
        applyLayout();
      };
      const onUp = () => {
        handle.removeEventListener("pointermove", onMove);
        handle.removeEventListener("pointerup", onUp);
        handle.removeEventListener("pointercancel", onUp);
        saveLayout(layout);
      };
      handle.addEventListener("pointermove", onMove);
      handle.addEventListener("pointerup", onUp);
      handle.addEventListener("pointercancel", onUp);
    };

    const allCharts = [chart];
    let anchor = containerRef.current;
    for (const paneIdx of subPaneIndices) {
      const paneIndicators = indicators.filter(i => i.pane === paneIdx);

      const wrap = document.createElement("div");
      wrap.style.cssText = "position:relative;width:100%;border-top:1px solid #161b22;background:#0d1117";
      anchor.parentNode.insertBefore(wrap, anchor.nextSibling);
      anchor = wrap;

      const paneEl = document.createElement("div");
      paneEl.style.width = "100%";
      wrap.appendChild(paneEl);

      // Drag handle straddling the top border.
      const handle = document.createElement("div");
      handle.title = "Drag to resize";
      handle.style.cssText = "position:absolute;left:0;right:0;top:-4px;height:8px;cursor:row-resize;z-index:4";
      handle.addEventListener("pointerenter", () => { wrap.style.borderTopColor = "#38bdf8"; });
      handle.addEventListener("pointerleave", () => { wrap.style.borderTopColor = "#161b22"; });

      // Eye toggle + pane label, top-left.
      const header = document.createElement("div");
      header.style.cssText = "position:absolute;left:6px;top:3px;z-index:3;display:flex;align-items:center;gap:6px;"
        + "font:10px 'JetBrains Mono',monospace;pointer-events:none";
      const eye = document.createElement("button");
      eye.type = "button";
      eye.style.cssText = "pointer-events:auto;display:flex;align-items:center;padding:1px 3px;border-radius:3px;"
        + "color:#8b949e;background:rgba(13,17,23,0.8);border:1px solid #21262d;cursor:pointer";
      const label = document.createElement("span");
      label.textContent = [...new Set(paneIndicators.map(i => i.label))].join(" · ");
      header.append(eye, label);
      wrap.append(handle, header);

      const subChart = createChart(paneEl, {
        ...CHART_THEME,
        width:  containerRef.current.clientWidth,
        height: MIN_PANE_H,
        timeScale: { ...CHART_THEME.timeScale, visible: false },
      });
      const pane = { id: String(paneIdx), chart: subChart, wrap, chartEl: paneEl, eye, label, handle };
      panes.push(pane);
      handle.addEventListener("pointerdown", (e) => startResize(pane, e));
      eye.addEventListener("click", () => {
        if (layout.hidden[pane.id]) delete layout.hidden[pane.id];
        else layout.hidden[pane.id] = true;
        applyLayout();
        saveLayout(layout);
      });

      panesRef.current[paneIdx] = { chart: subChart, el: wrap };
      pane.indicators = paneIndicators;
      allCharts.push(subChart);

      for (const ind of paneIndicators) {
        // Volume reads as 46.3M instead of 46306400.00.
        const fmt = isVolumeKey(ind.key) ? { priceFormat: { type: "volume" } } : {};
        let series;
        if (ind.type === "squeezeDots") {
          series = subChart.addLineSeries({
            lineVisible:           false,
            pointMarkersVisible:   true,
            pointMarkersRadius:    2.5,
            priceLineVisible:      false,
            lastValueVisible:      false,
            title:                 ind.label,
            autoscaleInfoProvider: () => null,
          });
          series.setData(candles.map(d =>
            d[ind.key] == null
              ? { time: d.time }
              : { time: d.time, value: 0, color: d[ind.key] ? "#ef4444" : "#22c55e" }
          ));
        } else if (ind.type === "histogram") {
          series = subChart.addHistogramSeries({ color: ind.color, priceLineVisible: false, title: ind.label, ...fmt });
          series.setData(seriesData(candles, ind.key, ind.colorMap, ind.colorMode));
        } else {
          series = subChart.addLineSeries({
            color:            ind.color,
            lineWidth:        1.5,
            lineStyle:        lineStyleFromStr(ind.lineStyle),
            lineType:         LineType.Curved,
            priceLineVisible: false,
            title:            ind.label,
            ...fmt,
          });
          series.setData(seriesData(candles, ind.key, ind.colorMap, ind.colorMode));
        }
        seriesMap.current[ind.key] = series;
        // Track the first non-squeezeDots series per sub-pane for crosshair mirroring.
        if (!pane.primarySeries || (pane.primaryIsDots && ind.type !== "squeezeDots")) {
          pane.primarySeries = series;
          pane.primaryKey = ind.key;
          pane.primaryIsDots = ind.type === "squeezeDots";
        }

        for (const level of ind.levels ?? []) {
          series.createPriceLine({
            price:      level.value,
            color:      level.color,
            lineWidth:  1,
            lineStyle:  LineStyle.Dotted,
            axisLabelVisible: true,
          });
        }
      }
    }

    applyLayout();

    // ── Crosshair legend (OHLCV + pane-0 overlays + sub-pane values) ────────
    // Updates DOM nodes directly so moving the cursor triggers zero React re-renders.
    const fmtPrice = (v) => (v == null || !Number.isFinite(v) ? "—" : v.toFixed(Math.abs(v) >= 1000 ? 1 : 2));
    const fmtVol = (v) => {
      if (v == null || !Number.isFinite(v)) return "—";
      if (v >= 1e9) return `${(v / 1e9).toFixed(2)}B`;
      if (v >= 1e6) return `${(v / 1e6).toFixed(2)}M`;
      if (v >= 1e3) return `${(v / 1e3).toFixed(1)}K`;
      return `${v}`;
    };
    const mainInds = indicators.filter(i => i.pane === 0 && i.type !== "scatter");
    const candleByTime = new Map(candles.map(c => [c.time, c]));
    const lastCandle = candles[candles.length - 1] ?? null;

    const legendEl = document.createElement("div");
    legendEl.style.cssText = "position:absolute;left:8px;top:6px;z-index:3;pointer-events:none;"
      + "font:10px 'JetBrains Mono',monospace;background:rgba(13,17,23,0.78);padding:2px 6px;"
      + "border-radius:3px;display:flex;flex-wrap:wrap;gap:8px;line-height:1.4";
    legendEl.style.maxWidth = hasScorecardRef.current ? "calc(100% - 380px)" : "calc(100% - 96px)";
    legendElRef.current = legendEl;
    containerRef.current.appendChild(legendEl);

    const makeSpan = (text, color) => {
      const s = document.createElement("span");
      s.textContent = text;
      if (color) s.style.color = color;
      return s;
    };

    const renderLegend = (bar) => {
      legendEl.textContent = "";
      if (bar) {
        legendEl.append(
          makeSpan(`O ${fmtPrice(bar.open)}`, "#e6edf3"),
          makeSpan(`H ${fmtPrice(bar.high)}`, "#22c55e"),
          makeSpan(`L ${fmtPrice(bar.low)}`, "#ef4444"),
          makeSpan(`C ${fmtPrice(bar.close)}`, "#e6edf3"),
          makeSpan(`V ${fmtVol(bar.volume)}`, "#fbbf24"),
        );
        const seenGroups = new Set();
        for (const ind of mainInds) {
          if (ind.group) {
            if (seenGroups.has(ind.group)) continue;
            seenGroups.add(ind.group);
            const members = mainInds.filter(m => m.group === ind.group);
            const vals = members.filter(m => bar[m.key] != null);
            if (!vals.length) continue;
            const primary = members.find(m => m.lastValueVisible) ?? members[0];
            const cluster = document.createElement("span");
            cluster.style.cssText = "display:inline-flex;gap:5px";
            cluster.append(makeSpan(ind.groupLabel ?? ind.label, primary.color));
            for (const m of vals) {
              cluster.append(makeSpan(`${m.shortLabel ?? m.label} ${fmtPrice(bar[m.key])}`, m.color));
            }
            legendEl.append(cluster);
            continue;
          }
          const val = bar[ind.key];
          if (val != null) legendEl.append(makeSpan(`${ind.label} ${fmtPrice(val)}`, ind.color));
        }
      }
      for (const p of panes.slice(1)) {
        const parts = [];
        for (const ind of p.indicators ?? []) {
          const val = bar?.[ind.key];
          if (ind.type === "squeezeDots") {
            parts.push(val == null ? ind.label : (val ? "SQZ ON" : "SQZ OFF"));
            continue;
          }
          if (ind.valueMap && val != null) {
            parts.push(`${ind.label} ${ind.valueMap[String(val)] ?? fmtPrice(val)}`);
            continue;
          }
          const formatted = val == null ? null : (isVolumeKey(ind.key) ? fmtVol(val) : fmtPrice(val));
          parts.push(formatted != null ? `${ind.label} ${formatted}` : ind.label);
        }
        p.label.textContent = [...new Set(parts)].join(" · ");
      }
    };

    let lastShownTime = null;
    let syncingCrosshair = false;
    renderLegend(lastCandle);
    for (const sourcePane of panes) {
      sourcePane.chart.subscribeCrosshairMove(param => {
        if (syncingCrosshair) return;
        const t = param?.time;
        if (t != null && candleByTime.has(t)) {
          const bar = candleByTime.get(t);
          if (t !== lastShownTime) {
            lastShownTime = t;
            renderLegend(bar);
          }
          syncingCrosshair = true;
          for (const target of panes) {
            if (target === sourcePane || isHidden(target) || !target.primarySeries) continue;
            const val = bar[target.primaryKey];
            target.chart.setCrosshairPosition(
              val != null && Number.isFinite(val) ? val : 0,
              t,
              target.primarySeries,
            );
          }
          syncingCrosshair = false;
        } else if (lastShownTime !== null) {
          lastShownTime = null;
          renderLegend(lastCandle);
          syncingCrosshair = true;
          for (const target of panes) {
            if (target !== sourcePane && !isHidden(target)) target.chart.clearCrosshairPosition();
          }
          syncingCrosshair = false;
        }
      });
    }

    // ── Keep every chart's visible range in sync ────────────────────────────
    let syncing = false;
    for (const source of allCharts) {
      source.timeScale().subscribeVisibleLogicalRangeChange(range => {
        if (!range || syncing) return;
        syncing = true;
        for (const target of allCharts) {
          if (target !== source) target.timeScale().setVisibleLogicalRange(range);
        }
        syncing = false;
        if (source === chart) viewRef.current.range = range;
      });
    }

    // Same symbol + timeframe (indicator or RL change): keep the user's zoom.
    // New symbol/timeframe: show the most recent bars.
    const saved = viewRef.current;
    if (saved.key === viewKey && saved.range) {
      chart.timeScale().setVisibleLogicalRange(saved.range);
    } else if (candles.length > DEFAULT_VISIBLE_BARS) {
      chart.timeScale().setVisibleLogicalRange({
        from: candles.length - DEFAULT_VISIBLE_BARS,
        to:   candles.length + CHART_THEME.timeScale.rightOffset,
      });
    } else {
      chart.timeScale().fitContent();
    }
    viewRef.current.key = viewKey;

    // Responsive resize
    // Width and height: the frame fills the chart area.
    const ro = new ResizeObserver(() => {
      if (containerRef.current) applyLayout();
    });
    ro.observe(frame ?? containerRef.current);

    return () => {
      ro.disconnect();
      legendEl.remove();
      for (const { chart: sub, el } of Object.values(panesRef.current)) {
        sub.remove();
        el.remove();
      }
      chart.remove();
      chartRef.current  = null;
      seriesMap.current = {};
      panesRef.current  = {};
      primitivesRef.current = [];
      levelLinesRef.current = [];
      prevHaRef.current = null;
      candlesRef.current = [];
      legendElRef.current = null;
    };
  }, [data, viewKey, chartType]);

  useEffect(() => buildChart(), [buildChart]);

  // Sync persistent horizontal S/R price lines without rebuilding charts.
  useEffect(() => {
    const candleSeries = seriesMap.current["__candles__"];
    if (!candleSeries) return;
    for (const line of levelLinesRef.current) {
      try { candleSeries.removePriceLine(line); } catch { /* series already torn down */ }
    }
    levelLinesRef.current = (priceLevels ?? []).map(price =>
      candleSeries.createPriceLine({
        price,
        color: "#fbbf24",
        lineWidth: 1,
        lineStyle: LineStyle.Dashed,
        axisLabelVisible: true,
        title: "S/R",
      }),
    );
  }, [priceLevels, data, chartType]);

  useEffect(() => {
    if (containerRef.current) {
      containerRef.current.style.cursor = drawLevelMode ? "crosshair" : "";
    }
  }, [drawLevelMode]);

  // Update BUY/SELL and RL trade markers without rebuilding the chart stack.
  useEffect(() => {
    const candleSeries = seriesMap.current["__candles__"];
    const candles = candlesRef.current;
    if (!candleSeries || !data) return;

    const markers = [];
    if (showSignals) {
      for (const ind of data.indicators.filter(i => i.pane === 0 && i.type === "scatter")) {
        const buy = ind.key.includes("BUY");
        for (const d of candles) {
          if (d[ind.key] == null) continue;
          markers.push({
            time: d.time,
            position: buy ? "belowBar" : "aboveBar",
            color: ind.color,
            shape: buy ? "arrowUp" : "arrowDown",
            text: ind.label,
          });
        }
      }
    }
    // RL signals are daily decisions; on intraday/weekly charts they'd be
    // snapped onto the wrong bars, so they're only drawn on 1D.
    if (timeframe === "1Day" && candles.length) {
      markers.push(...rlTradeMarkers(rlSignals, candles[0].time, candles[candles.length - 1].time));
    }
    markers.sort((a, b) => a.time - b.time);
    candleSeries.setMarkers(markers);
  }, [data, rlSignals, showSignals, timeframe]);

  // Reserve room on the top-right when SignalScorecard is visible so the legend wraps cleanly.
  useEffect(() => {
    if (legendElRef.current) {
      legendElRef.current.style.maxWidth = hasScorecard ? "calc(100% - 380px)" : "calc(100% - 96px)";
    }
  }, [hasScorecard]);

  // Switch Linear / Log / % scale without rebuilding the chart or losing zoom.
  useEffect(() => {
    chartRef.current?.priceScale("right").applyOptions({ mode: toPriceScaleMode(priceScaleMode) });
    for (const p of primitivesRef.current) p.requestUpdate();
  }, [priceScaleMode]);

  // Reset zoom back to the most recent DEFAULT_VISIBLE_BARS bars.
  useEffect(() => {
    if (!resetZoomNonce || !chartRef.current) return;
    const count = candleCountRef.current;
    if (count > DEFAULT_VISIBLE_BARS) {
      const range = {
        from: count - DEFAULT_VISIBLE_BARS,
        to:   count + CHART_THEME.timeScale.rightOffset,
      };
      chartRef.current.timeScale().setVisibleLogicalRange(range);
      viewRef.current.range = range;
    } else {
      chartRef.current.timeScale().fitContent();
      viewRef.current.range = null;
    }
  }, [resetZoomNonce]);

  // Live ticks are completed 1-minute bars. Fold them into the current bar of
  // whatever timeframe is shown (or start the next bar) instead of appending
  // each one as its own candle. Indicator lines update on the next refetch.
  useEffect(() => {
    const series = seriesMap.current["__candles__"];
    if (!lastTick || !series) return;
    const prevTime = liveBarRef.current?.time;
    const merged = mergeTick(liveBarRef.current, lastTick, TF_SECONDS[timeframe]);
    if (!merged) return;
    liveBarRef.current = merged;
    if (chartTypeRef.current === "line") {
      series.update({ time: merged.time, value: merged.close });
    } else if (chartTypeRef.current === "heikin") {
      const haBar = heikinAshiBar(merged, prevHaRef.current);
      if (prevTime != null && merged.time > prevTime) prevHaRef.current = haBar;
      series.update(haBar);
    } else {
      series.update({ time: merged.time, open: merged.open, high: merged.high, low: merged.low, close: merged.close });
    }
    // Silently refresh overlays when a live tick rolls onto a new bar.
    if (prevTime != null && merged.time > prevTime) {
      onNewBarRef.current?.();
    }
  }, [lastTick, timeframe]);

  return (
    <div
      className="chart-enter"
      style={{ display: "flex", flexDirection: "column", width: "100%", height: "100%" }}
    >
      <div ref={containerRef} style={{ width: "100%" }} />
    </div>
  );
}
