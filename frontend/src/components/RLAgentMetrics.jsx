/**
 * Quant Research & Carry Book Panel (collapsible right sidebar).
 * Supports both schema_version >= 2 cross-sectional Carry Book exports
 * (via /api/rankings + /api/signals/<symbol>) and legacy v1 single-stock PPO exports.
 */

function fmtSignedPct(w, decimals = 1) {
  if (typeof w !== "number" || !Number.isFinite(w)) return "—";
  return `${w >= 0 ? "+" : ""}${(w * 100).toFixed(decimals)}%`;
}

function fmtNum(v, decimals = 2) {
  if (typeof v !== "number" || !Number.isFinite(v)) return "—";
  return v.toFixed(decimals);
}

function fmtMark(px) {
  if (typeof px !== "number" || !Number.isFinite(px)) return null;
  if (px >= 1000) return px.toFixed(1);
  if (px >= 1) return px.toFixed(px >= 100 ? 2 : 3);
  return px.toFixed(4);
}

function fmtBps(f1h) {
  if (typeof f1h !== "number" || !Number.isFinite(f1h)) return null;
  const bp = f1h * 1e4;
  return `${bp >= 0 ? "+" : ""}${bp.toFixed(2)}bp/h`;
}

function LegButton({ row, isActive, onSelect }) {
  const isHedge = row.side === "HEDGE" || (row.symbol === "BTC-USD" && Math.abs(row.target_weight ?? 0) > 1e-6 && row.side !== "LONG" && row.side !== "SHORT");
  const isLong = !isHedge && (row.side === "LONG" || (row.target_weight ?? 0) > 0);
  const glyph = isHedge ? "◆" : isLong ? "▲" : "▼";
  const glyphColor = isHedge ? "text-accent-cyan" : isLong ? "text-accent-green" : "text-accent-red";
  const markStr = fmtMark(row.hl_mark_px);
  const fundStr = fmtBps(row.hl_funding_1h);

  return (
    <button
      type="button"
      onClick={() => onSelect?.(row.symbol)}
      aria-pressed={isActive}
      className={`w-full text-left px-2 py-1.5 rounded border transition-colors ${
        isActive
          ? "bg-surface-3 border-accent-cyan/70 text-white"
          : "bg-surface-2/60 border-transparent hover:bg-surface-2 hover:border-surface-4 text-white/90"
      }`}
    >
      <div className="flex items-center justify-between gap-2 text-[11px] font-mono">
        <span className="flex items-center gap-1.5 min-w-0 truncate">
          <span className={glyphColor} aria-hidden="true">{glyph}</span>
          <span className="font-bold truncate">{row.symbol}</span>
        </span>
        <span className={`font-bold shrink-0 tabular-nums ${glyphColor}`}>
          {fmtSignedPct(row.target_weight, 1)}
        </span>
      </div>
      {(markStr || fundStr) && (
        <div className="mt-0.5 pl-4 flex items-center justify-between gap-2 text-[9px] font-mono text-muted tabular-nums">
          <span>{markStr ? `$${markStr}` : "—"}</span>
          <span>{fundStr ?? ""}</span>
        </div>
      )}
    </button>
  );
}

