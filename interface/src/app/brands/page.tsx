"use client";

import { Card, NotBuilt, PageHeader } from "@/components/ui";

const STAGES = [
  "Discovery",
  "Concept generation",
  "Automatic categorization",
  "Preliminary evaluation",
  "Identity",
  "Visual",
  "Collections",
  "Commercial research",
  "Feasibility",
  "Strategic development",
  "Human review",
  "Market validation",
  "Launch approval",
  "Active brand",
  "Expansion",
];

export default function Brands() {
  return (
    <div>
      <PageHeader
        title="Brand Incubator"
        intro="Where the factory will discover and develop whole brands that could become their own businesses."
      />
      <NotBuilt
        what="brand discovery, brand profiles, identity systems and the brand portfolio"
        when="brand track BR-1 starts after the Phase 2 release; only the data model exists today"
      />
      <Card title="What this section will hold" className="mt-4">
        <p className="text-sm text-mute">
          Each brand gets its own record with provenance, a lifecycle stage, its identity (logo, type, palette, packaging), its
          collections and a commercial case that separates verified facts from AI estimates. Nothing is registered, bought, filed
          or published without your authorization, and trademark screening is never legal clearance.
        </p>
        <div className="mt-4 flex flex-wrap gap-2">
          {STAGES.map((s, i) => (
            <span key={s} className="rounded border border-line px-2 py-1 text-xs text-mute">
              {i + 1}. {s}
            </span>
          ))}
        </div>
        <p className="mt-3 text-xs text-mute">
          The 15 stages of ADR 0014. A brand can go dormant at any stage before launch and keeps everything.
        </p>
      </Card>
    </div>
  );
}
