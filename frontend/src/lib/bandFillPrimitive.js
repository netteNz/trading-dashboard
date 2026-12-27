// Lightweight Charts v4.2 ISeriesPrimitive that shades the polygon between
// two overlay series (e.g. Bollinger Bands upper & lower) behind candlesticks.

export class BandFillPrimitive {
  constructor(candles, upperKey, lowerKey, fillColor, lowerSeries = null) {
    this._candles = candles;
    this._upperKey = upperKey;
    this._lowerKey = lowerKey;
    this._fillColor = fillColor;
    this._lowerSeries = lowerSeries;
    this._chart = null;
    this._series = null;
    this._requestUpdate = null;
    this._segments = [];

    // Cached view object keeps the paneViews() array reference stable across renders.
    this._paneView = {
      zOrder: () => "bottom", // Render behind candlesticks and overlay lines.
      renderer: () => {
        if (!this._segments.length) return null;
        return {
          draw: (target) => {
            // Media coordinate space handles DPR scaling automatically.
            target.useMediaCoordinateSpace(({ context: ctx }) => {
              ctx.fillStyle = this._fillColor;
              for (const seg of this._segments) {
                ctx.beginPath();
                ctx.moveTo(seg[0].x, seg[0].yUpper);
                for (let i = 1; i < seg.length; i++) {
                  ctx.lineTo(seg[i].x, seg[i].yUpper);
                }
                for (let i = seg.length - 1; i >= 0; i--) {
                  ctx.lineTo(seg[i].x, seg[i].yLower);
                }
                ctx.closePath();
                ctx.fill();
              }
            });
          },
        };
      },
    };
    this._paneViews = [this._paneView];
  }

  attached({ chart, series, requestUpdate }) {
    this._chart = chart;
    this._series = series;
    this._requestUpdate = requestUpdate;
    this.updateAllViews();
  }

  detached() {
    this._chart = null;
    this._series = null;
    this._lowerSeries = null;
    this._requestUpdate = null;
    this._segments = [];
  }

  requestUpdate() {
    this._requestUpdate?.();
  }

  paneViews() {
    return this._paneViews;
  }

  updateAllViews() {
    if (!this._chart || !this._series || !this._candles?.length) {
      this._segments = [];
      return;
    }

    const timeScale = this._chart.timeScale();
    const range = timeScale.getVisibleLogicalRange();
    if (!range) {
      this._segments = [];
      return;
    }

    // Pad 1 bar past viewport edges so polygons don't clip mid-segment during pan/zoom.
    const from = Math.max(0, Math.floor(range.from) - 1);
    const to = Math.min(this._candles.length - 1, Math.ceil(range.to) + 1);

    const segments = [];
    let seg = [];

    // Candles and series share identical logical indices (whitespace fills warm-up bars).
    for (let i = from; i <= to; i++) {
      const bar = this._candles[i];
      const u = bar[this._upperKey];
      const l = bar[this._lowerKey];

      // Split segments across warm-up nulls or missing bars so fills never bridge gaps.
      if (u == null || l == null) {
        if (seg.length >= 2) segments.push(seg);
        seg = [];
        continue;
      }

      const lowerSeries = this._lowerSeries ?? this._series;
      const x = timeScale.logicalToCoordinate(i);
      // Use each series' own coordinate converter so Percentage mode aligns both
      // bands against their respective first-visible-bar baselines.
      const yUpper = this._series.priceToCoordinate(u);
      const yLower = lowerSeries.priceToCoordinate(l);

      if (
        x == null || yUpper == null || yLower == null ||
        !Number.isFinite(x) || !Number.isFinite(yUpper) || !Number.isFinite(yLower)
      ) {
        if (seg.length >= 2) segments.push(seg);
        seg = [];
        continue;
      }

      seg.push({ x, yUpper, yLower });
    }

    if (seg.length >= 2) segments.push(seg);
    this._segments = segments;
  }
}
