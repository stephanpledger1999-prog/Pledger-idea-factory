"use client";

import Link from "next/link";
import { Suspense } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { get } from "@/lib/api";
import { useData } from "@/lib/hooks";
import { ErrorBox, Loading, PageHeader } from "@/components/ui";
import { ShowcaseEditor, ShowcaseList } from "@/components/studio/Showcase";
import type { Showcase } from "@/lib/showcase";

function Existing({ id, saved }: Readonly<{ id: string; saved: boolean }>) {
  const router = useRouter();
  const s = useData(() => get<Showcase>(`/studio/showcases/${id}`), [id]);
  if (s.error) return <ErrorBox error={s.error} />;
  if (!s.data) return <Loading />;
  return <ShowcaseEditor key={id} existing={s.data} initialStep={saved ? 5 : 3} onSaved={(r) => (r.id === id ? s.setData(r) : router.replace(`/showcase?id=${r.id}&saved=1`))} />;
}

function Page() {
  const params = useSearchParams();
  const router = useRouter();
  const id = params.get("id");
  const fresh = params.get("new");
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
      {id ? <Existing id={id} saved={params.get("saved") === "1"} /> : fresh ? <ShowcaseEditor existing={null} onSaved={(r) => router.replace(`/showcase?id=${r.id}&saved=1`)} /> : <ShowcaseList />}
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
