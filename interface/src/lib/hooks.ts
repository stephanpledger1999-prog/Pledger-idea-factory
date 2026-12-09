"use client";

import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";

/** Load data, keep it fresh on an interval, and expose reload/replace. */
export function useData<T>(load: () => Promise<T>, deps: unknown[] = [], refreshMs = 0) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const loadRef = useRef(load);
  loadRef.current = load;

  const reload = useCallback(async () => {
    try {
      const value = await loadRef.current();
      setData(value);
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    setLoading(true);
    void reload();
    if (!refreshMs) return;
    const t = setInterval(() => void reload(), refreshMs);
    return () => clearInterval(t);
  }, deps);

  return { data, error, loading, reload, setData };
}

export interface OperatorCtx {
  operator: string;
  setOperator: (name: string) => void;
  operators: string[];
  setOperators: (names: string[]) => void;
}

export const OperatorContext = createContext<OperatorCtx>({
  operator: "",
  setOperator: () => {},
  operators: [],
  setOperators: () => {},
});

export const useOperator = () => useContext(OperatorContext);

/** Run an action, track busy state and surface its error. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const run = useCallback(async <T,>(fn: () => Promise<T>): Promise<T | undefined> => {
    setBusy(true);
    setError(null);
    try {
      return await fn();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      return undefined;
    } finally {
      setBusy(false);
    }
  }, []);
  return { busy, error, run, setError };
}
