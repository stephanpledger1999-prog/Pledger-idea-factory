"""Design principles, composition and colour."""

from __future__ import annotations

from idea_factory.knowledge.art_seed._node import n

P, C, K = "principle", "composition", "color"

NODES = [
    # Principles ------------------------------------------------------------------------
    n("figure_ground", P, "Figure and ground",
      "The eye splits an image into a figure (the thing) and a ground (everything else); "
      "designs read when that split is decisive.",
      why="Perception groups regions into objects in front of a background before it reads "
          "detail; an image with an ambiguous split makes the viewer work, one with a clean "
          "split reads in a glance, which is what a shirt seen across a room gets.",
      use="Squint or blur the design: the figure should survive as one clear shape. Give the "
          "figure a contrasting value from its ground, and a silhouette that names the subject.",
      breaks="Deliberately reversible figure-ground (two readings in one shape) is a strong "
             "idea device for logos and clever tees, when both readings are intended.",
      fails="Busy textures that touch the figure's edge; figure and ground at the same value; "
            "a subject lost in an equally detailed background.",
      signals=("silhouette readable when blurred", "value separation between subject and "
               "background", "accidental shapes formed by the ground"),
      vocab=("figure ground", "silhouette", "positive negative", "reversible", "readability"),
      suits=("apparel", "logo", "minimal", "engraving"),
      cites=("wertheimer_1923", "arnheim_1974", ("lidwell_2003", "Figure-Ground Relationship")),
      links=(("related", "negative_space"), ("related", "silhouette_readability"))),
    n("proximity_grouping", P, "Grouping by proximity and similarity",
      "Elements that sit close together, or look alike, are read as one group.",
      why="Gestalt grouping happens before conscious reading, so spacing and likeness tell the "
          "viewer what belongs together faster than any line or box can.",
      use="Keep a headline and its sub-line closer to each other than to the illustration; "
          "give related elements a shared colour, weight or shape so they read as a set.",
      breaks="Separating one element that 'should' belong to a group isolates it and makes it "
             "the focal point.",
      fails="Even spacing everywhere (nothing groups); a line of text equidistant from two "
            "blocks so it belongs to neither.",
      signals=("unequal spacing that clusters related parts", "stray elements floating "
               "between groups"),
      vocab=("proximity", "similarity", "gestalt", "grouping", "spacing"),
      cites=("wertheimer_1923", ("lidwell_2003", "Proximity; Similarity"), "arnheim_1974")),
    n("closure_continuation", P, "Closure and continuation",
      "The eye completes broken shapes and follows lines past where they stop.",
      why="Perception prefers complete, continuous forms; leaving part of a shape for the "
          "viewer to finish engages them and lets a design say more with less.",
      use="Break an outline where type or another form crosses it; let a contour imply the "
          "rest of an object; align elements on an implied line instead of drawing it.",
      fails="Gaps too large to bridge read as broken art; accidental alignments that pull the "
            "eye off the design.",
      signals=("implied shapes completed by the viewer", "lines that continue through gaps"),
      vocab=("closure", "continuation", "implied line", "broken outline", "gestalt"),
      suits=("logo", "minimal", "apparel"),
      cites=("wertheimer_1923", ("lidwell_2003", "Closure; Good Continuation"))),
    n("focal_point", P, "A single focal point",
      "One place the eye lands first; everything else supports it.",
      why="Attention is a scarce resource: a dominant element gives the viewer an entry point "
          "and makes the piece feel intentional; several equal contenders make it feel noisy.",
      use="Choose the one thing the piece is about. Give it the strongest contrast (value, "
          "size, colour, detail or isolation) and calm everything near it.",
      breaks="All-over patterns and maximalist collages have no single focus on purpose; they "
             "work when density itself is the message.",
      fails="Two or three elements fighting at the same strength; the focal point placed "
            "where print or a seam will cut it.",
      signals=("one element clearly dominant", "contrast concentrated at the subject",
               "competing hotspots"),
      vocab=("focal point", "emphasis", "dominance", "hero element", "entry point"),
      cites=("arnheim_1974", "dondis_1973", "lupton_phillips_2008"),
      links=(("pairs_with", "visual_hierarchy"),)),
    n("visual_hierarchy", P, "Visual hierarchy",
      "A deliberate order of seeing: first, second, third.",
      why="Viewers scan, then read. A clear order lets the message arrive in the order the "
          "designer intended (image, then hook line, then detail) instead of at random.",
      use="Write the order down before drawing. Separate the levels by size, weight, value, "
          "colour and space; three levels are usually enough for a garment graphic.",
      fails="Every element the same size and weight; the small print louder than the "
            "headline; decoration that outranks the message.",
      signals=("clear first, second and third read", "levels separated by size or weight"),
      vocab=("hierarchy", "reading order", "emphasis", "scale contrast", "levels"),
      suits=("typography", "poster", "apparel"),
      cites=("lupton_phillips_2008", ("lidwell_2003", "Hierarchy"), "lupton_2010"),
      links=(("pairs_with", "focal_point"), ("uses", "scale_contrast"))),
    n("contrast", P, "Contrast",
      "Difference between elements (value, size, colour, texture, shape, density) creates "
      "interest, separation and emphasis.",
      why="The visual system is built to detect differences; contrast is how a design gets "
          "noticed and how its parts are told apart. Value contrast carries the most.",
      use="Decide which contrast leads (usually value), and keep secondary contrasts smaller "
          "so they support rather than compete. Pair opposites: big and small, rough and "
          "clean, dense and empty.",
      breaks="Low-contrast, tone-on-tone work reads as quiet and premium, when the piece is "
             "meant to be discovered up close (tonal tees, embossing, engraving).",
      fails="Contrast everywhere (nothing stands out); contrast only in hue at equal value "
            "(vibrates, disappears in greyscale).",
      signals=("value range from dark to light", "one leading contrast", "flat mid-tones"),
      vocab=("contrast", "value contrast", "punch", "pop", "tone on tone"),
      cites=("dondis_1973", "arnheim_1974", "lupton_phillips_2008"),
      links=(("related", "value_structure"),)),
    n("balance", P, "Symmetric and asymmetric balance",
      "Visual weight distributed so the piece feels stable, or deliberately unstable.",
      why="Viewers sense weight (size, darkness, saturation, detail, isolation) around an "
          "axis; symmetry reads formal, iconic and calm, asymmetry reads lively and modern.",
      use="Use symmetry for crests, badges and sacred or ceremonial subjects; use asymmetry to "
          "create movement, balancing a large quiet mass with a small intense one.",
      breaks="Deliberate imbalance (everything crowded to one edge) creates tension that suits "
             "aggressive, urgent or uneasy subjects.",
      fails="Near-symmetry that looks like a mistake; a heavy element with nothing to answer it.",
      signals=("axis of symmetry", "counterweight between masses", "accidental near-symmetry"),
      vocab=("balance", "symmetry", "asymmetry", "visual weight", "equilibrium"),
      cites=("arnheim_1974", "dondis_1973", "wong_1972")),
    n("rhythm_repetition", P, "Rhythm and repetition",
      "Repeated elements set up a beat; varying the beat creates movement and surprise.",
      why="Repetition builds unity and expectation; a change in the pattern becomes an event "
          "the eye goes to.",
      use="Repeat a motif, line weight or interval to tie a piece together; break the "
          "repetition once at the point you want noticed (one plate a different colour).",
      fails="Mechanical repetition with no variation looks like clip art; too many different "
            "rhythms read as chaos.",
      signals=("repeated motif or interval", "one deliberate break in a pattern"),
      vocab=("rhythm", "repetition", "pattern", "beat", "interval", "motif"),
      suits=("pattern", "collection", "apparel"),
      cites=("wong_1972", "lupton_phillips_2008", "dondis_1973")),
    n("scale_contrast", P, "Scale and scale contrast",
      "Size relative to other elements and to the frame tells importance and creates drama.",
      why="Size is the most immediate signal of importance; an unexpected scale (a tiny figure "
          "in a vast space, a giant detail cropped by the frame) makes ordinary subjects "
          "feel monumental or intimate.",
      use="Make the size jump between levels decisive (not 10 percent, more like 3 times). Use "
          "a small subject in big space for solitude; oversize and crop for power.",
      fails="Everything medium-sized; scale steps so small they look accidental.",
      signals=("decisive size jumps", "subject scale relative to frame"),
      vocab=("scale", "oversized", "monumental", "tiny figure", "size contrast"),
      cites=("lupton_phillips_2008", "dondis_1973", "bang_1991")),
    n("negative_space", P, "Negative space",
      "The empty area around and between forms is a designed shape, not leftover.",
      why="Space isolates and therefore emphasises; it lets a design breathe, reads as "
          "confidence and premium restraint, and can carry a second image of its own.",
      use="Design the empty shapes as carefully as the forms. On apparel, let the garment "
          "colour be the negative space so fewer inks carry more.",
      breaks="Horror vacui (filling every gap) belongs to maximal, folk, metal and psychedelic "
             "work where density is the point.",
      fails="Awkward slivers of space; space that looks like something was forgotten; filling "
            "empty space out of fear.",
      signals=("intentional empty areas", "shapes formed by the gaps", "cramped edges"),
      vocab=("negative space", "white space", "breathing room", "empty space", "restraint"),
      suits=("minimal", "luxury", "logo", "apparel", "engraving"),
      cites=("lupton_phillips_2008", "edwards_1979", ("lidwell_2003", "Figure-Ground")),
      links=(("related", "figure_ground"), ("related", "ma_interval"))),
    n("ma_interval", P, "Ma: the meaningful interval",
      "A Japanese idea of space as an active interval that gives form its meaning.",
      why="Silence between notes makes music; an interval around a mark gives the mark weight "
          "and lets the viewer's imagination complete the scene.",
      use="Use a single gesture or small subject held in a large calm field; let asymmetry and "
          "emptiness carry mood.",
      fails="Read as 'emptiness as style' it becomes a generic minimal layout with nothing to "
            "say; the interval must hold tension.",
      signals=("single mark in a large calm field", "asymmetric placement with tension"),
      vocab=("ma", "japanese space", "interval", "stillness", "zen"),
      suits=("minimal", "luxury", "anime", "faith"),
      cites=("dow_1899", "koren_1994"),
      links=(("related", "negative_space"), ("related", "wabi_sabi"))),
    n("unity_variety", P, "Unity with variety",
      "A design (or collection) needs a shared language and enough variation to stay alive.",
      why="Unity makes parts belong together and read as intended; variety keeps attention. "
          "Too much unity is monotony; too much variety is chaos.",
      use="Fix a few constants (palette, line weight, type family, motif) and vary the rest "
          "(subject, composition, scale). In a collection, decide which levels are shared on "
          "purpose and which must differ.",
      fails="Each element drawn in a different style; a collection that is one design in "
            "three colours.",
      signals=("consistent line weight and palette", "varied subjects within a system"),
      vocab=("unity", "variety", "cohesion", "system", "collection", "consistency"),
      suits=("collection", "brand"),
      cites=("dondis_1973", "wong_1972", "wheeler_2003")),
    n("reduction", P, "Reduction and economy",
      "Removing everything that does not serve the idea until each element is necessary.",
      why="Fewer elements are read faster, remembered longer and reproduce better; economy "
          "also signals confidence. A design is finished when nothing more can be removed.",
      use="List every element and ask what it adds. Merge two weak elements into one strong "
          "one; replace descriptive detail with one telling detail.",
      breaks="Ornament and abundance are the point in baroque, folk, maximal and celebratory "
             "work; reduce there by organising, not by deleting.",
      fails="Reduced until the idea is gone (generic minimalism); 'clean' with no point of view.",
      signals=("few elements each doing work", "decorative leftovers"),
      vocab=("simplify", "less is more", "economy", "essential", "pare down", "clean"),
      suits=("minimal", "logo", "luxury"),
      cites=("rand_1947", "hofmann_1965", "lupton_phillips_2008"),
      links=(("contrasts_with", "maximalism"),)),
    n("tension_dynamism", P, "Tension and dynamism",
      "Diagonals, near-collisions, cropping and imbalance make a still image feel charged.",
      why="Horizontal and vertical read as rest; diagonals and forms about to touch or fall "
          "read as motion and energy because the viewer anticipates what happens next.",
      use="Tilt the main axis, bring forms close to touching, crop into the action, place the "
          "subject just off balance. Good for sport, rebellion, urgency.",
      fails="Every element tilted (no stable reference, just messy); motion lines added to a "
            "static pose instead of designing the pose.",
      signals=("dominant diagonals", "near-touching forms", "cropped action"),
      vocab=("dynamic", "energy", "tension", "movement", "aggressive", "action"),
      suits=("gym", "streetwear", "anime", "sport"),
      cites=("arnheim_1974", "bang_1991", "kandinsky_1926"),
      links=(("uses", "diagonal_composition"),)),
    n("shape_psychology", P, "Shape language",
      "Basic shapes carry associations: circles soft and whole, squares stable, triangles "
      "directed, sharp or dangerous.",
      why="Picture-making leans on bodily experience: rounded things are safe to touch, "
          "pointed things are not, flat bases do not fall. Characters and marks built on one "
          "dominant shape read their personality instantly.",
      use="Build a character or emblem on one dominant shape that matches its role, with "
          "secondary shapes for contrast (a square brute with a small round face).",
      fails="Mixed shape languages with no dominant one; using the cliché pairing only "
            "(villain equals triangle) with nothing personal.",
      signals=("one dominant base shape", "shape contrast between parts"),
      vocab=("shape language", "circles squares triangles", "character design", "silhouette"),
      suits=("character", "anime", "logo"),
      cites=("bang_1991", "bancroft_2006", "kandinsky_1926")),
    # Composition -----------------------------------------------------------------------
    n("value_structure", C, "Value structure (notan)",
      "Plan the image first as two or three flat values; colour and detail come after.",
      why="Value carries form, depth and readability; an image with a strong light-dark "
          "pattern reads from a distance and survives one-colour printing, engraving and "
          "greyscale.",
      use="Make a thumbnail in black and white (or three greys) before anything else. Group "
          "values into big connected masses; keep the darkest dark and lightest light at the "
          "focal point.",
      fails="Values scattered in small spots (spotty, noisy); everything mid-grey.",
      signals=("works as a two-value thumbnail", "big connected light and dark masses"),
      vocab=("notan", "value", "light and dark", "two tone", "thumbnail", "tonal design"),
      suits=("engraving", "screen print", "apparel", "poster", "woodcut"),
      cites=("dow_1899", "gurney_2010", "tate_tone"),
      links=(("related", "contrast"), ("related", "limited_ink_design"))),
    n("rule_of_thirds", C, "Thirds and off-centre placement",
      "Placing the subject near a third line instead of the centre creates movement and room.",
      why="An off-centre subject sets up a relationship with the empty side (where it looks or "
          "moves), which feels more natural and narrative than a dead-centre placement.",
      use="Use for scenes, landscapes and posters with a direction of gaze or motion; give "
          "the subject space to look or move into.",
      breaks="Garment chest prints, badges, icons and sacred subjects are usually stronger "
             "centred; thirds is a habit, not a law.",
      fails="Applied mechanically to emblems; subject facing out of the frame.",
      signals=("subject on a third", "space in the direction of gaze"),
      vocab=("rule of thirds", "off centre", "placement"),
      suits=("poster", "illustration", "scene"),
      cites=(("lidwell_2003", "Rule of Thirds"), "tate_composition"),
      links=(("alternative_to", "centered_emblem"),)),
    n("golden_ratio_caution", C, "Proportion systems (with a caution about the golden ratio)",
      "Consistent proportions (modular grids, ratios such as 1:2 or 2:3, the golden ratio) "
      "give a design internal order.",
      why="Repeating one ratio across sizes and spaces creates a felt coherence. The claim "
          "that the golden ratio is inherently more beautiful is not supported by evidence; "
          "its value is consistency, not magic.",
      use="Pick one ratio and use it for type sizes, margins and element sizes. Do not justify "
          "a design by overlaying spirals.",
      fails="Retrofitting golden spirals onto finished work; proportion systems that override "
            "what looks right.",
      signals=("consistent proportional relationships", "arbitrary sizes"),
      vocab=("golden ratio", "proportion", "modular scale", "fibonacci", "ratio"),
      cites=("elam_2001", "markowsky_1992", ("lidwell_2003", "Golden Ratio"))),
    n("centered_emblem", C, "Centred emblem or badge",
      "A compact, usually symmetric unit (crest, seal, badge) built to be read as one mark.",
      why="A closed shape reads as an object and as membership (team, club, order, brand); "
          "it scales well from chest print to cap patch and carries heritage associations.",
      use="Enclose the subject in a containing shape (circle, shield, arch); integrate type on "
          "a path or banner; keep internal detail proportional to the final size.",
      fails="The default for everything (every design becomes a circle badge); detail that "
            "fills in at small size; type on a curve with poor spacing.",
      signals=("containing shape", "symmetric internal layout", "type on a path or banner"),
      vocab=("badge", "crest", "seal", "emblem", "patch", "lockup", "roundel"),
      suits=("apparel", "headwear", "gym", "brand", "vintage", "collegiate"),
      cites=("fox_davies_1909", "airey_2009"),
      links=(("related", "heraldry"), ("alternative_to", "rule_of_thirds"))),
    n("diagonal_composition", C, "Diagonal composition",
      "The main forms run along a diagonal axis of the frame.",
      why="A diagonal is the longest line in a rectangle and reads as motion, effort or "
          "falling; it turns a static subject into an event.",
      use="Align the subject's action line (a lift, a swing, a sword) with a diagonal; balance "
          "it with a quieter counter-diagonal or horizontal base.",
      fails="Tilting the whole picture (dutch angle) without designing the action; diagonals "
            "that lead the eye out of the frame.",
      signals=("strong diagonal action line", "eye led out of the frame"),
      vocab=("diagonal", "action line", "dynamic angle", "motion"),
      suits=("gym", "sport", "anime", "action"),
      cites=("arnheim_1974", "bang_1991", "loomis_1943"),
      links=(("part_of", "tension_dynamism"),)),
    n("triangular_composition", C, "Triangle and pyramid composition",
      "Main forms arranged in a stable triangle (or an inverted, unstable one).",
      why="A broad-based triangle reads as solid, enduring and grounded (long used for "
          "sacred and heroic groups); inverted, it reads as precarious.",
      use="Build a group or a figure with arms and weight into a pyramid for gravity and "
          "dignity; invert it for tension.",
      fails="Every group stacked into the same pyramid; triangle so obvious it feels diagrammatic.",
      signals=("triangular arrangement of masses", "stable base"),
      vocab=("pyramid", "triangle", "stable", "monumental"),
      suits=("faith", "heroic", "poster"),
      cites=("arnheim_1974", "gombrich_1950")),
    n("frame_within_frame", C, "Frame within a frame",
      "An internal frame (window, arch, door, ring, panel) isolates and points to the subject.",
      why="The inner frame adds depth, focus and a sense of looking in; arches and circles "
          "also carry sacred and portal associations.",
      use="Use an arch, circle or panel to hold the subject; let one element break out of the "
          "frame to add energy.",
      fails="Frames that compete with the subject; break-outs on every piece.",
      signals=("internal frame isolating the subject", "element breaking the frame"),
      vocab=("frame", "arch", "window", "portal", "panel", "break the frame"),
      suits=("faith", "poster", "anime", "art nouveau"),
      cites=("arnheim_1974", "eisner_1985")),
    n("extreme_crop", C, "Extreme crop",
      "Cutting the subject with the frame so only a telling fragment remains.",
      why="The viewer completes the cropped subject in their head (closure), which feels "
          "closer, more intimate and more confident than showing everything.",
      use="Crop to the most expressive part (an eye, a gripping hand, chalked knuckles); keep "
          "enough to identify the whole.",
      fails="Crops at joints or ambiguous points that read as mistakes; crops that remove the "
            "identifying feature.",
      signals=("subject cut by the frame edge", "fragment that implies the whole"),
      vocab=("crop", "close up", "fragment", "tight framing", "detail"),
      suits=("apparel", "streetwear", "anime", "editorial"),
      cites=("lupton_phillips_2008", "mccloud_1993"),
      links=(("uses", "closure_continuation"),)),
    n("depth_layering", C, "Foreground, middle ground, background",
      "Separating the image into planes creates depth and a stage for the subject.",
      why="Overlap, scale change, value and detail fading with distance (atmospheric "
          "perspective) give a flat surface depth, and let the subject sit in a world.",
      use="Give each plane its own value range; keep the most contrast and detail in the "
          "plane of the subject; overlap forms to state what is in front.",
      fails="All planes at equal detail and contrast (flat clutter); depth effects on a design "
            "that should be graphic and flat.",
      signals=("overlapping planes", "detail and contrast fall off with distance"),
      vocab=("depth", "layers", "foreground", "background", "atmospheric perspective"),
      suits=("illustration", "poster", "anime"),
      cites=("loomis_1951", "gurney_2010", "tate_perspective")),
    n("grid_system", C, "Grid systems",
      "A structure of columns, rows and margins that places every element.",
      why="Shared alignments make many parts look like one decision; a grid makes type-led "
          "designs calm, rational and easy to extend into a series.",
      use="Set margins and a column or modular grid before placing type and image; align "
          "edges, not centres; let a few elements span columns for emphasis.",
      breaks="Breaking the grid on purpose (one element crossing it) gives energy against an "
             "established order; the order has to be visible first.",
      fails="Elements almost aligned; grids so rigid that nothing has emphasis.",
      signals=("shared alignment edges", "consistent margins", "near-misses in alignment"),
      vocab=("grid", "alignment", "columns", "swiss", "modular", "layout"),
      suits=("typography", "poster", "minimal", "editorial"),
      cites=("muller_brockmann_1981", "samara_2002", "lupton_phillips_2008"),
      links=(("part_of", "international_typographic_style"),)),
    n("radial_composition", C, "Radial composition",
      "Elements radiate from or circle a centre.",
      why="Radiating lines pull the eye to the centre and read as energy, glory, explosion or "
          "the sun; circular arrangements read as wholeness and ritual.",
      use="Place the subject at the hub; use rays, halos or concentric bands; vary ray length "
          "and spacing so it is not mechanical.",
      fails="Sunburst as a lazy backdrop for any subject; rays that overpower the centre.",
      signals=("rays or rings centred on the subject",),
      vocab=("radial", "sunburst", "rays", "halo", "mandala", "concentric"),
      suits=("faith", "vintage", "psychedelic", "badge"),
      cites=("arnheim_1974", "wong_1972")),
    n("eye_path", C, "Designed eye path",
      "The route the eye travels through an image, steered by lines, gaze, contrast and "
      "placement.",
      why="Eyes follow edges, gazes and pointing forms; a designed path makes sure the viewer "
          "meets the image, then the words, then the detail, and stays inside the frame.",
      use="Use the subject's gaze and gesture, leading lines and stepping contrasts to route "
          "the eye; close the loop so it returns to the focal point.",
      fails="Elements pointing out of the frame; text placed where nothing leads to it.",
      signals=("gaze and lines lead to the focal point", "eye exits the frame"),
      vocab=("eye flow", "leading lines", "gaze", "reading path"),
      cites=("arnheim_1974", "bang_1991", "eisner_1985")),
    n("silhouette_readability", C, "Silhouette readability",
      "The subject identifiable from its outline alone.",
      why="At distance and in one colour only the outline survives; a distinctive silhouette "
          "makes a character or object recognisable and the print legible.",
      use="Fill the subject solid black and check it still reads; open up gaps between limbs "
          "and body; turn the pose so the defining parts are in profile.",
      fails="Limbs overlapping the torso; frontal poses with no telling contour.",
      signals=("distinctive outline", "negative gaps between limbs"),
      vocab=("silhouette", "readability", "outline", "pose", "shape"),
      suits=("character", "anime", "apparel", "logo", "engraving"),
      cites=("bancroft_2006", "loomis_1943"),
      links=(("related", "figure_ground"),)),
    # Colour ----------------------------------------------------------------------------
    n("value_over_hue", K, "Value does the work, hue gets the credit",
      "Readability and form come from light-dark differences; hue is secondary.",
      why="The visual system resolves luminance contrast faster and at finer detail than hue "
          "contrast; two colours of equal value blur together even when the hues differ.",
      use="Check every palette in greyscale. Pick hues after the value plan; separate "
          "touching colours by value.",
      fails="Red on green, blue on purple at equal value; a palette that only works in colour.",
      signals=("palette holds up in greyscale", "equal-value colour edges that vibrate"),
      vocab=("value", "luminance", "greyscale check", "contrast"),
      cites=("gurney_2010", "albers_1963", "itten_1961"),
      links=(("related", "value_structure"),)),
    n("simultaneous_contrast", K, "Colour is relative (simultaneous contrast)",
      "A colour changes appearance with what surrounds it.",
      why="Perception judges colour by relation: the same grey looks lighter on black than on "
          "white, and a neutral picks up the complement of its neighbour.",
      use="Choose colours in place, against the garment or background they will sit on, not "
          "as swatches; use surrounding colour to make a small accent glow.",
      fails="Palettes chosen on white and printed on black; an accent that dies next to a "
            "louder neighbour.",
      signals=("colour shifts caused by surroundings", "accent glowing against complement"),
      vocab=("colour relativity", "simultaneous contrast", "interaction of colour"),
      cites=("albers_1963", "itten_1961")),
    n("complementary_scheme", K, "Complementary accents",
      "Opposite hues intensify each other; a small complementary accent draws the eye.",
      why="Complements maximise hue contrast and make each other look more saturated, so a "
          "small area of one in a field of the other becomes a focal point.",
      use="Use a large field of one and a small, precise accent of the other; mute one of the "
          "pair if both are large.",
      fails="Equal amounts of saturated complements (vibration, cheapness); complements at "
            "equal value side by side.",
      signals=("small complementary accent at focal point", "vibrating equal-area complements"),
      vocab=("complementary", "accent colour", "opposites", "pop"),
      cites=("itten_1961", "tate_complementary", "albers_1963")),
    n("analogous_harmony", K, "Analogous harmony",
      "Neighbouring hues (for example red, orange, gold) feel unified and atmospheric.",
      why="Shared hue components make colours belong together and set one mood strongly; "
          "contrast then has to come from value and saturation.",
      use="Choose three to four neighbours with one dominant; add a neutral; get punch from "
          "value range rather than hue jumps.",
      fails="Low value range, so everything is a muddy mid-tone.",
      signals=("hues from one sector of the wheel", "value range carries contrast"),
      vocab=("analogous", "harmonious", "warm palette", "cool palette", "monochromatic"),
      cites=("itten_1961", "gurney_2010")),
    n("limited_palette", K, "Limited palette",
      "Two to four colours used with discipline.",
      why="Fewer colours create a recognisable identity, unify a piece or collection, read "
          "from distance, and match how screen printing and many processes actually work.",
      use="Choose a dominant, a secondary and an accent (roughly 60/30/10 by area), plus the "
          "garment colour as a free colour.",
      fails="'Limited' palettes where every colour is equally loud; adding a colour to fix a "
            "composition problem.",
      signals=("two to four colours", "garment colour used as one of them"),
      vocab=("limited palette", "two colour", "spot colour", "duotone", "three colour"),
      suits=("screen print", "apparel", "brand", "collection", "vintage"),
      cites=("gurney_2010", "adam_robertson_2003"),
      links=(("related", "limited_ink_design"),)),
    n("color_temperature", K, "Colour temperature",
      "Warm and cool colours, and warm-cool contrast, set light, space and mood.",
      why="Warm colours read as near, active and lit; cool colours as far, calm and shaded. A "
          "warm light with cool shadows (or the reverse) reads as real light.",
      use="Decide the light's temperature first; make shadows the opposite temperature; use a "
          "warm focal point in a cool field to pull attention.",
      fails="Everything one temperature with no relief; random warm and cool patches.",
      signals=("consistent light temperature", "temperature contrast at focal point"),
      vocab=("warm", "cool", "temperature", "golden hour", "cold light"),
      cites=("gurney_2010", "itten_1961")),
    n("saturation_control", K, "Saturation control",
      "Keep most colour muted so a few saturated notes sing.",
      why="Saturation reads as intensity; when everything is saturated nothing is, and the "
          "image looks synthetic. Greyed colours make the saturated ones feel brilliant.",
      use="Mute large areas, saturate only the focal point or accent; check that the most "
          "saturated colour is where attention should go.",
      fails="Uniformly maxed saturation (the 'AI poster' look); mud from greying everything.",
      signals=("saturation concentrated at focal point", "uniformly maxed saturation"),
      vocab=("saturation", "muted", "vibrant", "chroma", "desaturated"),
      cites=("gurney_2010", "albers_1963"),
      links=(("related", "ai_oversaturation"),)),
    n("color_meaning_context", K, "Colour meaning depends on culture and context",
      "Colours carry associations (red danger or luck, white purity or mourning, gold value), "
      "but they are learned, cultural and situational, not universal laws.",
      why="Research finds real effects of colour on perception and behaviour, but they depend "
          "on context, culture and expectations; simple charts of 'colour emotions' overclaim.",
      use="Choose colour meaning for this audience and this subject: what does the community "
          "already use (team colours, liturgical colours, subculture codes)? Test against the "
          "subject, not a chart.",
      fails="Using a colour-emotion chart as proof; importing meanings across cultures.",
      signals=("colour meaning fits the audience's codes",),
      vocab=("colour psychology", "colour meaning", "symbolic colour", "liturgical colours"),
      cites=("elliot_maier_2014", "ferguson_1954", "itten_1961")),
    n("black_gold_luxury", K, "Black, charcoal and metallic gold",
      "A near-neutral dark field with a restrained metallic or gold accent.",
      why="Dark fields read as night, depth and seriousness; gold is historically tied to "
          "value, sacred light and reward. Restraint keeps it premium; abundance turns it "
          "into costume.",
      use="Let black or charcoal carry most of the area; use gold for one element (a line, a "
          "mark, the key word). Prefer flat gold or foil-like tone to rendered shiny chrome.",
      fails="Gradient 'gold' that looks plastic; gold on everything; low contrast gold on "
            "brown-black.",
      signals=("gold limited to one element", "rendered chrome gradients"),
      vocab=("black and gold", "metallic", "foil", "premium", "luxury", "charcoal"),
      suits=("luxury", "brand", "faith", "gym"),
      cites=("gombrich_1950", "wheeler_2003"),
      links=(("part_of", "luxury_restraint"),)),
    n("dark_garment_color", K, "Colour on dark garments",
      "Designing for a black or washed garment means designing with light inks on dark.",
      why="On dark fabric the garment is the darkest value; light inks carry the image, and "
          "colours shift (need an underbase in screen printing), so value planning reverses.",
      use="Plan the design as light on dark from the start; use the garment as the shadow "
          "colour; keep mid-tones few; test the palette against the actual garment colour.",
      fails="Art designed on white then dropped on black (muddy darks, lost outlines).",
      signals=("design reads light on dark", "dark outlines lost against fabric"),
      vocab=("black tee", "dark garment", "white ink", "underbase", "washed black"),
      suits=("apparel", "streetwear", "gym", "gothic"),
      cites=("adam_robertson_2003",),
      links=(("related", "limited_ink_design"),)),
]  # fmt: skip
