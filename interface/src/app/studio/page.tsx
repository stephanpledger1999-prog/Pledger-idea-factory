"use client";

import Link from "next/link";
import { Suspense } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { Loading, PageHeader, cx } from "@/components/ui";
import { DesignList, DesignWorkspace } from "@/components/studio/Workspace";
import { IdeaVisuals } from "@/components/studio/IdeaVisuals";

function Studio() {
  const params = useSearchParams();
  const router = useRouter();
  const design = params.get("design");
  const artwork = params.get("artwork");
  const step = params.get("step");
  const layout = params.get("layout");
  const layered = params.get("layered");
  const project = params.get("project");
  // Old links (?asset=, notification batches) open the idea visuals review.
  const tab = params.get("tab") ?? (params.get("asset") || params.get("notification") ? "visuals" : "designs");
  return (
    <div>
      <PageHeader
        title="Edit artwork"
        intro="Change part of an artwork, try versions and compare them, then place it on a product and save the layout. The original artwork is never changed."
        actions={
          <div className="flex items-center gap-1 self-center text-sm">
            {(
              [
                ["designs", "Artwork being edited"],
                ["visuals", "Pictures of ideas"],
              ] as const
            ).map(([k, name]) => (
              <Link
                key={k}
                href={k === "designs" ? "/studio" : "/studio?tab=visuals"}
                className={cx("rounded-md border px-3 py-1.5", tab === k ? "border-gold text-gold" : "border-line text-mute hover:text-gold")}
              >
                {name}
              </Link>
            ))}
            <Link href="/showcase" className="rounded-md border border-line px-3 py-1.5 text-mute hover:text-gold" data-testid="studio-showcase">
              Front + Back showcase
            </Link>
          </div>
        }
      />
      {project && (
        <Link href={`/projects?id=${project}`} className="mb-3 inline-block text-sm text-gold hover:underline" data-testid="back-to-project">
          ← Back to the project
        </Link>
      )}
      {tab === "visuals" ? (
        <IdeaVisuals />
      ) : design ? (
        <DesignWorkspace key={`${design}-${step ?? ""}-${layout ?? ""}-${layered ?? ""}`} id={design} initialStep={step} initialLayout={layout} initialLayered={layered} />
      ) : (
        <DesignList initialArtwork={artwork} onOpen={(id) => {
            // Opened from an artwork's "Edit artwork" / "Place on product": go straight there,
            // without leaving the in-between page in the history.
            const to = `/studio?design=${id}${step ? `&step=${step}` : ""}${project ? `&project=${project}` : ""}`;
            if (artwork) router.replace(to);
            else router.push(to);
          }} />
      )}
    </div>
  );
}

export default function StudioPage() {
  return (
    <Suspense fallback={<Loading />}>
      <Studio />
    </Suspense>
  );
}
