import { useState, useMemo } from "react";
import { hasInstance as listHas, sameInstance } from "../lib/indicators";

// ── Static display metadata (param min/max/type hydrated from /api/indicators) ──

const BASE_INDICATORS = [
  { fn: "ema",    label: "EMA" },
  { fn: "sma",    label: "SMA" },
  { fn: "bbands", label: "Bollinger Bands" },
  { fn: "bbp",    label: "Bollinger %B" },
  { fn: "bbw",    label: "Bollinger Bandwidth" },
  { fn: "rsi",    label: "RSI" },
  { fn: "macd",   label: "MACD" },
  { fn: "atr",    label: "ATR" },
  { fn: "stoch",  label: "Stochastic" },
  { fn: "vwap",   label: "VWAP Band" },
  { fn: "mom",    label: "Mom Oscillator" },
  { fn: "sqz",    label: "Squeeze Mom" },
  { fn: "vol",    label: "Volume Profile" },
  { fn: "tma",    label: "Triple MA" },
  { fn: "adx",    label: "ADX / DMI" },
  { fn: "kc",     label: "Keltner Channel" },
  { fn: "mfi",    label: "Money Flow Index" },
  { fn: "obv",    label: "OBV" },
  { fn: "cmf",    label: "Chaikin Money Flow" },
  { fn: "mrd",    label: "Market Regime" },
  { fn: "vdelta", label: "Volume Delta" },
];

// Human labels & defaults for params exposed by /api/indicators.
const PARAM_META = {
  length:     { label: "Period",   default: 20 },
  std:        { label: "Std ×",    default: 2.0 },
  std_mult:   { label: "Std ×",    default: 2.0 },
  scalar:     { label: "ATR ×",    default: 1.5 },
  fast:       { label: "Fast",     default: 12 },
  mid:        { label: "Mid",      default: 7 },
  slow:       { label: "Slow",     default: 26 },
  signal:     { label: "Signal",   default: 9 },
  k:          { label: "K",        default: 14 },
  d:          { label: "D",        default: 3 },
  smooth_k:   { label: "Smooth K", default: 3 },
  period:     { label: "Period",   default: 14 },
  smooth:     { label: "Smooth",   default: 3 },
  cum_period: { label: "Cum Bars", default: 20 },
  sqz_window: { label: "Sqz Win",  default: 50 },
  anchor:     { label: "Anchor",   default: "" },
};

// Per-indicator default overrides where generic PARAM_META differs.
const FN_DEFAULTS = {
  rsi:    { length: 14 },
  atr:    { length: 14 },
  adx:    { length: 14 },
  mfi:    { length: 14 },
  tma:    { fast: 3, mid: 7, slow: 20 },
  obv:    { signal: 21 },
  vwap:   { std_mult: 2, period: 20 },
  vdelta: { cum_period: 20 },
};

const SIGNAL_LABEL = "Signals";

function pillText(ind) {
  if (ind.fn === "sig") return "SIG";
  const vals = Object.values(ind.kwargs ?? {});
  return vals.length ? `${ind.fn.toUpperCase()} ${vals.join("/")}` : ind.fn.toUpperCase();
}

const GROUPS = [
  { key: "ma",         label: "Moving Averages", fns: ["ema", "sma", "tma"] },
  { key: "osc",        label: "Oscillators",     fns: ["rsi", "macd", "stoch", "mom", "sqz", "mfi"] },
  { key: "trend",      label: "Trend & Regime",  fns: ["adx", "mrd"] },
  { key: "volatility", label: "Volatility",      fns: ["atr", "bbands", "bbp", "bbw", "kc"] },
  { key: "volume",     label: "Volume",          fns: ["vwap", "vol", "obv", "cmf", "vdelta"] },
];

function buildParamList(fn, schemaObj) {
  if (!schemaObj) return [];
  const fnDefs = FN_DEFAULTS[fn] ?? {};
  return Object.entries(schemaObj).map(([key, spec]) => {
    const meta = PARAM_META[key] ?? { label: key, default: spec.min ?? 1 };
    const def = fnDefs[key] ?? meta.default;
    if (spec.type === "choice") {
      return { key, label: meta.label, type: "choice", values: spec.values ?? [], default: "" };
    }
    return {
      key,
      label: meta.label,
      type: spec.type === "float" ? "float" : "int",
      min: spec.min ?? (spec.type === "float" ? 0.1 : 1),
      max: spec.max ?? 500,
      default: def,
    };
  });
}

