"use client";

import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { get, send, type S } from "./api";
import { useOperator } from "./hooks";

export type Summary = S["Summary"];
export type Notification = S["Notification"];
export type NotificationPage = S["NotificationPage"];
export type Preferences = S["Preferences"];
export type Follow = S["Follow"];
export type ItemRef = { type: string; id: string };

export interface NotifyCtx {
  summary: Summary | null;
  live: boolean;
  prefs: Preferences | null;
  setPrefs: (p: Preferences) => void;
  /** Mark items read (opened) or unread, for the person using the app. */
  mark: (items: ItemRef[], read?: boolean, section?: string) => Promise<void>;
  refresh: () => void;
  toasts: Notification[];
  dismiss: (id: number) => void;
}

const Ctx = createContext<NotifyCtx>({
  summary: null,
  live: false,
  prefs: null,
  setPrefs: () => {},
  mark: async () => {},
  refresh: () => {},
  toasts: [],
  dismiss: () => {},
});

export const useNotify = () => useContext(Ctx);

/** A short chime made in the browser (no sound file), for important alerts only. */
function chime() {
  try {
    const AC = window.AudioContext ?? (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
    const ac = new AC();
    const o = ac.createOscillator();
    const g = ac.createGain();
    o.frequency.value = 880;
    g.gain.setValueAtTime(0.08, ac.currentTime);
    g.gain.exponentialRampToValueAtTime(0.0001, ac.currentTime + 0.4);
    o.connect(g).connect(ac.destination);
    o.start();
    o.stop(ac.currentTime + 0.4);
  } catch {
    /* sound is optional */
  }
}

export function NotifyProvider({ children, enabled }: { children: ReactNode; enabled: boolean }) {
  const { operator } = useOperator();
  const [summary, setSummary] = useState<Summary | null>(null);
  const [live, setLive] = useState(false);
  const [prefs, setPrefs] = useState<Preferences | null>(null);
  const [toasts, setToasts] = useState<Notification[]>([]);
  // The revision (updated_at) of each alert already announced in this window, so a
  // reconnect doesn't repeat it but a new event in the same group does alert again.
  const shown = useRef<Map<number, number> | null>(null);
  const since = useRef(0);
  const prefsRef = useRef<Preferences | null>(null);
  prefsRef.current = prefs;

  const accept = useCallback((s: Summary) => {
    setSummary(s);
    const p = prefsRef.current;
    if (shown.current === null) {
      // First answer: what is already there is not "arriving now". Older alerts that
      // move into the top five later (as others are read) are not new either, so only
      // alerts updated after this moment can pop up.
      shown.current = new Map(s.alerts.map((a) => [a.id, Date.parse(a.updated_at)]));
      since.current = Date.parse(s.changed) || 0;
      return;
    }
    const seen = shown.current;
    const fresh = s.alerts.filter((a) => {
      const at = Date.parse(a.updated_at);
      return at > since.current && at > (seen.get(a.id) ?? 0);
    });
    fresh.forEach((a) => seen.set(a.id, Date.parse(a.updated_at)));
    // "Pop-ups for important alerts" off: they stay in the bell and the center only.
    if (!fresh.length || (p && !p.critical_alerts)) return;
    setToasts((t) => [...fresh, ...t].slice(0, 4));
    if (p?.sound) chime();
    if (p?.desktop && typeof Notification !== "undefined" && Notification.permission === "granted") {
      for (const a of fresh) {
        try {
          const n = new Notification(a.title, { body: a.description, tag: `factory-${a.id}` });
          n.onclick = () => {
            window.focus();
            window.location.href = a.link;
          };
        } catch {
          /* desktop notifications are optional */
        }
      }
    }
  }, []);

  const refresh = useCallback(() => {
    if (!enabled || !operator) return;
    void get<Summary>("/notifications/summary", { operator })
      .then(accept)
      .catch(() => {});
  }, [enabled, operator, accept]);

  useEffect(() => {
    setSummary(null);
    shown.current = null;
    if (!enabled || !operator) return;
    // Retry until the preferences load: live updates start only after they do.
    let alive = true;
    let timer: ReturnType<typeof setTimeout> | null = null;
    const load = (wait: number) => {
      void get<Preferences>("/notifications/preferences", { operator })
        .then((p) => {
          if (alive) setPrefs(p);
        })
        .catch(() => {
          if (alive) timer = setTimeout(() => load(Math.min(wait * 2, 60000)), wait);
        });
    };
    load(2000);
    return () => {
      alive = false;
      if (timer) clearTimeout(timer);
    };
  }, [enabled, operator]);

  // Live updates: one Server-Sent Events stream; polling when it is off or unavailable.
  useEffect(() => {
    if (!enabled || !operator || !prefs) return;
    let es: EventSource | null = null;
    let poll: ReturnType<typeof setInterval> | null = null;
    const startPolling = (ms: number) => {
      if (poll) return;
      refresh();
      poll = setInterval(refresh, ms);
    };
    if (prefs.realtime && typeof EventSource !== "undefined") {
      es = new EventSource(`/api/notifications/stream?operator=${encodeURIComponent(operator)}`);
      es.addEventListener("summary", (e) => {
        setLive(true);
        if (poll) {
          clearInterval(poll);
          poll = null;
        }
        try {
          accept(JSON.parse((e as MessageEvent).data) as Summary);
        } catch {
          /* ignore a malformed event */
        }
      });
      es.onerror = () => {
        setLive(false);
        // The browser reconnects by itself; poll meanwhile so nothing is missed.
        startPolling(15000);
      };
    } else {
      setLive(false);
      startPolling(60000);
    }
    return () => {
      es?.close();
      if (poll) clearInterval(poll);
    };
  }, [enabled, operator, prefs?.realtime, accept, refresh, prefs]);

  const mark = useCallback(
    async (items: ItemRef[], read = true, section?: string) => {
      if (!operator || !items.length) return;
      const s = await send<Summary>("POST", "/notifications/seen", { actor: operator, items, read, section });
      setSummary(s);
    },
    [operator],
  );

  const dismiss = useCallback((id: number) => setToasts((t) => t.filter((x) => x.id !== id)), []);

  return (
    <Ctx.Provider value={{ summary, live, prefs, setPrefs, mark, refresh, toasts, dismiss }}>{children}</Ctx.Provider>
  );
}

/** Keys ("type:id") of the items new for this person in a section, or in one project or
 *  brand; follows the live counters. */
export function useUnread(section: string, scope?: { project?: string; brand?: string }): Set<string> {
  const { summary } = useNotify();
  const { operator } = useOperator();
  const [ids, setIds] = useState<Set<string>>(new Set());
  const count = scope?.project
    ? (summary?.projects[scope.project] ?? 0)
    : scope?.brand
      ? (summary?.brands[scope.brand] ?? 0)
      : (summary?.counters[section] ?? 0);
  useEffect(() => {
    if (!operator) return;
    if (!summary || count === 0) {
      setIds(new Set());
      return;
    }
    let alive = true;
    void get<S["UnreadItems"]>("/notifications/unread", { section: scope ? "" : section, operator, project: scope?.project, brand: scope?.brand })
      .then((r) => {
        if (alive) setIds(new Set(r.items.map((i) => `${i.type}:${i.id}`)));
      })
      .catch(() => {});
    return () => {
      alive = false;
    };
  }, [section, scope?.project, scope?.brand, operator, count, summary?.changed]);
  return ids;
}

/** Mark one item read once it is actually open on screen. */
export function useMarkOpened(type: string, id: string | null | undefined) {
  const { mark } = useNotify();
  const { operator } = useOperator();
  useEffect(() => {
    if (!id || !operator) return;
    void mark([{ type, id }]).catch(() => {});
  }, [type, id, operator, mark]);
}

/** The item ids a notification stands for (to show just that batch), or null. */
export function useBatchIds(notification: string | null): Set<string> | null {
  const { operator } = useOperator();
  const { summary } = useNotify();
  const changed = summary?.changed;
  const [ids, setIds] = useState<Set<string> | null>(null);
  useEffect(() => {
    if (!notification || !operator) {
      setIds(null);
      return;
    }
    void get<S["Batch"]>(`/notifications/${notification}/items`, { operator })
      .then((b) => setIds(new Set(b.items.map((i) => i.id))))
      .catch(() => setIds(new Set()));
    // Refetch when the factory changes: the batch may have grown since the link was opened.
  }, [notification, operator, changed]);
  return ids;
}
