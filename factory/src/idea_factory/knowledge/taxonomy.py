"""Creative areas: the searchable hierarchy the Generation Control Center selects from (ADR 0020).

The seed list is a starting point, not a limit. Areas can be added by a person (`custom`)
or by the factory when its categorization finds something new (`discovered`); a discovered
area always hangs under an existing parent, so an exclusion of that parent covers it the
moment it exists. Areas are never deleted (they may be retired), because runs, rules and
assignments refer to them.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from uuid import UUID

import psycopg

# (slug, name, kind, synonyms, children). Children use the same shape without children.
_A = tuple[str, str, str, tuple[str, ...]]

SEED: list[tuple[str, str, list[_A]]] = [
    (
        "artwork_illustration",
        "Artwork and Illustration",
        [
            ("fine_art", "Fine art", "area", ("painting", "gallery art")),
            ("realism", "Realism", "style", ("realistic",)),
            ("photorealism", "Photorealism", "style", ("photoreal", "hyperrealism")),
            ("abstract", "Abstract", "style", ("non-representational",)),
            ("surrealism", "Surrealism", "style", ("surreal", "dreamlike")),
            ("gothic", "Gothic", "style", ("goth", "gothic revival")),
            ("dark_fantasy", "Dark fantasy", "area", ("grimdark", "dark fairy tale")),
            (
                "horror",
                "Horror",
                "area",
                (
                    "horror",
                    "gore",
                    "macabre",
                    "terror",
                    "creepy",
                    "monster horror",
                    "body horror",
                    "zombie",
                    "slasher",
                    "haunted",
                    "eldritch",
                ),
            ),
            ("mythology", "Mythology", "subject", ("myth", "mythic", "gods and monsters")),
            (
                "christian_art",
                "Christian",
                "subject",
                ("biblical", "scripture", "faith art", "religious art"),
            ),
            ("historical", "Historical", "subject", ("history", "period piece")),
            ("landscapes", "Landscapes", "subject", ("landscape", "scenery", "vista")),
            ("nature", "Nature", "subject", ("wildlife", "botanical", "animals")),
            ("automotive", "Automotive", "subject", ("cars", "motorcycles", "hot rod")),
            ("military_inspired", "Military-inspired", "subject", ("military", "tactical")),
            ("tattoo_art", "Tattoo artwork", "style", ("tattoo flash", "flash sheet")),
            ("typography", "Typography", "style", ("lettering", "type art", "calligraphy")),
            ("japanese_art", "Japanese art", "style", ("ukiyo-e", "sumi-e", "japanese")),
            (
                "patterns_textures",
                "Patterns and textures",
                "area",
                ("seamless pattern", "texture", "repeat pattern"),
            ),
        ],
    ),
    (
        "anime_entertainment",
        "Anime and Entertainment",
        [
            ("original_anime", "Original anime", "area", ("anime", "original manga style")),
            ("anime_fan_art", "Anime fan art", "area", ("anime fanart",)),
            ("manga", "Manga", "style", ("comic panels", "manga panel")),
            ("video_game_fan_art", "Video game fan art", "area", ("game fanart",)),
            ("comic_fan_art", "Comic book fan art", "area", ("superhero fan art",)),
            ("movie_fan_art", "Movie fan art", "area", ("film fan art",)),
            ("tv_fan_art", "Television fan art", "area", ("tv show fan art",)),
            ("character_design", "Character design", "area", ("character concept", "oc")),
            ("fictional_worlds", "Fictional worlds", "area", ("worldbuilding", "lore")),
            ("cinematic", "Cinematic compositions", "style", ("cinematic", "film still")),
            ("original_ip", "Original intellectual properties", "area", ("original ip",)),
        ],
    ),
    (
        "apparel_fashion",
        "Apparel and Fashion",
        [
            ("graphic_tees", "Graphic tees", "product_type", ("t-shirt", "tee", "graphic tee")),
            (
                "gym_apparel",
                "Gym apparel",
                "product_type",
                ("gym wear", "training apparel", "lifting shirt"),
            ),
            ("streetwear", "Streetwear", "style", ("street wear", "urban fashion")),
            ("luxury_fashion", "Luxury fashion", "style", ("high fashion", "couture")),
            ("oversized", "Oversized clothing", "style", ("oversized fit", "boxy fit")),
            ("athletic", "Athletic clothing", "product_type", ("sportswear", "activewear")),
            ("hoodies", "Hoodies", "product_type", ("hoodie", "sweatshirt")),
            ("jackets", "Jackets", "product_type", ("jacket", "outerwear", "bomber")),
            ("headwear", "Headwear", "product_type", ("hat", "hats", "cap")),
            ("snapbacks", "Snapbacks", "product_type", ("snapback",)),
            ("beanies", "Beanies", "product_type", ("beanie", "knit cap")),
            ("fashion_accessories", "Accessories", "product_type", ("bags", "scarves")),
            (
                "garment_construction",
                "Original garment construction",
                "process",
                ("cut and sew", "pattern making", "garment design"),
            ),
            ("fabrics", "Fabrics", "material", ("textile", "fabric")),
            ("fashion_collections", "Fashion collections", "area", ("capsule collection",)),
            (
                "childrens_apparel",
                "Children's apparel",
                "product_type",
                (
                    "kids clothing",
                    "kids apparel",
                    "toddler",
                    "baby clothes",
                    "youth apparel",
                    "onesie",
                ),
            ),
        ],
    ),
    (
        "products_manufacturing",
        "Products and Manufacturing",
        [
            ("drinkware", "Drinkware", "product_type", ("tumbler", "mug", "glassware")),
            ("jewelry", "Jewelry", "product_type", ("necklace", "ring", "pendant")),
            ("home_decor", "Home décor", "product_type", ("home decor", "wall decor")),
            ("collectibles", "Collectibles", "product_type", ("collectible", "figurine")),
            ("acrylic", "Acrylic", "material", ("acrylic sign", "plexiglass")),
            ("wood", "Wood", "material", ("wooden", "hardwood", "walnut", "oak")),
            ("metal", "Metal", "material", ("steel", "brass", "aluminum")),
            ("glass", "Glass", "material", ("etched glass",)),
            ("leather", "Leather", "material", ("leatherwork", "tooled leather")),
            (
                "personalized_products",
                "Personalized products",
                "product_type",
                (
                    "personalized gift",
                    "personalised gift",
                    "custom name",
                    "monogram",
                    "engraved name",
                    "custom engraved gift",
                ),
            ),
            ("packaging", "Packaging", "product_type", ("box design", "label design")),
            ("product_accessories", "Accessories", "product_type", ("keychain", "phone case")),
            (
                "experimental_manufacturing",
                "Experimental manufacturing",
                "process",
                ("unconventional manufacturing", "new process"),
            ),
            # Laser engraving, screen printing and embroidery live under the equipment
            # categories (knowledge/equipment_seed.py, ADR 0021).
        ],
    ),
    (
        "business_brand",
        "Business and Brand Development",
        [
            ("fitness_brands", "Fitness brands", "industry", ("gym brand", "fitness brand")),
            ("luxury_brands", "Luxury brands", "industry", ("luxury brand", "premium brand")),
            ("clothing_brands", "Clothing brands", "industry", ("apparel brand",)),
            ("christian_brands", "Christian brands", "industry", ("faith brand",)),
            ("lifestyle_brands", "Lifestyle brands", "industry", ("lifestyle brand",)),
            ("new_ventures", "New business ventures", "area", ("startup", "new venture")),
            ("commercial_innovation", "Commercial innovation", "area", ("innovation",)),
            ("product_collections", "Product collections", "area", ("product line",)),
            ("marketing_concepts", "Marketing concepts", "area", ("campaign", "marketing")),
            ("recurring_revenue", "Recurring revenue", "area", ("subscription box",)),
            ("emerging_markets", "Emerging markets", "area", ("new market",)),
        ],
    ),
    (
        "audiences",
        "Audiences",
        [
            ("children", "Children", "audience", ("kids", "toddlers", "babies", "child")),
            ("teens", "Teens", "audience", ("teenagers", "youth")),
            ("churches", "Churches and ministries", "audience", ("church", "ministry")),
            ("athletes", "Athletes", "audience", ("lifters", "runners")),
            ("collectors", "Collectors", "audience", ("collector",)),
            ("gamers", "Gamers", "audience", ("gaming community",)),
        ],
    ),
]


@dataclass(frozen=True)
class Area:
    id: UUID
    parent_id: UUID | None
    slug: str
    name: str
    kind: str
    synonyms: tuple[str, ...]
    origin: str
    status: str
    description: str = ""


@dataclass
class Taxonomy:
    by_id: dict[UUID, Area]
    children: dict[UUID | None, list[UUID]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for a in self.by_id.values():
            self.children.setdefault(a.parent_id, []).append(a.id)
        self.by_slug = {a.slug: a for a in self.by_id.values()}

    def get(self, ref: str | UUID) -> Area | None:
        if isinstance(ref, UUID):
            return self.by_id.get(ref)
        return self.by_slug.get(ref)

    def descendants(self, area_id: UUID) -> list[UUID]:
        out: list[UUID] = []
        stack = list(self.children.get(area_id, []))
        while stack:
            a = stack.pop()
            out.append(a)
            stack.extend(self.children.get(a, []))
        return out

    def ancestors(self, area_id: UUID) -> list[UUID]:
        out: list[UUID] = []
        cur = self.by_id[area_id].parent_id
        while cur is not None and cur not in out:
            out.append(cur)
            cur = self.by_id[cur].parent_id
        return out

    def terms(self, area_id: UUID) -> list[str]:
        a = self.by_id[area_id]
        return [a.name, a.slug.replace("_", " "), *a.synonyms]

    def path(self, area_id: UUID) -> str:
        names = [self.by_id[i].name for i in reversed(self.ancestors(area_id))]
        return " / ".join([*names, self.by_id[area_id].name])


def slugify(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    return (s or "area")[:80]


def ensure_seed(conn: psycopg.Connection, business: UUID) -> int:
    """Create missing seed areas (idempotent; areas a person renamed or retired are kept)."""
    made = 0
    for cat_slug, cat_name, children in SEED:
        cur = conn.execute(
            """INSERT INTO creative_area (business_id, slug, name, kind, origin, created_by)
               VALUES (%s, %s, %s, 'category', 'seed', 'seed') ON CONFLICT DO NOTHING""",
            (business, cat_slug, cat_name),
        )
        made += cur.rowcount
        parent = conn.execute(
            "SELECT id FROM creative_area WHERE business_id = %s AND slug = %s",
            (business, cat_slug),
        ).fetchone()
        assert parent is not None  # noqa: S101
        for slug, name, kind, syn in children:
            cur = conn.execute(
                """INSERT INTO creative_area (business_id, parent_id, slug, name, kind, synonyms,
                       origin, created_by)
                   VALUES (%s, %s, %s, %s, %s, %s, 'seed', 'seed') ON CONFLICT DO NOTHING""",
                (business, parent[0], slug, name, kind, list(syn)),
            )
            made += cur.rowcount
    from idea_factory.knowledge.equipment import ensure_seed as ensure_equipment

    return made + ensure_equipment(conn, business)


def load(conn: psycopg.Connection, business: UUID, *, include_retired: bool = False) -> Taxonomy:
    rows = conn.execute(
        """SELECT id, parent_id, slug, name, kind, synonyms, origin, status, description
           FROM creative_area WHERE business_id = %s""",
        (business,),
    ).fetchall()
    areas = {r[0]: Area(r[0], r[1], r[2], r[3], r[4], tuple(r[5]), r[6], r[7], r[8]) for r in rows}
    if include_retired:
        return Taxonomy(areas)
    # A retired area stays in the tree while it still has active areas under it, so their
    # paths resolve; it is marked retired and never offered for new work.
    keep: set[UUID] = set()
    for a in areas.values():
        if a.status != "active":
            continue
        node: UUID | None = a.id
        while node is not None and node in areas and node not in keep:
            keep.add(node)
            node = areas[node].parent_id
    return Taxonomy({k: v for k, v in areas.items() if k in keep})


def add_area(
    conn: psycopg.Connection,
    business: UUID,
    *,
    name: str,
    parent: str | None,
    kind: str = "area",
    origin: str = "custom",
    by: str,
    synonyms: Iterable[str] = (),
    description: str = "",
) -> UUID:
    """Add an area under `parent` (a slug), or return the existing one with that slug."""
    clean = " ".join(name.split())[:80]
    if len(clean) < 2:
        raise ValueError("an area needs a name")
    parent_id = None
    if parent:
        row = conn.execute(
            "SELECT id FROM creative_area WHERE business_id = %s AND slug = %s",
            (business, parent),
        ).fetchone()
        if row is None:
            raise ValueError(f"no area {parent!r}")
        parent_id = row[0]
    elif origin == "discovered":
        raise ValueError("a discovered area must hang under an existing area")
    slug = slugify(clean)
    found = conn.execute(
        "SELECT id FROM creative_area WHERE business_id = %s AND slug = %s", (business, slug)
    ).fetchone()
    if found:
        return UUID(str(found[0]))
    row = conn.execute(
        """INSERT INTO creative_area (business_id, parent_id, slug, name, kind, synonyms,
               description, origin, created_by)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
        (
            business,
            parent_id,
            slug,
            clean,
            kind if parent_id else "category",
            [s.strip() for s in synonyms if s.strip()][:12],
            description[:400],
            origin,
            by,
        ),
    ).fetchone()
    assert row is not None  # noqa: S101
    return UUID(str(row[0]))


def search(tax: Taxonomy, query: str, limit: int = 30) -> list[Area]:
    q = query.strip().lower()
    if not q:
        return []
    scored: list[tuple[int, str, Area]] = []
    for a in tax.by_id.values():
        terms = [t.lower() for t in tax.terms(a.id)]
        if any(t == q for t in terms):
            rank = 0
        elif any(t.startswith(q) for t in terms):
            rank = 1
        elif any(q in t for t in terms):
            rank = 2
        else:
            continue
        scored.append((rank, a.name, a))
    return [a for _, _, a in sorted(scored, key=lambda x: (x[0], x[1]))[:limit]]
