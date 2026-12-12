"""Art and design movements, contemporary and subcultural aesthetics, and disciplines.

Movements are knowledge to learn principles from, never styles to imitate wholesale or
artists to copy. Aesthetics without a citation are Claude's own studio observation."""

from __future__ import annotations

from idea_factory.knowledge.art_seed._node import n

M, A, X = "movement", "aesthetic", "discipline"

NODES = [
    # Movements -------------------------------------------------------------------------
    n("art_nouveau", M, "Art Nouveau",
      "c. 1890 to 1910: flowing organic 'whiplash' lines, plant forms, decorative frames "
      "and figures integrated with lettering.",
      why="It treated the whole surface as one ornamental design, so figure, frame and type "
          "flow together; its curves read as graceful, natural and romantic.",
      use="Borrow the principle: let one continuous line system carry figure, border and "
          "lettering; frame the subject in an arch or halo of organic forms.",
      fails="Pastiche of famous posters; ornament that buries the subject.",
      signals=("continuous organic line through figure and frame",),
      vocab=("art nouveau", "mucha", "organic lines", "whiplash curve", "ornamental"),
      suits=("anime", "faith", "poster", "luxury"),
      cites=("tate_art_nouveau", "meggs_purvis", "heller_chwast_2011"),
      links=(("influenced_by", "ukiyo_e"), ("uses", "frame_within_frame"))),
    n("art_deco", M, "Art Deco",
      "1920s to 1930s: geometric, symmetric, streamlined forms, stepped shapes, sunbursts, "
      "metallic and luxurious finishes.",
      why="Its geometry signals modernity and its materials signal wealth; symmetry and "
          "verticality feel glamorous and monumental.",
      use="Use stepped symmetry, fan and sunburst motifs, tall condensed geometric lettering, "
          "black with gold or cream.",
      fails="Overloaded with every deco motif at once; gold gradients instead of flat metal.",
      signals=("geometric symmetry", "stepped forms and sunbursts"),
      vocab=("art deco", "gatsby", "geometric luxury", "1920s", "streamline"),
      suits=("luxury", "brand", "poster"),
      cites=("tate_art_deco", "meggs_purvis", "heller_chwast_2011"),
      links=(("related", "black_gold_luxury"),)),
    n("arts_and_crafts", M, "Arts and Crafts",
      "Late 19th century: handmade craft, honest materials, dense botanical pattern and "
      "medieval inspiration.",
      why="A reaction against industrial production, it values the hand and the material, "
          "which reads as authentic and heritage.",
      use="Use pattern and craft marks for heritage, faith and engraving pieces; show the "
          "material and the hand.",
      fails="Wallpaper-like density on a small print.",
      signals=("hand-crafted pattern", "botanical repeat"),
      vocab=("arts and crafts", "william morris", "handmade", "botanical pattern"),
      suits=("engraving", "faith", "pattern", "heritage"),
      cites=("tate_arts_and_crafts", "meggs_purvis"),
      links=(("related", "pattern_design"),)),
    n("bauhaus", M, "Bauhaus",
      "1919 to 1933 German school: form follows function, basic geometric forms, primary "
      "colours, unified art, craft and technology.",
      why="Reducing design to geometry and function produced clarity that still defines "
          "modern design; circles, squares and triangles in primaries feel rational and bold.",
      use="Build images from basic shapes and primary colours; use asymmetric layouts and "
          "sans serif type; let function decide form.",
      fails="Bauhaus as a 'retro geometric' skin with no functional idea.",
      signals=("geometric primitives", "primary colours", "asymmetric layout"),
      vocab=("bauhaus", "geometric", "primary colours", "modernist", "functional"),
      suits=("minimal", "poster", "typography"),
      cites=("tate_bauhaus", "meggs_purvis", "hollis_1994"),
      links=(("influenced_by", "constructivism"), ("influenced_by", "de_stijl"))),
    n("constructivism", M, "Constructivism",
      "Russian avant-garde from c. 1915: dynamic diagonals, red and black, photomontage, "
      "bold sans lettering, art as social construction.",
      why="Diagonals, stark contrast and huge type create urgency and collective energy; it "
          "was built to move people to act.",
      use="Use steep diagonal type, red and black on cream, cut-out photographic figures and "
          "geometric bars for calls to action and team energy; keep political symbols out.",
      fails="Copying propaganda imagery and its political symbols.",
      signals=("diagonal type and bars", "red black cream palette"),
      vocab=("constructivism", "soviet poster", "russian avant garde", "propaganda style"),
      suits=("gym", "streetwear", "poster"),
      cites=("tate_constructivism", "meggs_purvis", "hollis_1994"),
      links=(("uses", "diagonal_composition"),)),
    n("de_stijl", M, "De Stijl",
      "Dutch movement from 1917: horizontal and vertical lines, rectangles, primary colours "
      "with black, white and grey.",
      why="Pure abstraction and balance by asymmetry; strict limits produce strong identity.",
      use="Use strict orthogonal grids and primary accents for minimal and pattern work.",
      fails="Mondrian pastiche.",
      signals=("orthogonal grid of colour blocks",),
      vocab=("de stijl", "mondrian", "neoplasticism", "primary grid"),
      suits=("minimal", "pattern"),
      cites=("tate_de_stijl", "meggs_purvis")),
    n("dada", M, "Dada",
      "c. 1916 to 1924: anti-art absurdity, collage, chance and nonsense typography.",
      why="Breaking every expectation of art makes the viewer question meaning itself; its "
          "typographic chaos opened up expressive type.",
      use="Use chance, collage and mixed type for experimental pieces that mean their chaos.",
      fails="Randomness without an idea.",
      signals=("collage of mismatched type and images",),
      vocab=("dada", "absurd", "anti art", "collage", "nonsense"),
      suits=("experimental", "punk", "collage"),
      cites=("tate_dada", "hollis_1994"),
      links=(("related", "punk_diy"),)),
    n("surrealism", M, "Surrealism",
      "From 1924: dream logic, impossible combinations rendered convincingly.",
      why="The more realistically an impossible thing is rendered, the more uncanny it feels; "
          "it opens the subconscious and strange metaphors.",
      use="Render one impossible element with full realism in a believable setting; use dream "
          "logic to express a feeling (a gym floating on clouds of chalk).",
      fails="Random melting objects as a style; 'trippy' clichés.",
      signals=("impossible element rendered realistically",),
      vocab=("surreal", "dreamlike", "uncanny", "impossible", "dali", "magritte"),
      suits=("experimental", "poster", "illustration"),
      cites=("tate_surrealism", "gombrich_1950"),
      links=(("related", "visual_metaphor"),)),
    n("futurism", M, "Futurism",
      "Italian movement from 1909: speed, machines, motion shown by repeated forms and "
      "force lines.",
      why="Showing several moments at once and lines of force makes stillness feel fast.",
      use="Repeat a form along its path; use force lines that follow the movement; for sport "
          "and speed subjects. Leave its politics behind.",
      fails="Motion blur effects pasted on static poses.",
      signals=("repeated forms along a path", "lines of force"),
      vocab=("futurism", "speed", "motion", "dynamism", "machine"),
      suits=("sport", "gym", "automotive"),
      cites=("tate_futurism", "gombrich_1950"),
      links=(("related", "tension_dynamism"),)),
    n("german_expressionism", M, "Expressionism and expressionist woodcut",
      "Early 20th century: distortion of form and colour to express inner emotion; harsh "
      "angular woodcuts.",
      why="Distortion and raw marks convey anguish, intensity and spirituality more directly "
          "than accurate depiction.",
      use="Distort angles and proportions in service of the feeling; use high-contrast carved "
          "marks; let colour be emotional rather than descriptive.",
      fails="Distortion that reads as poor drawing rather than feeling.",
      signals=("emotional distortion", "angular carved marks"),
      vocab=("expressionism", "expressionist", "angular", "raw", "emotional"),
      suits=("gothic", "faith", "experimental", "engraving"),
      cites=("tate_expressionism", "gombrich_1950"),
      links=(("related", "relief_print_look"),)),
    n("pop_art", M, "Pop Art",
      "1950s to 1960s: consumer culture, comics, advertising imagery, flat bold colour, "
      "halftone dots and repetition.",
      why="Elevating everyday commercial imagery to art is ironic and celebratory at once; "
          "bold flat colour and comic language read instantly.",
      use="Treat an everyday object of the niche as an icon; use halftone, outlines and bold "
          "primaries; repeat with variation.",
      fails="Copying famous pop works or brand packaging; dots as decoration.",
      signals=("everyday object as icon", "halftone and bold outlines"),
      vocab=("pop art", "warhol", "lichtenstein", "comic dots", "consumer"),
      suits=("humor", "apparel", "poster"),
      cites=("tate_pop_art", "heller_chwast_2011"),
      links=(("uses", "stippling"),)),
    n("op_art", M, "Op Art",
      "1960s: optical patterns that create movement, vibration and depth illusions.",
      why="Exploits how the eye processes contrast and repetition, producing motion where "
          "there is none.",
      use="Use precise black and white line patterns that warp around a form; for pattern "
          "and experimental pieces.",
      fails="Moire in printing; vibrations that hurt to look at on a moving garment.",
      signals=("illusion of movement from pattern",),
      vocab=("op art", "optical illusion", "vibrating pattern", "bridget riley"),
      suits=("pattern", "experimental"),
      cites=("tate_op_art",)),
    n("minimalism_art", M, "Minimalism",
      "1960s: reduction to essential forms, repetition and material; no illusion or story.",
      why="Stripping away narrative makes the viewer attend to form, space and material.",
      use="As a principle for luxury and minimal pieces: one form, precise placement, "
          "exacting material and finish.",
      fails="Emptiness without precision.",
      signals=("essential geometric form", "exact placement"),
      vocab=("minimalism", "minimal", "essential", "reductive"),
      suits=("minimal", "luxury"),
      cites=("tate_minimalism",),
      links=(("related", "reduction"),)),
    n("psychedelic_poster", M, "Psychedelic poster art",
      "1960s concert posters: swirling hand lettering filling shapes, vibrating complementary "
      "colours, Art Nouveau curves.",
      why="Lettering that must be decoded and colours that vibrate mimic altered perception "
          "and reward a closer look.",
      use="Let lettering fill and warp into a shape; use equal-value complements carefully "
          "for vibration; borrow Art Nouveau curves.",
      fails="Generic rainbow swirls; illegible text on a product that needs to be read.",
      signals=("lettering filling shapes", "vibrating colours"),
      vocab=("psychedelic", "60s poster", "trippy", "swirling"),
      suits=("experimental", "music", "streetwear"),
      cites=("tate_psychedelic_art", "heller_chwast_2011"),
      links=(("influenced_by", "art_nouveau"),)),
    n("postmodern_design", M, "Postmodern design and grunge typography",
      "1980s to 1990s: rule-breaking, layered, eclectic and deconstructed graphics; Memphis "
      "colour and pattern; grunge type in music and surf magazines.",
      why="Breaking modernist rules on purpose makes design expressive, personal and "
          "anti-corporate; legibility becomes a choice, not a law.",
      use="Layer, overlap and distort type when the audience values attitude over clarity; "
          "make the disorder deliberate and consistent.",
      fails="Chaos that is just messy; unreadable type on a product meant to be read.",
      signals=("deliberate layered disorder",),
      vocab=("postmodern", "grunge typography", "david carson", "memphis", "deconstructed"),
      suits=("experimental", "streetwear", "music"),
      cites=("poynor_2003", "tate_postmodernism", "meggs_purvis"),
      links=(("reacts_against", "international_typographic_style"),)),
    n("international_typographic_style", M, "International Typographic (Swiss) Style",
      "1950s on: grids, sans serif type, asymmetric layouts, objective photography.",
      why="Order and neutrality make information clear and timeless; the grid creates calm.",
      use="For type-led minimal pieces: one grotesque in a few weights, strict grid, flush "
          "left, generous space.",
      fails="Swiss look as a filter with nothing to communicate.",
      signals=("grid-based sans layout", "flush-left type"),
      vocab=("swiss style", "international style", "helvetica", "grid", "modernist"),
      suits=("minimal", "typography", "poster"),
      cites=("muller_brockmann_1981", "hollis_1994", "hofmann_1965"),
      links=(("uses", "grid_system"),)),
    n("ukiyo_e", M, "Ukiyo-e woodblock prints",
      "Edo-period Japanese prints: flat colour areas, strong outlines, bold cropping, "
      "patterned textiles, waves and weather as design.",
      why="Flat shapes, asymmetric cropping and decorative pattern deeply influenced Western "
          "modern art (Japonisme) and later manga.",
      use="Use outline and flat colour, dramatic asymmetric crops, pattern as texture, "
          "nature forces stylised as shapes. Avoid copying famous prints.",
      fails="Generic great-wave pastiche.",
      signals=("flat colour and outline", "asymmetric crop"),
      vocab=("ukiyo-e", "japanese woodblock", "hokusai", "edo", "japonisme"),
      suits=("anime", "streetwear", "poster"),
      cites=("tate_japonisme", "gombrich_1950", "schodt_1983"),
      links=(("related", "anime_manga_language"),)),
    n("suprematism", M, "Suprematism",
      "From 1915: pure geometric forms floating in white space.",
      why="Abstract forms in space feel weightless and dynamic; a precursor of much modern "
          "graphic design.",
      use="Arrange a few tilted geometric forms with tension in open space.",
      fails="Decoration without tension.",
      signals=("floating tilted geometry",),
      vocab=("suprematism", "malevich", "geometric abstraction"),
      suits=("minimal", "experimental"),
      cites=("tate_suprematism",),
      links=(("related", "constructivism"),)),
    n("baroque_drama", M, "Baroque",
      "17th century: drama, movement, strong diagonals and chiaroscuro, emotional intensity, "
      "abundant ornament.",
      why="Built to overwhelm and move the viewer (often for faith); light and motion stage "
          "a theatrical moment.",
      use="Stage the decisive moment with dramatic light and swirling diagonals for awe and "
          "devotion, or for mock-heroic humour.",
      fails="Ornament without drama.",
      signals=("theatrical light", "swirling diagonals"),
      vocab=("baroque", "caravaggio", "dramatic", "theatrical", "ornate"),
      suits=("faith", "luxury", "humor"),
      cites=("tate_baroque", "gombrich_1950"),
      links=(("uses", "chiaroscuro_drama"),)),
    n("romantic_sublime", M, "Romanticism and the sublime",
      "Late 18th to 19th century: awe at vast nature, storms, mountains, tiny figures.",
      why="A small figure against vast forces produces awe and an inner struggle the viewer "
          "can project onto.",
      use="Use extreme scale contrast between a lone figure and an overwhelming environment; "
          "dramatic weather and light.",
      fails="'Epic landscape' wallpaper with no human stake.",
      signals=("tiny figure against vast nature",),
      vocab=("sublime", "romanticism", "awe", "vast", "storm", "lone figure"),
      suits=("faith", "poster", "outdoor"),
      cites=("tate_sublime", "tate_romanticism"),
      links=(("uses", "scale_contrast"),)),
    n("victorian_ornament", M, "Victorian ornamental print",
      "19th century: many decorative wood and metal typefaces on one page, engraved "
      "illustrations, ornate borders.",
      why="Abundance and craft signal showmanship; mixed decorative faces recall posters, "
          "labels and circuses.",
      use="Use for heritage, apothecary and vintage looks: engraved illustration, banners, "
          "borders, a carefully organised mix of display faces.",
      fails="Every face different with no hierarchy.",
      signals=("ornate borders and mixed display faces",),
      vocab=("victorian", "letterpress", "wood type", "apothecary", "circus poster"),
      suits=("vintage", "heritage", "engraving"),
      cites=("heller_chwast_2011", "meggs_purvis")),
    n("street_art_graffiti", M, "Graffiti and street art",
      "Tags, throw-ups, wildstyle letters, stencils, posters and murals in public space.",
      why="It claims space with personal style; letter style is identity; its codes "
          "(crews, tags, styles) are insider knowledge.",
      use="Learn the letter structures (flow, arrows, connections); use spray texture and "
          "drips with intent; respect that copying writers' styles is biting.",
      fails="Fake 'graffiti font' on clean art; biting known styles.",
      signals=("structured letter flow", "spray texture"),
      vocab=("graffiti", "street art", "tag", "stencil", "wildstyle", "spray paint"),
      suits=("streetwear", "urban", "experimental"),
      cites=("tate_street_art", "tate_graffiti_art"),
      links=(("related", "streetwear_codes"),)),
    n("outsider_raw", M, "Outsider and raw art",
      "Art by self-taught makers outside the art world: raw, obsessive, personal.",
      why="Intensity and personal vision can matter more than technical polish; its rawness "
          "reads as honest.",
      use="For experimental pieces: naive drawing, obsessive repetition, personal symbols. "
          "Credit the principle, don't mimic a living artist.",
      fails="Faux-naive drawing that is just careless.",
      signals=("raw personal mark-making",),
      vocab=("outsider art", "naive", "raw", "art brut", "self-taught"),
      suits=("experimental",),
      cites=("tate_outsider_art",)),
    # Contemporary and subcultural aesthetics --------------------------------------------
    n("streetwear_codes", A, "Streetwear codes",
      "Graphic tees and hoodies built on logo play, irony, scarcity, youth subcultures "
      "(skate, surf, hip-hop, punk) and big back prints.",
      why="Streetwear sells belonging and in-group knowledge; graphics reference music, "
          "skate, art and internet culture, often with irony.",
      use="Base pieces on an attitude and a cultural reference the audience owns; use bold "
          "back prints with a small front mark; flip familiar formats (warning labels, "
          "receipts) rather than copying brands.",
      fails="Parodying a real brand's logo (rights problem); generic 'hypebeast' fonts and "
            "slogans; drops with nothing to say.",
      signals=("small front mark with large back print", "cultural reference with attitude"),
      vocab=("streetwear", "hypebeast", "skate", "drop", "graphic tee", "oversized"),
      suits=("streetwear", "apparel"),
      cites=("adz_stone_2018", "hebdige_1979"),
      links=(("related", "street_art_graffiti"), ("related", "punk_diy"))),
    n("gothic_dark", A, "Gothic and dark aesthetics",
      "Dark romanticism: cathedrals and pointed arches, blackletter, ravens, moons, roses, "
      "skulls, black with silver or red.",
      why="It aestheticises melancholy, mortality and mystery; its codes come from medieval "
          "architecture, Victorian mourning and later goth and metal subcultures.",
      use="Pick one strong gothic structure (an arch, a rose window, a reliquary) and a "
          "personal subject; keep blackletter short; use silver or deep red accents.",
      fails="Every gothic cliché at once (skull, rose, raven, moon); horror gore instead of "
            "atmosphere.",
      signals=("gothic architecture used as structure",),
      vocab=("gothic", "goth", "dark", "occult", "cathedral", "raven", "metal"),
      suits=("gothic", "streetwear", "tattoo"),
      cites=("hebdige_1979", "kane_2002"),
      links=(("uses", "blackletter"), ("uses", "memento_mori"))),
    n("punk_diy", A, "Punk and DIY graphics",
      "Photocopied zines, ransom-note lettering, collage, rough cut-and-paste, one colour.",
      why="The crude production is the message: anyone can make it, and it rejects polish "
          "and authority.",
      use="Use cut-out letters, photocopy texture, hand-written type, black on a bright "
          "colour; mean the defiance.",
      fails="Polished 'punk' made with clean digital tools; attitude without a target.",
      signals=("cut-and-paste lettering", "photocopy texture"),
      vocab=("punk", "zine", "diy", "ransom note", "collage", "xerox"),
      suits=("streetwear", "experimental", "music"),
      cites=("kugelberg_savage_2012", "hebdige_1979", "tate_collage"),
      links=(("influenced_by", "dada"),)),
    n("vintage_americana", A, "Vintage Americana and athletic heritage",
      "Faded collegiate, gym-club, roadside and workwear graphics: badges, script, cracked "
      "ink, limited colours.",
      why="Wear and heritage signals suggest history and authenticity; badge forms suggest "
          "membership in a club that existed for decades.",
      use="Invent a club, place and year that fit the idea; use one or two inks with a "
          "convincing wear pattern; use script plus block type.",
      fails="Generic 'EST. 2024' with no story; uniform distress filter.",
      signals=("invented heritage with specific details",),
      vocab=("vintage", "retro", "americana", "athletic dept", "est", "heritage"),
      suits=("gym", "apparel", "headwear"),
      cites=("heller_chwast_2011",),
      links=(("uses", "centered_emblem"), ("uses", "distressing_production"))),
    n("tattoo_traditional", A, "Traditional tattoo flash",
      "Bold black outlines, limited saturated palette, solid black shading, iconic motifs "
      "(daggers, swallows, roses, panthers, banners).",
      why="Designed to read for decades on skin: bold lines and simple shapes age well and "
          "read from distance, which also suits screen printing.",
      use="Use bold consistent outlines, flat red, yellow and green, black shading, a banner "
          "with a word; invent new motifs in the old grammar.",
      fails="Copying a famous flash sheet; thin lines and gradients that ignore the grammar.",
      signals=("bold outline and flat limited colour",),
      vocab=("tattoo", "flash", "american traditional", "old school tattoo", "sailor"),
      suits=("streetwear", "gothic", "apparel"),
      cites=(),
      links=(("uses", "line_weight"), ("uses", "limited_palette"))),
    n("anime_manga_language", A, "Anime and manga visual language",
      "Expressive eyes, simplified faces, speed lines, screentone, dramatic panel cuts, "
      "chibi and super-deformed modes, iconic transformation and power-up imagery.",
      why="Simplified characters invite identification, while cinematic framing and graphic "
          "effects give still images motion and emotion; genre codes (shonen intensity, "
          "slice-of-life calm) set expectations.",
      use="Invent original characters with clear silhouettes and a signature detail; use "
          "speed lines, screentone and dramatic angles from the medium's grammar; never copy "
          "existing characters, costumes or logos.",
      fails="Generic 'anime girl' with no character; borrowing protected characters; "
            "AI-smooth faces with no linework.",
      signals=("original character with signature detail", "medium-specific effects"),
      vocab=("anime", "manga", "shonen", "chibi", "speed lines", "screentone", "otaku",
             "waifu", "power up"),
      suits=("anime", "character", "apparel"),
      cites=("schodt_1983", "lamarre_2009", "mccloud_1993"),
      links=(("uses", "cel_shading"), ("related", "ukiyo_e"))),
    n("wabi_sabi", A, "Wabi-sabi",
      "Beauty in imperfection, impermanence and the modest and worn.",
      why="Irregularity and wear make objects feel human and lived; it counters the sterile "
          "perfection of digital images.",
      use="Use irregular brush marks, natural textures, asymmetry and muted earthy colour; "
          "leave visible traces of making.",
      fails="Faking age with filters; 'imperfect' that is just careless.",
      signals=("intentional irregularity", "earthy muted palette"),
      vocab=("wabi sabi", "imperfect", "organic", "earthy", "handmade", "japanese"),
      suits=("minimal", "luxury", "engraving"),
      cites=("koren_1994",),
      links=(("related", "ma_interval"),)),
    n("luxury_restraint", A, "Quiet luxury and restraint",
      "Premium design as editing: few elements, generous space, refined type, exact "
      "materials and finishes.",
      why="Restraint signals that nothing needs to shout; precision and material quality "
          "carry the value.",
      use="One small mark or monogram, fine or high-contrast type, tone-on-tone or one "
          "metallic, perfect spacing; let material and finish do the work.",
      fails="'Luxury' through gold everything and baroque clip art; generic minimal that "
            "says nothing.",
      signals=("few elements with exact spacing", "loud luxury signifiers"),
      vocab=("luxury", "premium", "quiet luxury", "refined", "high end", "monogram"),
      suits=("luxury", "brand", "minimal"),
      cites=("wheeler_2003", "rand_1947"),
      links=(("uses", "negative_space"), ("uses", "reduction"))),
    n("maximalism", A, "Maximalism",
      "Density, clashing pattern, many colours and layered references on purpose.",
      why="Abundance can feel joyful, rebellious and generous; organisation within the "
          "density keeps it from being noise.",
      use="Keep one organising rule (a grid, a palette, a repeated motif) while layering "
          "abundance; still give a focal point.",
      fails="Clutter with no rule; density that kills legibility of the key message.",
      signals=("dense layering with one organising rule",),
      vocab=("maximalist", "busy", "layered", "pattern clash", "more is more"),
      suits=("experimental", "streetwear", "pattern"),
      cites=("poynor_2003",),
      links=(("contrasts_with", "reduction"),)),
    n("gym_culture_codes", A, "Strength and gym culture codes",
      "Distinct tribes with their own visual codes: old-time strongmen and circus posters, "
      "powerlifting (meet numbers, chalk, belts, singlets), golden-era bodybuilding, "
      "hardcore garage gyms, CrossFit, calisthenics.",
      why="Lifters identify with a tribe; graphics that use the right tribe's details (and "
          "humour about its pains) feel authentic, generic 'beast mode' graphics do not.",
      use="Pick one tribe and one ritual or pain point; use its real objects, numbers and "
          "slang; use humour about shared suffering.",
      fails="Generic muscular hero with 'no pain no gain'; mixing tribes' codes.",
      signals=("tribe-specific equipment and rituals",),
      vocab=("gym", "powerlifting", "bodybuilding", "strongman", "lifting", "pr", "leg day",
             "deadlift", "squat", "bench", "chalk", "garage gym"),
      suits=("gym", "sport", "apparel"),
      cites=(),
      links=(("uses", "insider_symbols"), ("uses", "insider_humor"))),
    n("contemporary_church_design", A, "Contemporary faith design",
      "Modern church and faith graphics: clean typography, warm minimal illustration, "
      "scripture set with care, symbols handled respectfully.",
      why="Faith communities want design that is reverent but not dated; clarity and warmth "
          "invite, kitsch alienates.",
      use="Set scripture accurately with the translation noted; use one symbol with meaning; "
          "warm restrained palettes; avoid trivialising sacred imagery.",
      fails="Clip-art doves and glowing crosses; misquoted scripture; kitsch.",
      signals=("accurate scripture with respectful symbol",),
      vocab=("church", "faith", "christian", "scripture", "bible verse", "worship"),
      suits=("faith", "church"),
      cites=("ferguson_1954",),
      links=(("uses", "christian_iconography"), ("risks", "kitsch_risk"))),
    n("y2k_digital_revival", A, "Y2K and early-internet revival",
      "Chrome, bubble type, pixel and low-poly graphics, gradients and early-web interface "
      "elements, revived with irony.",
      why="Nostalgia for early digital optimism, used ironically by audiences who grew up "
          "online.",
      use="Use one era-specific element (pixel type, window chrome, chrome text) with a "
          "contemporary idea; keep it deliberate.",
      fails="Shiny chrome as default 'cool'; trend chasing without an idea.",
      signals=("era-specific digital element",),
      vocab=("y2k", "chrome", "pixel", "early internet", "vaporwave", "retro digital"),
      suits=("streetwear", "experimental"),
      cites=()),
    # Disciplines -----------------------------------------------------------------------
    n("apparel_graphics", X, "Apparel graphic design",
      "Designing for a body in motion: placement, size, garment colour, fabric and how the "
      "wearer will be seen.",
      why="A tee graphic is read in a second from a few metres, on a curved, moving surface; "
          "the wearer is part of the message (they say it).",
      use="Choose placement first (left chest about 3 to 4 inches, full front about 10 to 12, "
          "back up to about 12 to 14); design for the garment colour; keep the key read at "
          "chest height; ask what wearing it says about the wearer.",
      fails="Poster compositions shrunk onto a chest; text at belly height; designs that only "
            "work on white.",
      signals=("design sized for its placement", "garment colour used"),
      vocab=("t-shirt", "tee", "hoodie", "chest print", "back print", "apparel", "merch"),
      suits=("apparel", "streetwear", "gym"),
      cites=("adam_robertson_2003",),
      links=(("related", "dark_garment_color"),)),
    n("logo_identity", X, "Logo and identity design",
      "A mark and system that identifies a brand across every size and medium.",
      why="Identity is recognition through repetition; a simple, distinctive and appropriate "
          "mark works everywhere and accumulates meaning over time.",
      use="Design in one colour first; test tiny and huge; build a system (wordmark, mark, "
          "lockups, colours, type) rather than one picture.",
      fails="Illustrations used as logos; trend-dependent marks; marks that resemble "
            "existing brands.",
      signals=("works in one colour at small size",),
      vocab=("logo", "brand identity", "wordmark", "monogram", "brand mark"),
      suits=("logo", "brand"),
      cites=("wheeler_2003", "airey_2009", "rand_1947"),
      links=(("uses", "symbol_reduction"),)),
    n("poster_design", X, "Poster design",
      "A single sheet that must stop a passer-by and deliver one message.",
      why="Posters compete at distance: one bold image or word, strong contrast and a clear "
          "hierarchy win attention.",
      use="One idea, one focal image or word, high contrast, information hierarchy for the "
          "details.",
      fails="Several ideas; small type everywhere.",
      signals=("one dominant idea readable at distance",),
      vocab=("poster", "print", "wall art", "gig poster"),
      suits=("poster",),
      cites=("hollis_1994", "meggs_purvis")),
    n("headwear_design", X, "Headwear design",
      "Caps, beanies and hats: small curved front panels, side marks, patches and "
      "embroidery.",
      why="The front panel is small, curved and usually embroidered or patched, so detail, "
          "thin lines and small text disappear; simple marks and short words work.",
      use="Keep the front design about 2 to 2.5 inches high; use bold simple marks, short "
          "words, patches with borders; consider a small side or back mark.",
      fails="Full illustrations on a cap front; fine detail for embroidery.",
      signals=("simple mark sized for a cap front",),
      vocab=("cap", "hat", "snapback", "dad hat", "beanie", "patch", "headwear"),
      suits=("headwear", "apparel"),
      cites=(),
      links=(("related", "embroidery_constraints"),)),
    n("collection_design", X, "Designing a collection",
      "A set of pieces that share a system and each have their own role.",
      why="Collections sell a world, not one image; a shared system (palette, type, motif, "
          "theme) builds recognition, while distinct roles (hero, everyday, accent) give "
          "range.",
      use="Define the shared constants and the variable; plan roles (one hero, several "
          "supporting, one surprise); check each piece stands alone too.",
      fails="One design recoloured; unrelated designs with a shared name.",
      signals=("shared system with distinct roles",),
      vocab=("collection", "capsule", "drop", "series", "range", "line"),
      suits=("collection", "brand", "apparel"),
      cites=("wheeler_2003",),
      links=(("uses", "unity_variety"),)),
    n("pattern_design", X, "Pattern and repeat design",
      "Motifs arranged to repeat seamlessly (block, half-drop, brick, all-over).",
      why="A good repeat hides its tile, balances density and gives a surface rhythm; "
          "patterns work as fabric, wrap and background.",
      use="Check the tile for obvious lines and clumps; vary motif rotation and scale; keep a "
          "consistent density.",
      fails="Visible seams; repeated hotspots forming unintended stripes.",
      signals=("seamless tile", "visible repeat lines"),
      vocab=("pattern", "repeat", "all over print", "seamless", "tile", "textile"),
      suits=("pattern", "apparel"),
      cites=("wong_1972",),
      links=(("uses", "rhythm_repetition"),)),
    n("character_design", X, "Character design",
      "Creating an original character with personality expressed in shape, pose, costume "
      "and expression.",
      why="A character is remembered by silhouette, signature details and attitude; it "
          "carries a story and can live across a collection.",
      use="Define personality and role first; build on a dominant shape; give two or three "
          "signature details; test silhouette and expression range.",
      fails="Generic features with no personality; designs that resemble existing "
            "characters.",
      signals=("readable silhouette with signature details",),
      vocab=("character", "oc", "original character", "mascot", "character sheet"),
      suits=("character", "anime", "mascot"),
      cites=("bancroft_2006", "mccloud_1993"),
      links=(("uses", "shape_psychology"), ("uses", "silhouette_readability"))),
]  # fmt: skip
