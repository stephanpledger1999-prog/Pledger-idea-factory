"""Starting artistic knowledge (ADR 0032).

A starting point, not a limit: people add, edit, review and retire entries, and the
reasoning model may propose entries that stay unused until a person accepts them.

Every entry describes a principle in words (why it works, how to use it, when breaking it
works, how it fails, what it looks like in an image). Nothing here is a design to copy.

Provenance, stated plainly:
- Entries were written by Claude from the cited literature and general studio practice.
  Citations name the book or page a principle is discussed in; most are whole-book
  citations without page numbers. Nobody has checked the entries against the sources yet,
  so each one shows "curated by Claude from cited literature, not checked by a person"
  until a person marks it reviewed.
- Web links were opened on 2026-12-12 (url_checked_on); other sources have no link.
- Entries with no citation are Claude's own studio knowledge or observation and say so.
"""

from __future__ import annotations

from typing import Any

from idea_factory.knowledge.art_seed import (
    apparel_lockup,
    craft,
    culture,
    direction,
    foundations,
    meaning,
    type_image,
)

# Bump when entries change: unedited seed entries are updated to the new text; entries a
# person edited are left alone.
SEED_VERSION = 3  # 2: art direction entries (ADR 0033); 3: apparel lockup entries (ADR 0036)
CHECKED = "2026-12-12"


def _book(title: str, author: str, year: int, publisher: str) -> dict[str, Any]:
    return {"title": title, "author": author, "year": year, "publisher": publisher,
            "kind": "book"}  # fmt: skip


def _tate(slug: str, term: str) -> dict[str, Any]:
    return {
        "title": f"Tate Art Terms: {term}",
        "author": "Tate",
        "year": None,
        "publisher": "Tate",
        "kind": "museum",
        "url": f"https://www.tate.org.uk/art/art-terms/{slug}",
        "url_checked_on": CHECKED,
    }


