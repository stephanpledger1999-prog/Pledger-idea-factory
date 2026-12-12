"use client";

import { useState } from "react";
import { useAction, useData, useOperator } from "@/lib/hooks";
import { Badge, Button, Card, ErrorBox, PageHeader, when } from "@/components/ui";
import { StyleStudio } from "@/components/StyleStudio";
import { EMPTY_BLEND, archivePreset, asBlend, listPresets, type Blend } from "@/lib/visualStyles";

/** The Visual Style Studio on its own (ADR 0034): browse the library, try blends, keep presets. */
export default function StylesPage() {
  const { operator } = useOperator();
  const [blend, setBlend] = useState<Blend>(EMPTY_BLEND);
  const presets = useData(listPresets, []);
  const act = useAction();
  return (
    <div className="space-y-4">
      <PageHeader
        title="Visual styles"
        intro="Every style, medium, tattoo style, texture and colour treatment the artist knows. Pick several to blend them into one look, then save the mix as a preset. Presets and chosen styles can be used from Create, saved directions and the Studio."
      />
      <Card title="Try a blend">
        <StyleStudio value={blend} onChange={setBlend} startOpen testId="styles-page" title="Styles" />
      </Card>
      <Card title="Saved presets" right={<span className="text-xs text-mute">{(presets.data ?? []).length}</span>}>
        <ErrorBox error={presets.error ?? act.error} />
        {(presets.data ?? []).length === 0 ? (
          <p className="text-sm text-mute">No presets yet. Choose styles above and press “Save as preset”.</p>
        ) : (
          <ul className="divide-y divide-line text-sm" data-testid="preset-list">
            {(presets.data ?? []).map((p) => (
              <li key={p.id} className="flex flex-wrap items-center gap-2 py-2">
                <span className="font-medium text-text">{p.name}</span>
                {p.origin === "dna" && <Badge tone="gold">from Artwork DNA</Badge>}
                <span className="text-xs text-mute">{p.short}</span>
                <span className="text-[11px] text-mute">
                  rev {p.revision} · {p.updated_by} · {when(p.updated_at)}
                </span>
                <span className="ml-auto flex gap-2">
                  <Button small onClick={() => setBlend(asBlend(p.blend))}>
                    Open
                  </Button>
                  <Button small tone="ghost" disabled={!operator || act.busy} onClick={() => void act.run(async () => (await archivePreset(p.id, operator), presets.reload()))}>
                    Archive
                  </Button>
                </span>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}
