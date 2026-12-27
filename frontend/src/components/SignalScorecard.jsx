import { useState } from "react";

const COLLAPSE_KEY = "tv.scorecard";
const MIN_SAMPLE = 5;
const HORIZONS = [5, 10, 20];
const COSTS = [0, 10, 25];

function readCollapsed() {
  try { return localStorage.getItem(COLLAPSE_KEY) === "1"; } catch { return false; }
}

const pct = (x) => `${Math.round(x * 100)}%`;
const signed = (x) => `${x > 0 ? "+" : ""}${x.toFixed(2)}%`;

// One side (BUY or SELL) of a combo's in-sample scorecard.
function Side({ label, arrow, color, s, base }) {
  if (!s || (s.n === 0 && s.open === 0)) return null;
  const thin = s.n < MIN_SAMPLE;
  return (
    <div className={`flex flex-wrap items-center gap-x-2 gap-y-0.5 ${thin ? "opacity-50" : ""}`}>
      <span className={color}>{arrow} {label} {s.n}</span>
      {thin ? (
        <span className="text-[#8b949e]">too few to judge{s.open ? ` · ${s.open} open` : ""}</span>
      ) : (
        <>
          <span className="text-white">hit {pct(s.hit)}</span>
          {base != null && <span className="text-[#8b949e]">(base {pct(base)})</span>}
          <span className="text-[#8b949e]">· median <span className="text-white">{signed(s.median_move_pct)}</span></span>
          {s.median_mfe_atr != null && (
            <span className="text-[#8b949e]">· peak <span className="text-accent-green">+{s.median_mfe_atr.toFixed(1)} ATR</span></span>
          )}
          {s.median_mae_atr != null && (
            <span className="text-[#8b949e]">· dd <span className="text-white">{s.median_mae_atr.toFixed(1)} ATR</span></span>
          )}
          {s.expectancy_pct != null && (
            <span className="text-[#8b949e]">
              · exp{" "}
              <span className={s.expectancy_pct > 0 ? "text-accent-green" : s.expectancy_pct < 0 ? "text-accent-red" : "text-white"}>
                {signed(s.expectancy_pct)}
              </span>
            </span>
          )}
          {s.expectancy_pct != null && (
            <span className="text-[#8b949e]">
              · PF{" "}
              <span className="text-white">
                {s.profit_factor != null ? s.profit_factor.toFixed(2) : (s.expectancy_pct > 0 ? "∞" : "0.00")}
              </span>
            </span>
          )}
          {s.open > 0 && <span className="text-[#8b949e]">· {s.open} open</span>}
        </>
      )}
    </div>
  );
}

// What price did N bars after each combo marker, on the loaded bars. Positioned
// top-right (left of the 80px price axis) so it never overlaps the top-left legend.
export default function SignalScorecard({
  stats, horizon = 10, onHorizonChange, costBps = 10, onCostBpsChange,
}) {
  const [collapsed, setCollapsed] = useState(readCollapsed);
  const entries = Object.entries(stats ?? {});
  if (!entries.length) return null;

  const toggle = () => {
    const next = !collapsed;
    setCollapsed(next);
    try { localStorage.setItem(COLLAPSE_KEY, next ? "1" : "0"); } catch { /* storage blocked */ }
  };

  return (
    <div className="absolute top-2 right-[88px] z-[5] bg-surface-1/90 border border-surface-3 rounded px-2 py-1.5 text-[10px] font-mono max-w-[min(560px,calc(100%-104px))]">
      <div className="flex items-center justify-between gap-3">
        <button onClick={toggle} className="flex items-center gap-1.5 text-[#8b949e] hover:text-accent-cyan">
          <span>{collapsed ? "▸" : "▾"}</span>
          <span className="uppercase tracking-wider">Scorecard</span>
          {collapsed && <span className="normal-case">· {entries.map(([k]) => k).join(", ")}</span>}
        </button>
        {!collapsed && (onHorizonChange || onCostBpsChange) && (
          <div className="flex items-center gap-2" onClick={e => e.stopPropagation()}>
            {onHorizonChange && (
              <div className="flex items-center gap-0.5">
                <span className="text-[#8b949e] mr-1">bars:</span>
                {HORIZONS.map(h => (
                  <button
                    key={h}
                    onClick={() => onHorizonChange(h)}
                    className={`px-1 py-0.25 rounded transition-colors ${
                      horizon === h
                        ? "bg-accent-cyan text-surface-0 font-bold"
                        : "text-[#8b949e] hover:text-white hover:bg-surface-2"
                    }`}
                  >
                    {h}
                  </button>
                ))}
              </div>
            )}
            {onCostBpsChange && (
              <div className="flex items-center gap-0.5">
                <span className="text-[#8b949e] mr-1">bps:</span>
                {COSTS.map(c => (
                  <button
                    key={c}
                    onClick={() => onCostBpsChange(c)}
                    className={`px-1 py-0.25 rounded transition-colors ${
                      costBps === c
                        ? "bg-accent-cyan text-surface-0 font-bold"
                        : "text-[#8b949e] hover:text-white hover:bg-surface-2"
                    }`}
                  >
                    {c}
                  </button>
                ))}
              </div>
            )}
          </div>
        )}
      </div>
      {!collapsed && (
        <div className="mt-1 flex flex-col gap-1.5">
          {entries.map(([name, s]) => (
            <div key={name} className="flex flex-col gap-0.5">
              <span className="text-accent-cyan">{name} <span className="text-[#8b949e]">· {s.horizon} bars after</span></span>
              {s.buy.n + s.buy.open + s.sell.n + s.sell.open === 0 ? (
                <span className="text-[#8b949e]">no markers on these bars</span>
              ) : (
                <>
                  <Side label="BUY"  arrow="▲" color="text-accent-green" s={s.buy}  base={s.base_up} />
                  <Side label="SELL" arrow="▼" color="text-accent-red"   s={s.sell}
                        base={s.base_up == null ? null : 1 - s.base_up} />
                </>
              )}
            </div>
          ))}
          <span className="text-[#8b949e] opacity-70">
            {costBps > 0
              ? `In-sample · net of ${costBps} bps RT · not a backtest`
              : "In-sample · gross (0 bps) · not a backtest"}
          </span>
        </div>
      )}
    </div>
  );
}