// ── Inline param form ─────────────────────────────────────────────────────────

function ParamEditor({ title, paramList, values, onChange, onSubmit, onCancel, submitLabel }) {
  return (
    <div className="mx-2 my-1 bg-surface-2 border border-surface-3 rounded p-2">
      {title && <p className="text-[10px] font-mono text-accent-cyan mb-1.5">{title}</p>}
      {paramList.map(p => (
        <div key={p.key} className="mb-1.5">
          <label className="text-[9px] text-surface-4 block mb-0.5">{p.label}</label>
          {p.type === "choice" ? (
            <select
              value={values[p.key] ?? ""}
              onChange={e => onChange(p.key, e.target.value)}
              className="w-full bg-surface-1 border border-surface-3 rounded px-1.5 py-0.5 text-[11px] font-mono text-white outline-none focus:border-accent-cyan"
            >
              <option value="">auto</option>
              {p.values.map(v => <option key={v} value={v}>{v}</option>)}
            </select>
          ) : (
            <input
              type="number"
              value={values[p.key] ?? p.default}
              min={p.min}
              max={p.max}
              step={p.type === "float" ? 0.1 : 1}
              onChange={e => onChange(p.key, e.target.value)}
              onKeyDown={e => {
                if (e.key === "Enter") onSubmit();
                if (e.key === "Escape") onCancel();
              }}
              className="w-full bg-surface-1 border border-surface-3 rounded px-1.5 py-0.5 text-[11px] font-mono text-white outline-none focus:border-accent-cyan"
            />
          )}
        </div>
      ))}
      <div className="flex gap-1.5 mt-1.5">
        <button
          onClick={onSubmit}
          className="flex-1 bg-accent-cyan text-surface-0 text-[10px] font-mono font-bold py-0.5 rounded hover:opacity-90"
        >
          {submitLabel}
        </button>
        <button
          onClick={onCancel}
          className="flex-1 bg-surface-3 text-surface-4 text-[10px] font-mono py-0.5 rounded hover:text-white"
        >
          Cancel
        </button>
      </div>
    </div>
  );
}

// ── Accordion section ─────────────────────────────────────────────────────────

function Section({ label, count, isOpen, onToggle, action, children }) {
  return (
    <div className="border-b border-surface-2">
      <div className="flex items-center justify-between px-2 py-2 hover:bg-surface-2 transition-colors group">
        <button onClick={onToggle} className="flex-1 flex items-center gap-1.5 text-left min-w-0">
          <span
            className={`text-[8px] text-surface-4 transition-transform duration-150 inline-block leading-none ${
              isOpen ? "rotate-90" : ""
            }`}
          >
            ▸
          </span>
          <span className="text-[10px] font-mono uppercase tracking-widest text-surface-4 group-hover:text-white transition-colors truncate">
            {label}
          </span>
        </button>
        <div className="flex items-center gap-1 shrink-0">
          {action}
          {count > 0 && (
            <span className="text-[9px] font-mono px-1.5 py-0.5 bg-accent-cyan/10 text-accent-cyan rounded">
              {count}
            </span>
          )}
        </div>
      </div>
      {isOpen && <div className="pb-1">{children}</div>}
    </div>
  );
}

// ── Panel ─────────────────────────────────────────────────────────────────────

