"""Art direction (ADR 0033): interpretation, mature looks, garment systems and the
defaults that make apparel art literal, cartoony or generic."""

from __future__ import annotations

from idea_factory.knowledge.art_seed._node import n

P, A, X, T, F = "principle", "aesthetic", "discipline", "typography", "pitfall"

NODES = [
    n("interpretation_ladder", P, "Interpretation ladder",
      "The same brief can be read at different distances from its words: literal (show "
      "the thing), narrative (a moment with a before and after), symbolic (an emblem that "
      "stands for it), metaphorical (one thing shown as another), mythological (an "
      "archetype or legend), psychological (the inner state), atmospheric (a mood or "
      "place), abstract (shape, rhythm and texture), minimalist (one reduced mark).",
      why="The further a picture sits from the slogan's words, the more work the viewer "
          "does and the more the design means; premium apparel lives mostly in the middle "
          "rungs, where the idea is felt before it is decoded.",
      use="Name the rung before drawing. For premium streetwear start symbolic or "
          "metaphorical and move one rung toward literal only if the idea stops reading; "
          "vary rungs across a batch so it is not ten versions of one picture.",
      breaks="Literal is right for fan art, character sheets, product shots, instruction "
             "and some humour, where recognition is the point.",
      fails="Every brief read literally (the slogan illustrated word for word); abstraction "
            "so far that nothing connects back to the meaning.",
      signals=("the picture adds meaning the words do not", "image repeats the slogan"),
      vocab=("literal", "symbolic", "metaphor", "abstract", "interpretation", "conceptual",
             "mythological", "atmospheric", "minimalist", "narrative"),
      suits=("apparel", "streetwear", "poster", "gym", "anime", "faith"),
      cites=("forceville_1996", "barthes_1964"),
      links=(("related", "visual_metaphor"), ("related", "abstraction_ladder"),
             ("related", "allegory_personification"))),
    n("audience_is_not_subject", P, "The audience is not the subject",
      "Who a design is for, the product it goes on, its slogan, its style, what it shows "
      "and what it means are separate decisions. A shirt for lifters can show a fallen "
      "knight, a dragon or an abstract form; the link to lifting can live in the meaning "
      "and the words.",
      why="Drawing the audience's most obvious object (a barbell for lifters, a big-eyed "
          "character for anime fans) makes the design interchangeable with every other one "
          "for that niche; choosing the subject for its meaning makes it ownable.",
      use="Decide the meaning first (endurance, discipline, rebirth), then pick a subject "
          "from anywhere that carries it, then a style; let the slogan or one small insider "
          "detail connect it back to the audience.",
      breaks="Insider designs whose whole joke is the niche object, done with a specific "
             "detail rather than the generic symbol.",
      fails="Niche clip-art: the audience's object drawn in the requested style and nothing "
            "else.",
      signals=("subject chosen for meaning", "generic niche object as the subject"),
      vocab=("audience", "niche", "subject", "meaning", "gym", "symbolism"),
      suits=("apparel", "streetwear", "gym", "anime", "faith"),
      links=(("related", "insider_symbols"), ("contrasts_with", "cartoon_gym_clipart"))),
    n("seinen_dark_fantasy_ink", A, "Seinen and dark fantasy manga ink",
      "The look of manga made for adult readers: heavy black ink, dense hatching and "
      "cross-hatching, realistic proportions, scarred armour and cloth, ruined architecture, "
      "dramatic shadows that swallow half the figure, restrained or no colour.",
      why="Ink density and realistic proportion read as seriousness and weight; large black "
          "areas make silhouettes powerful and print well as one or two screen colours on "
          "a dark garment.",
      use="Keep proportions adult (small heads, real hands), let shadow carry the drama, "
          "build texture with hatching rather than gradients, keep the palette to bone, "
          "black and one muted accent, and leave strong negative space around the "
          "silhouette.",
      breaks="Mix with clean shapes or flat colour when the piece needs to read at a "
             "distance or on a small emblem.",
      fails="Big eyes, soft cel shading and bright colour (that is a different style); "
            "hatching everywhere until the silhouette is lost; generic AI fantasy polish.",
      signals=("dense black ink with hatching", "adult proportions", "big-eyed cel shading"),
      vocab=("seinen", "dark fantasy", "manga", "ink", "gothic", "engraved", "medieval",
             "knight", "mature"),
      suits=("anime", "streetwear", "gothic", "apparel"),
      cites=("schodt_1983", "janson_2003"),
      links=(("uses", "hatching_engraving_tone"), ("related", "anime_manga_language"),
             ("related", "gothic_dark"), ("uses", "chiaroscuro_drama"))),
    n("front_back_system", X, "Front and back as one system",
      "On an oversized tee the front carries a small emblem (left chest or centre, about "
      "3-4 inches) and the back carries the statement piece across the printable area; "
      "both share one visual identity.",
      why="The emblem is what people see face to face and must read in a second; the back "
          "is seen at distance and can hold the full image. Sharing a motif, line quality "
          "and palette makes the pair feel designed rather than two prints on one shirt.",
      use="Derive the emblem from the back art (a reduced crest, a fragment, one symbol), "
          "keep its detail low enough to survive 3 inches, repeat the palette and line "
          "weight, and keep words off the emblem unless the brand mark needs them.",
      fails="A shrunken copy of the back art as the emblem; unrelated front and back; an "
            "emblem with fine detail that fills in when printed small.",
      signals=("emblem derived from the back art", "shrunken copy of the back print"),
      vocab=("front", "back", "emblem", "chest print", "back print", "oversized",
             "streetwear", "front and back"),
      suits=("apparel", "streetwear"),
      cites=("wheeler_2003",),
      links=(("part_of", "apparel_graphics"), ("uses", "symbol_reduction"))),
    n("type_behind_art", T, "Type behind the artwork",
      "Large lettering set first, with the illustration placed over part of it so the "
      "figure overlaps the letters: a common premium streetwear back layout.",
      why="Layering creates depth and ties word and image into one unit; the letters stay "
          "readable because the eye completes the covered parts.",
      use="Set a heavy, wide word across the top third; let the figure cover no more than "
          "about a third of the letter height; keep the uncovered parts of each letter "
          "distinct; keep type and art as separate layers so either can move.",
      fails="Covering so much that the word cannot be read; thin letters that disappear "
            "under the art; type and art merged into one flattened image.",
      signals=("figure overlapping large lettering", "unreadable covered word"),
      vocab=("type behind", "layered type", "overlap", "headline", "back print"),
      suits=("apparel", "streetwear", "poster"),
      cites=("lupton_phillips_2008",),
      links=(("related", "closure_continuation"), ("related", "depth_layering"))),
    n("literal_slogan_trap", F, "Illustrating the slogan word for word",
      "The picture repeats what the words already say: 'No pain no gain' shown as a "
      "sweating lifter, 'Rise' shown as a person standing up.",
      why="When image and text say the same thing, one of them is wasted and the design "
          "reads as clip-art; the strongest pairs let the words anchor an image that adds "
          "something the words do not say.",
      use="Ask what the slogan means underneath (endurance, defiance, rebirth) and draw "
          "that through a symbol, metaphor or mood; check that the image would still be "
          "worth wearing without the words.",
      fails="Literal repeat of the words; an image so unrelated that the pair does not "
            "connect at all.",
      signals=("image repeats the slogan", "image adds a second meaning"),
      vocab=("literal", "slogan", "on the nose", "clip art"),
      suits=("apparel", "streetwear", "gym", "faith"),
      cites=("barthes_1964",),
      links=(("related", "word_image_relation"), ("alternative_to", "interpretation_ladder"))),
    n("cartoon_gym_clipart", F, "Cartoon gym clip-art",
      "Grinning dumbbells, flexing cartoon mascots, chunky outlined barbells, sweat drops "
      "and motivational banners: the default picture of gym apparel.",
      why="It is the first image everyone thinks of, so it is everywhere; it reads as cheap "
          "merchandise rather than a brand, and serious lifters rarely wear it.",
      use="Keep gym imagery off by default or reduce it to one insider detail (chalk dust, "
          "a worn grip, a plate's edge) inside a stronger idea; carry the gym link through "
          "the meaning and the words.",
      breaks="Deliberate humour or retro parody, done with intent and a specific joke.",
      fails="Equipment as the whole subject; cartoon gear inside an otherwise mature piece.",
      signals=("cartoon gym equipment", "flexing mascot", "one subtle insider detail"),
      vocab=("dumbbell", "barbell", "gym", "kettlebell", "flex", "mascot", "motivational"),
      suits=("gym", "apparel"),
      links=(("risks", "cliche_imagery"), ("related", "gym_culture_codes"))),
    n("cute_by_default", F, "Cute and childish by default",
      "Chibi proportions, oversized sparkling eyes, soft cel shading, sticker outlines and "
      "pastel colour appearing when nobody asked for them.",
      why="Image models drift toward the most common anime and mascot looks; for an adult "
          "streetwear audience the result reads childish and cheap.",
      use="Name the maturity and proportions in the brief (adult anatomy, small heads, real "
          "hands), ask for ink and shadow instead of soft shading, and list these traits as "
          "looks to avoid unless the person chooses them.",
      breaks="Kawaii, mascot and children's products, chosen on purpose.",
      fails="Cute traits mixed into a mature piece (big eyes on an armoured knight).",
      signals=("chibi proportions", "oversized eyes", "sticker outline"),
      vocab=("chibi", "cute", "kawaii", "sticker", "mascot", "big eyes", "childish"),
      suits=("anime", "apparel"),
      links=(("related", "cel_shading"), ("related", "mascot_character_mark"),
             ("risks", "ai_generic_epic"))),
]  # fmt: skip
