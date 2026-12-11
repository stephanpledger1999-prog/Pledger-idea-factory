"""Generation strategies: independent directions for raw discovery (ADR 0018).

Each strategy changes what the generator is asked to invent, not only the topic. The
original strategy (`gift_product`) produced personalized gift objects; the others push
toward artwork-led products, premium design, apparel construction, collections, brands,
new manufacturing uses and new commercial models. Strategies are configuration: new ones
can be added without a migration once their facet value exists.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Strategy:
    name: str
    label: str
    guidance: str
    # Facet value recorded on ideas (when it differs from the name).
    facet: str | None = None

    @property
    def facet_value(self) -> str:
        return self.facet or self.name


STRATEGIES: dict[str, Strategy] = {
    s.name: s
    for s in [
        Strategy(
            "gift_product",
            "Personalized gift products",
            "Personalized products and gifts. Avoid the pattern 'a niche group + a "
            "personalized object + a matching second object'; one excellent object beats a set.",
        ),
        Strategy(
            "artistic_composition",
            "Original artistic compositions",
            "Products whose value is an original piece of art: a striking composition, "
            "illustration or graphic that people buy because it is beautiful or moving, "
            "not because it carries their name. Describe the artwork itself concretely: "
            "subject, style, composition, palette, mood.",
        ),
        Strategy(
            "signature_product",
            "Signature product designs",
            "A signature design a shop could become known for: a distinctive form, "
            "pattern, material combination or detail that is recognisable at a glance and "
            "is not personalized.",
        ),
        Strategy(
            "premium_luxury",
            "Premium and luxury products",
            "Premium and luxury pieces: exceptional materials, craftsmanship, finishing, "
            "packaging and presentation, limited editions, prices over $200. Explain what "
            "justifies the price.",
        ),
        Strategy(
            "apparel_graphic",
            "Original clothing graphics",
            "Original graphics for apparel and headwear (tees, oversized tees, hoodies, "
            "jackets, hats, socks, bags): describe the artwork, its placement (front, back, "
            "sleeve, hat panel, all-over) and the decoration method (screen print, DTF, "
            "embroidery, patches, heat transfer).",
        ),
        Strategy(
            "garment_design",
            "Original garment construction",
            "Original garments, not graphics on blanks: cut, silhouette, fit, fabric "
            "combinations, panels, stitching, hardware, trims and how it would be "
            "manufactured (cut-and-sew, outsourced). Streetwear, athletic, luxury, workwear "
            "or children's wear.",
        ),
        Strategy(
            "headwear_design",
            "Headwear design",
            "Headwear: fitted, snapback, trucker, dad hat, beanie, bucket, cowboy and new "
            "forms. Panel layout, crown and brim shape, materials, embroidery or patch "
            "decoration, front, side and rear details.",
        ),
        Strategy(
            "collection",
            "Cohesive product collections",
            "A cohesive collection of 4 to 8 different products that share one design "
            "language, story or artwork family. Describe the unifying idea and each piece.",
        ),
        Strategy(
            "design_product",
            "Design-led merchandise",
            "Existing kinds of products (apparel, headwear, drinkware, stickers, patches, "
            "signs, decor, engraved goods) made desirable by an original design: artwork, "
            "graphics, lettering, a pattern or a coordinated set. Describe the design itself "
            "concretely (subject, idea, composition, typography, palette) and which product "
            "carries it. Do not invent new tools, machines, mechanisms or product categories.",
        ),
        Strategy(
            "innovative_product",
            "Innovative physical products",
            "A physical product that solves a problem in a new way or creates a new "
            "category: a new mechanism, form, function or use of a material. Not a "
            "decorated version of an existing object.",
        ),
        Strategy(
            "brand_concept",
            "Brand concepts",
            "A complete new brand concept: who it is for, the point of view, the name idea, "
            "the visual direction and the first products. Not tied to Pledger Customs' own "
            "aesthetic.",
        ),
        Strategy(
            "unconventional_manufacturing",
            "Unconventional manufacturing applications",
            "An unusual use of a making process: engraving, printing, cutting, embroidery, "
            "casting or fabrication applied to materials, scales or markets where it is not "
            "normally used.",
        ),
        Strategy(
            "new_opportunity",
            "New commercial opportunities",
            "A new commercial opportunity: a business model, service, subscription, "
            "partnership format, licensing play or market a creative manufacturer could "
            "enter. Describe how it makes money.",
        ),
        Strategy(
            "equipment_business",
            "Business lines on the selected equipment",
            "A business concept the shop could sell now with the selected equipment: a "
            "design-led product line, coordinated collection or service for a clear buyer "
            "(for example a powerlifting gym merch line with original artwork on tees and "
            "custom tumblers, or a wedding collection with coordinated acrylic signs and UV "
            "DTF favors). Every item must be made with the selected machines and add-ons, "
            "within their stated capabilities. Do not invent new tools, machines or "
            "manufacturing processes, and do not depend on equipment that is not listed.",
            facet="new_opportunity",
        ),
    ]
}

# The default rotation is design-first (ADR 0030): artwork, graphics, merchandise, apparel,
# collections and brands. Physical invention, unusual manufacturing uses and business
# models are their own output types and never come up unless they are selected; strategies
# that need context (selected equipment) stay out too.
NOT_IN_ROTATION = frozenset(
    {"equipment_business", "innovative_product", "unconventional_manufacturing", "new_opportunity"}
)
DEFAULT_ROTATION = tuple(k for k in STRATEGIES if k not in NOT_IN_ROTATION)


def get(name: str) -> Strategy:
    try:
        return STRATEGIES[name]
    except KeyError:
        raise ValueError(f"unknown strategy {name!r}; known: {', '.join(STRATEGIES)}") from None
