import { useState, useEffect } from "react";
import { apiFetch } from "../lib/api";

const POLL_MS = 60_000;

export function useQuotes(symbols) {
  const [quotes, setQuotes] = useState({});
  const key = (symbols ?? []).join(",");

  useEffect(() => {
    if (!key) return;
    let active = true;
    let ctrl = null;

    const load = async () => {
      if (document.visibilityState === "hidden") return;
      if (ctrl) ctrl.abort();
      ctrl = new AbortController();
      try {
        const res = await apiFetch(`/api/quotes?symbols=${encodeURIComponent(key)}`, { signal: ctrl.signal });
        if (!res.ok) return;
        const json = await res.json();
        if (active && json?.quotes) {
          setQuotes(prev => ({ ...prev, ...json.quotes }));
        }
      } catch (e) {
        if (e.name !== "AbortError") console.warn("[quotes] fetch failed:", e);
      }
    };

    load();
    const id = setInterval(load, POLL_MS);
    return () => {
      active = false;
      clearInterval(id);
      if (ctrl) ctrl.abort();
    };
  }, [key]);

  return quotes;
}
