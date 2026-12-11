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
  // Old links (?asset=, notification batches) open the idea visuals review.
  const tab = params.get("tab") ?? (params.get("asset") || params.get("notification") ? "visuals" : "designs");
  return (
    <div>
      <PageHeader
        title="Creative Studio"
        intro="Direct and refine artwork: references with roles, Keep / Change / Avoid, a preview of every instruction, versions you can compare and branch from, a lead design, and product layouts kept apart from the art."
        actions={
          <div className="flex items-center gap-1 self-center text-sm">
            {(
              [
                ["designs", "Design workspace"],
                ["visuals", "Idea visuals"],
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
          </div>
        }
      />
      {tab === "visuals" ? (
        <IdeaVisuals />
      ) : design ? (
        <DesignWorkspace id={design} />
      ) : (
        <DesignList initialArtwork={artwork} onOpen={(id) => router.push(`/studio?design=${id}`)} />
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
