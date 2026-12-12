"""Production-aware art and pitfalls (including familiar AI-image habits).

Production entries are general shop practice; check them against the actual machine,
supplier and material. Pitfall entries about AI images are Claude's own observation from
generated images, with no published source."""

from __future__ import annotations

from idea_factory.knowledge.art_seed._node import n

R, F = "production", "pitfall"

NODES = [
    # Production ------------------------------------------------------------------------
    n("limited_ink_design", R, "Designing for spot-colour screen printing",
      "Each colour is a separate screen and pass; designs are built as flat spot colours, "
      "with the garment as a free colour.",
      why="Fewer colours cost less and register better, so the strongest screen-printed "
          "designs are conceived in a few flat inks; dark garments need a white underbase "
          "under bright colours.",
      use="Design in separations from the start (two to four inks); use the garment colour "
          "for shadows or highlights; overlap inks slightly (trap) where colours meet; avoid "
          "soft gradients or convert them to halftones.",
      fails="Photographic art with dozens of colours; colours butting with no trap; thin "
            "gaps that fill in.",
      signals=("flat separable colours", "photographic gradients"),
      vocab=("screen print", "spot colour", "separations", "plastisol", "underbase", "inks"),
      suits=("apparel", "screen print", "streetwear", "gym"),
      cites=("adam_robertson_2003", "tate_screenprint", "printmaking_bible_2008"),
      links=(("related", "limited_palette"), ("related", "value_structure"))),
    n("halftone_production", R, "Halftones for print",
      "Converting continuous tone into dots of a printable size and angle.",
      why="Screens and many processes can only print solid ink; dots create the illusion of "
          "tone, but dots too small wash out and screens at clashing angles cause moire.",
      use="Choose a coarse enough screen for the process and fabric; keep the smallest dots "
          "printable; prefer designed halftones (visible, graphic) to fake photographic tone.",
      fails="Tiny dots that disappear; moire on textured fabric.",
      signals=("printable dot size",),
      vocab=("halftone", "lpi", "dot gain", "moire", "screen"),
      suits=("screen print", "apparel"),
      cites=("adam_robertson_2003", "printmaking_bible_2008"),
      links=(("related", "stippling"),)),
    n("distressing_production", R, "Designed distress and knock-outs",
      "Wear patterns cut out of the ink so the garment shows through.",
      why="Real knock-out distress reduces ink, softens the hand of the print and suggests "
          "age; it works when it follows how ink actually cracks and wears.",
      use="Apply distress as knocked-out shapes, heavier at edges and high points; vary it; "
          "keep it off the key read (faces, key words).",
      fails="Uniform grunge overlay; distress cutting through the message.",
      signals=("distress concentrated where wear happens",),
      vocab=("distressed", "vintage wash", "cracked ink", "worn print", "knock out"),
      suits=("vintage", "apparel", "streetwear"),
      cites=("adam_robertson_2003",),
      links=(("related", "texture_surface"),)),
    n("laser_engraving_art", R, "Art for laser engraving",
      "Engraving turns value into burn depth or colour change; the material decides what "
      "light and dark mean.",
      why="Lasers mark (usually) darker on wood and leather and lighter on slate, anodised "
          "aluminium and coated metal; tone comes from line density or dithering, and wood "
          "grain changes results.",
      use="Design in line and solid shapes or planned dithering; invert the art for "
          "materials that engrave light; avoid large fills on wood (uneven); test on scrap; "
          "keep lines above the machine's minimum.",
      fails="Photographic gradients with no dither plan; tiny text that chars together; "
            "forgetting to invert for slate.",
      signals=("line or dither based tone", "fine detail below burn width"),
      vocab=("laser engraving", "engraved", "wood burn", "slate", "dithering", "xtool"),
      suits=("engraving", "luxury", "faith"),
      cites=("printmaking_bible_2008", "tate_engraving"),
      links=(("uses", "hatching_engraving_tone"), ("uses", "value_structure"))),
    n("embroidery_constraints", R, "Designing for embroidery",
      "Stitches have thickness and direction; small detail and gradients do not survive.",
      why="Thread can't make lines thinner than a stitch or text much smaller than about a "
          "quarter inch high; satin and fill stitches give texture and catch light by "
          "direction.",
      use="Simplify shapes, use few thread colours, keep text bold and short, design "
          "outlines as satin borders, avoid tiny gaps and gradients.",
      fails="Detailed illustrations; thin serif text; tiny holes that close up.",
      signals=("bold simple shapes with few colours", "fine detail"),
      vocab=("embroidery", "embroidered", "stitch", "satin stitch", "patch", "thread"),
      suits=("headwear", "apparel", "luxury"),
      cites=(),
      links=(("related", "headwear_design"),)),
    n("full_color_transfer", R, "Full-colour processes (DTF, DTG, sublimation)",
      "Processes that print photographic colour: direct-to-film transfers, direct-to-garment "
      "inkjet, dye sublimation on polyester.",
      why="They free the palette, but each has limits: DTG on dark shirts needs a white "
          "underbase, DTF edges and semi-transparent pixels show, sublimation only works on "
          "light polyester.",
      use="Give a clean transparent background with no semi-transparent haze or halo; avoid "
          "large solid areas on DTF (heavy hand); match the process to the garment.",
      fails="Soft drop shadows and glows on transparent backgrounds; sublimation art for "
            "cotton.",
      signals=("clean edges with no haze", "soft glows on transparency"),
      vocab=("dtf", "dtg", "sublimation", "full colour print", "transfer"),
      suits=("apparel", "dtf", "dtg"),
      cites=()),
    n("print_resolution_vector", R, "Resolution, vector and print size",
      "Print files need enough pixels at size (about 300 ppi) or vector paths for marks.",
      why="A 1024-pixel image is about 3.4 inches at 300 ppi; enlarging it softens edges. "
          "Vector marks scale without loss and are needed for cutting, embroidery "
          "digitising and many engraving jobs.",
      use="Plan the final print size; generate or upscale accordingly; trace logos and "
          "simple marks to vector and label traced art as traced.",
      fails="Low-resolution art at full-back size; auto-traced illustrations with lumpy curves.",
      signals=("enough pixels for the placement",),
      vocab=("resolution", "dpi", "ppi", "vector", "svg", "upscale", "print size"),
      suits=("apparel", "logo", "engraving"),
      cites=()),
    n("transparent_background", R, "Clean transparent backgrounds",
      "Print art usually needs the subject cut out with crisp, halo-free edges.",
      why="Remnants of a removed background (light halos, grey fringes, partial transparency) "
          "print as visible outlines, especially on dark garments.",
      use="Design on a flat background colour that is easy to remove, or with a deliberate "
          "shape boundary; check edges on black and white.",
      fails="Glows, drop shadows and soft edges that print as dirty fringes.",
      signals=("crisp edges on dark and light", "halo around the cut-out"),
      vocab=("transparent background", "png", "cut out", "knockout", "halo"),
      suits=("apparel", "dtf", "sticker"),
      cites=(),
      links=(("risks", "halo_cutout"),)),
    # Pitfalls --------------------------------------------------------------------------
    n("ai_generic_epic", F, "The generic epic look",
      "Default heroic poses, glowing auras, lightning, sparks, lens flares and smoke used "
      "to make anything feel important.",
      why="These effects are what image models fall back on when the idea is thin; viewers "
          "now read them as 'AI' and as filler, so they lower perceived quality.",
      use="Replace effects with an idea: a specific moment, an insider detail, a composition "
          "decision. Use one effect only if the concept needs it.",
      fails="Auras and lightning on every subject; 'epic' as the only emotion.",
      signals=("glow, aura or lightning without a reason", "heroic pose as default"),
      vocab=("epic", "glowing", "aura", "lightning", "sparks", "lens flare", "smoke"),
      cites=(),
      links=(("contrasts_with", "decisive_moment"),)),
    n("ai_oversaturation", F, "Oversaturated, over-sharpened rendering",
      "Every colour at full saturation and every edge equally sharp and detailed.",
      why="Without saturation and focus hierarchy nothing stands out and the image looks "
          "synthetic.",
      use="Mute the big areas; keep saturation and sharpness for the focal point.",
      signals=("uniform high saturation", "equal sharpness everywhere"),
      vocab=("oversaturated", "hdr", "vivid", "hyper detailed"),
      cites=(),
      links=(("related", "saturation_control"),)),
    n("ai_anatomy_errors", F, "Anatomy and object errors",
      "Extra or fused fingers, impossible joints, warped barbells and plates, melted "
      "equipment, asymmetric faces.",
      why="Image models assemble plausible textures without structure; one structural error "
          "breaks the viewer's trust in the whole piece.",
      use="Check hands, grips, joints, eyes and every mechanical object; prefer poses and "
          "crops that avoid complicated hands when they are not the point.",
      signals=("finger count and grip", "barbell and plate geometry", "joint direction"),
      vocab=("hands", "fingers", "anatomy error", "warped", "melted"),
      cites=(),
      links=(("related", "anatomy_structure"),)),
    n("ai_text_errors", F, "Lettering errors",
      "Misspelled words, invented glyphs, inconsistent repeated letters, text that melts "
      "into the art.",
      why="Text is read letter by letter; one wrong letter makes the product unusable and "
          "looks careless.",
      use="Check every word letter by letter against the intended text; keep words short; "
          "consider live lettering added after the art.",
      signals=("every letter matches the intended text", "gibberish glyphs"),
      vocab=("misspelled", "typo", "garbled text", "lettering error"),
      cites=()),
    n("ai_plastic_render", F, "Plastic digital sheen",
      "Smooth airbrushed skin, rubbery materials, no linework or brush evidence, the "
      "'digital painting' gloss.",
      why="It reads as no specific medium; choosing a real medium (ink, woodcut, gouache, "
          "screen print) gives the image texture, honesty and a point of view.",
      use="Name a concrete medium and its marks in the brief; ask for visible line or print "
          "texture.",
      signals=("no identifiable medium", "airbrushed surfaces"),
      vocab=("plastic", "airbrushed", "smooth", "digital painting", "cgi look"),
      cites=()),
    n("ai_default_centering", F, "Default front-and-centre composition",
      "Subject centred, facing the viewer, medium shot, on a plain or blurred background, "
      "every time.",
      why="It is the statistical average of images, so it carries no decision; repeated "
          "across a library it makes everything look the same.",
      use="Make a composition decision on purpose: crop, angle, scale, placement, viewpoint; "
          "keep centring when the piece is an emblem or icon and that is the idea.",
      signals=("centred frontal medium shot",),
      vocab=("centered", "symmetrical", "portrait", "front facing"),
      cites=(),
      links=(("alternative_to", "extreme_crop"),)),
    n("ai_detail_clutter", F, "Meaningless detail",
      "Filigree, particles, ornaments and textures everywhere, with no hierarchy.",
      why="Detail without purpose competes with the subject and fills in when printed "
          "small.",
      use="Concentrate detail at the focal point; leave calm areas; remove ornament that "
          "says nothing.",
      signals=("uniform detail density", "ornament without meaning"),
      vocab=("cluttered", "busy", "intricate", "ornate", "too much"),
      cites=(),
      links=(("related", "reduction"),)),
    n("ai_style_mush", F, "Style mush",
      "A blend of several styles with no point of view (half anime, half oil painting, "
      "half vector), the 'trending' look.",
      why="Coherent styles come from a medium and a culture; averages of many styles feel "
          "anonymous.",
      use="Commit to one medium and one tradition (and say why); mix styles only as a "
          "deliberate concept.",
      signals=("inconsistent rendering logic within the image",),
      vocab=("mixed styles", "generic style", "trending"),
      cites=()),
    n("cliche_imagery", F, "Visual and verbal clichés",
      "Lightbulbs for ideas, handshakes for trust, roaring lions for strength, 'no pain no "
      "gain' for training.",
      why="Clichés are understood instantly but felt by nobody; they signal that no thinking "
          "happened.",
      use="Name the cliché out loud, then find the specific, insider or surprising version "
          "of the same meaning.",
      signals=("first-thought symbol or phrase",),
      vocab=("cliche", "overused", "generic", "motivational quote"),
      cites=("koestler_1964",),
      links=(("related", "animal_symbolism"),)),
    n("kitsch_risk", F, "Kitsch and sentimentality",
      "Mass-produced sentiment: cute, sugary or pious imagery that asks for an emotion "
      "instead of earning it.",
      why="Kitsch flatters instead of engaging; audiences who care about a subject (faith, "
          "family) often find it cheapening.",
      use="Earn emotion through a specific idea, honest observation and restraint; use kitsch "
          "only knowingly, as irony.",
      signals=("sentimental cues without an idea",),
      vocab=("kitsch", "cheesy", "sentimental", "corny"),
      cites=("tate_kitsch",)),
    n("copying_risk", F, "Copying protected work",
      "Using existing characters, logos, famous artworks, brand marks or a living artist's "
      "distinctive style as the content of a design.",
      why="It creates rights problems and adds nothing; learning a principle (why a famous "
          "poster works) is different from reproducing its look.",
      use="Name the principle you are learning from a reference; change the subject, "
          "composition, palette and drawing language; declare fan art as fan art.",
      signals=("recognisable protected character or logo", "near-copy of a known work"),
      vocab=("copyright", "trademark", "fan art", "parody", "homage", "appropriation"),
      cites=("tate_appropriation",)),
    n("halo_cutout", F, "Cut-out halos and dirty edges",
      "Light or grey fringes around a subject after background removal.",
      why="Fringes print as an outline, especially white halos on dark garments.",
      use="Check edges against black and white; design with a crisp boundary; avoid soft "
          "glows near the edge.",
      signals=("light fringe around the subject on dark",),
      vocab=("halo", "fringe", "jagged edge", "background removal"),
      cites=(),
      links=(("related", "transparent_background"),)),
]  # fmt: skip
