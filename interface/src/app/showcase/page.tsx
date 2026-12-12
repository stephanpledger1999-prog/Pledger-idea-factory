"use client";

import Link from "next/link";
import { Suspense } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { get } from "@/lib/api";
import { useData } from "@/lib/hooks";
import { ErrorBox, Loading, PageHeader } from "@/components/ui";
import { ShowcaseEditor, ShowcaseList, type ShowcaseStart } from "@/components/studio/Showcase";
import type { ArtPick, ShirtColor, Showcase, Side } from "@/lib/showcase";
import type { ArtworkDetail } from "@/lib/api";

function Existing({ id, saved }: Readonly<{ id: string; saved: boolean }>) {
  const router = useRouter();
  const s = useData(() => get<Showcase>(`/studio/showcases/${id}`), [id]);
  if (s.error) return <ErrorBox error={s.error} />;
  // While another showcase loads, the previous one's data is still held: wait for this one.
  if (s.data?.id !== id) return <Loading />;
  return <ShowcaseEditor key={s.data.id} existing={s.data} initialStep={saved ? 5 : 3} onSaved={(r) => (r.id === id ? s.setData(r) : router.replace(`/showcase?id=${r.id}&saved=1`))} />;
}

/** A new showcase with one artwork already on the front or back (from the Studio). */
function WithArt({ artwork, side, onSaved }: Readonly<{ artwork: string; side: Side; onSaved: (s: Showcase) => void }>) {
  const a = useData(() => get<ArtworkDetail>(`/artwork/${artwork}`), [artwork]);
  if (a.error) return <ErrorBox error={a.error} />;
  if (!a.data) return <Loading />;
  const pick: ArtPick = { artwork_id: a.data.id, title: a.data.title, image: a.data.master_asset_id, thumbnail: a.data.thumbnail_asset_id ?? a.data.master_asset_id, width: a.data.width, height: a.data.height };
  return <ShowcaseEditor existing={null} initialArt={{ side, pick }} onSaved={onSaved} />;
}

const toPick = (a: ArtworkDetail): ArtPick => ({ artwork_id: a.id, title: a.title, image: a.master_asset_id, thumbnail: a.thumbnail_asset_id ?? a.master_asset_id, width: a.width, height: a.height });

/** A try-on from a result's "Try on a shirt": front emblem, back print and the slogan. */
function TryOn({ front, back, start, project, onSaved }: Readonly<{ front: string | null; back: string | null; start: Omit<ShowcaseStart, "front" | "back">; project: string | null; onSaved: (s: Showcase) => void }>) {
  const f = useData(() => (front ? get<ArtworkDetail>(`/artwork/${front}`) : Promise.resolve(null)), [front]);
  const b = useData(() => (back ? get<ArtworkDetail>(`/artwork/${back}`) : Promise.resolve(null)), [back]);
  if (f.error || b.error) return <ErrorBox error={f.error ?? b.error} />;
  if ((front && !f.data) || (back && !b.data)) return <Loading />;
  const set: ShowcaseStart = { ...start, front: f.data ? toPick(f.data) : undefined, back: b.data ? toPick(b.data) : undefined };
  return <ShowcaseEditor existing={null} initialSet={set} projectId={project} onSaved={onSaved} />;
}

const SHIRT_COLORS: ShirtColor[] = ["washed_black", "charcoal", "gray"];

function Page() {
  const params = useSearchParams();
  const router = useRouter();
  const id = params.get("id");
  const fresh = params.get("new");
  const artwork = params.get("artwork");
  const side: Side = params.get("side") === "front" ? "front" : "back";
  const front = params.get("front");
  const back = params.get("back");
  const color = params.get("color") as ShirtColor | null;
  const tryOn: Omit<ShowcaseStart, "front" | "back"> = {
    headline: params.get("headline") ?? undefined,
    headlineSide: params.get("headline_side") === "front" ? "front" : params.get("headline_side") === "back" ? "back" : undefined,
    headlineLayout: params.get("headline_layout") === "behind" ? "behind" : undefined,
    color: color && SHIRT_COLORS.includes(color) ? color : undefined,
    name: params.get("name") ?? undefined,
    frontPlacement: params.get("front_placement") ?? undefined,
    backPlacement: params.get("back_placement") ?? undefined,
  };
  const project = params.get("project");
  const saved = (r: Showcase) => router.replace(`/showcase?id=${r.id}&saved=1`);
  return (
    <div>
      <PageHeader
        title="Front + Back showcase"
        intro="Choose a shirt, put artwork on the front and the back, adjust each side, preview it as a realistic product picture, then save the layouts, print files and picture."
      />
      {(id || fresh) && (
        <Link href="/showcase" className="mb-3 inline-block text-sm text-gold hover:underline">
          ← All showcases
        </Link>
      )}
      {id ? <Existing id={id} saved={params.get("saved") === "1"} /> : fresh && (front || back) ? <TryOn front={front} back={back} start={tryOn} project={project} onSaved={saved} /> : fresh && artwork ? <WithArt artwork={artwork} side={side} onSaved={(r) => router.replace(`/showcase?id=${r.id}&saved=1`)} /> : fresh ? <ShowcaseEditor existing={null} onSaved={(r) => router.replace(`/showcase?id=${r.id}&saved=1`)} /> : <ShowcaseList />}
    </div>
  );
}

export default function ShowcasePage() {
  return (
    <Suspense fallback={<Loading />}>
      <Page />
    </Suspense>
  );
}
