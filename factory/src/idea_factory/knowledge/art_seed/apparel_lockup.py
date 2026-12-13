"""Streetwear and tactical apparel graphics (ADR 0036): the emblem lockup, the monochrome
back print, stencil lettering, the faith / warrior / strength aesthetic, and the commonest
way such graphics fail. Claude's own studio knowledge unless a citation is given."""

from __future__ import annotations

from idea_factory.knowledge.art_seed._node import n

P, C, A, X, T, F = "principle", "composition", "aesthetic", "discipline", "typography", "pitfall"

NODES = [
    n("emblem_lockup", C, "Emblem lockup: image and words as one mark",
      "In premium apparel graphics the illustration and the lettering are built together: "
      "a central image framed by a ring of curved words, a crest with a ribbon banner, a "
      "headline band the figure overlaps, separators (stars, crosses, rules) that close the "
      "shape. The result reads as one object, like a seal or a medal.",
      why="A closed shape is read as a single unit (figure-ground and closure), so the eye "
          "takes in image and words at once; shared line weight and texture make them "
          "belong to each other, which is what separates a designed graphic from a picture "
          "with a caption.",
      use="Choose the structure first (ring, crest, banner, band, stacked block), size the "
          "words to the structure, match the lettering's stroke weight to the illustration's "
          "heaviest lines, run the same distress through both, and keep one clear "
          "silhouette for the whole mark.",
      breaks="Poster layouts and big type-led backs, where the words are a separate "
             "headline block on purpose; still align them on one axis with the image.",
      fails="Words floating beside the picture; ring text with uneven spacing or letters "
            "not upright to the arc; lettering much thinner than the art so it disappears "
            "when printed.",
      signals=("words sit on the emblem's structure", "text floats beside the picture"),
      vocab=("emblem", "badge", "seal", "crest", "ring text", "lockup", "banner",
             "circular", "arched"),
      suits=("apparel", "streetwear", "faith", "gym", "tactical"),
      links=(("part_of", "centered_emblem"), ("uses", "type_on_path"),
             ("related", "heraldry"), ("related", "word_image_relation"))),
    n("monochrome_back_print", X, "Monochrome back print",
      "A large one-ink graphic for the back of a tee or hoodie (about 12 x 16 inches): a "
      "headline across the shoulders or a ring around the image, one dominant illustration, "
      "a small footer line; usually white ink on black or black ink on bone.",
      why="One ink is cheap and crisp in screen printing and reads at distance; the "
          "garment colour becomes a second colour (the shadows on a black shirt), so a "
          "single ink can carry a full tonal image through line and hatching.",
      use="Design in pure black on white, put tone into line density and spot blacks "
          "rather than grey, keep the silhouette readable from across a room, decide which "
          "parts the ink covers on a dark garment, and make a matching small front emblem "
          "from one element of the back.",
      breaks="DTF or full-colour work, where gradients and many colours are free.",
      fails="Soft grey shading that turns to mush in one ink; detail too fine for the "
            "mesh; a back print that is just a centred picture with no structure.",
      signals=("tone from line density and spot blacks", "grey wash in a one-ink design"),
      vocab=("back print", "one ink", "monochrome", "white ink", "screen print",
             "black and white", "large graphic"),
      suits=("apparel", "streetwear", "faith", "gym", "tactical"),
      cites=("adam_robertson_2003",),
      links=(("uses", "limited_ink_design"), ("related", "front_back_system"),
             ("related", "dark_garment_color"), ("uses", "hatching_engraving_tone"))),
    n("military_stencil_type", T, "Military stencil lettering",
      "Capitals with bridges that hold the stencil's islands in place, as on crates, gear "
      "and vehicles; utilitarian spacing, often worn.",
      why="The bridges are an honest trace of how the letters were made, so the type "
          "carries duty, equipment and discipline before a word is read.",
      use="Use it for short words or serial-number lines; pair it with an engraved or "
          "woodcut image, not with an ornate script; keep the bridges consistent and the "
          "letters heavy enough for the bridges to survive printing.",
      breaks="Faith or memorial pieces that need dignity: use a serif or blackletter "
             "instead, with stencil only for a small line.",
      fails="Fake camouflage and stencil on everything (costume, not design); bridges so "
            "thin they close up in print.",
      signals=("bridged capitals", "camouflage cliché"),
      vocab=("stencil", "military", "tactical", "utilitarian", "serial", "gear"),
      suits=("apparel", "streetwear", "tactical", "gym"),
      links=(("related", "type_classification"), ("related", "athletic_collegiate_type"))),
    n("faith_warrior_streetwear", A, "Faith, warrior and strength streetwear",
      "A genre of apparel graphics built on discipline as a spiritual and physical "
      "practice: crusader knights, lions, crosses, crowns of thorns, swords, helmets and "
      "iron, drawn in engraved, woodcut, tattoo-flash or blackwork line, monochrome, "
      "distressed, set in emblems and big back prints with bold uppercase, stencil or "
      "blackletter words that read like a creed.",
      why="The look borrows the authority of old prints, heraldry and military insignia, "
          "so the wearer's commitment reads as heritage rather than fashion; one ink and "
          "worn texture make it feel earned and durable.",
      use="Lead with one strong symbol, chosen for its meaning (sacrifice, watchfulness, "
          "endurance), give it an emblem or back-print structure, keep the words short and "
          "declarative, and stay reverent with sacred imagery.",
      breaks="Lighter, humorous gym designs, where the same structure can carry irony.",
      fails="Copying a known brand's graphics or slogans; flags and crosses as clip art; "
            "glorified violence or gore; cheesy motivational phrases; generic AI epic "
            "polish.",
      signals=("one reverent central symbol in an emblem", "clip-art cross and flag"),
      vocab=("faith", "warrior", "tactical", "spiritual warfare", "discipline", "strength",
             "brotherhood", "crusader", "knight", "lion", "cross", "creed"),
      suits=("apparel", "streetwear", "faith", "gym", "tactical"),
      links=(("uses", "christian_iconography"), ("uses", "heraldry"),
             ("related", "gym_culture_codes"), ("related", "memento_mori"),
             ("risks", "copying_risk"), ("risks", "ai_generic_epic"))),
    n("text_beside_picture", F, "A picture with text added",
      "The commonest failure of generated apparel art: a finished illustration with the "
      "slogan typed above or below it in a default font, unrelated in weight, texture and "
      "shape.",
      why="Nothing ties the two together, so the eye reads two separate things; the design "
          "looks unfinished and cheap however good the drawing is.",
      use="Give the words a structure in the design (ring, banner, band, stack), match "
          "their weight and texture to the art, let the image overlap or frame them, and "
          "check that the slogan's meaning and the image's meaning are one idea.",
      breaks="Deliberately plain caption designs where the deadpan gap is the joke.",
      fails="Default fonts, centred caption under a picture, lettering thinner than the "
            "art, slogans that describe the picture.",
      signals=("caption under a picture", "words built into the structure"),
      vocab=("slogan", "caption", "typography", "lockup", "text"),
      suits=("apparel", "streetwear", "faith", "gym"),
      links=(("contrasts_with", "emblem_lockup"), ("related", "literal_slogan_trap"))),
]  # fmt: skip
