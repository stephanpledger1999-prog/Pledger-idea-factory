"use client";

import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState, type ReactNode } from "react";
import { get, send, SIGNED_OUT_EVENT, type Activity, type AuthStatus, type Status } from "@/lib/api";
import { SignInScreen } from "./SignIn";
import { ActivityContext, ActivityDot } from "./Activity";
import { OperatorContext } from "@/lib/hooks";
import { NotifyProvider, useNotify } from "@/lib/notify";
import { Bell, NavCount, Toasts } from "./Notify";
import { cx } from "./ui";
import { ALERT_COUNTERS, SECTIONS, SETTINGS, sectionOf, tabActive, type NavSection, type NavTab } from "@/lib/nav";

function useCount(keys: string[] | undefined): { n: number; alert: boolean } {
  const { summary } = useNotify();
  if (!keys || !summary) return { n: 0, alert: false };
  const alerts = keys.filter((k) => ALERT_COUNTERS.has(k)).reduce((sum, k) => sum + (summary.counters[k] ?? 0), 0);
  const n = keys.reduce((sum, k) => sum + (summary.counters[k] ?? 0), 0);
  return { n, alert: alerts > 0 };
}

function SectionCount({ section }: { section: NavSection }) {
  const { summary } = useNotify();
  const c = useCount(section.counters);
  if (section.key === "notifications") return <NavCount n={summary?.unread_notifications} />;
  return <NavCount n={c.n} tone={c.alert ? "bad" : "gold"} />;
}

function TabCount({ tab }: { tab: NavTab }) {
  const c = useCount(tab.counters);
  return <NavCount n={c.n} tone={c.alert ? "bad" : "gold"} />;
}

const MODE_STYLE: Record<string, string> = {
  running: "border-ok/50 text-ok",
  paused: "border-warn/60 text-warn",
  stopped: "border-bad/60 text-bad",
  emergency: "border-bad bg-bad/20 text-bad",
};

