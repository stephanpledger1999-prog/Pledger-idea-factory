"use client";

import { useEffect, useState } from "react";
import { get, send, type Settings } from "@/lib/api";
import { useAction, useData, useOperator } from "@/lib/hooks";
import { Button, Card, ErrorBox, Loading, PageHeader, input } from "@/components/ui";
import { ModesCard } from "@/components/Modes";
import { CreativeDnaCard } from "@/components/Quality";
import { PipelineCard } from "@/components/Critique";
import { LearnedPreferences } from "@/components/Directions";
import { SignInCard } from "@/components/SignIn";
import { SimilarityCard } from "@/components/Similarity";

export default function SettingsPage() {
  const s = useData(() => get<Settings>("/settings"));
  const { operator, setOperators } = useOperator();
  const act = useAction();
  const [ops, setOps] = useState("");
  const [capacity, setCapacity] = useState(10);
  const [ceiling, setCeiling] = useState("200");
  const [profile, setProfile] = useState("");
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    if (!s.data) return;
    setOps(s.data.operators.join(", "));
    setCapacity(s.data.review_capacity_per_week);
    setCeiling(String(Number(s.data.monthly_ceiling_usd)));
    setProfile(s.data.business_profile);
  }, [s.data]);

  const d = s.data;
  if (!d) return s.error ? <ErrorBox error={s.error} /> : <Loading />;

  const save = () =>
    act.run(async () => {
      const next = await send<Settings>("PUT", "/settings", {
        actor: operator,
        operators: ops.split(",").map((x) => x.trim()).filter(Boolean),
        review_capacity_per_week: capacity,
        monthly_ceiling_usd: ceiling,
        business_profile: profile,
      });
      s.setData(next);
      setOperators(next.operators);
      setSaved(true);
      setTimeout(() => setSaved(false), 2500);
    });

  return (
    <div>
      <PageHeader title="Settings" intro="Every change is recorded in the Activity Log with your name." />
      <ErrorBox error={act.error} />
      <div className="grid max-w-4xl gap-4">
        <Card title="People">
          <label className="text-sm text-mute">Who can make changes (comma separated)</label>
          <input value={ops} onChange={(e) => setOps(e.target.value)} className={`${input} mt-1 w-full`} />
          <p className="mt-1 text-xs text-mute">
            The app has no passwords yet: anyone using this computer can pick a name. Sign-in is planned before the app is ever
            reachable from another device.
          </p>
        </Card>
        <Card title="Review and budget">
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label className="text-sm text-mute">Ideas you want to review per week</label>
              <input type="number" min={0} max={500} value={capacity} onChange={(e) => setCapacity(Number(e.target.value))} className={`${input} mt-1 w-28`} />
              <p className="mt-1 text-xs text-mute">Limits what reaches the Review Queue, never what the factory discovers.</p>
            </div>
            <div>
              <label className="text-sm text-mute">Monthly ceiling for paid services ($)</label>
              <input value={ceiling} onChange={(e) => setCeiling(e.target.value)} inputMode="decimal" className={`${input} mt-1 w-28`} />
              <p className="mt-1 text-xs text-mute">Shown on Budgets. Individual budget limits are set there.</p>
            </div>
          </div>
        </Card>
        <Card title="Business profile">
          <p className="mb-2 text-xs text-mute">What the factory is told about the business when it generates ideas.</p>
          <textarea value={profile} onChange={(e) => setProfile(e.target.value)} rows={8} className={`${input} w-full`} />
        </Card>
        <SignInCard />
        <PipelineCard />
        <CreativeDnaCard />
        <Card title="Learned from quick feedback">
          <p className="mb-2 text-xs text-mute">Favorite, Would wear this, Too generic and the other buttons beside results teach future batches. Review or reset them here.</p>
          <LearnedPreferences />
        </Card>
        <ModesCard />
        <SimilarityCard />
        <Card title="Where things live">
          <p className="text-sm text-mute">
            Image store: <code className="text-text">{d.asset_root}</code>
          </p>
        </Card>
        <div className="flex items-center gap-3">
          <Button tone="gold" disabled={!operator || act.busy} onClick={save}>
            Save settings
          </Button>
          {saved && <span className="text-sm text-ok">Saved.</span>}
        </div>
      </div>
    </div>
  );
}
