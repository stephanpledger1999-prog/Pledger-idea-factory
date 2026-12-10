"use client";

import { useState, type FormEvent } from "react";
import { send, type AuthStatus } from "@/lib/api";
import { useAction, useOperator } from "@/lib/hooks";
import { Badge, Button, Card, ErrorBox, input } from "@/components/ui";

const MIN = 10;

/** Full-screen sign-in, shown instead of the app while sign-in is on and nobody is signed in. */
export function SignInScreen({ auth, onSignedIn }: { auth: AuthStatus; onSignedIn: (a: AuthStatus) => void }) {
  const [name, setName] = useState(auth.with_passphrase[0] ?? "");
  const [passphrase, setPassphrase] = useState("");
  const act = useAction();
  const submit = (e: FormEvent) => {
    e.preventDefault();
    void act.run(async () => {
      const a = await send<AuthStatus>("POST", "/auth/login", { operator: name, passphrase });
      setPassphrase("");
      onSignedIn(a);
    });
  };
  return (
    <div className="flex min-h-screen items-center justify-center p-6">
      <form onSubmit={submit} className="w-full max-w-sm space-y-4 rounded-lg border border-line bg-panel p-6">
        <div>
          <div className="gold-text text-lg font-bold tracking-[0.2em]">PLEDGER</div>
          <div className="text-[11px] uppercase tracking-[0.3em] text-mute">Idea Factory</div>
        </div>
        <p className="text-sm text-mute">Sign in to use the command center.</p>
        <label className="block text-sm">
          <span className="mb-1 block text-mute">Who are you?</span>
          <select value={name} onChange={(e) => setName(e.target.value)} className={`${input} w-full`}>
            {auth.with_passphrase.map((o) => (
              <option key={o}>{o}</option>
            ))}
          </select>
        </label>
        <label className="block text-sm">
          <span className="mb-1 block text-mute">Passphrase</span>
          <input
            type="password"
            autoComplete="current-password"
            value={passphrase}
            onChange={(e) => setPassphrase(e.target.value)}
            className={`${input} w-full`}
            autoFocus
          />
        </label>
        <ErrorBox error={act.error} />
        <Button type="submit" tone="gold" disabled={act.busy || !name || !passphrase}>
          Sign in
        </Button>
        <p className="text-[11px] text-mute">
          Locked out? On the PC, run <code>signin-reset --operator NAME</code> from the factory folder.
        </p>
      </form>
    </div>
  );
}

function NewPassphrase({
  label,
  needCurrent,
  onSubmit,
  busy,
}: {
  label: string;
  needCurrent: boolean;
  onSubmit: (next: string, current: string) => Promise<boolean>;
  busy: boolean;
}) {
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [again, setAgain] = useState("");
  const mismatch = again !== "" && next !== again;
  const ok = next.length >= MIN && next === again && (!needCurrent || current !== "");
  return (
    <form
      className="space-y-2"
      onSubmit={(e) => {
        e.preventDefault();
        void onSubmit(next, current).then((done) => {
          if (!done) return;
          setCurrent("");
          setNext("");
          setAgain("");
        });
      }}
    >
      {needCurrent && (
        <input type="password" autoComplete="current-password" placeholder="Current passphrase" value={current} onChange={(e) => setCurrent(e.target.value)} className={`${input} w-full`} />
      )}
      <input type="password" autoComplete="new-password" placeholder={`New passphrase (at least ${MIN} characters)`} value={next} onChange={(e) => setNext(e.target.value)} className={`${input} w-full`} />
      <input type="password" autoComplete="new-password" placeholder="Type it again" value={again} onChange={(e) => setAgain(e.target.value)} className={`${input} w-full`} />
      {mismatch && <p className="text-xs text-bad">The two don&apos;t match.</p>}
      <Button type="submit" tone="gold" small disabled={busy || !ok}>
        {label}
      </Button>
    </form>
  );
}

/** Settings card: turn sign-in on, change or remove your passphrase, set one for someone else. */
export function SignInCard() {
  const { operator, operators, auth, setAuth } = useOperator();
  const act = useAction();
  const [removeWith, setRemoveWith] = useState("");
  if (!auth) return null;
  const mine = operator && auth.with_passphrase.includes(operator);
  const others = operators.filter((o) => o !== operator && !auth.with_passphrase.includes(o));
  const post = (path: string, body: object) =>
    act.run(async () => setAuth(await send<AuthStatus>("POST", path, { actor: operator, ...body })));

  return (
    <Card title="Sign-in" right={<Badge tone={auth.enabled ? "ok" : "warn"}>{auth.enabled ? "on" : "off"}</Badge>}>
      <div className="space-y-4 text-sm">
        <p className="text-mute">
          {auth.enabled
            ? `Everyone needs a passphrase to use the app. Set for: ${auth.with_passphrase.join(", ")}.`
            : "Off: anyone who can open the app on this computer can use it. Setting your passphrase turns sign-in on for everyone."}{" "}
          Passphrases stay on this computer (stored only as a one-way hash), and a sign-in lasts 30 days.
        </p>
        <ErrorBox error={act.error} />
        {!operator ? (
          <p className="text-mute">Choose who you are at the bottom of the menu first.</p>
        ) : (
          <>
            <div>
              <div className="mb-1 font-medium">{mine ? "Change your passphrase" : "Set your passphrase"}</div>
              <NewPassphrase
                label={mine ? "Change passphrase" : auth.enabled ? "Set passphrase" : "Set passphrase and turn sign-in on"}
                needCurrent={!!mine}
                busy={act.busy}
                onSubmit={(next, current) => post("/auth/passphrase", { operator, passphrase: next, current: current || null })}
              />
            </div>
            {auth.enabled &&
              others.map((o) => (
                <div key={o}>
                  <div className="mb-1 font-medium">Set a first passphrase for {o}</div>
                  <p className="mb-2 text-xs text-mute">Tell {o} what it is; they can change it once they sign in.</p>
                  <NewPassphrase label={`Set for ${o}`} needCurrent={false} busy={act.busy} onSubmit={(next) => post("/auth/passphrase", { operator: o, passphrase: next })} />
                </div>
              ))}
            {mine && (
              <div className="space-y-2 border-t border-line pt-3">
                <Button small disabled={act.busy} onClick={() => void post("/auth/sign-out-everywhere", {})}>
                  Sign out everywhere
                </Button>
                <form
                  className="flex flex-wrap items-center gap-2"
                  onSubmit={(e) => {
                    e.preventDefault();
                    void post("/auth/remove", { current: removeWith }).then((done) => done && setRemoveWith(""));
                  }}
                >
                  <input type="password" autoComplete="current-password" placeholder="Current passphrase" value={removeWith} onChange={(e) => setRemoveWith(e.target.value)} className={input} />
                  <Button type="submit" small disabled={act.busy || !removeWith}>
                    Remove my passphrase
                  </Button>
                </form>
                <p className="text-xs text-mute">Sign-in turns off when nobody has a passphrase left.</p>
              </div>
            )}
          </>
        )}
      </div>
    </Card>
  );
}