export default function Shell({ children }: { children: ReactNode }) {
  const path = usePathname();
  const [operator, setOperatorState] = useState("");
  const [auth, setAuth] = useState<AuthStatus | null>(null);
  const [operators, setOperators] = useState<string[]>([]);
  const [status, setStatus] = useState<Status | null>(null);
  const [offline, setOffline] = useState<string | null>(null);
  const [menuOpen, setMenuOpen] = useState(false);
  const [activity, setActivity] = useState<Activity | null>(null);
  const [activityError, setActivityError] = useState<string | null>(null);
  const [activityAt, setActivityAt] = useState<string | null>(null);
  // Until the first answer arrives, age the dot from page load so a hung request turns red.
  const [mountedAt] = useState(() => new Date().toISOString());

  useEffect(() => setMenuOpen(false), [path]);

  useEffect(() => {
    setOperatorState(localStorage.getItem("factory.operator") ?? "");
  }, []);

  // Sign-in: ask once, and again whenever the app answers 401 (the session ended).
  useEffect(() => {
    const check = () => {
      void get<AuthStatus>("/auth/status")
        .then(setAuth)
        .catch(() => {});
    };
    check();
    window.addEventListener(SIGNED_OUT_EVENT, check);
    return () => window.removeEventListener(SIGNED_OUT_EVENT, check);
  }, []);
  const signedIn = auth?.operator ?? null;
  // From another device (phone access) the app refuses everything until sign-in is on.
  const remoteRefused = !!auth?.remote && !auth.enabled;
  const locked = (!!auth?.enabled && !signedIn) || remoteRefused;

  useEffect(() => {
    if (locked) return;
    const load = () =>
      get<Status>("/status")
        .then((s) => {
          setStatus(s);
          setOperators(s.operators);
          setOffline(null);
        })
        .catch((e: Error) => setOffline(e.message));
    void load();
    const t = setInterval(load, 10000);
    return () => clearInterval(t);
  }, [path, locked]);

  useEffect(() => {
    if (locked) return;
    let alive = true;
    let inflightSince = 0; // ms; 0 = no request in flight
    let newestAccepted = 0; // ms the newest accepted request was sent
    const load = () => {
      const sent = Date.now();
      // Don't overlap polls (a slow factory would otherwise discard every answer), but
      // don't wait forever on a request that hangs either.
      if (inflightSince && sent - inflightSince < 30000) return;
      inflightSince = sent;
      const settle = () => {
        if (inflightSince === sent) inflightSince = 0;
      };
      get<Activity>("/activity")
        .then((a) => {
          settle();
          // Never let an older answer replace a newer one. Its age counts from when it
          // was asked, so a slow reply can't look freshly checked.
          if (!alive || sent < newestAccepted) return;
          newestAccepted = sent;
          setActivity(a);
          setActivityError(null);
          setActivityAt(new Date(sent).toISOString());
        })
        .catch((e: Error) => {
          settle();
          if (alive && sent >= newestAccepted) setActivityError(e.message);
        });
    };
    load();
    const t = setInterval(load, 5000);
    return () => {
      alive = false;
      clearInterval(t);
    };
  }, [locked]);
  const feed = { activity, error: activityError, checkedAt: activityAt ?? mountedAt };

  const setOperator = (name: string) => {
    localStorage.setItem("factory.operator", name);
    setOperatorState(name);
  };
  const signOut = () =>
    void send<AuthStatus>("POST", "/auth/logout", {})
      .then(setAuth)
      .catch(() => {});

  if (remoteRefused)
    return (
      <main className="signin" data-testid="remote-needs-sign-in">
        <h1>Sign-in needed</h1>
        <p>
          The Idea Factory only opens on other devices once sign-in is on. On the factory computer, open
          Settings and set a passphrase, then reload this page.
        </p>
      </main>
    );
  if (locked && auth) return <SignInScreen auth={auth} onSignedIn={setAuth} />;
  const acting = signedIn ?? operator;

  return (
    <OperatorContext.Provider value={{ operator: acting, setOperator, operators, setOperators, auth, setAuth }}>
      <NotifyProvider enabled={!locked}>
      <ActivityContext.Provider value={feed}>
      <div className="flex min-h-screen">
        {menuOpen && (
          <button
            type="button"
            aria-label="Close menu"
            onClick={() => setMenuOpen(false)}
            className="fixed inset-0 z-30 bg-ink/70 md:hidden"
          />
        )}
        <aside
          className={cx(
            "fixed inset-y-0 left-0 z-40 flex h-dvh w-64 shrink-0 flex-col border-r border-line bg-coal transition-transform",
            "md:sticky md:top-0 md:h-screen md:w-60 md:translate-x-0",
            menuOpen ? "translate-x-0" : "-translate-x-full",
          )}
        >
          <div className="px-5 pb-4 pt-6">
            <div className="gold-text text-lg font-bold tracking-[0.2em]">PLEDGER</div>
            <div className="text-[11px] uppercase tracking-[0.3em] text-mute">Idea Factory</div>
          </div>
          <div className="px-5 pb-4">
            <ActivityDot {...feed} />
          </div>
          <div className="gold-rule mx-4 opacity-50" />
          <Suspense fallback={<NavList path={path} status={status} kindParam={null} />}>
            <NavWithParams path={path} status={status} />
          </Suspense>
          <div className="border-t border-line p-4 text-xs">
            {signedIn ? (
              <div className="flex items-center justify-between gap-2">
                <span className="text-mute">
                  Signed in as <span className="text-text">{signedIn}</span>
                </span>
                <button type="button" onClick={signOut} className="text-gold hover:text-gold-hi">
                  Sign out
                </button>
              </div>
            ) : (
              <>
                <label className="mb-1 block text-mute">Who is using the app?</label>
                <select
                  value={operator}
                  onChange={(e) => setOperator(e.target.value)}
                  className="w-full rounded-md border border-line bg-ink px-2 py-1.5 text-sm text-text"
                >
                  <option value="">Choose…</option>
                  {operators.map((o) => (
                    <option key={o}>{o}</option>
                  ))}
                </select>
              </>
            )}
            {status && (
              <div className="mt-3 flex items-center justify-between text-mute">
                <span className={cx("rounded border px-1.5 py-0.5 text-[11px] uppercase", MODE_STYLE[status.mode])}>
                  {status.mode}
                </span>
                <span>{status.environment}</span>
              </div>
            )}
          </div>
        </aside>
        <main className="min-w-0 flex-1 px-4 pb-6 md:px-8 md:py-6">
          <div className="sticky top-0 z-20 -mx-4 mb-4 border-b border-line bg-coal/95 px-4 py-3 backdrop-blur md:hidden">
            <div className="flex items-center justify-between">
            <button
              type="button"
              onClick={() => setMenuOpen(true)}
              aria-label="Open menu"
              className="rounded-md border border-line px-3 py-1.5 text-sm text-gold"
            >
              ☰ Menu
            </button>
            <div className="gold-text text-sm font-bold tracking-[0.2em]">PLEDGER</div>
            <Bell />
            </div>
            <div className="mt-2">
              <ActivityDot {...feed} compact />
            </div>
          </div>
          <div className="mb-3 hidden items-center justify-end gap-3 md:flex">
            <Bell />
          </div>
          {offline && (
            <div className="mb-4 rounded-md border border-bad/50 bg-bad/10 px-3 py-2 text-sm text-bad">
              The factory is not answering: {offline}
            </div>
          )}
          {status && status.mode !== "running" && (
            <div className="mb-4 rounded-md border border-warn/50 bg-warn/10 px-3 py-2 text-sm text-warn">
              The factory is <strong>{status.mode}</strong> ({status.mode_reason}, by {status.mode_changed_by}). Nothing new is
              made until someone resumes it in{" "}
              <Link href="/control" className="underline">
                Settings, Factory controls
              </Link>
              .
            </div>
          )}
          {!acting && operators.length > 0 && (
            <div className="mb-4 rounded-md border border-gold/40 bg-gold/5 px-3 py-2 text-sm text-gold">
              Choose who you are at the bottom of the menu. Every change is recorded under that name.
            </div>
          )}
          <Suspense fallback={null}>
            <SectionTabsWithParams path={path} status={status} />
          </Suspense>
          {children}
        </main>
      </div>
      <Toasts />
      </ActivityContext.Provider>
      </NotifyProvider>
    </OperatorContext.Provider>
  );
}

