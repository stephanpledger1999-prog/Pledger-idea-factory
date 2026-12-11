"""Creative intents: what kind of thing a person wants to discover (ADR 0030).

The factory's default is design-first: artwork, graphics, merchandise, apparel,
collections and brands that can be sold. Physical product invention (new tools,
machines, mechanisms) is its own intent and only happens when it is selected.
"""

from __future__ import annotations

INTENTS: dict[str, str] = {
    "standalone_artwork": "Standalone artwork",
    "graphic_design": "Graphic design (marks, emblems, badges, lettering)",
    "merchandise_design": "Merchandise design",
    "apparel_design": "Apparel and headwear design",
    "product_customization": "Product customization",
    "physical_invention": "Physical product invention",
    "brand_development": "Brand development",
    "collection_development": "Collection development",
    "business_opportunity": "Business opportunities",
}

# Output type (generation run) -> intent.
OUTPUT_INTENT: dict[str, str] = {
    "artwork": "standalone_artwork",
    "fan_art": "standalone_artwork",
    "anime": "standalone_artwork",
    "characters": "standalone_artwork",
    "universes": "standalone_artwork",
    "graphic_design": "graphic_design",
    "merch_design": "merchandise_design",
    "product_concepts": "merchandise_design",
    "product_mockups": "merchandise_design",
    "apparel": "apparel_design",
    "headwear": "apparel_design",
    "customization": "product_customization",
    "inventions": "physical_invention",
    "brands": "brand_development",
    "brand_identities": "brand_development",
    "collections": "collection_development",
    "business_opportunities": "business_opportunity",
    "ideas": "merchandise_design",
    "mixed": "merchandise_design",
}

# Idea strategies that invent new physical things or processes: only for the invention
# intent, never in the default rotation.
INVENTION_STRATEGIES = frozenset({"innovative_product", "unconventional_manufacturing"})


def intent_of(output_type: str) -> str:
    return OUTPUT_INTENT.get(output_type, "standalone_artwork")


def allows_invention(output_type: str) -> bool:
    return intent_of(output_type) == "physical_invention"