export default function RLAgentMetrics({
  metrics,
  rankings,
  activeSymbol,
  onSelectSymbol,
  rlEnabled = false,
  onEnableRl,
  isCollapsed,
  onToggleCollapse,
}) {
  if (!metrics && !rankings) {
    return null;
  }

  const isV2 = Boolean(rankings || (metrics && (metrics.schema_version ?? 1) >= 2));
  const prodReady = Boolean(rankings?.production_ready ?? metrics?.production_ready ?? false);

  if (!isV2 && metrics) {
    const { ensemble_metrics = {}, leaderboard_aggregate = {} } = metrics;
    const pnl = ensemble_metrics.simulated_return_pct || 0;
    const maxDD = ensemble_metrics.simulated_max_dd_pct || 0;
    const tradeCount = ensemble_metrics.simulated_trade_count || 0;
    const avgSharpe = leaderboard_aggregate.avg_sharpe || 0;
    const modelCount = leaderboard_aggregate.model_count || 0;
    const pnlColor = pnl >= 0 ? "text-accent-green" : "text-accent-red";
    const pnlBg = pnl >= 0 ? "bg-green-500/10 border-green-500/40" : "bg-red-500/10 border-red-500/40";

    return (
      <aside
        aria-label="RL Agent Metrics"
        className={`transition-all duration-300 ease-in-out ${
          isCollapsed ? "w-10" : "w-72"
        } h-full bg-surface-1 border-l border-surface-3 flex flex-col overflow-hidden shrink-0`}
      >
        <div className="px-2.5 py-2 bg-surface-2 border-b border-surface-3 flex items-center justify-between gap-2">
          {!isCollapsed && (
            <h2 className="text-[10px] font-bold uppercase tracking-wider text-muted">
              RL P&amp;L
            </h2>
          )}
          <button
            type="button"
            onClick={() => onToggleCollapse()}
            aria-expanded={!isCollapsed}
            aria-label={isCollapsed ? "Expand RL P&L panel" : "Collapse RL P&L panel"}
            className="p-1 hover:bg-surface-3 rounded transition-colors text-muted hover:text-white text-xs leading-none"
          >
            {isCollapsed ? "←" : "→"}
          </button>
        </div>

        {!isCollapsed && (
          <div className="flex-1 overflow-y-auto p-3 space-y-3">
            <div className={`${pnlBg} border rounded-lg p-3`}>
              <div className="text-[9px] text-muted uppercase font-bold tracking-wider mb-1">
                Simulated P&amp;L
              </div>
              <div className={`text-2xl font-bold font-mono tabular-nums ${pnlColor}`}>
                {pnl >= 0 ? "+" : ""}{pnl.toFixed(2)}%
              </div>
              <div className="text-[10px] text-muted mt-1 tabular-nums">
                Final: ${(ensemble_metrics.simulated_final_balance || 0).toLocaleString("en-US", {
                  maximumFractionDigits: 0,
                })}
              </div>
            </div>

            <div className="bg-surface-2 rounded-lg p-3 space-y-2 border border-surface-3">
              <h3 className="text-[9px] text-muted uppercase font-bold tracking-wider">Risk</h3>
              <div className="flex justify-between items-center text-[10px]">
                <span className="text-muted">Max Drawdown</span>
                <span className="font-mono font-bold text-accent-orange tabular-nums">{maxDD.toFixed(2)}%</span>
              </div>
              <div className="flex justify-between items-center text-[10px]">
                <span className="text-muted">Trade Count</span>
                <span className="font-mono font-bold text-white tabular-nums">{tradeCount}</span>
              </div>
            </div>

            <div className="bg-surface-2 rounded-lg p-3 space-y-2 border border-surface-3">
              <h3 className="text-[9px] text-muted uppercase font-bold tracking-wider">Leaderboard</h3>
              <div className="flex justify-between items-center text-[10px]">
                <span className="text-muted">Avg Sharpe</span>
                <span className="font-mono font-bold text-accent-cyan tabular-nums">{avgSharpe.toFixed(2)}</span>
              </div>
              <div className="flex justify-between items-center text-[10px]">
                <span className="text-muted">Models</span>
                <span className="font-mono font-bold text-accent-cyan tabular-nums">{modelCount}</span>
              </div>
            </div>

            {metrics.last_updated_utc && (
              <div className="text-[9px] text-muted text-center tabular-nums">
                {new Date(metrics.last_updated_utc).toLocaleTimeString()}
              </div>
            )}
          </div>
        )}
      </aside>
    );
  }

  const rm = rankings?.research_metrics ?? metrics?.research_metrics ?? {};
  const trialName = rankings?.trial_name || rm.trial_name || rankings?.exp_id || metrics?.exp_id || "carry";
  const venue = (rankings?.venue || rm.venue || "").toUpperCase();
  const asOfDate = rankings?.as_of_utc ? String(rankings.as_of_utc).slice(0, 10) : "—";
  const volScale = typeof rankings?.vol_scale === "number" ? `${rankings.vol_scale.toFixed(2)}x` : "—";
  const grossLev = typeof rankings?.gross_leverage === "number" ? `${rankings.gross_leverage.toFixed(2)}x` : "—";

  const allRows = Array.isArray(rankings?.rankings) ? rankings.rankings : [];
  const activeRows = allRows.filter(
    r => Math.abs(r.target_weight ?? 0) > 1e-6 || (r.action ?? 0) !== 0
  );
  const hedgeRows = activeRows.filter(
    r => r.side === "HEDGE" || (r.symbol === "BTC-USD" && Math.abs(r.target_weight ?? 0) > 1e-6 && r.side !== "LONG" && r.side !== "SHORT")
  );
  const hedgeSet = new Set(hedgeRows.map(r => r.symbol));
  const longRows = activeRows
    .filter(r => !hedgeSet.has(r.symbol) && (r.side === "LONG" || (r.target_weight ?? 0) > 0))
    .sort((a, b) => (b.target_weight ?? 0) - (a.target_weight ?? 0));
  const shortRows = activeRows
    .filter(r => !hedgeSet.has(r.symbol) && (r.side === "SHORT" || (r.target_weight ?? 0) < 0))
    .sort((a, b) => (a.target_weight ?? 0) - (b.target_weight ?? 0));

  const latestSig = metrics?.signals?.length ? metrics.signals[metrics.signals.length - 1] : null;
  let sigLabel = "● FLAT";
  let sigColor = "text-muted";
  if (latestSig) {
    if (latestSig.reason === "beta_hedge_overlay" && latestSig.action !== 0) {
      sigLabel = "◆ HEDGE";
      sigColor = "text-accent-cyan";
    } else if (latestSig.action === 1) {
      sigLabel = "▲ LONG";
      sigColor = "text-accent-green";
    } else if (latestSig.action === -1) {
      sigLabel = "▼ SHORT";
      sigColor = "text-accent-red";
    }
  }

  return (
    <aside
      aria-label="Quant Research and Carry Book"
      className={`transition-all duration-300 ease-in-out ${
        isCollapsed ? "w-10" : "w-72"
      } h-full bg-surface-1 border-l border-surface-3 flex flex-col overflow-hidden shrink-0`}
    >
      {/* Header */}
      <div className="px-2.5 py-2 bg-surface-2 border-b border-surface-3 flex items-center justify-between gap-2 shrink-0">
        {!isCollapsed && (
          <div className="flex items-center gap-1.5 min-w-0">
            <h2 className="text-[10px] font-bold uppercase tracking-wider text-white truncate">
              Carry Book
            </h2>
            {!prodReady && (
              <span className="px-1.5 py-0.5 text-[8px] font-bold uppercase tracking-wider rounded bg-amber-500/15 border border-amber-500/40 text-accent-yellow shrink-0">
                Research Only
              </span>
            )}
          </div>
        )}
        <button
          type="button"
          onClick={() => onToggleCollapse()}
          aria-expanded={!isCollapsed}
          aria-label={isCollapsed ? "Expand Carry Book panel" : "Collapse Carry Book panel"}
          className="p-1 hover:bg-surface-3 rounded transition-colors text-muted hover:text-white text-xs leading-none shrink-0"
        >
          {isCollapsed ? "←" : "→"}
        </button>
      </div>

      {!isCollapsed && (
        <div className="flex-1 overflow-y-auto p-2.5 space-y-3">
          {/* Research & Book Summary Card */}
          <div className="bg-surface-2 border border-surface-3 rounded-lg p-2.5 space-y-2">
            <div className="flex items-center justify-between gap-2">
              <span className="text-[10px] font-mono text-accent-cyan truncate" title={trialName}>
                {trialName}
              </span>
              {venue && (
                <span className="text-[8px] font-bold uppercase tracking-wider px-1.5 py-0.5 rounded bg-surface-3 text-muted shrink-0">
                  {venue}
                </span>
              )}
            </div>

            <div className="grid grid-cols-3 gap-1.5 pt-1 border-t border-surface-3">
              <div>
                <div className="text-[8px] uppercase text-muted">Net SR</div>
                <div className="text-[11px] font-bold font-mono text-accent-green tabular-nums">
                  {fmtNum(rm.net_sharpe, 2)}
                </div>
              </div>
              <div>
                <div className="text-[8px] uppercase text-muted">Max DD</div>
                <div className="text-[11px] font-bold font-mono text-accent-orange tabular-nums">
                  {typeof rm.max_drawdown === "number" ? `${(rm.max_drawdown * 100).toFixed(1)}%` : "—"}
                </div>
              </div>
              <div>
                <div className="text-[8px] uppercase text-muted">DSR</div>
                <div className="text-[11px] font-bold font-mono text-accent-cyan tabular-nums">
                  {fmtNum(rm.dsr, 3)}
                </div>
              </div>
              <div>
                <div className="text-[8px] uppercase text-muted">Mean IC</div>
                <div className="text-[11px] font-bold font-mono text-white tabular-nums">
                  {typeof rm.mean_ic === "number" ? `${rm.mean_ic >= 0 ? "+" : ""}${rm.mean_ic.toFixed(4)}` : "—"}
                </div>
              </div>
              <div>
                <div className="text-[8px] uppercase text-muted">BTC Beta</div>
                <div className="text-[11px] font-bold font-mono text-white tabular-nums">
                  {typeof rm.btc_beta === "number" ? `${rm.btc_beta >= 0 ? "+" : ""}${rm.btc_beta.toFixed(4)}` : "—"}
                </div>
              </div>
              <div>
                <div className="text-[8px] uppercase text-muted">Vol Scale</div>
                <div className="text-[11px] font-bold font-mono text-white tabular-nums">
                  {volScale}
                </div>
              </div>
            </div>

            <div className="flex items-center justify-between text-[9px] font-mono text-muted pt-1 border-t border-surface-3 tabular-nums">
              <span>Gross {grossLev}</span>
              <span>As-of {asOfDate}</span>
            </div>
          </div>

          {/* Active Symbol Strip */}
          <div className="bg-surface-2 border border-surface-3 rounded-lg p-2.5">
            <div className="flex items-center justify-between gap-2 mb-1">
              <span className="text-[10px] font-bold text-white font-mono">{activeSymbol}</span>
              {latestSig && (
                <span className={`text-[10px] font-bold font-mono ${sigColor}`}>
                  {sigLabel} {typeof latestSig.target_weight === "number" ? fmtSignedPct(latestSig.target_weight, 1) : ""}
                </span>
              )}
            </div>
            {latestSig ? (
              <div className="flex items-center justify-between gap-2 text-[9px] font-mono text-muted tabular-nums">
                <span>
                  Rank {typeof latestSig.rank_pct === "number" ? `${Math.round(latestSig.rank_pct * 100)}%` : "—"}
                </span>
                {!rlEnabled && onEnableRl && (
                  <button
                    type="button"
                    onClick={onEnableRl}
                    className="px-1.5 py-0.5 rounded bg-accent-cyan/15 border border-accent-cyan/50 text-accent-cyan hover:bg-accent-cyan/25 transition-colors text-[9px] font-bold"
                  >
                    Show 1D Markers
                  </button>
                )}
              </div>
            ) : (
              <p className="text-[9px] text-muted leading-snug">
                No signal export for {activeSymbol}. Select a Carry Book leg below.
              </p>
            )}
          </div>

          {/* Clickable Carry Book */}
          {hedgeRows.length > 0 && (
            <div className="space-y-1">
              <h3 className="text-[9px] font-bold uppercase tracking-wider text-muted px-0.5">
                BTC Hedge
              </h3>
              <div className="space-y-1">
                {hedgeRows.map(r => (
                  <LegButton
                    key={r.symbol}
                    row={r}
                    isActive={r.symbol === activeSymbol}
                    onSelect={onSelectSymbol}
                  />
                ))}
              </div>
            </div>
          )}

          {longRows.length > 0 && (
            <div className="space-y-1">
              <h3 className="text-[9px] font-bold uppercase tracking-wider text-muted px-0.5">
                Longs ({longRows.length})
              </h3>
              <div className="space-y-1">
                {longRows.map(r => (
                  <LegButton
                    key={r.symbol}
                    row={r}
                    isActive={r.symbol === activeSymbol}
                    onSelect={onSelectSymbol}
                  />
                ))}
              </div>
            </div>
          )}

          {shortRows.length > 0 && (
            <div className="space-y-1">
              <h3 className="text-[9px] font-bold uppercase tracking-wider text-muted px-0.5">
                Shorts ({shortRows.length})
              </h3>
              <div className="space-y-1">
                {shortRows.map(r => (
                  <LegButton
                    key={r.symbol}
                    row={r}
                    isActive={r.symbol === activeSymbol}
                    onSelect={onSelectSymbol}
                  />
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </aside>
  );
}
