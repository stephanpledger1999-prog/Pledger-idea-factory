"use client";

import Link from "next/link";
import { assetUrl, get, type ArtworkPage, type Status } from "@/lib/api";
import { useData } from "@/lib/hooks";
import { useNotify } from "@/lib/notify";
import { NavCount } from "@/components/Notify";
import { Card, PageHeader } from "@/components/ui";

const PLACES: { href: string; title: string; body: string; counters: string[] }[] = [
  { href: "/artwork", title: "Artwork", body: "Every artwork made so far. Open one to edit it, place it on a product or add it to a project.", counters: ["artwork", "artwork_versions"] },
  { href: "/studio", title: "Artwork being edited", body: "Artwork you are changing, with its versions and saved product layouts.", counters: ["studio"] },
  { href: "/ideas", title: "Ideas", body: "Product, collection and business ideas, with their scores and plans.", counters: ["ideas"] },
  { href: "/review", title: "Ideas to review", body: "Developed ideas waiting for your yes or no.", counters: ["review"] },
  { href: "/brands", title: "Brands", body: "Brand concepts the factory is developing.", counters: ["brands"] },
  { href: "/universes", title: "Universes", body: "Original worlds and characters.", counters: ["universes"] },
  { href: "/topics", title: "Art topics", body: "Topics the artwork explores.", counters: ["topics"] },
  { href: "/themes", title: "Categories", body: "How ideas are grouped.", counters: ["themes"] },
  { href: "/graph", title: "Idea map", body: "How ideas relate to each other.", counters: [] },
  { href: "/benchmark", title: "Design benchmark", body: "Old prompts against the new creative engine: judge pairs blind, then see the numbers.", counters: [] },
];

/** The Library: everything made so far, in one place to start from. */
export default function LibraryPage() {
  const { summary } = useNotify();
  const status = useData(() => get<Status>("/status"), [], 30000);
  const art = useData(() => get<ArtworkPage>("/artwork", { limit: 8 }), []);
  const s = status.data;
  const counts: Record<string, string> = s
    ? { "/ideas": `${s.ideas_active} ideas`, "/review": `${s.review_waiting} waiting`, "/themes": `${s.themes_active} categories` }
    : {};
  return (
    <div>
      <PageHeader title="Library" intro="Everything made so far. New things show a gold count until you open them." />
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3" data-testid="library-places">
        {PLACES.map((p) => (
          <Link key={p.href} href={p.href} className="rounded-lg border border-line bg-panel p-4 transition hover:border-gold/60">
            <div className="flex items-center font-semibold text-gold-hi">
              {p.title}
              <NavCount n={p.counters.reduce((sum, k) => sum + (summary?.counters[k] ?? 0), 0)} />
              {counts[p.href] && <span className="ml-auto text-xs font-normal text-mute">{counts[p.href]}</span>}
            </div>
            <p className="mt-1 text-sm text-mute">{p.body}</p>
          </Link>
        ))}
      </div>
      {art.data && art.data.items.length > 0 && (
        <Card title="Newest artwork" className="mt-6" right={<Link href="/artwork" className="text-xs text-gold hover:underline">All artwork</Link>}>
          <div className="grid grid-cols-4 gap-2 md:grid-cols-8">
            {art.data.items.map((a) => (
              <Link key={a.id} href={`/artwork?id=${a.id}`} title={a.title} className="overflow-hidden rounded border border-line hover:border-gold/60">
                <img src={assetUrl(a.thumbnail_asset_id ?? a.master_asset_id)} alt={a.title} loading="lazy" className="art-surface aspect-square w-full object-cover" />
              </Link>
            ))}
          </div>
        </Card>
      )}
    </div>
  );
}
