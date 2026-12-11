import type { GenConfig } from "@/lib/api";

/** The Creative Intelligence Engine's quality modes (ADR 0030), in the order shown. */
export const QUALITY_MODES: { value: NonNullable<GenConfig["quality_mode"]>; label: string; hint: string }[] = [
  { value: "quick", label: "Quick exploration", hint: "Straight to images, no review. Cheapest." },
  { value: "balanced", label: "Balanced creation", hint: "Writes several ideas first, draws the strongest, an art director reviews each." },
  { value: "high_quality", label: "High-quality design", hint: "More ideas to pick from, a review, and one targeted fix for weak pieces." },
  { value: "deep_exploration", label: "Deep creative exploration", hint: "Many ideas plus a round of deliberately different alternatives." },
  { value: "brand_consistent", label: "Brand-consistent", hint: "Stays inside the brand's look; reviewed against the brand and fixed once." },
];