export default function IndicatorPanel({
  active, onChange, combos = [], symbol, watchlist = [], quotes = {},
  onSymbolChange, indicatorSchemas = {}, isCustomWatchlist = false,
  onAddSymbol, onRemoveSymbol, onResetWatchlist,
}) {
  const [addingFn, setAddingFn] = useState(null);
  const [addParams, setAddParams] = useState({});
  const [editingIdx, setEditingIdx] = useState(null);
  const [editParams, setEditParams] = useState({});
  const [addingSymbol, setAddingSymbol] = useState(false);
  const [newTicker, setNewTicker] = useState("");
  const [sections, setSections] = useState({
    watchlist:  true,
    active:     true,
    combos:     false,
    ma:         false,
    osc:        false,
    trend:      false,
    volatility: false,
    volume:     false,
  });

  const available = useMemo(
    () => BASE_INDICATORS.map(item => ({
      ...item,
      params: buildParamList(item.fn, indicatorSchemas?.[item.fn]),
    })),
    [indicatorSchemas],
  );

  const toggle = (key) => setSections(prev => ({ ...prev, [key]: !prev[key] }));

  // ── Helpers ─────────────────────────────────────────────────────────────────

  const hasInstance = (ind) => listHas(active, ind);
  const hasAnyOf    = (fn)  => active.some(a => a.fn === fn);
  const isComboActive = (combo) => combo.indicators.every(hasInstance);

  const handleLoadCombo = (combo) => {
    onChange([...active, ...combo.indicators.filter(ci => !hasInstance(ci))]);
  };

  const handleRemoveCombo = (combo) => {
    onChange(active.filter(a => !combo.indicators.some(ci => sameInstance(a, ci))));
  };

  const addInstance = (ind) => {
    if (!hasInstance(ind)) onChange([...active, ind]);
  };

  const cleanParams = (paramList, raw) => {
    const out = {};
    for (const p of paramList) {
      if (p.type === "choice") {
        const val = raw[p.key];
        if (val && p.values.includes(val)) out[p.key] = val;
        continue;
      }
      let v = Number(raw[p.key]);
      if (!Number.isFinite(v) || v < p.min || v > p.max) v = p.default;
      out[p.key] = p.type === "float" ? v : Math.max(p.min, Math.min(p.max, Math.round(v)));
    }
    return out;
  };

  const handleAdd = (indicator) => {
    if (indicator.params.length === 0) {
      addInstance({ fn: indicator.fn, kwargs: {} });
      return;
    }
    if (addingFn === indicator.fn) {
      setAddingFn(null);
      return;
    }
    const defaults = {};
    indicator.params.forEach(p => { defaults[p.key] = p.default; });
    setAddParams(defaults);
    setAddingFn(indicator.fn);
    setEditingIdx(null);
  };

  const handleConfirmAdd = (indicator) => {
    addInstance({ fn: indicator.fn, kwargs: cleanParams(indicator.params, addParams) });
    setAddingFn(null);
    setAddParams({});
  };

  const handleStartEdit = (idx, ind) => {
    const meta = available.find(a => a.fn === ind.fn);
    if (!meta || meta.params.length === 0) return;
    if (editingIdx === idx) {
      setEditingIdx(null);
      return;
    }
    const initial = {};
    meta.params.forEach(p => { initial[p.key] = ind.kwargs?.[p.key] ?? p.default; });
    setEditParams(initial);
    setEditingIdx(idx);
    setAddingFn(null);
  };

  const handleConfirmEdit = (idx, meta) => {
    const updated = { fn: meta.fn, kwargs: cleanParams(meta.params, editParams) };
    const duplicate = active.some((a, i) => i !== idx && sameInstance(a, updated));
    if (!duplicate) {
      onChange(active.map((a, i) => (i === idx ? updated : a)));
    }
    setEditingIdx(null);
    setEditParams({});
  };

  const handleRemoveAt = (index) => {
    if (editingIdx === index) setEditingIdx(null);
    onChange(active.filter((_, i) => i !== index));
  };
  const handleRemoveFn = (fn) => onChange(active.filter(a => a.fn !== fn));

  const submitNewTicker = () => {
    const sym = newTicker.trim().toUpperCase();
    if (sym) onAddSymbol?.(sym);
    setNewTicker("");
    setAddingSymbol(false);
  };

  // ── Render ──────────────────────────────────────────────────────────────────

  return (
    <div className="flex flex-col w-full">

      {/* ── Watchlist ──────────────────────────────────────────────────────── */}
      <Section
        label="Watchlist"
        count={watchlist.length}
        isOpen={sections.watchlist}
        onToggle={() => toggle("watchlist")}
        action={
          <div className="flex items-center gap-1">
            {isCustomWatchlist && onResetWatchlist && (
              <button
                onClick={onResetWatchlist}
                title="Reset watchlist to defaults"
                className="text-[9px] font-mono text-surface-4 hover:text-accent-cyan px-1"
              >
                ↺
              </button>
            )}
            {onAddSymbol && (
              <button
                onClick={() => {
                  setSections(prev => ({ ...prev, watchlist: true }));
                  setAddingSymbol(v => !v);
                }}
                title="Add ticker to watchlist"
                className="text-[11px] font-mono text-surface-4 hover:text-accent-cyan px-1 leading-none"
              >
                +
              </button>
            )}
          </div>
        }
      >
        {addingSymbol && (
          <div className="flex items-center gap-1 px-2 py-1">
            <input
              autoFocus
              value={newTicker}
              onChange={e => setNewTicker(e.target.value.toUpperCase())}
              onKeyDown={e => {
                if (e.key === "Enter") submitNewTicker();
                if (e.key === "Escape") { setAddingSymbol(false); setNewTicker(""); }
              }}
              placeholder="TICKER"
              className="flex-1 min-w-0 bg-surface-2 border border-surface-3 rounded px-1.5 py-0.5 text-[10px] font-mono text-accent-cyan outline-none focus:border-accent-cyan"
            />
            <button
              onClick={submitNewTicker}
              className="text-[10px] font-mono text-accent-cyan hover:text-white px-1"
            >
              Add
            </button>
          </div>
        )}
        {watchlist.map(ticker => {
          const q = quotes[ticker];
          const pctColor = q ? (q.changePct >= 0 ? "text-accent-green" : "text-accent-red") : "";
          return (
            <div
              key={ticker}
              className={`group/wl flex items-center justify-between gap-1 px-3 py-1.5 transition-colors ${
                symbol === ticker
                  ? "text-accent-cyan bg-surface-2"
                  : "text-surface-4 hover:bg-surface-2 hover:text-white"
              }`}
            >
              <button
                onClick={() => onSymbolChange?.(ticker)}
                className="flex-1 flex items-center justify-between gap-2 text-left min-w-0"
              >
                <span className="flex items-center gap-1.5 min-w-0">
                  {symbol === ticker && (
                    <span className="w-1.5 h-1.5 rounded-full bg-accent-cyan shrink-0" />
                  )}
                  <span className="text-[11px] font-mono truncate">{ticker}</span>
                </span>
                {q && (
                  <span className="flex items-center gap-1 text-[10px] font-mono shrink-0">
                    <span className="text-white/80">{q.price.toFixed(q.price >= 1000 ? 0 : 2)}</span>
                    <span className={pctColor}>{q.changePct >= 0 ? "+" : ""}{q.changePct.toFixed(1)}%</span>
                  </span>
                )}
              </button>
              {onRemoveSymbol && watchlist.length > 1 && (
                <button
                  onClick={() => onRemoveSymbol(ticker)}
                  title={`Remove ${ticker}`}
                  className="text-[9px] text-surface-4 hover:text-accent-red opacity-0 group-hover/wl:opacity-100 transition-opacity shrink-0"
                >
                  ✕
                </button>
              )}
            </div>
          );
        })}
      </Section>

      {/* ── Active (click parameterized rows to edit inline) ───────────────── */}
      <Section
        label="Active"
        count={active.length}
        isOpen={sections.active}
        onToggle={() => toggle("active")}
      >
        {active.length === 0 ? (
          <p className="text-[10px] text-surface-4 px-4 py-2">Nothing loaded</p>
        ) : (
          active.map((ind, i) => {
            const meta = ind.fn === "sig" ? { label: SIGNAL_LABEL, params: [] } : available.find(a => a.fn === ind.fn);
            const kwVals = Object.values(ind.kwargs || {});
            const suffix = kwVals.length ? ` · ${kwVals.join(", ")}` : "";
            const editable = meta?.params?.length > 0;
            return (
              <div key={`${ind.fn}-${i}`}>
                <div className="flex items-center justify-between px-4 py-1.5 group/row hover:bg-surface-2 transition-colors">
                  <button
                    onClick={() => editable && handleStartEdit(i, ind)}
                    title={editable ? "Click to edit parameters" : undefined}
                    className={`flex-1 text-left text-[11px] font-mono text-accent-cyan truncate ${
                      editable ? "cursor-pointer hover:underline" : "cursor-default"
                    }`}
                  >
                    {meta?.label || ind.fn.toUpperCase()}
                    {suffix && <span className="text-surface-4">{suffix}</span>}
                  </button>
                  <button
                    onClick={() => handleRemoveAt(i)}
                    title="Remove"
                    className="text-[10px] text-surface-4 hover:text-accent-red opacity-0 group-hover/row:opacity-100 transition-opacity ml-1"
                  >
                    ✕
                  </button>
                </div>
                {editingIdx === i && editable && (
                  <ParamEditor
                    paramList={meta.params}
                    values={editParams}
                    onChange={(k, v) => setEditParams(prev => ({ ...prev, [k]: v }))}
                    onSubmit={() => handleConfirmEdit(i, meta)}
                    onCancel={() => setEditingIdx(null)}
                    submitLabel="Save"
                  />
                )}
              </div>
            );
          })
        )}
      </Section>

      {/* ── Combos ─────────────────────────────────────────────────────────── */}
      <Section
        label="Combos"
        count={combos.filter(c => isComboActive(c)).length}
        isOpen={sections.combos}
        onToggle={() => toggle("combos")}
      >
        <div className="flex flex-col gap-1 px-2 py-1">
          {combos.length === 0 && (
            <p className="text-[10px] text-surface-4 px-2 py-1">No combos loaded</p>
          )}
          {combos.map(combo => {
            const comboOn = isComboActive(combo);
            return (
              <div
                key={combo.name}
                className={`rounded border px-2 py-2 transition-colors ${
                  comboOn ? "bg-surface-2 border-accent-cyan/30" : "border-surface-3"
                }`}
              >
                <div className="flex items-start justify-between gap-1">
                  <div className="min-w-0">
                    <p className={`text-[11px] font-mono truncate ${comboOn ? "text-accent-cyan" : "text-white"}`}>
                      {combo.label}
                    </p>
                    <p className="text-[10px] text-surface-4 mt-0.5">{combo.desc}</p>
                    <p className="text-[9px] text-surface-4 mt-0.5 opacity-70">{combo.tf}</p>
                    <div className="flex flex-wrap gap-1 mt-1.5">
                      {combo.indicators.map((ind, i) => (
                        <span
                          key={i}
                          className={`text-[9px] font-mono px-1 py-0.5 bg-surface-3 rounded ${
                            ind.fn === "sig" ? "text-accent-green" : "text-surface-4"
                          }`}
                        >
                          {pillText(ind)}
                        </span>
                      ))}
                    </div>
                  </div>
                  <button
                    onClick={() => comboOn ? handleRemoveCombo(combo) : handleLoadCombo(combo)}
                    className={`shrink-0 text-[11px] font-mono px-2 py-1 rounded transition-colors mt-0.5 ${
                      comboOn
                        ? "text-accent-red hover:bg-surface-3"
                        : "text-accent-cyan hover:bg-surface-2"
                    }`}
                  >
                    {comboOn ? "✕" : "+"}
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      </Section>

      {/* ── Indicator groups (inline param form under clicked row) ─────────── */}
      {GROUPS.map(group => {
        const groupInds   = available.filter(a => group.fns.includes(a.fn));
        const activeCount = active.filter(a => group.fns.includes(a.fn)).length;
        return (
          <Section
            key={group.key}
            label={group.label}
            count={activeCount}
            isOpen={sections[group.key]}
            onToggle={() => toggle(group.key)}
          >
            {groupInds.map(ind => {
              const on = hasAnyOf(ind.fn);
              const canRemove = on && ind.params.length === 0;
              return (
                <div key={ind.fn}>
                  <div className="flex items-center justify-between px-4 py-1.5 group/item hover:bg-surface-2 transition-colors">
                    <span className={`text-[11px] font-mono ${on ? "text-accent-cyan" : "text-surface-4"}`}>
                      {ind.label}
                    </span>
                    <button
                      onClick={() => canRemove ? handleRemoveFn(ind.fn) : handleAdd(ind)}
                      title={canRemove ? "Remove" : on ? "Add another" : "Add"}
                      className={`text-[10px] font-mono transition-colors ${
                        canRemove
                          ? "text-surface-4 hover:text-accent-red opacity-0 group-hover/item:opacity-100"
                          : "text-surface-4 hover:text-accent-cyan"
                      }`}
                    >
                      {canRemove ? "✕" : "+"}
                    </button>
                  </div>
                  {addingFn === ind.fn && (
                    <ParamEditor
                      title={ind.label}
                      paramList={ind.params}
                      values={addParams}
                      onChange={(k, v) => setAddParams(prev => ({ ...prev, [k]: v }))}
                      onSubmit={() => handleConfirmAdd(ind)}
                      onCancel={() => { setAddingFn(null); setAddParams({}); }}
                      submitLabel="Add"
                    />
                  )}
                </div>
              );
            })}
          </Section>
        );
      })}
    </div>
  );
}
