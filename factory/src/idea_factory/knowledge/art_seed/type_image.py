"""Typography and lettering, illustration techniques, and drawing."""

from __future__ import annotations

from idea_factory.knowledge.art_seed._node import n

T, IL, D = "typography", "illustration", "drawing"

NODES = [
    # Typography ------------------------------------------------------------------------
    n("type_classification", T, "Type classification and what each class says",
      "Typefaces fall into families with histories: humanist and old-style serifs, "
      "transitional, didone (high contrast), slab, grotesque, neo-grotesque, geometric and "
      "humanist sans, scripts, blackletter and display faces.",
      why="Each class carries the time and use it came from: didones read fashion and luxury, "
          "slabs read industrial and athletic, geometric sans reads modern and engineered, "
          "humanist faces read warm and literate, blackletter reads old-world, gothic or "
          "rebellious. Readers feel this even without the names.",
      use="Name the voice the words need first (calm authority, street swagger, sacred, "
          "playful), then pick the class whose history speaks that way.",
      fails="Choosing a face by novelty; a class whose history fights the message (a "
            "wedding script on a deadlift tee).",
      signals=("type class consistent with the message's voice",),
      vocab=("serif", "sans serif", "didone", "slab", "grotesque", "geometric", "humanist",
             "blackletter", "script", "display", "typeface"),
      suits=("typography", "brand", "apparel"),
      cites=("kane_2002", "lupton_2010", "bringhurst_1992", "google_fonts_knowledge")),
    n("type_pairing", T, "Pairing typefaces",
      "Combine faces that contrast clearly in role while sharing something underneath.",
      why="Two faces that are almost alike look like a mistake; two that differ in every way "
          "look unrelated. Clear contrast of role (display versus support) plus a shared trait "
          "(proportion, era, stroke logic) reads as intentional.",
      use="Use one expressive display face for the hook and one quiet face for support; or "
          "one superfamily in different weights and widths. Rarely more than two families.",
      fails="Two scripts; two similar grotesques; a third face added for variety.",
      signals=("two faces with distinct roles", "conflicting similar faces"),
      vocab=("font pairing", "type pairing", "superfamily", "display and text"),
      suits=("typography", "brand", "poster"),
      cites=("lupton_2010", "bringhurst_1992", "google_fonts_knowledge"),
      links=(("related", "type_classification"),)),
    n("letterspacing_kerning", T, "Spacing: kerning, tracking and word space",
      "Letters should look evenly spaced, which means optically, not mathematically, even.",
      why="Uneven gaps (a hole between 'A' and 'V', crowded 'rn' that reads 'm') break words "
          "into pieces and make lettering look amateur; good spacing makes short slogans "
          "read as one confident unit.",
      use="Kern capital pairs by eye; track out all-caps slightly; tighten big display type; "
          "never letterspace lowercase text much. Check spacing at the final size, upside down.",
      fails="Default spacing on large caps; arcs and paths that open gaps on the outer curve.",
      signals=("even optical spacing", "holes between capital pairs", "touching letters"),
      vocab=("kerning", "tracking", "letterspacing", "spacing", "optical spacing"),
      suits=("typography", "apparel", "logo"),
      cites=("bringhurst_1992", "lupton_2010", "cheng_2005")),
    n("lettering_vs_type", T, "Custom lettering versus set type",
      "Lettering is drawn for one phrase; type is a system of reusable letters.",
      why="Drawn lettering can bend, connect, ligate and interlock with the image, which makes "
          "a short slogan feel like part of the artwork rather than a caption.",
      use="For a short apparel phrase, consider lettering that shares the illustration's line "
          "and texture; for longer copy or a brand system, use real type.",
      fails="Inconsistent letter shapes (two different 'R's); illegible flourishes; lettering "
            "that ignores the image's line quality.",
      signals=("letters drawn to fit the composition", "inconsistent repeated letters"),
      vocab=("lettering", "hand lettering", "custom type", "wordmark", "ligature"),
      suits=("apparel", "streetwear", "logo", "typography"),
      cites=("willen_strals_2009", "cheng_2005")),
    n("word_image_relation", T, "Words and image: anchorage and relay",
      "Text can pin down what an image means (anchorage) or add something the image does "
      "not show (relay).",
      why="An image alone is open to many readings; a caption chooses one. The strongest "
          "slogan tees let words and picture each do half the joke or half the idea, so "
          "neither is redundant.",
      use="Avoid captions that describe the picture ('lift heavy' under a barbell). Make the "
          "words turn the image (an unexpected label, a deadpan line under an epic picture).",
      fails="Redundant text that repeats the picture; text and image that tell two unrelated "
            "stories.",
      signals=("words and image add up to more than either", "caption repeats picture"),
      vocab=("slogan", "caption", "text and image", "anchorage", "relay", "copy"),
      suits=("apparel", "humor", "typography", "gym"),
      cites=("barthes_1964", "mccloud_1993"),
      links=(("related", "incongruity_humor"), ("related", "visual_metaphor"))),
    n("type_hierarchy", T, "Typographic hierarchy",
      "Size, weight, width, case and colour separate the levels of a text.",
      why="Readers need to know what to read first; contrasting one property strongly works "
          "better than changing several properties a little.",
      use="Change one or two properties per level, decisively; keep the support line small "
          "and quiet so the hook line owns the piece.",
      fails="Five sizes and three weights; every word emphasised.",
      signals=("decisive size or weight steps between levels",),
      vocab=("type hierarchy", "headline", "subhead", "weight", "case"),
      cites=("lupton_2010", "kane_2002"),
      links=(("part_of", "visual_hierarchy"),)),
    n("legibility_at_distance", T, "Legibility at distance and small sizes",
      "Text on apparel, caps and signs is read quickly, from far away, on moving fabric.",
      why="Thin strokes, tight counters, high-contrast hairlines and busy scripts fill in or "
          "vanish when printed small or seen from metres away.",
      use="Check the smallest letter at actual print size; keep strokes and counters open; "
          "use bolder weights and fewer words for chest prints and cap fronts.",
      breaks="Hard-to-read type can be the point (black metal logos, experimental posters) "
             "when the audience is meant to decode it.",
      fails="Script taglines at one inch high; hairline serifs in embroidery.",
      signals=("open counters at print size", "hairlines that will vanish"),
      vocab=("legibility", "readability", "small text", "minimum size"),
      suits=("apparel", "headwear", "embroidery", "engraving"),
      cites=("bringhurst_1992", "kane_2002"),
      links=(("related", "embroidery_constraints"),)),
    n("blackletter", T, "Blackletter",
      "Broken, angular scripts descended from medieval European book hands.",
      why="Its history gives it old-world authority, sacredness and (through later uses in "
          "metal, hip-hop, tattoo and chicano lettering) defiance and street credibility.",
      use="Use for one or two words, big; pair with a clean sans for support; be aware of its "
          "political history in some contexts and avoid those associations.",
      fails="Long sentences in blackletter; mixing several blackletter styles; illegible caps.",
      signals=("broken angular strokes", "blackletter used for a short word"),
      vocab=("blackletter", "gothic lettering", "old english", "fraktur", "textura"),
      suits=("gothic", "streetwear", "metal", "tattoo", "faith"),
      cites=("kane_2002", "meggs_purvis"),
      links=(("related", "gothic_dark"), ("related", "tattoo_traditional"))),
    n("script_brush_lettering", T, "Script and brush lettering",
      "Connected or brush-made letters with visible stroke rhythm.",
      why="The trace of a hand reads as human, energetic and personal; consistent stroke "
          "angle and rhythm make it feel skilled rather than messy.",
      use="Keep one slant and one contrast logic; give it a clean baseline or a deliberate "
          "bounce; pair with simple caps; let a swash lead into the image.",
      fails="Script in all caps; inconsistent slants; brush fonts with obviously repeating "
            "letters.",
      signals=("consistent slant and stroke rhythm", "repeated identical brush letters"),
      vocab=("script", "brush lettering", "signature", "swash", "calligraphy"),
      suits=("streetwear", "vintage", "surf", "apparel"),
      cites=("willen_strals_2009", "cheng_2005")),
    n("athletic_collegiate_type", T, "Athletic, collegiate and varsity type",
      "Heavy slabs, block letters, arched names, outlines and numbers from sports uniforms.",
      why="These forms are tied to teams, membership and competition; they turn a word into "
          "a jersey and the wearer into a team member.",
      use="Arch a word over a central number or mascot; use outline and inline layers; keep "
          "the letterforms heavy and simple so they read at distance.",
      fails="Collegiate as costume with no team idea; arches with bad spacing; too many "
            "outline layers for the process.",
      signals=("arched block letters", "jersey numbers", "layered outlines"),
      vocab=("varsity", "collegiate", "athletic", "jersey", "block letters", "team"),
      suits=("gym", "sport", "streetwear", "apparel"),
      cites=("heller_chwast_2011", "willen_strals_2009"),
      links=(("related", "centered_emblem"),)),
    n("type_as_image", T, "Type as image",
      "Letters arranged, distorted or drawn so the words themselves form a picture.",
      why="When the form of the words acts out their meaning (a word that buckles under "
          "weight), the reader gets the idea twice, which is memorable and witty.",
      use="Let one word do the action (stretch, break, stack, bend); keep it readable; use a "
          "single idea per word.",
      fails="Distortion for its own sake; warps that destroy letter recognition.",
      signals=("letterform behaviour expresses meaning", "arbitrary warping"),
      vocab=("expressive type", "calligram", "typographic illustration", "word art"),
      suits=("typography", "humor", "poster", "apparel"),
      cites=("lupton_2010", "poynor_2003", "willen_strals_2009")),
    n("type_on_path", T, "Type on curves and paths",
      "Text following an arc, circle or banner, typical of badges and seals.",
      why="It binds words to a shape and reads as a stamp of identity; it also introduces "
          "spacing and legibility problems that must be fixed by eye.",
      use="Run top text clockwise and bottom text reading left to right; adjust tracking so "
          "the outer curve doesn't open gaps; keep words short.",
      fails="Upside-down bottom text; letters splaying on tight curves; too much text on a ring.",
      signals=("arched text with even spacing", "splayed letters on curves"),
      vocab=("text on path", "arched text", "circle text", "banner", "seal"),
      suits=("badge", "headwear", "vintage", "logo"),
      cites=("airey_2009", "lupton_2010"),
      links=(("part_of", "centered_emblem"),)),
    n("dimensional_type", T, "Outline, inline, drop shadow and dimensional type",
      "Layers around and inside letters create depth, signage nostalgia and pop.",
      why="Extra layers separate type from busy backgrounds and recall signs, packaging and "
          "jerseys; each layer also costs legibility and print colours.",
      use="Use one dimensional effect consistently; keep the light direction of shadows the "
          "same as the illustration's; count layers against ink limits.",
      fails="Bevel and emboss effects; shadows lit from the wrong side; outline gaps that fill "
            "in when printed.",
      signals=("consistent shadow direction", "plastic bevel effects"),
      vocab=("drop shadow", "outline", "inline", "3d type", "extruded", "dimensional"),
      suits=("vintage", "streetwear", "sport", "pop"),
      cites=("heller_chwast_2011", "willen_strals_2009")),
    # Illustration ----------------------------------------------------------------------
    n("line_weight", IL, "Line weight",
      "Varying the thickness of lines to describe form, light, depth and importance.",
      why="Thick lines advance and anchor, thin lines recede and describe detail; outer "
          "contours heavier than inner lines make a drawing read as solid and graphic.",
      use="Heavier outer contour, lighter interior lines; thicken lines on the shadow side and "
          "where forms overlap; thin them toward light and distance.",
      fails="Uniform monoline everywhere (flat, clip-art); line weights that ignore the light.",
      signals=("heavier contours than interior lines", "uniform monoline"),
      vocab=("line weight", "inking", "contour", "outline", "monoline"),
      suits=("illustration", "tattoo", "anime", "apparel", "engraving"),
      cites=("janson_2003", "loomis_1951")),
    n("hatching_engraving_tone", IL, "Hatching, cross-hatching and engraved tone",
      "Building tone from parallel and crossing lines, as in engraving, etching and "
      "banknote art.",
      why="Line-built tone prints in one colour, survives laser engraving and screen printing "
          "without halftones, and carries a crafted, heritage feeling. Line direction can "
          "follow the form and describe it.",
      use="Let hatching follow the form's contour; keep spacing consistent within a tone; "
          "leave pure white for highlights; plan line thickness for the process's minimum.",
      fails="Hatching in random directions; lines too fine for the process; grey mush from "
            "over-crossed areas.",
      signals=("lines follow the form", "line spacing too tight to reproduce"),
      vocab=("hatching", "cross hatching", "engraving style", "etching", "line art", "banknote"),
      suits=("engraving", "luxury", "vintage", "faith", "screen print"),
      cites=("printmaking_bible_2008", "tate_engraving", "janson_2003"),
      links=(("related", "laser_engraving_art"),)),
    n("stippling", IL, "Stippling and dot tone",
      "Tone made from dots, by hand or as a halftone screen.",
      why="Dot density reads as tone at distance and as texture up close; halftones are also "
          "the visual language of print, comics and pop art.",
      use="Use stippling for soft gradients in one ink; choose halftone dot size and angle for "
          "the process; make dots big enough to hold.",
      fails="Dots too small to print; moiré from clashing screens; halftone used to fake "
            "texture on everything.",
      signals=("dot-built tone", "dots below printable size"),
      vocab=("stipple", "halftone", "dot screen", "ben day dots", "pointillism"),
      suits=("screen print", "pop", "vintage", "engraving"),
      cites=("printmaking_bible_2008", "meggs_purvis"),
      links=(("related", "halftone_production"),)),
    n("flat_graphic", IL, "Flat graphic shapes",
      "Solid colour shapes with no rendered shading, defined by edges and colour blocks.",
      why="Flat shapes read instantly, scale anywhere, print cleanly and feel modern, poster-"
          "like or iconic; their success depends entirely on shape design and colour.",
      use="Design strong silhouettes and interlocking shapes; use two or three values per "
          "form at most; get depth from overlap and value, not gradients.",
      fails="Generic corporate flat illustration (rubbery limbs, faceless people); flat "
            "colours chosen with no value plan.",
      signals=("solid colour shapes", "generic corporate flat figures"),
      vocab=("flat", "vector", "graphic", "solid shapes", "minimal illustration"),
      suits=("minimal", "poster", "logo", "apparel"),
      cites=("hofmann_1965", "heller_chwast_2011")),
    n("relief_print_look", IL, "Woodcut and linocut character",
      "Bold carved marks, strong black and white, visible gouge texture.",
      why="The carving process forces simplification and decisive contrast; the marks show "
          "the hand and the material, which reads as authentic, raw and timeless.",
      use="Think in carved white shapes on black (or the reverse); let the gouge direction "
          "describe form; keep a few large areas of solid black.",
      fails="Digital 'woodcut' filters with uniform texture; detail too fine to have been carved.",
      signals=("carved white marks on black", "uniform filter texture"),
      vocab=("woodcut", "linocut", "relief print", "block print", "carved"),
      suits=("engraving", "faith", "folk", "apparel", "screen print"),
      cites=("tate_woodcut", "tate_linocut", "printmaking_bible_2008"),
      links=(("related", "german_expressionism"),)),
    n("ink_wash_brush", IL, "Ink wash and brush painting",
      "Diluted ink and expressive brush strokes, from East Asian ink painting to modern "
      "illustration.",
      why="A few confident strokes and graded washes suggest form, mood and atmosphere with "
          "great economy; the visible decision of each stroke reads as mastery.",
      use="Plan big shapes in few strokes; leave paper white as light and mist; vary dry "
          "brush and wet wash for texture.",
      fails="Overworked, muddy washes; 'zen' brush cliches (enso circle, bamboo) with no idea.",
      signals=("confident single strokes", "graded washes and paper white"),
      vocab=("ink wash", "sumi-e", "brush painting", "dry brush", "calligraphic"),
      suits=("anime", "minimal", "luxury", "japanese"),
      cites=("dow_1899", "gombrich_1950"),
      links=(("related", "ma_interval"),)),
    n("cel_shading", IL, "Cel shading and anime rendering",
      "Hard-edged shadow shapes (one or two tones) over flat base colours, with clean line art.",
      why="Graphic shadow shapes read clearly, animate and print well, and are central to the "
          "anime and manga visual language; designed shadow shapes also add drama.",
      use="Decide one light source; design shadow shapes as deliberate graphic forms; add a "
          "rim light or highlight sparingly.",
      fails="Soft airbrushed gradients mixed with hard cel shapes; shadows that ignore the "
            "light source.",
      signals=("hard-edged shadow shapes", "single consistent light"),
      vocab=("cel shading", "anime style", "toon shading", "hard shadows"),
      suits=("anime", "character", "apparel"),
      cites=("lamarre_2009", "schodt_1983"),
      links=(("part_of", "anime_manga_language"),)),
    n("abstraction_ladder", IL, "Degree of abstraction",
      "Every image sits between realistic depiction and simple icon; choose the level.",
      why="Simple, iconic faces invite viewers to identify with them (they can see "
          "themselves); detailed rendering makes a subject specific and other. Comics often "
          "combine iconic characters with detailed settings.",
      use="Choose abstraction for the job: iconic for marks and relatable mascots, detailed "
          "for awe or specificity; keep it consistent within one piece.",
      fails="Inconsistent levels (a photoreal hand on a cartoon body) by accident.",
      signals=("consistent level of stylisation",),
      vocab=("abstraction", "stylisation", "iconic", "realism", "simplified"),
      suits=("character", "logo", "anime"),
      cites=("mccloud_1993", "lamarre_2009")),
    n("texture_surface", IL, "Texture and surface",
      "Visible grain, paper, print wear, brush or material texture.",
      why="Texture gives tactility and age, separates areas without extra colours, and "
          "softens the sterile look of digital images.",
      use="Use texture with purpose (wear on a vintage tee, grain on a print look); vary it "
          "by area; keep it at a printable scale.",
      fails="One distress overlay on everything; texture at a scale that becomes noise or "
            "breaks the print.",
      signals=("purposeful texture by area", "uniform overlay texture"),
      vocab=("texture", "grain", "distressed", "worn", "grunge", "paper texture"),
      suits=("vintage", "streetwear", "grunge", "apparel"),
      cites=("wong_1972", "adam_robertson_2003"),
      links=(("related", "distressing_production"),)),
    n("mascot_character_mark", IL, "Mascot and character marks",
      "A character designed to represent a team, brand or idea.",
      why="A face and attitude are remembered and loved more readily than abstract marks; "
          "a mascot carries tone (fierce, funny, loyal) instantly.",
      use="Give it one clear attitude, a strong silhouette, limited colours and a pose that "
          "acts out the brand's idea; design it to work tiny.",
      fails="Generic snarling animal; too much detail; a mascot with no idea beyond the animal.",
      signals=("clear attitude", "works at small size"),
      vocab=("mascot", "character logo", "team mascot", "brand character"),
      suits=("gym", "sport", "brand", "streetwear"),
      cites=("bancroft_2006", "airey_2009"),
      links=(("uses", "shape_psychology"),)),
    # Drawing ---------------------------------------------------------------------------
    n("gesture_line_of_action", D, "Gesture and line of action",
      "One flowing line through the body that carries the pose's energy.",
      why="Viewers read a pose's intent from its overall curve before any anatomy; a clear "
          "line of action makes figures feel alive, stiff ones feel like mannequins.",
      use="Start with a C or S curve through the spine and limbs; push it further than "
          "feels natural; build anatomy on top.",
      fails="Stiff, symmetrical poses; action described by motion lines instead of the body.",
      signals=("clear curve through the figure", "stiff vertical poses"),
      vocab=("gesture", "line of action", "pose", "dynamic pose"),
      suits=("character", "anime", "gym", "sport"),
      cites=("hogarth_1970", "loomis_1943", "bancroft_2006")),
    n("anatomy_structure", D, "Anatomy and structure",
      "Believable proportion, landmarks, joints and muscle groups under the style.",
      why="Even stylised figures read as wrong when joints bend impossibly or muscles sit in "
          "the wrong place; knowledge of structure lets a style exaggerate convincingly. "
          "Hands, feet and gripping are where errors show first.",
      use="Check proportions (head units), joint directions, how hands wrap around a bar, "
          "how weight compresses one side; exaggerate on top of correct structure.",
      fails="Extra or fused fingers; muscles drawn as random bumps; limbs that change length.",
      signals=("correct hand and grip structure", "consistent limb lengths", "plausible joints"),
      vocab=("anatomy", "proportion", "hands", "muscles", "physique", "body"),
      suits=("gym", "character", "anime", "illustration"),
      cites=("loomis_1943", "hogarth_1970"),
      links=(("risks", "ai_anatomy_errors"),)),
    n("perspective_basics", D, "Linear perspective",
      "Converging lines to vanishing points (one, two or three-point) give believable space.",
      why="Consistent convergence tells the viewer where they stand; low horizons make "
          "subjects heroic, high horizons make them small or observed.",
      use="Choose the eye level for the emotion you want; keep all receding lines consistent; "
          "use strong worm's-eye views for power.",
      fails="Objects on different horizons in one scene; equipment (barbells, benches) drawn "
            "with impossible perspective.",
      signals=("consistent horizon and vanishing points", "objects in conflicting perspective"),
      vocab=("perspective", "vanishing point", "eye level", "worm's eye", "bird's eye"),
      suits=("illustration", "anime", "poster"),
      cites=("loomis_1951", "tate_perspective")),
    n("foreshortening", D, "Foreshortening",
      "Forms pointing toward the viewer compress in length and grow in size.",
      why="It throws a limb or object into the viewer's space, the most dramatic depth cue, "
          "much used in action comics and anime.",
      use="Overlap forms front to back; enlarge the nearest form strongly; keep the "
          "silhouette readable.",
      fails="Foreshortened limbs that read as short limbs; overlaps in the wrong order.",
      signals=("forms thrust toward viewer", "confusing overlaps"),
      vocab=("foreshortening", "punch toward viewer", "dramatic angle"),
      suits=("anime", "action", "gym"),
      cites=("tate_foreshortening", "hogarth_1970")),
    n("light_logic", D, "Consistent light",
      "One designed light situation with form shadows, cast shadows and reflected light.",
      why="Consistent light makes form believable and sets mood (top light heroic, under-light "
          "sinister, rim light dramatic); inconsistent light is one of the quickest tells of "
          "an assembled or generated image.",
      use="Decide the key light's direction and colour; separate form and cast shadows; add "
          "rim light to separate the subject from a dark ground.",
      fails="Highlights from several directions; shadows that contradict each other.",
      signals=("shadows agree on one light direction", "contradictory highlights"),
      vocab=("lighting", "light source", "rim light", "shadow", "backlight"),
      suits=("illustration", "anime", "poster"),
      cites=("gurney_2010", "loomis_1951")),
    n("chiaroscuro_drama", D, "Chiaroscuro and dramatic light",
      "Strong light-dark contrast modelling forms out of deep shadow.",
      why="Pools of light in darkness direct attention and add gravity, mystery and "
          "sacredness; it is a long tradition in religious and baroque painting.",
      use="Let most of the image fall into shadow; light only what matters; keep the shadow "
          "shapes simple.",
      fails="Darkness everywhere so the subject is lost; 'moody' lighting on a playful idea.",
      signals=("subject lit from darkness", "lost subject in murky darks"),
      vocab=("chiaroscuro", "dramatic lighting", "tenebrism", "dark and light", "moody"),
      suits=("faith", "gothic", "luxury", "poster"),
      cites=("tate_chiaroscuro", "gombrich_1950", "tate_baroque")),
    n("exaggeration", D, "Purposeful exaggeration",
      "Pushing proportion, pose and expression beyond reality to make the idea clearer.",
      why="Caricature and cartoon exaggerate what matters and drop the rest; the viewer reads "
          "the exaggerated feature as the meaning.",
      use="Choose one or two traits to push (the trapezius of a lifter, the grin of a "
          "gremlin); keep the rest restrained so the push reads.",
      fails="Everything exaggerated equally; exaggeration that reads as an anatomy mistake.",
      signals=("one or two pushed traits", "uniform distortion"),
      vocab=("exaggeration", "caricature", "cartoon", "push the pose"),
      suits=("humor", "character", "gym", "mascot"),
      cites=("bancroft_2006", "mccloud_1993")),
    n("weight_and_balance", D, "Weight, balance and force",
      "Figures and objects feel heavy when their balance, compression and strain are drawn.",
      why="Viewers feel weight through the body's response (braced legs, compressed spine, "
          "bent bar, shifted hips); a heavy load drawn without strain looks fake.",
      use="Place the centre of gravity over the base of support; show compression and "
          "bracing; let objects deform under load (a bending bar, a flexing plate stack).",
      fails="A loaded barbell held like a broom; figures floating over the ground.",
      signals=("visible strain and bracing", "centre of gravity over support"),
      vocab=("weight", "balance", "strain", "heavy", "centre of gravity", "force"),
      suits=("gym", "sport", "character"),
      cites=("loomis_1943", "hogarth_1970")),
]  # fmt: skip
