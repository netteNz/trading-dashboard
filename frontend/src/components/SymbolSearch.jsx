import { useState, useRef, useEffect, forwardRef, useImperativeHandle } from "react";
import { apiFetch } from "../lib/api";

// `popular` is the active market's watchlist (from /api/markets or localStorage).
const SymbolSearch = forwardRef(function SymbolSearch({ value, onChange, popular = [] }, ref) {
  const [query,     setQuery]     = useState(value || "");
  const [open,      setOpen]      = useState(false);
  const [results,   setResults]   = useState(popular.map(s => ({ symbol: s, name: "" })));
  const [searching, setSearching] = useState(false);
  const [activeIdx, setActiveIdx] = useState(-1);
  const inputRef    = useRef(null);
  const debounceRef = useRef(null);

  useImperativeHandle(ref, () => ({
    focus() {
      inputRef.current?.focus();
      inputRef.current?.select();
    },
  }));

  const search = async (q) => {
    if (!q) {
      setResults(popular.map(s => ({ symbol: s, name: "" })));
      setSearching(false);
      return;
    }
    setSearching(true);
    try {
      const res  = await apiFetch(`/api/search?q=${encodeURIComponent(q)}`);
      const data = res.ok ? await res.json() : [];
      const apiSymbols = new Set(data.map(r => r.symbol));
      const popularHits = popular
        .filter(s => s.includes(q.toUpperCase()) && !apiSymbols.has(s))
        .map(s => ({ symbol: s, name: "" }));
      setResults([...data, ...popularHits]);
    } catch {
      setResults(
        popular
          .filter(s => s.includes(q.toUpperCase()))
          .map(s => ({ symbol: s, name: "" }))
      );
    } finally {
      setSearching(false);
    }
  };

  const handleChange = (e) => {
    const q = e.target.value.toUpperCase();
    setQuery(q);
    setOpen(true);
    clearTimeout(debounceRef.current);
    debounceRef.current = setTimeout(() => search(q), 350);
  };

  const handleFocus = () => {
    setOpen(true);
    if (!query) search("");
  };

  const select = (sym) => {
    setQuery(sym);
    setOpen(false);
    setActiveIdx(-1);
    onChange(sym);
  };

  const shown = results.slice(0, 10);

  const handleKeyDown = (e) => {
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setOpen(true);
      setActiveIdx(i => (shown.length ? (i + 1) % shown.length : -1));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setOpen(true);
      setActiveIdx(i => (shown.length ? (i <= 0 ? shown.length - 1 : i - 1) : -1));
    } else if (e.key === "Enter") {
      if (open && activeIdx >= 0 && shown[activeIdx]) {
        select(shown[activeIdx].symbol);
      } else if (query.trim()) {
        select(query.trim().toUpperCase());
      }
    } else if (e.key === "Escape") {
      setOpen(false);
      setActiveIdx(-1);
      inputRef.current?.blur();
    }
  };

  // Reset highlight whenever result list changes.
  useEffect(() => { setActiveIdx(-1); }, [results]);

  // Keep input in sync when parent changes symbol externally
  useEffect(() => { setQuery(value || ""); }, [value]);

  // Market switch / watchlist change: show updated list on next open.
  useEffect(() => { setResults(popular.map(s => ({ symbol: s, name: "" }))); }, [popular]);

  return (
    <div className="relative">
      <div className="flex items-center gap-2 bg-surface-2 border border-surface-3 rounded px-3 py-1.5 focus-within:border-accent-cyan transition-colors">
        <span className="text-surface-4 text-xs">$</span>
        <input
          ref={inputRef}
          value={query}
          onChange={handleChange}
          onFocus={handleFocus}
          onBlur={() => setTimeout(() => setOpen(false), 150)}
          onKeyDown={handleKeyDown}
          placeholder="SYMBOL (/)"
          className="bg-transparent text-accent-cyan text-sm font-mono outline-none w-28 placeholder:text-surface-4"
        />
        {searching && (
          <span className="w-3 h-3 border border-accent-cyan border-t-transparent rounded-full animate-spin shrink-0" />
        )}
      </div>

      {open && shown.length > 0 && (
        <div className="absolute top-full mt-1 left-0 z-50 bg-surface-1 border border-surface-3 rounded shadow-xl min-w-[180px]">
          {shown.map((r, idx) => (
            <button
              key={r.symbol}
              onMouseDown={() => select(r.symbol)}
              onMouseEnter={() => setActiveIdx(idx)}
              className={`w-full text-left px-3 py-1.5 flex items-center justify-between gap-3 transition-colors ${
                idx === activeIdx ? "bg-surface-2 text-white" : "hover:bg-surface-2"
              }`}
            >
              <span className="text-xs font-mono text-accent-cyan">{r.symbol}</span>
              {r.name && (
                <span className="text-[10px] font-mono text-surface-4 truncate max-w-[100px]">{r.name}</span>
              )}
            </button>
          ))}
        </div>
      )}
    </div>
  );
});

export default SymbolSearch;