SOURCES: dict[str, dict[str, Any]] = {
    # Perception, form and composition
    "arnheim_1974": _book("Art and Visual Perception: A Psychology of the Creative Eye "
                          "(new version)", "Rudolf Arnheim", 1974,
                          "University of California Press"),
    "wertheimer_1923": {"title": "Untersuchungen zur Lehre von der Gestalt II (laws of "
                        "organization in perceptual forms)", "author": "Max Wertheimer",
                        "year": 1923, "publisher": "Psychologische Forschung 4",
                        "kind": "article"},
    "dondis_1973": _book("A Primer of Visual Literacy", "Donis A. Dondis", 1973, "MIT Press"),
    "lidwell_2003": _book("Universal Principles of Design", "William Lidwell, Kritina Holden, "
                          "Jill Butler", 2003, "Rockport"),
    "wong_1972": _book("Principles of Two-Dimensional Design", "Wucius Wong", 1972,
                       "Van Nostrand Reinhold"),
    "dow_1899": _book("Composition", "Arthur Wesley Dow", 1899, "J. M. Bowles"),
    "bang_1991": _book("Picture This: How Pictures Work", "Molly Bang", 1991,
                       "Little, Brown (revised edition Chronicle Books, 2016)"),
    "kandinsky_1926": _book("Point and Line to Plane", "Wassily Kandinsky", 1926,
                            "Bauhausbücher (Albert Langen)"),
    "elam_2001": _book("Geometry of Design", "Kimberly Elam", 2001,
                       "Princeton Architectural Press"),
    "markowsky_1992": {"title": "Misconceptions about the Golden Ratio",
                       "author": "George Markowsky", "year": 1992,
                       "publisher": "The College Mathematics Journal 23(1)", "kind": "article"},
    "lupton_phillips_2008": _book("Graphic Design: The New Basics", "Ellen Lupton, "
                                  "Jennifer Cole Phillips", 2008, "Princeton Architectural Press"),
    "hofmann_1965": _book("Graphic Design Manual: Principles and Practice", "Armin Hofmann",
                          1965, "Niggli / Reinhold"),
    "muller_brockmann_1981": _book("Grid Systems in Graphic Design", "Josef Müller-Brockmann",
                                   1981, "Niggli"),
    "samara_2002": _book("Making and Breaking the Grid", "Timothy Samara", 2002, "Rockport"),
    "rand_1947": _book("Thoughts on Design", "Paul Rand", 1947, "Wittenborn"),
    "koren_1994": _book("Wabi-Sabi for Artists, Designers, Poets & Philosophers",
                        "Leonard Koren", 1994, "Stone Bridge Press"),
    # Colour
    "albers_1963": _book("Interaction of Color", "Josef Albers", 1963, "Yale University Press"),
    "itten_1961": _book("The Art of Color", "Johannes Itten", 1961, "Reinhold"),
    "gurney_2010": _book("Color and Light: A Guide for the Realist Painter", "James Gurney",
                         2010, "Andrews McMeel"),
    "elliot_maier_2014": {"title": "Color psychology: effects of perceiving color on "
                          "psychological functioning in humans", "author": "Andrew J. Elliot, "
                          "Markus A. Maier", "year": 2014,
                          "publisher": "Annual Review of Psychology 65", "kind": "article"},
    # Typography and lettering
    "bringhurst_1992": _book("The Elements of Typographic Style", "Robert Bringhurst", 1992,
                             "Hartley & Marks"),
    "lupton_2010": _book("Thinking with Type (2nd edition)", "Ellen Lupton", 2010,
                         "Princeton Architectural Press"),
    "kane_2002": _book("A Type Primer", "John Kane", 2002, "Laurence King"),
    "cheng_2005": _book("Designing Type", "Karen Cheng", 2005, "Yale University Press"),
    "willen_strals_2009": _book("Lettering & Type: Creating Letters and Designing Typefaces",
                                "Bruce Willen, Nolen Strals", 2009,
                                "Princeton Architectural Press"),
    "google_fonts_knowledge": {"title": "Google Fonts Knowledge", "author": "Google Fonts",
                               "year": None, "publisher": "Google", "kind": "reference",
                               "url": "https://fonts.google.com/knowledge",
                               "url_checked_on": CHECKED},
    # Drawing, illustration, comics
    "loomis_1943": _book("Figure Drawing for All It's Worth", "Andrew Loomis", 1943, "Viking"),
    "loomis_1951": _book("Successful Drawing", "Andrew Loomis", 1951, "Viking"),
    "hogarth_1970": _book("Dynamic Figure Drawing", "Burne Hogarth", 1970, "Watson-Guptill"),
    "bancroft_2006": _book("Creating Characters with Personality", "Tom Bancroft", 2006,
                           "Watson-Guptill"),
    "janson_2003": _book("The DC Comics Guide to Inking Comics", "Klaus Janson", 2003,
                         "Watson-Guptill"),
    "mccloud_1993": _book("Understanding Comics: The Invisible Art", "Scott McCloud", 1993,
                          "Tundra / Kitchen Sink Press"),
    "eisner_1985": _book("Comics and Sequential Art", "Will Eisner", 1985, "Poorhouse Press"),
    "schodt_1983": _book("Manga! Manga! The World of Japanese Comics", "Frederik L. Schodt",
                         1983, "Kodansha International"),
    "lamarre_2009": _book("The Anime Machine: A Media Theory of Animation", "Thomas Lamarre",
                          2009, "University of Minnesota Press"),
    "edwards_1979": _book("Drawing on the Right Side of the Brain", "Betty Edwards", 1979,
                          "J. P. Tarcher"),
    # Meaning, symbols, rhetoric
    "hall_1974": _book("Dictionary of Subjects and Symbols in Art", "James Hall", 1974,
                       "John Murray"),
    "ferguson_1954": _book("Signs & Symbols in Christian Art", "George Ferguson", 1954,
                           "Oxford University Press"),
    "fox_davies_1909": _book("A Complete Guide to Heraldry", "Arthur Charles Fox-Davies",
                             1909, "T. C. & E. C. Jack"),
    "barthes_1964": {"title": "Rhetoric of the Image (Rhétorique de l'image)",
                     "author": "Roland Barthes", "year": 1964, "publisher": "Communications 4",
                     "kind": "article"},
    "forceville_1996": _book("Pictorial Metaphor in Advertising", "Charles Forceville", 1996,
                             "Routledge"),
    "koestler_1964": _book("The Act of Creation", "Arthur Koestler", 1964, "Hutchinson"),
    "berger_1972": _book("Ways of Seeing", "John Berger", 1972, "BBC / Penguin"),
    # History and culture
    "gombrich_1950": _book("The Story of Art", "E. H. Gombrich", 1950, "Phaidon"),
    "meggs_purvis": _book("Meggs' History of Graphic Design (5th edition)",
                          "Philip B. Meggs, Alston W. Purvis", 2011, "Wiley"),
    "hollis_1994": _book("Graphic Design: A Concise History", "Richard Hollis", 1994,
                         "Thames & Hudson"),
    "heller_chwast_2011": _book("Graphic Style: From Victorian to Hipster", "Steven Heller, "
                                "Seymour Chwast", 2011, "Abrams"),
    "poynor_2003": _book("No More Rules: Graphic Design and Postmodernism", "Rick Poynor",
                         2003, "Laurence King"),
    "hebdige_1979": _book("Subculture: The Meaning of Style", "Dick Hebdige", 1979, "Methuen"),
    "kugelberg_savage_2012": _book("Punk: An Aesthetic", "Johan Kugelberg, Jon Savage", 2012,
                                   "Rizzoli"),
    "adz_stone_2018": _book("This Is Not Fashion: Streetwear Past, Present and Future",
                            "King Adz, Wilma Stone", 2018, "Thames & Hudson"),
    "wheeler_2003": _book("Designing Brand Identity", "Alina Wheeler", 2003, "Wiley"),
    "airey_2009": _book("Logo Design Love", "David Airey", 2009, "New Riders"),
    # Printmaking and production
    "printmaking_bible_2008": _book("The Printmaking Bible", "Ann d'Arcy Hughes, "
                                    "Hebe Vernon-Morris", 2008, "Chronicle Books"),
    "adam_robertson_2003": _book("Screenprinting: The Complete Water-Based System",
                                 "Robert Adam, Carol Robertson", 2003, "Thames & Hudson"),
    # Museum glossary pages (opened 2026-12-12)
    "tate_art_nouveau": _tate("a/art-nouveau", "Art nouveau"),
    "tate_art_deco": _tate("a/art-deco", "Art deco"),
    "tate_arts_and_crafts": _tate("a/arts-and-crafts", "Arts and crafts"),
    "tate_bauhaus": _tate("b/bauhaus", "Bauhaus"),
    "tate_constructivism": _tate("c/constructivism", "Constructivism"),
    "tate_de_stijl": _tate("d/de-stijl", "De Stijl"),
    "tate_dada": _tate("d/dada", "Dada"),
    "tate_surrealism": _tate("s/surrealism", "Surrealism"),
    "tate_futurism": _tate("f/futurism", "Futurism"),
    "tate_expressionism": _tate("e/expressionism", "Expressionism"),
    "tate_pop_art": _tate("p/pop-art", "Pop art"),
    "tate_op_art": _tate("o/op-art", "Op art"),
    "tate_minimalism": _tate("m/minimalism", "Minimalism"),
    "tate_psychedelic_art": _tate("p/psychedelic-art", "Psychedelic art"),
    "tate_postmodernism": _tate("p/postmodernism", "Postmodernism"),
    "tate_japonisme": _tate("j/japonisme", "Japonisme"),
    "tate_suprematism": _tate("s/suprematism", "Suprematism"),
    "tate_street_art": _tate("s/street-art", "Street art"),
    "tate_graffiti_art": _tate("g/graffiti-art", "Graffiti art"),
    "tate_collage": _tate("c/collage", "Collage"),
    "tate_chiaroscuro": _tate("c/chiaroscuro", "Chiaroscuro"),
    "tate_complementary": _tate("c/complementary-colours", "Complementary colours"),
    "tate_composition": _tate("c/composition", "Composition"),
    "tate_perspective": _tate("p/perspective", "Perspective"),
    "tate_foreshortening": _tate("f/foreshortening", "Foreshortening"),
    "tate_tone": _tate("t/tone", "Tone"),
    "tate_woodcut": _tate("w/woodcut", "Woodcut"),
    "tate_linocut": _tate("l/linocut", "Linocut"),
    "tate_screenprint": _tate("s/screenprint", "Screenprint"),
    "tate_engraving": _tate("e/engraving", "Engraving"),
    "tate_iconography": _tate("i/iconography", "Iconography"),
    "tate_allegory": _tate("a/allegory", "Allegory"),
    "tate_vanitas": _tate("v/vanitas", "Vanitas"),
    "tate_memento_mori": _tate("m/memento-mori", "Memento mori"),
    "tate_kitsch": _tate("k/kitsch", "Kitsch"),
    "tate_appropriation": _tate("a/appropriation", "Appropriation"),
    "tate_baroque": _tate("b/baroque", "Baroque"),
    "tate_romanticism": _tate("r/romanticism", "Romanticism"),
    "tate_sublime": _tate("s/sublime", "Sublime"),
    "tate_outsider_art": _tate("o/outsider-art", "Outsider art"),
}  # fmt: skip

NODES: list[dict[str, Any]] = [
    *foundations.NODES,
    *type_image.NODES,
    *meaning.NODES,
    *culture.NODES,
    *craft.NODES,
    *direction.NODES,
    *apparel_lockup.NODES,
]
