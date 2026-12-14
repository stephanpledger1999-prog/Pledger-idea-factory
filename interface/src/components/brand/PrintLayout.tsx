"use client";

import Link from "next/link";
import { useState } from "react";
import { send } from "@/lib/api";
import { useAction, useOperator } from "@/lib/hooks";
import type { Member, Workspace } from "@/lib/brandStudio";
import { Badge, Button, Card, ErrorBox } from "@/components/ui";

type Layout = {
  design_id: string;
  layered_doc_id: string;
  print_artwork_id: string;
  mark: { name: string; version: number };
  layers: string[];
  studio_link: string;
  checks: {
    side: string;
    mark_source_sha256: string;
    mark_redrawn: boolean;
    mark_pixels: { unchanged: boolean; compared?: number };
    size_px: number[];
    ppi_at_12in: number;
    print_note: string;
    transparent_share: number;
    semi_transparent_share: number;
  };
};

/** Make a front or back print layout: the art and the official mark as separate layers. */
export function PrintLayoutPanel({
  w,
  piece,
  onClose,
}: {
  w: Workspace;
  piece: Member;
  onClose: () => void;
}) {
  const { operator } = useOperator();
  const { busy, error, run } = useAction();
  const [made, setMade] = useState<Layout[]>([]);
  const make = (side: "front" | "back") =>
    run(async () => {
      const r = await send<Layout>("POST", `/brand-studio/${w.id}/layout`, {
        actor: operator,
        artwork_id: piece.artwork_id,
        side,
      });
      setMade((m) => [...m.filter((x) => x.checks.side !== side), r]);
    });
  return (
    <div data-testid="print-layout">
      <Card title={`Print layout: ${piece.title}`}>
        <p className="text-xs text-muted">
          The front puts the art on top and the official logo below it. The back
          holds the emblem alone, small and high. The logo is placed as its own
          locked layer from the original file and is never redrawn.
        </p>
        <div className="mt-2 flex flex-wrap gap-2">
          <Button disabled={busy} onClick={() => make("front")}>
            Make front print
          </Button>
          <Button disabled={busy} onClick={() => make("back")}>
            Make back print
          </Button>
          <Button onClick={onClose}>Close</Button>
        </div>
        <ErrorBox error={error} />
        {made.map((m) => (
          <div
            key={m.layered_doc_id}
            className="mt-3 space-y-1 rounded border border-line p-2 text-xs"
            data-testid={`layout-${m.checks.side}`}
          >
            <div className="font-semibold capitalize">
              {m.checks.side} print
            </div>
            <div>Layers: {m.layers.join(", ")}</div>
            <div>
              Mark: {m.mark.name} v{m.mark.version}{" "}
              {m.checks.mark_pixels.unchanged ? (
                <Badge tone="ok">pixels unchanged</Badge>
              ) : (
                <Badge tone="bad">pixels changed</Badge>
              )}
            </div>
            <div className="break-all text-muted">
              Source file sha256 {m.checks.mark_source_sha256.slice(0, 16)}…
            </div>
            <div>
              {m.checks.size_px.join(" x ")} px. {m.checks.print_note}
            </div>
            {m.checks.semi_transparent_share > 0.05 && (
              <div className="text-warn">
                {Math.round(m.checks.semi_transparent_share * 100)}% of visible
                pixels are partly see-through (glows). Check how these print.
              </div>
            )}
            <div className="text-muted">
              Not approved for print. Someone has to check it first.
            </div>
            <div className="flex gap-3">
              <Link className="text-gold underline" href={m.studio_link}>
                Open the layers
              </Link>
              <Link
                className="text-gold underline"
                href={`/artwork?id=${m.print_artwork_id}`}
              >
                Open the print file
              </Link>
            </div>
          </div>
        ))}
      </Card>
    </div>
  );
}
