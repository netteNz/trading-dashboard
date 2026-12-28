import { useEffect, useState } from "react";
import { apiFetch } from "../lib/api";

/**
 * Latest cross-sectional rankings & Carry Book (/api/rankings), fetched once on
 * mount and shared with the sidebar panel so it stays visible even on stocks.
 * data is null when no rankings export exists (404).
 */
export function useRankings() {
  const [data,    setData]    = useState(null);
  const [loading, setLoading] = useState(false);
  const [error,   setError]   = useState(null);

  useEffect(() => {
    const ctrl = new AbortController();
    setLoading(true);
    setError(null);

    apiFetch("/api/rankings", { signal: ctrl.signal })
      .then(async res => {
        if (res.status === 404) {
          setData(null);
          return;
        }
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        setData(await res.json());
      })
      .catch(e => {
        if (e.name !== "AbortError") setError(e.message);
      })
      .finally(() => {
        if (!ctrl.signal.aborted) setLoading(false);
      });

    return () => ctrl.abort();
  }, []);

  return { data, loading, error };
}
