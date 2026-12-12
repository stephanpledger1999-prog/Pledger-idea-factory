"""Symbolism, metaphor and storytelling (including humour)."""

from __future__ import annotations

from idea_factory.knowledge.art_seed._node import n

S, N = "symbolism", "storytelling"

NODES = [
    # Symbolism -------------------------------------------------------------------------
    n("visual_metaphor", S, "Visual metaphor",
      "Showing one thing in terms of another (a heart as a kettlebell, a barbell as a "
      "spine), so the viewer transfers meaning between them.",
      why="The viewer has to make the connection themselves, which produces a small 'aha' "
          "and makes the idea stick; a fused image says in one shape what would take a "
          "sentence.",
      use="Pick a target idea and a source object that shares one surprising property with "
          "it; fuse them in one form (hybrid), place them side by side, or replace one with "
          "the other in a familiar context.",
      fails="Metaphors that need explaining; clichés everyone has seen (lightbulb idea); "
            "fusions that look like a rendering error.",
      signals=("two domains fused into one form", "connection readable without words"),
      vocab=("metaphor", "visual pun", "hybrid", "symbolic", "double meaning"),
      suits=("apparel", "poster", "humor", "minimal", "faith"),
      cites=("forceville_1996", "koestler_1964"),
      links=(("related", "word_image_relation"), ("related", "incongruity_humor"))),
    n("insider_symbols", S, "Insider symbols and codes",
      "Objects, numbers and phrases only a community fully understands (chalk, a 405 on "
      "the bar, a lifting belt notch, a fandom gesture).",
      why="Recognising a code signals belonging; designs built on insider knowledge make "
          "wearers feel seen and outsiders curious, which is how subculture graphics spread.",
      use="Research the community's rituals, equipment, numbers and slang; build the idea on "
          "one specific detail rather than the generic symbol of the niche.",
      fails="Using the most generic symbol (dumbbell, crown) instead of the insider detail; "
            "getting the code wrong, which insiders notice instantly.",
      signals=("specific community detail", "generic niche symbol"),
      vocab=("insider", "in-joke", "subculture code", "community", "niche detail", "slang"),
      suits=("gym", "anime", "streetwear", "humor", "faith"),
      cites=("hebdige_1979", "barthes_1964"),
      links=(("related", "insider_humor"),)),
    n("christian_iconography", S, "Christian symbols and iconography",
      "A long, specific visual vocabulary: the cross in its forms, the Chi-Rho, the fish "
      "(ichthys), the lamb, the dove, alpha and omega, the crown of thorns, the lion, light "
      "and halos.",
      why="Each symbol carries centuries of meaning and recognition; used accurately and "
          "with respect, a single symbol can carry a whole confession of faith.",
      use="Choose the symbol whose meaning matches the message (dove for the Spirit and "
          "peace, lamb for sacrifice, anchor for hope); draw it with care and respect; avoid "
          "trivialising combinations.",
      fails="Generic glowing crosses; mixing symbols without regard to meaning; jokes that "
            "the faith community would find disrespectful.",
      signals=("symbol chosen for its specific meaning", "generic glow and rays"),
      vocab=("cross", "chi rho", "ichthys", "dove", "lamb", "alpha omega", "christian",
             "faith", "scripture", "church"),
      suits=("faith", "church"),
      cites=("ferguson_1954", "hall_1974", "tate_iconography")),
    n("heraldry", S, "Heraldry",
      "Shields, charges, tinctures and crests: a historical system for identity marks.",
      why="Heraldry is designed to be recognised at distance and to encode lineage and "
          "virtues; its conventions (the rule of tincture: metal on colour, colour on metal) "
          "are good contrast rules.",
      use="Build an emblem with a shield, one bold charge, two tinctures with strong "
          "contrast, and a motto ribbon; give the charge a meaning tied to the subject.",
      fails="Cluttered fake crests; random lions and crowns as decoration; colour on colour.",
      signals=("one bold charge on a shield", "metal-colour contrast"),
      vocab=("heraldry", "crest", "coat of arms", "shield", "charge", "motto", "tincture"),
      suits=("luxury", "brand", "vintage", "collegiate", "gym"),
      cites=("fox_davies_1909", "hall_1974"),
      links=(("related", "centered_emblem"),)),
    n("memento_mori", S, "Memento mori and vanitas",
      "Skulls, hourglasses, candles and wilting flowers as reminders of mortality and the "
      "passing of time.",
      why="It turns a decorative skull into a statement about time and urgency; the same "
          "tradition can be serious, devotional or darkly funny.",
      use="Use the symbol for its meaning (time running out, make it count) and pair it with "
          "a contemporary context (a skull with a stopwatch on a training tee).",
      fails="Skulls as generic edginess with no idea; gore instead of meaning.",
      signals=("mortality symbol tied to a message",),
      vocab=("skull", "memento mori", "vanitas", "hourglass", "mortality", "time"),
      suits=("gothic", "streetwear", "tattoo", "gym"),
      cites=("tate_memento_mori", "tate_vanitas", "hall_1974")),
    n("allegory_personification", S, "Allegory and personification",
      "Abstract ideas shown as figures or scenes (Discipline as a monk, Fatigue as a beast).",
      why="Giving an idea a body makes it dramatic and memorable; viewers can project their "
          "own struggle onto the figure.",
      use="Personify the force the audience fights or embodies; give it attributes that "
          "identify it; stage a confrontation.",
      fails="Allegories so private that nobody reads them; labels needed to explain them.",
      signals=("abstract idea embodied as a figure",),
      vocab=("allegory", "personification", "embodiment", "myth"),
      suits=("faith", "gym", "poster", "illustration"),
      cites=("tate_allegory", "hall_1974")),
    n("animal_symbolism", S, "Animal symbolism",
      "Animals carry associations (lion courage, wolf pack loyalty, bull force, raven omen, "
      "dove peace) that vary by culture and are heavily overused.",
      why="An animal gives a quality a face instantly; its overuse means the choice and the "
          "treatment must be specific to stand out.",
      use="Choose a less obvious animal with a fitting behaviour (a bowerbird for craft, an "
          "ant for strength-to-weight); or show a familiar one doing something unexpected.",
      fails="Roaring lion, howling wolf, eagle with spread wings as default motifs.",
      signals=("animal chosen for a specific behaviour", "default roaring predator"),
      vocab=("animal", "lion", "wolf", "bear", "eagle", "totem", "spirit animal"),
      suits=("gym", "brand", "mascot", "streetwear"),
      cites=("hall_1974", "ferguson_1954"),
      links=(("risks", "ai_generic_epic"),)),
    n("symbol_reduction", S, "Reducing a symbol to a mark",
      "Distilling a symbol to its fewest essential strokes so it works as a logo or icon.",
      why="Marks are seen small and fast; a symbol reduced to its essence is memorable, "
          "reproducible in any process and ownable.",
      use="Draw the symbol many times, removing a detail each time while it stays "
          "recognisable; test at 10 mm, in one colour, reversed.",
      fails="Stopping at an illustration (too detailed); reducing past recognition.",
      signals=("recognisable at very small size", "single colour works"),
      vocab=("logo", "mark", "icon", "symbol", "monogram", "simplify"),
      suits=("logo", "brand", "headwear", "engraving"),
      cites=("rand_1947", "airey_2009", "wheeler_2003"),
      links=(("uses", "reduction"),)),
    # Storytelling ----------------------------------------------------------------------
    n("decisive_moment", N, "The decisive moment",
      "Show the instant just before or after the climax, not the climax itself.",
      why="A moment of anticipation (the breath before the lift, the bar leaving the floor) "
          "lets the viewer play the story forward in their head, which is more engaging than "
          "a frozen peak.",
      use="Ask what happens a second before and a second after; show the moment with the "
          "most tension and the most implied story.",
      fails="Generic peak-action poses; a static portrait when the idea needs time.",
      signals=("moment of anticipation", "implied before and after"),
      vocab=("moment", "anticipation", "tension", "story", "action"),
      suits=("illustration", "gym", "anime", "poster"),
      cites=("mccloud_1993", "eisner_1985", "bang_1991")),
    n("implied_narrative", N, "Implied narrative",
      "A single image that suggests a story through clues: traces, aftermath, objects.",
      why="Clues make the viewer a detective; a scene of aftermath (an empty bar with torn "
          "chalk, a cracked plate) can say more than showing the event.",
      use="Choose the clue that implies the most; leave the rest to the viewer; keep one "
          "unanswered question.",
      fails="Explaining everything; clues too obscure to connect.",
      signals=("telling detail implies events",),
      vocab=("narrative", "story", "aftermath", "clue", "scene"),
      suits=("illustration", "poster", "apparel"),
      cites=("bang_1991", "eisner_1985", "berger_1972")),
    n("incongruity_humor", N, "Incongruity and bisociation",
      "Humour and insight from colliding two frames of reference that do not normally meet.",
      why="The surprise of seeing one thing through an unrelated frame (a gym as a monastery, "
          "a protein shaker as a holy grail) creates the laugh or the 'aha'; the shared "
          "logic underneath makes it clever rather than random.",
      use="List the niche's rituals and an unrelated world's rituals; find one exact overlap; "
          "stage the niche in the other world's visual language.",
      fails="Random mashups with no shared logic; jokes that explain themselves.",
      signals=("two frames collide with a shared logic",),
      vocab=("humor", "funny", "parody", "mashup", "absurd", "joke", "incongruity"),
      suits=("humor", "apparel", "gym", "anime"),
      cites=("koestler_1964", "forceville_1996"),
      links=(("related", "mock_heroic"), ("related", "word_image_relation"))),
    n("mock_heroic", N, "Mock-heroic treatment",
      "Rendering a mundane subject with epic, sacred or classical gravity (or the reverse).",
      why="The gap between the grand style and the small subject is funny and affectionate; "
          "it lets a community laugh at its own obsessions.",
      use="Choose the grandest visual language available (renaissance altarpiece, propaganda "
          "poster, anime transformation) for the smallest ritual (rest day, leg day, meal "
          "prep).",
      fails="Epic treatment of an epic subject (no gap, no joke); the style done poorly so "
            "the gap reads as a mistake.",
      signals=("grand style, trivial subject",),
      vocab=("mock heroic", "epic parody", "over the top", "dramatic for no reason"),
      suits=("humor", "gym", "anime", "faith"),
      cites=("koestler_1964", "gombrich_1950"),
      links=(("part_of", "incongruity_humor"),)),
    n("deadpan_understatement", N, "Deadpan and understatement",
      "A plain, calm statement about something intense, or a tiny reaction to a huge event.",
      why="Restraint makes the viewer supply the emotion; dry wording often reads as more "
          "confident and more insider than shouting.",
      use="Pair intense imagery with flat, matter-of-fact words, or a calm image with an "
          "absurd fact. Keep the type plain.",
      fails="Understatement so quiet nobody gets it; mixing deadpan with exclamation marks.",
      signals=("calm wording over intense content",),
      vocab=("deadpan", "dry humor", "understatement", "ironic", "minimal joke"),
      suits=("humor", "minimal", "streetwear", "gym"),
      cites=("koestler_1964", "barthes_1964")),
    n("wordplay", N, "Wordplay and double meaning",
      "Puns, double readings and twisted idioms that work in the niche's language.",
      why="A double reading rewards the reader twice and travels by being repeated; the best "
          "ones only work for insiders.",
      use="Start from the community's real phrases and jargon; twist one word; check that "
          "both readings are intended and that it reads aloud well.",
      fails="Puns everyone has made; wordplay that only works written; offensive second "
            "readings nobody checked.",
      signals=("two readings in one line",),
      vocab=("pun", "wordplay", "double meaning", "slogan", "twist"),
      suits=("humor", "apparel", "typography", "gym"),
      cites=("koestler_1964", "barthes_1964"),
      links=(("related", "insider_humor"),)),
    n("insider_humor", N, "Insider humour",
      "Jokes built on shared experiences of a community (the pain of leg day, gacha luck, "
      "Sunday potluck politics).",
      why="Laughing at a shared experience signals belonging; outsiders don't get it, which "
          "is part of the appeal.",
      use="Find a universally felt frustration or ritual inside the community; exaggerate "
          "one true detail; avoid punching down at members.",
      fails="Generic jokes any niche could wear; humour that mocks the audience.",
      signals=("specific shared experience",),
      vocab=("in-joke", "relatable", "meme", "niche humor", "community"),
      suits=("humor", "gym", "anime", "faith"),
      cites=("hebdige_1979", "koestler_1964"),
      links=(("uses", "insider_symbols"),)),
    n("emotional_objective", N, "Designing for one emotion",
      "Decide the single feeling the viewer should have, then make every choice serve it.",
      why="Composition, colour, line and words all push emotion; when they push the same way "
          "the piece feels strong, when they disagree it feels confused.",
      use="Name the emotion in one or two words (quiet pride, defiant joy, awe); check each "
          "decision (angle, palette, type, density) against it.",
      fails="'Epic' as the default emotion; mixed signals (a cosy palette on an aggressive "
            "message).",
      signals=("all choices push one feeling", "conflicting tone signals"),
      vocab=("emotion", "mood", "feeling", "tone", "vibe"),
      cites=("bang_1991", "dondis_1973", "arnheim_1974")),
    n("point_of_view", N, "Point of view",
      "Whose eyes the viewer looks through: the hero, the spectator, the opponent, the object.",
      why="Viewpoint decides the viewer's relationship to the subject (looking up in awe, "
          "down in pity, eye to eye as equals, through the subject's eyes as the subject).",
      use="Choose the viewpoint for the relationship you want; first-person views (looking "
          "down at your own hands on the bar) put the wearer in the scene.",
      fails="Default eye-level three-quarter view for everything.",
      signals=("viewpoint chosen for the relationship",),
      vocab=("point of view", "pov", "camera angle", "low angle", "first person"),
      suits=("illustration", "anime", "gym", "poster"),
      cites=("eisner_1985", "mccloud_1993", "berger_1972")),
    n("juxtaposition", N, "Juxtaposition",
      "Placing two contrasting things side by side so each changes the other's meaning.",
      why="Meaning arises from the comparison: old and new, fragile and heavy, sacred and "
          "everyday; the viewer reads the relationship.",
      use="Put the two elements at comparable scale and weight; let the design do nothing "
          "else; make the contrast the subject.",
      fails="Contrasts with no point; one side visually dominating so it isn't a comparison.",
      signals=("two contrasting elements in balance",),
      vocab=("juxtaposition", "contrast", "side by side", "before and after"),
      suits=("minimal", "poster", "apparel"),
      cites=("berger_1972", "forceville_1996")),
    n("sequential_panels", N, "Sequence and panels",
      "Several panels or steps tell a small story in time.",
      why="Panels turn a design into a strip the viewer reads in order; the gutter between "
          "panels is where the reader's imagination completes the action.",
      use="Use three or four panels with one change each; a punchline panel breaks the "
          "pattern; keep it readable on a garment.",
      fails="Too many panels or words for the surface; no change between panels.",
      signals=("ordered panels with a final twist",),
      vocab=("comic panels", "strip", "sequence", "manga panels", "storyboard"),
      suits=("anime", "humor", "apparel"),
      cites=("mccloud_1993", "eisner_1985", "schodt_1983")),
]  # fmt: skip