function NavWithParams({ path, status }: { path: string; status: Status | null }) {
  return <NavList path={path} status={status} kindParam={useSearchParams().get("kind")} />;
}

function NavItem({ section, active, extra }: { section: NavSection; active: boolean; extra?: ReactNode }) {
  return (
    <Link
      href={section.href}
      title={section.hint}
      data-testid={`nav-${section.key}`}
      aria-current={active ? "page" : undefined}
      className={cx(
        "flex items-center rounded-md px-3 py-2 text-[15px] transition",
        active ? "bg-gold/10 text-gold-hi" : "text-text/85 hover:bg-panel hover:text-gold",
      )}
    >
      <span>{section.label}</span>
      <SectionCount section={section} />
      {extra}
    </Link>
  );
}

function NavList({ path, status }: { path: string; status: Status | null; kindParam: string | null }) {
  const current = sectionOf(path);
  return (
    <nav className="flex flex-1 flex-col overflow-y-auto px-3 py-4" aria-label="Main">
      <div className="space-y-1">
        {SECTIONS.map((s) => (
          <NavItem
            key={s.key}
            section={s}
            active={current?.key === s.key}
            extra={
              s.key === "library" && status && status.review_waiting > 0 ? (
                <span className="ml-1.5 rounded-full border border-gold/50 px-1.5 text-[10px] text-gold" title="Ideas waiting for your decision">
                  {status.review_waiting} to review
                </span>
              ) : undefined
            }
          />
        ))}
      </div>
      <div className="mt-auto pt-4">
        <NavItem section={SETTINGS} active={current?.key === "settings"} />
      </div>
    </nav>
  );
}

function SectionTabsWithParams({ path, status }: { path: string; status: Status | null }) {
  return <SectionTabs path={path} status={status} kind={useSearchParams().get("kind")} />;
}

/** The current place's own pages, as tabs above the page. */
function SectionTabs({ path, status, kind }: { path: string; status: Status | null; kind: string | null }) {
  const section = sectionOf(path);
  if (!section?.tabs) return null;
  return (
    <nav className="mb-4 flex gap-1 overflow-x-auto [scrollbar-width:none] border-b border-line pb-2 text-sm" aria-label={`${section.label} pages`} data-testid="section-tabs">
      {section.tabs.map((t) => {
        const active = tabActive(t, path, kind);
        return (
          <Link
            key={t.href}
            href={t.href}
            aria-current={active ? "page" : undefined}
            className={cx("shrink-0 whitespace-nowrap rounded-md px-2.5 py-1 transition", active ? "bg-gold/10 text-gold-hi" : "text-mute hover:text-gold")}
          >
            {t.label}
            <TabCount tab={t} />
            {t.href === "/review" && status && status.review_waiting > 0 && <span className="ml-1 text-[10px] text-gold">({status.review_waiting} waiting)</span>}
          </Link>
        );
      })}
    </nav>
  );
}
