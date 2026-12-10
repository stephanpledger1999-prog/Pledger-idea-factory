"""Starting knowledge for the Equipment and Manufacturing Registry (ADR 0021).

This is a starting point, not a limit: people add categories, types, models, processes,
materials and rules, and equipment research proposes more. Every fact carries its evidence:

- Machine specifications marked `sourced` were read from the cited page on 2026-12-10;
  nobody has checked them against the machine, so none is `verified`.
- Material rules marked `sourced` cite a manufacturer or lab safety page. Rules marked
  `ai_generated` are general shop knowledge written by Claude and still need a source.
- Artwork constraints per process are general practice (`ai_generated`), not a machine's
  documented limits.

No machine here is owned: the registry is knowledge, not inventory.
"""

from __future__ import annotations

from typing import Any

# Categories (slug, name, synonyms, [(type slug, type name, synonyms)]). The three process
# areas that already existed under Products and Manufacturing (laser_engraving,
# screen_printing, embroidery) move under their equipment category.
_T = tuple[str, str, tuple[str, ...]]
CATEGORIES: list[tuple[str, str, tuple[str, ...], list[_T]]] = [
    ("laser_processing", "Laser engraving and cutting", ("laser", "laser cutter", "engraver"), [
        ("co2_laser", "CO2 laser", ("co2 laser cutter", "glass tube laser")),
        ("diode_laser", "Diode laser", ("blue laser", "diode engraver")),
        ("fiber_laser", "Fiber laser", ("fibre laser", "metal marking laser")),
        ("infrared_laser", "Infrared (1064 nm) laser module", ("ir laser", "1064nm")),
        ("uv_laser", "UV laser marker", ("355nm laser",)),
        ("galvo_laser", "Galvo laser", ("galvanometer laser",)),
    ]),
    ("uv_printing", "UV printing", ("uv printer", "uv flatbed"), [
        ("flatbed_uv_printer", "Flatbed UV printer", ("desktop uv printer",)),
        ("rotary_uv_printer", "Rotary UV printing", ("cylinder uv printing", "tumbler uv")),
        ("large_format_uv_printer", "Large-format UV printer", ("wide format uv",)),
    ]),
    ("uv_dtf_printing", "UV DTF printing", ("uv dtf", "uv transfer stickers"), [
        ("uv_dtf_printer", "UV DTF printer", ("uv dtf sticker printer",)),
        ("uv_dtf_laminator", "UV DTF laminator", ("ab film laminator",)),
    ]),
    ("dtf_printing", "DTF printing", ("direct to film", "dtf transfer"), [
        ("dtf_printer", "DTF printer", ("direct-to-film printer",)),
        ("dtf_powder_shaker", "DTF powder shaker", ("powder shaker",)),
        ("dtf_curing_oven", "DTF curing oven", ("dtf oven",)),
    ]),
    ("dtg_printing", "DTG printing", ("direct to garment",), [
        ("dtg_printer", "DTG printer", ("direct-to-garment printer",)),
        ("pretreatment_machine", "Pretreatment machine", ("pretreat sprayer",)),
    ]),
    ("sublimation", "Sublimation", ("dye sublimation", "dye-sub"), [
        ("sublimation_printer", "Sublimation printer", ("dye sublimation printer",)),
        ("large_format_sublimation_printer", "Large-format sublimation printer", ()),
        ("mug_press", "Mug press", ("mug heat press",)),
        ("tumbler_press", "Tumbler press", ("tumbler heat press",)),
    ]),
    ("screen_printing_equipment", "Screen printing", ("silkscreen", "serigraphy"), [
        ("manual_screen_press", "Manual screen press", ("screen printing press",)),
        ("automatic_screen_press", "Automatic screen press", ()),
        ("exposure_unit", "Screen exposure unit", ()),
        ("flash_dryer", "Flash dryer", ("flash cure",)),
        ("conveyor_dryer", "Conveyor dryer", ("tunnel dryer",)),
    ]),
    ("heat_transfer", "Heat transfer", ("heat press", "htv application"), [
        ("clamshell_heat_press", "Clamshell heat press", ()),
        ("swing_away_heat_press", "Swing-away heat press", ()),
        ("hat_press", "Hat press", ("cap heat press",)),
        ("auto_heat_press", "Auto-open heat press", ("pneumatic heat press",)),
    ]),
    ("embroidery_equipment", "Embroidery", ("embroidery machine",), [
        ("single_needle_embroidery", "Single-needle embroidery machine", ("home embroidery",)),
        ("multi_needle_embroidery", "Multi-needle embroidery machine", ("commercial embroidery",)),
        ("cap_embroidery_attachment", "Cap embroidery frame", ("cap driver", "hat hoop")),
    ]),
    ("sewing_textile", "Sewing and textile manufacturing", ("cut and sew", "textile"), [
        ("sewing_machine", "Sewing machine", ("lockstitch",)),
        ("serger", "Serger / overlock", ("overlocker",)),
        ("coverstitch_machine", "Coverstitch machine", ()),
        ("industrial_sewing_machine", "Industrial sewing machine", ()),
        ("fabric_cutter", "Fabric cutter", ("cloth cutter", "rotary fabric cutter")),
        ("knitting_machine", "Knitting machine", ("knit machine",)),
    ]),
    ("additive_manufacturing", "3D printing", ("3d printer", "additive manufacturing"), [
        ("fdm_printer", "FDM printer", ("fff printer", "filament printer")),
        ("resin_printer", "Resin printer (MSLA/SLA)", ("sla printer", "msla")),
        ("sls_printer", "SLS printer", ("powder bed printer",)),
        ("multi_material_printer", "Multi-material printer", ("multi color 3d printer",)),
    ]),
    ("cnc_machining", "CNC machining", ("cnc",), [
        ("cnc_router", "CNC router", ("cnc carving machine",)),
        ("desktop_cnc_mill", "Desktop CNC mill", ("cnc mill",)),
        ("cnc_lathe", "CNC lathe", ()),
        ("cnc_plasma", "CNC plasma cutter", ("plasma table",)),
    ]),
    ("vinyl_cutting", "Vinyl cutting", ("cutting plotter",), [
        ("vinyl_cutter", "Vinyl cutter", ("sign cutter",)),
        ("craft_cutter", "Craft cutting machine", ("cricut", "cameo")),
        ("print_and_cut", "Print-and-cut system", ()),
    ]),
    ("jewelry_manufacturing", "Jewelry manufacturing", ("jewellery making",), [
        ("jewelry_casting_machine", "Jewelry casting machine", ("vacuum casting machine",)),
        ("rolling_mill", "Rolling mill", ()),
        ("jewelry_polisher", "Jewelry polisher", ("tumbler polisher",)),
        ("castable_resin_printer", "Castable-resin printer", ("wax printer",)),
        ("ultrasonic_cleaner", "Ultrasonic cleaner", ()),
    ]),
    ("metal_casting", "Metal casting", ("foundry",), [
        ("melting_furnace", "Melting furnace", ("induction furnace", "crucible furnace")),
        ("centrifugal_caster", "Centrifugal caster", ()),
        ("sand_casting", "Sand casting setup", ()),
    ]),
    ("resin_casting", "Resin casting", ("epoxy casting",), [
        ("pressure_pot", "Pressure pot", ()),
        ("vacuum_chamber", "Vacuum degassing chamber", ()),
        ("silicone_mold_making", "Silicone mold making", ("mould making",)),
        ("uv_resin_curing", "UV resin curing", ()),
    ]),
    ("injection_molding", "Injection molding", ("injection moulding",), [
        ("benchtop_injection_molder", "Benchtop injection molder", ()),
        ("industrial_injection_molder", "Industrial injection molder", ()),
    ]),
    ("woodworking", "Woodworking", ("joinery",), [
        ("table_saw", "Table saw", ()),
        ("bandsaw", "Bandsaw", ()),
        ("scroll_saw", "Scroll saw", ()),
        ("wood_lathe", "Wood lathe", ()),
        ("router_table", "Router table", ()),
        ("planer_jointer", "Planer and jointer", ()),
    ]),
    ("metalworking", "Metalworking", ("metal fabrication",), [
        ("welder", "Welder", ("mig welder", "tig welder")),
        ("metal_brake", "Sheet metal brake", ()),
        ("metal_stamping", "Metal stamping tools", ("hand stamping",)),
        ("metal_shear", "Metal shear", ()),
    ]),
    ("leatherworking", "Leatherworking", ("leathercraft",), [
        ("leather_sewing_machine", "Leather sewing machine", ()),
        ("leather_skiver", "Leather skiver / splitter", ()),
        ("clicker_press", "Clicker press", ("die press",)),
        ("leather_stamping", "Leather stamping and tooling", ("leather tooling",)),
    ]),
    ("glass_manufacturing", "Glass manufacturing", ("glasswork",), [
        ("sandblast_cabinet", "Sandblast cabinet", ("glass etching cabinet",)),
        ("glass_kiln", "Glass kiln", ("fusing kiln",)),
        ("glass_cutter", "Glass cutting tools", ()),
    ]),
    ("ceramics", "Ceramics", ("pottery",), [
        ("pottery_wheel", "Pottery wheel", ()),
        ("ceramic_kiln", "Ceramic kiln", ()),
        ("slip_casting", "Slip casting", ()),
    ]),
    ("packaging_manufacturing", "Packaging manufacturing", ("packaging production",), [
        ("label_printer", "Label printer", ()),
        ("box_cutting_plotter", "Box cutting plotter", ("sample maker",)),
        ("foil_stamper", "Hot foil stamping machine", ("hot foil",)),
        ("shrink_wrapper", "Shrink wrapper", ()),
    ]),
    ("surface_finishing", "Surface finishing", ("finishing",), [
        ("sandblaster", "Sandblaster", ("media blaster",)),
        ("powder_coating", "Powder coating setup", ()),
        ("cerakote", "Cerakote / ceramic coating", ()),
        ("polishing_station", "Polishing station", ("buffing wheel",)),
        ("paint_booth", "Paint and spray booth", ("airbrush station",)),
        ("anodizing", "Anodizing setup", ()),
    ]),
    ("industrial_manufacturing", "Industrial manufacturing", ("factory production",), [
        ("die_cutting_press", "Die-cutting press", ()),
        ("industrial_stamping_press", "Stamping press", ()),
        ("laser_tube_cutter", "Laser tube cutter", ()),
    ]),
    ("design_software", "Digital design and production software", ("software", "cad"), [
        ("vector_design_software", "Vector design software", ("illustrator", "inkscape")),
        ("laser_control_software", "Laser control software", ("lightburn", "xtool studio")),
        ("rip_software", "RIP software", ("raster image processor",)),
        ("embroidery_digitizing_software", "Embroidery digitizing software", ("digitizing",)),
        ("cad_3d_software", "3D CAD software", ("fusion 360", "blender", "rhino")),
        ("slicer_software", "Slicer software", ("bambu studio", "chitubox")),
        ("cam_software", "CAM software", ("toolpaths",)),
    ]),
]  # fmt: skip

# Existing process areas re-parented under their equipment category.
REPARENT = {
    "laser_engraving": "laser_processing",
    "screen_printing": "screen_printing_equipment",
    "embroidery": "embroidery_equipment",
}

_ART = "ai_generated"  # artwork constraints are general practice, not a machine's limits


def _art(color: str, max_colors: int | None, **kw: Any) -> dict[str, Any]:
    return {"color_mode": color, "max_colors": max_colors, "evidence": _ART, **kw}


# (slug, name, category, description, food_safe, art constraints)
PROCESSES: list[tuple[str, str, str, str, str, dict[str, Any]]] = [
    ("laser_engraving", "Laser engraving", "laser_processing",
     "Removing or darkening the surface with a laser beam.", "conditional",
     _art("grayscale", 1, min_detail_mm=0.2, vector=False,
          guidance="High contrast, 1-bit or grayscale only; detail survives to about 0.2 mm; "
          "the material's own colour is the 'ink' (wood darkens, anodized aluminium turns "
          "white, slate turns pale); no colour, no soft glows on light woods.")),
    ("laser_cutting", "Laser cutting", "laser_processing",
     "Cutting through sheet material with a laser.", "unknown",
     _art("none", 0, min_detail_mm=0.5, vector=True,
          guidance="Closed vector outlines; every island needs a bridge or it falls out; "
          "kerf about 0.1-0.2 mm; thin necks under 1 mm break in wood.")),
    ("laser_marking", "Laser marking (metal)", "laser_processing",
     "Marking metal or some plastics with a fiber or IR laser.", "conditional",
     _art("grayscale", 1, min_detail_mm=0.05, vector=False,
          guidance="Very fine detail possible; colour marking on stainless needs tuned "
          "settings and is not reliable without tests; keep it monochrome.")),
    ("uv_printing", "UV printing", "uv_printing",
     "Printing UV-cured ink straight onto rigid or curved objects.", "no",
     _art("full_color", None, white_ink=True, varnish=True, min_detail_mm=0.1, vector=False,
          guidance="Full colour with a white underbase on dark or clear surfaces; raised "
          "varnish or texture is possible on some printers; keep critical detail away from "
          "edges and curves; not for food-contact surfaces.")),
    ("uv_dtf_transfer", "UV DTF transfer", "uv_dtf_printing",
     "Printing UV-cured stickers on film that are transferred onto hard surfaces.", "no",
     _art("full_color", None, white_ink=True, min_detail_mm=0.3, vector=False,
          guidance="Full colour with white; shapes must be one connected piece or easy to "
          "weed; avoid hairline gaps; not for food-contact or dishwasher surfaces.")),
    ("dtf_transfer", "DTF transfer", "dtf_printing",
     "Printing on film, powdering with adhesive, curing, then heat pressing onto fabric.",
     "unknown",
     _art("full_color", None, white_ink=True, transparent_background=True, min_detail_mm=0.5,
          vector=False,
          guidance="Detailed full-colour art on a transparent background; avoid semi-"
          "transparent pixels and soft drop shadows (they print as a white haze); lines at "
          "least about 0.5 mm; works on any garment colour.")),
    ("dtg_printing", "DTG printing", "dtg_printing",
     "Inkjet printing straight onto garments.", "unknown",
     _art("full_color", None, white_ink=True, min_detail_mm=0.5, vector=False,
          guidance="Full colour photo-style art; best on cotton; dark garments need a white "
          "underbase and pretreatment; avoid large solid areas on dark shirts (feel).")),
    ("sublimation", "Sublimation", "sublimation",
     "Dye turned to gas by heat bonding into polyester or polymer-coated blanks.",
     "conditional",
     _art("full_color", None, white_ink=False, all_over=True, vector=False,
          guidance="Full colour, edge to edge, no white ink: white areas show the blank; "
          "only light or white polyester or polymer-coated blanks.")),
    ("screen_printing", "Screen printing", "screen_printing_equipment",
     "Pushing ink through a stencil screen, one screen per colour.", "unknown",
     _art("spot_color", 6, halftones=True, min_detail_mm=0.3, vector=True,
          guidance="Limited spot colours (each colour is a screen and a setup cost: 1-3 "
          "is cheapest); no gradients except halftones; thin lines at least 0.3 mm.")),
    ("heat_pressing", "Heat pressing", "heat_transfer",
     "Applying transfers (DTF, HTV, sublimation) with heat and pressure.", "unknown",
     _art("depends", None, guidance="Follows the transfer being applied.")),
    ("htv_application", "Heat transfer vinyl", "heat_transfer",
     "Cutting coloured heat-transfer vinyl and pressing it onto fabric.", "unknown",
     _art("spot_color", 3, min_detail_mm=1.0, vector=True,
          guidance="Solid shapes, 1-3 colours (each colour is a separate layer), no "
          "gradients, nothing thinner than about 1 mm (it won't weed or stay on).")),
    ("embroidery", "Embroidery", "embroidery_equipment",
     "Stitching a design with thread.", "unknown",
     _art("thread_colors", 8, min_detail_mm=1.0, min_text_mm=5, vector=True,
          guidance="Simplified shapes, 4-8 thread colours (each change costs time; a home "
          "single-needle machine stops for every colour), no gradients or photo detail, "
          "text at least about 5 mm tall, satin columns under about 7-10 mm wide; needs "
          "digitizing into stitches before it can run.")),
    ("sewing", "Sewing and garment construction", "sewing_textile",
     "Cutting and sewing fabric into products.", "unknown",
     _art("depends", None, guidance="Art placed on panels before or after sewing.")),
    ("fdm_printing", "FDM 3D printing", "additive_manufacturing",
     "Building objects layer by layer from melted filament.", "conditional",
     _art("model", None, min_wall_mm=0.8, overhangs_deg=45,
          guidance="A 3D model, not a picture: walls at least about 0.8 mm, overhangs under "
          "about 45 degrees or supports, visible layer lines.")),
    ("resin_printing", "Resin 3D printing", "additive_manufacturing",
     "Curing liquid photopolymer layer by layer.", "no",
     _art("model", None, min_wall_mm=0.5,
          guidance="A 3D model with fine detail; hollow parts need drain holes; uncured "
          "resin is a skin sensitizer.")),
    ("cnc_routing", "CNC routing and carving", "cnc_machining",
     "Cutting and carving with a spinning bit.", "conditional",
     _art("depth_map", None, min_detail_mm=1.0, undercuts=False,
          guidance="Relief or 2.5D geometry (a depth map or toolpaths), no undercuts, "
          "inside corners rounded to the bit radius.")),
    ("cnc_milling", "CNC milling", "cnc_machining",
     "Milling metal or plastic parts.", "conditional",
     _art("model", None, undercuts=False, guidance="Machinable geometry, no undercuts.")),
    ("vinyl_cutting", "Vinyl cutting", "vinyl_cutting",
     "Cutting adhesive or heat-transfer vinyl with a blade.", "unknown",
     _art("spot_color", 3, min_detail_mm=1.0, vector=True,
          guidance="Solid single-colour shapes per layer, weedable (no hairline islands), "
          "nothing under about 1 mm.")),
    ("lost_wax_casting", "Lost-wax casting", "jewelry_manufacturing",
     "Casting metal into a mould made from a wax or castable-resin pattern.", "conditional",
     _art("model", None, min_wall_mm=0.6,
          guidance="A concept for later CAD modelling: walls at least about 0.6-0.8 mm, "
          "no paper-thin parts, think about sprue placement and stone settings.")),
    ("metal_casting", "Metal casting", "metal_casting",
     "Pouring molten metal into a mould.", "conditional",
     _art("model", None, guidance="Solid forms with draft angles.")),
    ("resin_casting", "Resin casting", "resin_casting",
     "Pouring epoxy or polyurethane resin into moulds.", "no",
     _art("model", None, guidance="Forms that release from a silicone mould.")),
    ("injection_molding", "Injection molding", "injection_molding",
     "Injecting molten plastic into a steel or aluminium mould.", "conditional",
     _art("model", None, guidance="Uniform walls, draft angles, no undercuts unless "
          "the mould has slides.")),
    ("woodworking", "Woodworking", "woodworking",
     "Sawing, joining, turning and finishing wood.", "conditional",
     _art("model", None, guidance="Shapes that follow the grain.")),
    ("welding", "Welding and metal fabrication", "metalworking",
     "Joining and forming metal.", "unknown",
     _art("model", None, guidance="Fabricated forms.")),
    ("metal_stamping", "Metal stamping", "metalworking",
     "Stamping letters and marks into metal.", "unknown",
     _art("none", 0, guidance="Letters and simple marks only.")),
    ("leather_stamping", "Leather stamping and tooling", "leatherworking",
     "Pressing marks and tooling into vegetable-tanned leather.", "unknown",
     _art("none", 0, guidance="Bold shapes without colour; detail limited by the stamp.")),
    ("leather_sewing", "Leather sewing", "leatherworking",
     "Stitching leather goods.", "unknown", _art("depends", None, guidance="")),
    ("glass_etching", "Glass etching (sandblast)", "glass_manufacturing",
     "Frosting glass with abrasive through a stencil.", "conditional",
     _art("grayscale", 1, vector=True, guidance="One-colour frosted art from a stencil.")),
    ("glass_fusing", "Glass fusing", "glass_manufacturing",
     "Fusing glass pieces in a kiln.", "conditional", _art("full_color", None, guidance="")),
    ("ceramic_forming", "Ceramic forming and firing", "ceramics",
     "Forming clay and firing it in a kiln.", "conditional",
     _art("full_color", None, guidance="Glaze colours shift in firing.")),
    ("die_cutting", "Die cutting", "packaging_manufacturing",
     "Cutting shapes with a steel-rule die.", "unknown",
     _art("none", 0, vector=True, guidance="Simple closed outlines.")),
    ("foil_stamping", "Hot foil stamping", "packaging_manufacturing",
     "Pressing metallic foil with a heated die.", "unknown",
     _art("spot_color", 1, min_detail_mm=0.3, vector=True,
          guidance="One foil colour per die, solid areas, no gradients.")),
    ("label_printing", "Label printing", "packaging_manufacturing",
     "Printing labels and stickers.", "unknown", _art("full_color", None, guidance="")),
    ("powder_coating", "Powder coating", "surface_finishing",
     "Electrostatic powder baked onto metal.", "conditional",
     _art("spot_color", 1, guidance="Solid colours.")),
    ("painting", "Painting and airbrushing", "surface_finishing",
     "Hand or spray painting.", "conditional", _art("full_color", None, guidance="")),
    ("polishing", "Polishing", "surface_finishing", "Buffing to a finish.", "unknown",
     _art("none", 0, guidance="")),
    ("sandblasting", "Sandblasting", "surface_finishing",
     "Abrasive blasting for texture or cleaning.", "unknown", _art("none", 0, guidance="")),
    ("hand_finishing", "Hand finishing and assembly", "industrial_manufacturing",
     "Manual assembly, finishing and packing.", "unknown", _art("none", 0, guidance="")),
]  # fmt: skip

# (slug, name, family, synonyms, hazards)
MATERIALS: list[tuple[str, str, str, tuple[str, ...], str]] = [
    ("hardwood", "Hardwood", "wood", ("walnut", "maple", "oak", "cherry", "solid wood"), ""),
    ("basswood", "Basswood", "wood", ("limewood",), ""),
    ("plywood", "Plywood", "wood", ("birch plywood",), "Glues vary; some are not laser-safe."),
    ("mdf", "MDF", "wood", ("medium density fibreboard",), "Formaldehyde resins in the fumes."),
    ("bamboo", "Bamboo", "wood", (), ""),
    ("cork", "Cork", "wood", (), ""),
    ("cast_acrylic", "Cast acrylic", "plastic", ("acrylic", "plexiglass", "pmma"), ""),
    ("clear_acrylic", "Clear acrylic", "plastic", ("transparent acrylic",), ""),
    ("pvc", "PVC", "plastic", ("vinyl", "polyvinyl chloride", "faux leather pvc"),
     "Releases chlorine compounds when heated or burned."),
    ("polycarbonate", "Polycarbonate", "plastic", ("lexan",), "Burns and discolours."),
    ("abs", "ABS plastic", "plastic", ("abs",), "Toxic fumes when burned; styrene when printed."),
    ("hdpe", "HDPE", "plastic", ("high density polyethylene",), "Melts and catches fire."),
    ("pla", "PLA filament", "plastic", ("pla",), ""),
    ("petg", "PETG filament", "plastic", ("petg",), ""),
    ("photopolymer_resin", "Photopolymer resin", "plastic", ("uv resin", "3d printing resin"),
     "Uncured resin is a skin and eye sensitizer."),
    ("epoxy_resin", "Epoxy resin", "plastic", ("art resin", "casting resin"),
     "Skin sensitizer before it cures."),
    ("silicone", "Silicone", "rubber", ("silicone rubber",), ""),
    ("eva_foam", "EVA foam", "foam", ("craft foam",), ""),
    ("veg_tan_leather", "Vegetable-tanned leather", "leather", ("veg tan", "tooling leather"), ""),
    ("chrome_tan_leather", "Chrome-tanned leather", "leather", ("chrome tan",),
     "Chromium compounds in the fumes when lasered."),
    ("pu_leather", "PU faux leather", "leather", ("vegan leather", "pu leather"), ""),
    ("cotton", "Cotton fabric", "textile", ("100% cotton", "cotton tee"), ""),
    ("polyester", "Polyester fabric", "textile", ("poly", "performance fabric"), ""),
    ("poly_cotton", "Poly-cotton blend", "textile", ("tri-blend", "50/50 blend"), ""),
    ("nylon", "Nylon fabric", "textile", ("nylon",), ""),
    ("fleece", "Fleece", "textile", ("hoodie fleece",), ""),
    ("felt", "Felt", "textile", ("wool felt",), ""),
    ("denim", "Denim", "textile", ("jeans",), ""),
    ("paper", "Paper and cardstock", "paper", ("cardstock", "card"), "Burns easily."),
    ("cardboard", "Cardboard", "paper", ("corrugated board", "kraft board"), "Burns easily."),
    ("glass", "Glass", "glass", ("glassware",), ""),
    ("ceramic", "Ceramic", "ceramic", ("ceramic tile", "porcelain"), ""),
    ("slate", "Slate", "stone", (), ""),
    ("granite", "Granite and stone", "stone", ("stone",), ""),
    ("stainless_steel", "Stainless steel", "metal", ("stainless",), ""),
    ("anodized_aluminum", "Anodized aluminium", "metal", ("anodised aluminium",), ""),
    ("aluminum", "Aluminium", "metal", ("aluminum", "aluminium"), ""),
    ("brass", "Brass", "metal", (), ""),
    ("copper", "Copper", "metal", (), "Reflects laser light."),
    ("galvanized_metal", "Galvanized metal", "metal", ("galvanised steel", "zinc coated"),
     "Zinc fumes when heated."),
    ("chrome_plated", "Chrome-plated metal", "metal", ("chrome",), "Reflects laser light."),
    ("sterling_silver", "Sterling silver", "metal", ("silver",), ""),
    ("gold", "Gold", "metal", ("14k gold", "18k gold"), ""),
    ("powder_coated_metal", "Powder-coated metal", "metal", ("powder coated tumbler",), ""),
    ("sublimation_blank", "Polymer-coated sublimation blank", "coated",
     ("sublimation mug", "sublimation tumbler", "poly-coated blank"), ""),
    ("fiberglass", "Fiberglass", "composite", ("glass fibre",), "Toxic fumes when lasered."),
    ("coated_carbon_fiber", "Coated carbon fiber", "composite", ("carbon fiber",),
     "Toxic fumes when lasered."),
    ("wax", "Jewelry wax", "wax", ("carving wax",), ""),
    ("castable_resin", "Castable resin", "plastic", ("castable wax resin",), ""),
]  # fmt: skip

GF = (
    "https://support.glowforge.com/hc/en-us/articles/4605593296027-Non-Proofgrade-Materials-FAQ",
    "Glowforge Support: Non-Proofgrade Materials FAQ",
)
UW = (
    "https://fablab.cs.washington.edu/wp-content/uploads/2023/02/"
    "Laser-Cutter-Approved-Materials-2022.12.29.pdf",
    "University of Washington FabLab: Laser cutter approved materials",
)
EMORY = (
    "https://ats.emory.edu/_includes/documents/Emory TechLab Prohibited Laser Cutter Materials.pdf",
    "Emory TechLab: Prohibited laser cutter materials",
)
P2S = (
    "https://www.xtool.com/products/xtool-p2s-55w-desktop-co2-laser-cutter",
    "xTool P2S product page",
)

_LASER = ("laser_engraving", "laser_cutting", "laser_marking")

# (process or None, equipment type or None, material, verdict, reason, conditions, evidence,
#  source)
RULES: list[tuple[str | None, str | None, str, str, str, str, str, tuple[str, str] | None]] = []
for _p in _LASER:
    RULES += [
        (_p, None, "pvc", "prohibited",
         "Vinyl/PVC releases hazardous gases that can hurt people and damage the laser.",
         "", "sourced", GF),
        (_p, None, "galvanized_metal", "prohibited",
         "Galvanized metal releases hazardous gases and can damage the laser.", "", "sourced",
         GF),
        (_p, None, "copper", "prohibited",
         "Copper reflects infrared laser light, which can hurt people and damage the laser.",
         "", "sourced", GF),
        (_p, None, "chrome_plated", "prohibited",
         "Chrome reflects infrared laser light, which can hurt people and damage the laser.",
         "", "sourced", GF),
        (_p, None, "polycarbonate", "prohibited",
         "Polycarbonate burns and releases harmful fumes; labs ban it from laser cutters.", "",
         "sourced", EMORY),
        (_p, None, "abs", "prohibited",
         "ABS melts and releases hazardous fumes; labs ban it from laser cutters.", "",
         "sourced", EMORY),
        (_p, None, "hdpe", "prohibited",
         "HDPE melts and catches fire under a laser.", "", "sourced", EMORY),
        (_p, None, "fiberglass", "prohibited",
         "Fiberglass releases toxic fumes when lasered.", "", "sourced", EMORY),
        (_p, None, "coated_carbon_fiber", "prohibited",
         "Coated carbon fiber releases toxic fumes when lasered.", "", "sourced", EMORY),
        (_p, None, "chrome_tan_leather", "conditional",
         "Chrome-tanned leather releases chromium compounds; veg-tan is preferred.",
         "Strong extraction; prefer vegetable-tanned leather.", "ai_generated", None),
    ]  # fmt: skip
RULES += [
    ("laser_cutting", None, "hardwood", "compatible", "Wood cuts and engraves well.",
     "Thickness limits per machine.", "sourced", P2S),
    ("laser_engraving", None, "hardwood", "compatible", "Wood engraves well.", "", "sourced",
     P2S),
    ("laser_cutting", None, "basswood", "compatible", "Basswood cuts cleanly.", "",
     "sourced", P2S),
    ("laser_cutting", None, "plywood", "conditional", "Plywood glue varies by brand.",
     "Use laser-grade plywood; xTool advises against plywood over 12 mm on the P2S.",
     "sourced", P2S),
    ("laser_cutting", None, "mdf", "conditional", "MDF cuts but its resin fumes are harsh.",
     "Good extraction.", "ai_generated", None),
    ("laser_cutting", None, "cast_acrylic", "compatible", "Acrylic cuts with polished edges "
     "on CO2 lasers.", "", "sourced", P2S),
    ("laser_engraving", None, "cast_acrylic", "compatible", "Acrylic engraves.", "",
     "sourced", P2S),
    ("laser_cutting", None, "veg_tan_leather", "compatible", "Leather cuts and engraves.",
     "", "sourced", P2S),
    ("laser_engraving", None, "veg_tan_leather", "compatible", "Leather engraves.", "",
     "sourced", P2S),
    ("laser_cutting", None, "felt", "compatible", "Felt cuts.", "", "sourced", P2S),
    ("laser_cutting", None, "paper", "compatible", "Paper cuts.", "Watch for fire.",
     "sourced", P2S),
    ("laser_cutting", None, "cardboard", "compatible", "Cardboard cuts.", "Watch for fire.",
     "sourced", P2S),
    ("laser_cutting", None, "cork", "compatible", "Cork cuts.", "", "sourced", P2S),
    ("laser_cutting", None, "eva_foam", "compatible", "EVA foam cuts.", "", "sourced", P2S),
    ("laser_engraving", None, "glass", "conditional", "CO2 lasers engrave (frost) glass; "
     "they cannot cut it.", "Engrave only.", "sourced", P2S),
    ("laser_cutting", None, "glass", "incompatible", "Desktop lasers cannot cut glass.", "",
     "sourced", P2S),
    ("laser_cutting", None, "stainless_steel", "incompatible",
     "Desktop CO2 and diode lasers cannot cut metal.", "", "sourced", P2S),
    ("laser_engraving", "co2_laser", "stainless_steel", "conditional",
     "CO2 lasers mark bare stainless only with a marking coating.",
     "Needs a marking spray or coating.", "sourced", P2S),
    ("laser_engraving", None, "anodized_aluminum", "compatible",
     "Anodized aluminium engraves to white.", "", "sourced", P2S),
    ("laser_engraving", None, "slate", "compatible", "Slate engraves to a pale grey.", "",
     "ai_generated", None),
    ("laser_engraving", None, "powder_coated_metal", "compatible",
     "Removes the coating to show the metal (tumblers).", "", "ai_generated", None),
    ("laser_marking", "fiber_laser", "stainless_steel", "compatible",
     "Fiber lasers mark bare stainless steel.", "", "ai_generated", None),
    ("laser_cutting", "diode_laser", "clear_acrylic", "incompatible",
     "Blue diode light passes through clear and transparent acrylic.", "",
     "ai_generated", None),
    ("laser_cutting", "fiber_laser", "hardwood", "conditional",
     "Fiber lasers are built for metal; wood results are poor.", "", "ai_generated", None),
    ("sublimation", None, "polyester", "compatible",
     "Sublimation dye bonds with polyester.", "Light or white polyester only.",
     "ai_generated", None),
    ("sublimation", None, "poly_cotton", "conditional", "Colours fade on blends.",
     "High polyester share (about 65% or more) and a vintage look.", "ai_generated", None),
    ("sublimation", None, "cotton", "incompatible",
     "Sublimation dye does not bond with cotton.", "", "ai_generated", None),
    ("sublimation", None, "sublimation_blank", "compatible",
     "Polymer-coated blanks take sublimation.", "", "ai_generated", None),
    ("sublimation", None, "stainless_steel", "incompatible",
     "Uncoated metal does not take sublimation dye.", "Use a polymer-coated blank.",
     "ai_generated", None),
    ("sublimation", None, "glass", "incompatible",
     "Uncoated glass does not take sublimation dye.", "Use a coated blank.",
     "ai_generated", None),
    ("sublimation", None, "ceramic", "incompatible",
     "Uncoated ceramic does not take sublimation dye.", "Use a coated blank.",
     "ai_generated", None),
    ("dtf_transfer", None, "cotton", "compatible", "DTF works on cotton.", "",
     "sourced", ("https://www.procolored.com/products/13-single-head-dtf-printer-roll",
                 "Procolored F13 Panda product page")),
    ("dtf_transfer", None, "polyester", "compatible", "DTF works on polyester.", "",
     "sourced", ("https://www.procolored.com/products/13-single-head-dtf-printer-roll",
                 "Procolored F13 Panda product page")),
    ("dtf_transfer", None, "poly_cotton", "compatible", "DTF works on blends.", "",
     "sourced", ("https://www.procolored.com/products/13-single-head-dtf-printer-roll",
                 "Procolored F13 Panda product page")),
    ("dtf_transfer", None, "fleece", "compatible", "DTF works on hoodie fleece.", "",
     "ai_generated", None),
    ("dtf_transfer", None, "nylon", "conditional", "Nylon scorches at normal temperatures.",
     "Low-temperature powder and settings.", "ai_generated", None),
    ("dtg_printing", None, "cotton", "compatible", "DTG is made for cotton.", "",
     "ai_generated", None),
    ("dtg_printing", None, "polyester", "conditional",
     "Polyester needs special pretreatment and can show dye migration.", "",
     "ai_generated", None),
    ("embroidery", None, "cotton", "compatible", "Embroiders well with stabilizer.", "",
     "ai_generated", None),
    ("embroidery", None, "fleece", "compatible", "Embroiders with a topping on fleece.", "",
     "ai_generated", None),
    ("embroidery", None, "polyester", "compatible", "Embroiders with stabilizer.", "",
     "ai_generated", None),
    ("embroidery", None, "veg_tan_leather", "conditional",
     "Needle holes in leather are permanent.", "Leather needle, low density.",
     "ai_generated", None),
    ("uv_printing", None, "glass", "conditional", "UV ink needs an adhesion primer on glass.",
     "Primer; not for food or drink contact areas.", "ai_generated", None),
    ("uv_printing", None, "stainless_steel", "conditional",
     "UV ink needs an adhesion primer on metal.", "Primer.", "ai_generated", None),
    ("uv_printing", None, "hardwood", "compatible", "UV prints on wood.", "",
     "sourced", ("https://www.eufy.com/sg-en/eufymake-spec", "eufyMake E1 specifications")),
    ("uv_printing", None, "cast_acrylic", "compatible", "UV prints on acrylic.", "",
     "sourced", ("https://www.eufy.com/sg-en/eufymake-spec", "eufyMake E1 specifications")),
    ("uv_printing", None, "veg_tan_leather", "conditional", "UV prints on leather but may "
     "crack when flexed.", "Flexible ink.", "ai_generated", None),
    ("uv_printing", None, "cotton", "incompatible",
     "UV ink cracks on fabric that stretches and is not wash-fast.", "",
     "ai_generated", None),
    ("cnc_routing", None, "hardwood", "compatible", "CNC routers carve wood.", "",
     "ai_generated", None),
    ("cnc_routing", None, "aluminum", "conditional", "Aluminium needs rigid machines and "
     "proper bits.", "", "ai_generated", None),
    ("cnc_routing", None, "glass", "incompatible", "Routers cannot machine glass.", "",
     "ai_generated", None),
    ("vinyl_cutting", None, "pvc", "compatible", "Blade cutting vinyl is safe (no heat).",
     "", "ai_generated", None),
    ("vinyl_cutting", None, "hardwood", "incompatible", "Craft cutters cannot cut "
     "hardwood.", "", "ai_generated", None),
    ("resin_printing", None, "photopolymer_resin", "compatible", "Resin printers use "
     "photopolymer resin.", "Gloves, ventilation; resin is a skin sensitizer.",
     "ai_generated", None),
    ("fdm_printing", None, "pla", "compatible", "PLA prints on FDM printers.", "",
     "sourced", ("https://www.aniwaa.com/product/3d-printers/bambu-lab-x1-carbon-combo/",
                 "Aniwaa: Bambu Lab X1-Carbon Combo")),
    ("fdm_printing", None, "petg", "compatible", "PETG prints on FDM printers.", "",
     "ai_generated", None),
    ("fdm_printing", None, "abs", "conditional", "ABS releases styrene when printed.",
     "Enclosure and ventilation.", "ai_generated", None),
    ("lost_wax_casting", None, "sterling_silver", "compatible", "Silver casts well.", "",
     "ai_generated", None),
    ("lost_wax_casting", None, "castable_resin", "compatible", "Castable resin burns out "
     "like wax.", "Follow the resin's burnout schedule.", "ai_generated", None),
    ("resin_casting", None, "epoxy_resin", "compatible", "Epoxy casts in silicone moulds.",
     "Gloves, ventilation; not food-safe unless certified.", "ai_generated", None),
    ("leather_stamping", None, "veg_tan_leather", "compatible", "Veg-tan takes tooling.",
     "", "ai_generated", None),
    ("leather_stamping", None, "chrome_tan_leather", "incompatible",
     "Chrome-tanned leather does not hold tooling.", "", "ai_generated", None),
    ("glass_etching", None, "glass", "compatible", "Sandblasting frosts glass.", "",
     "ai_generated", None),
]  # fmt: skip

# (from process, to process, kind, note)
RELATIONS: list[tuple[str, str, str, str]] = [
    (
        "laser_engraving",
        "uv_printing",
        "sequence",
        "Engrave texture or a cut-out first, then UV print colour into or over it.",
    ),
    (
        "laser_cutting",
        "uv_printing",
        "sequence",
        "Laser-cut acrylic or wood blanks, then UV print full colour on them.",
    ),
    (
        "dtf_transfer",
        "embroidery",
        "complement",
        "Full-colour DTF art with embroidered accents or patches on the same garment.",
    ),
    (
        "resin_printing",
        "lost_wax_casting",
        "sequence",
        "Print a castable-resin master, then cast it in metal.",
    ),
    (
        "lost_wax_casting",
        "laser_engraving",
        "sequence",
        "Engrave or mark cast pieces after polishing.",
    ),
    (
        "laser_cutting",
        "sewing",
        "sequence",
        "Laser-cut leather patches sewn onto hats, jackets or bags.",
    ),
    ("cnc_routing", "painting", "sequence", "Carve, then paint, stain or seal."),
    ("cnc_milling", "polishing", "sequence", "Machine, then polish, blast or coat."),
    ("fdm_printing", "painting", "sequence", "Print, then sand, prime and paint."),
    ("dtf_transfer", "heat_pressing", "sequence", "DTF transfers are applied by heat press."),
    ("sublimation", "heat_pressing", "sequence", "Sublimation needs a heat press."),
    ("htv_application", "heat_pressing", "sequence", "HTV is applied by heat press."),
    ("vinyl_cutting", "htv_application", "sequence", "Cut HTV, weed, then press."),
    (
        "embroidery",
        "laser_cutting",
        "complement",
        "Laser-trim embroidered patches cleanly to shape.",
    ),
    ("laser_engraving", "painting", "sequence", "Engrave, then paint-fill the engraving."),
    ("sandblasting", "powder_coating", "sequence", "Blast metal clean, then powder coat."),
    (
        "powder_coating",
        "laser_engraving",
        "sequence",
        "Engrave through powder coat to show the metal (tumblers).",
    ),
]


def spec(value: Any, evidence: str, source: str | None = None, note: str = "") -> dict[str, Any]:
    out: dict[str, Any] = {"value": value, "evidence": evidence}
    if source:
        out["source"] = source
    if note:
        out["note"] = note
    return out


_XF = "https://support.xtool.com/article/1353"
_XP = P2S[0]
_BR = "https://www.brother-usa.com/products/pe900"
_EP = "https://epson.com/For-Work/Printers/Sublimation/SureColor-F170-Dye-Sublimation-Printer/p/C11CJ80201"
_BB = "https://www.aniwaa.com/product/3d-printers/bambu-lab-x1-carbon-combo/"
_EU = "https://www.eufy.com/sg-en/eufymake-spec"
_CR = "https://cricut.com/en/cutting-machines/cricut-maker-3/2008335.html"
_RI = "https://ricoma.com/products/em-1010-multi-needle-easy-to-use-embroidery-machine-for-startups"
_PC = "https://www.procolored.com/products/13-single-head-dtf-printer-roll"
_EL = "https://elegoo.com/blogs/news/elegoo-unveils-saturn-4-ultra-16k-a-major-leap-in-accuracy-and-user-experience"

_LASER_PROHIBITED = ["pvc", "galvanized_metal", "copper", "chrome_plated", "polycarbonate",
                     "abs", "hdpe", "fiberglass", "coated_carbon_fiber"]  # fmt: skip
_AI = "ai_generated"

# Starter machine library: manufacturer pages read 2026-12-10. Specs the page did not give
# are left out or marked as Claude's own knowledge (ai_generated).
MODELS: list[dict[str, Any]] = [
    {
        "manufacturer": "xTool", "model": "F1 Ultra", "type": "galvo_laser",
        "summary": "Enclosed galvo laser with a 20 W blue diode and a 20 W 1064 nm fiber laser.",
        "processes": ["laser_engraving", "laser_marking", "laser_cutting"],
        "docs": [("xTool F1 Ultra user guide", _XF)],
        "specs": {
            "technical_specifications": spec(
                "445 ± 15 nm blue diode 20 W and 1064 ± 5 nm fiber IR 20 W; max processing "
                "speed 10,000 mm/s", "sourced", _XF),
            "working_area": spec({"x_mm": 220, "y_mm": 220, "z_mm": 145}, "sourced", _XF,
                                 "Internal working area W x D x H."),
            "electrical": spec("24-25 V input, max 10 A", "sourced", _XF),
            "supported_file_formats": spec(
                ["xTool Studio", "xTool Creative Space", "LightBurn"], "sourced", _XF,
                "Software named by the guide; file formats not listed there."),
            "safety": spec("Key switch, emergency stop, EU/UK safety mode", "sourced", _XF),
            "prohibited_materials": spec(_LASER_PROHIBITED, _AI,
                                         note="General laser safety list, not xTool's own."),
            "ventilation": spec("Needs fume extraction or venting outdoors", _AI),
            "limitations": spec("Galvo: small field, thin cuts only; not a sheet cutter", _AI),
        },
    },
    {
        "manufacturer": "xTool", "model": "P2S", "variant": "55W",
        "type": "co2_laser",
        "summary": "Desktop 55 W CO2 laser cutter with passthrough, autofocus and camera.",
        "processes": ["laser_cutting", "laser_engraving"],
        "docs": [("xTool P2S product page", _XP)],
        "specs": {
            "technical_specifications": spec(
                "55 W CO2 glass tube, rated 6,000-8,000 h; max engraving speed 600 mm/s",
                "sourced", _XP),
            "working_area": spec({"x_mm": 600, "y_mm": 305}, "sourced", _XP),
            "max_object_dimensions": spec(
                {"x_mm": 2997, "y_mm": 305, "note": "AutoPassthrough up to 118 in long"},
                "sourced", _XP),
            "cutting_thickness": spec("20 mm acrylic, 18 mm basswood in one pass", "sourced",
                                      _XP),
            "compatible_materials": spec(
                ["hardwood", "basswood", "cast_acrylic", "veg_tan_leather", "felt", "paper",
                 "cardboard", "cork", "eva_foam", "anodized_aluminum", "glass"], "sourced", _XP,
                "Metal and glass engrave only (stainless needs a coating)."),
            "prohibited_materials": spec(_LASER_PROHIBITED, _AI,
                                         note="General laser safety list, not xTool's own."),
            "supported_file_formats": spec(["SVG", "DXF", "JPG", "PNG", "BMP", "TIF"],
                                           "sourced", _XP),
            "resolution_precision": spec("Autofocus within 0.001 in; camera positioning "
                                         "0.3 mm", "sourced", _XP),
            "ventilation": spec("Built-in 145 CFM exhaust fan, vent out of a window",
                                "sourced", _XP),
            "safety": spec("Fire detection, lid lock, emergency stop; Class 1 and Class 4 "
                           "versions", "sourced", _XP),
            "consumables": spec("CO2 tube (6,000-8,000 h), lens, mirrors", "sourced", _XP),
            "accessories": spec(["Rotary attachment (3-42 mm, 0-180 mm with riser)",
                                 "Riser base"], "sourced", _XP),
            "limitations": spec("Cannot cut metal or glass", "sourced", _XP),
        },
    },
    {
        "manufacturer": "Brother", "model": "PE900", "type": "single_needle_embroidery",
        "summary": "Home single-needle 5x7 in embroidery-only machine with Wi-Fi.",
        "processes": ["embroidery"],
        "docs": [("Brother PE900 product page", _BR)],
        "specs": {
            "purchase_price": spec({"usd": 1179.99}, "sourced", _BR, "List price, out of stock."),
            "working_area": spec({"x_mm": 127, "y_mm": 178}, "sourced", _BR,
                                 "Max embroidery area 5 x 7 in."),
            "production_speed": spec("Up to 650 stitches per minute", "sourced", _BR),
            "technical_specifications": spec("193 built-in designs, 13 fonts, Wi-Fi, USB",
                                             "sourced", _BR),
            "supported_file_formats": spec(["PES (Brother)"], _AI,
                                           note="The page lists no formats."),
            "supported_colors_finishes": spec("One thread at a time: stops for each colour",
                                              _AI),
            "limitations": spec("Flat items only, no cap frame, small field", _AI),
        },
    },
    {
        "manufacturer": "Ricoma", "model": "EM-1010", "type": "multi_needle_embroidery",
        "summary": "10-needle commercial embroidery machine with cap frame.",
        "processes": ["embroidery"],
        "docs": [("Ricoma EM-1010 product page", _RI)],
        "specs": {
            "purchase_price": spec({"usd": 4999, "note": "Core bundle; Ultra $6,799"},
                                   "sourced", _RI),
            "working_area": spec({"x_mm": 310, "y_mm": 211}, "sourced", _RI,
                                 "Max embroidery area 12.2 x 8.3 in."),
            "production_speed": spec("Up to 1,000 stitches per minute", "sourced", _RI),
            "supported_colors_finishes": spec("10 thread colours without stopping",
                                              "sourced", _RI),
            "accessories": spec(["Cap driver (220°)", "Cap rings", "Hooping station"],
                                "sourced", _RI),
            "supported_file_formats": spec(["DST"], "sourced", _RI),
            "electrical": spec("110 V", "sourced", _RI),
            "technical_specifications": spec("Weight 99 lb", "sourced", _RI),
        },
    },
    {
        "manufacturer": "Epson", "model": "SureColor F170", "type": "sublimation_printer",
        "summary": "Desktop 8.5 in dye-sublimation printer.",
        "processes": ["sublimation"],
        "docs": [("Epson SureColor F170 product page", _EP)],
        "specs": {
            "purchase_price": spec({"usd": 399}, "sourced", _EP, "MSRP."),
            "working_area": spec({"x_mm": 216, "y_mm": 1199}, "sourced", _EP,
                                 "Max sheet 8.5 x 47.2 in."),
            "resolution_precision": spec("Up to 1200 x 600 dpi", "sourced", _EP),
            "consumables": spec("T49M CMYK ink bottles (140 mL), DS transfer paper",
                                "sourced", _EP),
            "supported_colors_finishes": spec("CMYK, no white", "sourced", _EP),
            "required_accessories": spec(["Heat press, mug press or tumbler press"], _AI),
            "compatible_materials": spec(["polyester", "sublimation_blank"], _AI),
        },
    },
    {
        "manufacturer": "Procolored", "model": "F13 Panda", "type": "dtf_printer",
        "summary": "13 in (A3) roll DTF printer with white ink.",
        "processes": ["dtf_transfer"],
        "docs": [("Procolored F13 Panda product page", _PC)],
        "specs": {
            "purchase_price": spec({"usd": 2299, "note": "Sale price; listed $2,999"},
                                   "sourced", _PC),
            "working_area": spec({"x_mm": 330}, "sourced", _PC, "13 in print width, roll."),
            "resolution_precision": spec("1440 x 1440 dpi (8 pass)", "sourced", _PC),
            "supported_colors_finishes": spec("CMYK + white", "sourced", _PC),
            "production_speed": spec("About 6 letter-size transfers per hour", "sourced", _PC),
            "compatible_materials": spec(["cotton", "polyester", "poly_cotton"], "sourced", _PC),
            "required_accessories": spec(["Curing oven", "Heat press", "Adhesive powder"],
                                         "sourced", _PC),
            "supported_file_formats": spec("Pro RIP (Windows only)", "sourced", _PC),
            "ventilation": spec("Curing oven fumes need extraction", _AI),
        },
    },
    {
        "manufacturer": "eufyMake", "model": "E1", "type": "flatbed_uv_printer",
        "summary": "Personal UV printer with raised-texture printing and rotary option.",
        "processes": ["uv_printing", "uv_dtf_transfer"],
        "docs": [("eufyMake E1 specifications", _EU)],
        "specs": {
            "working_area": spec({"x_mm": 330, "y_mm": 420}, "sourced", _EU),
            "max_object_dimensions": spec({"note": "max print load 1.5 kg"}, "sourced", _EU),
            "resolution_precision": spec("1,440 dpi; texture up to 5 mm", "sourced", _EU),
            "supported_colors_finishes": spec("CMYK + white + gloss", "sourced", _EU),
            "compatible_materials": spec(["hardwood", "stainless_steel", "glass",
                                          "cast_acrylic"], "sourced", _EU),
            "electrical": spec("100-240 V, 66 W max", "sourced", _EU),
            "accessories": spec(["Rotary attachment", "Roll-to-film (UV DTF)"], "sourced", _EU),
        },
    },
    {
        "manufacturer": "Cricut", "model": "Maker 3", "type": "craft_cutter",
        "summary": "Craft cutting machine for vinyl, HTV, paper, fabric and thin leather.",
        "processes": ["vinyl_cutting", "htv_application"],
        "docs": [("Cricut Maker 3 product page", _CR)],
        "specs": {
            "max_object_dimensions": spec({"y_mm": 3600, "note": "matless Smart Materials"},
                                          "sourced", _CR),
            "cutting_thickness": spec("Up to 2.4 mm with the Knife Blade", "sourced", _CR),
            "accessories": spec(["Knife, rotary, deep-point, perforation blades",
                                 "Scoring, engraving, debossing tips"], "sourced", _CR),
            "supported_file_formats": spec("Cricut Design Space", "sourced", _CR),
        },
    },
    {
        "manufacturer": "Bambu Lab", "model": "X1-Carbon", "type": "fdm_printer",
        "summary": "Fast enclosed FDM printer.",
        "processes": ["fdm_printing"],
        "docs": [("Aniwaa: X1-Carbon Combo (third-party listing)", _BB)],
        "specs": {
            "purchase_price": spec({"usd": 1449}, "sourced", _BB, "Third-party listing."),
            "working_area": spec({"x_mm": 256, "y_mm": 256, "z_mm": 256}, "sourced", _BB),
            "production_speed": spec("500 mm/s max", "sourced", _BB),
            "technical_specifications": spec("1.75 mm filament, 0.4 mm nozzle", "sourced", _BB),
            "compatible_materials": spec(["pla", "petg", "abs"], _AI),
        },
    },
    {
        "manufacturer": "Elegoo", "model": "Saturn 4 Ultra 16K", "type": "resin_printer",
        "summary": "16K MSLA resin printer for fine detail (miniatures, jewelry masters).",
        "processes": ["resin_printing"],
        "docs": [("Elegoo announcement", _EL)],
        "specs": {
            "purchase_price": spec({"usd": 519.99}, "sourced", _EL),
            "working_area": spec({"x_mm": 211.68, "y_mm": 118.37, "z_mm": 220}, "sourced", _EL),
            "resolution_precision": spec("14 x 19 µm XY; Z accuracy 0.02 mm", "sourced", _EL),
            "production_speed": spec("Up to 150 mm/h", "sourced", _EL),
            "safety": spec("Uncured resin is a skin sensitizer: gloves and ventilation", _AI),
        },
    },
]  # fmt: skip

# The fields of an equipment profile, in display order.
SPEC_FIELDS: list[tuple[str, str]] = [
    ("purchase_price", "Purchase price"),
    ("technical_specifications", "Technical specifications"),
    ("working_area", "Working area"),
    ("max_object_dimensions", "Maximum object dimensions"),
    ("cutting_thickness", "Cutting thickness"),
    ("compatible_materials", "Compatible materials"),
    ("prohibited_materials", "Prohibited materials"),
    ("supported_file_formats", "Supported file formats"),
    ("supported_colors_finishes", "Supported colors and finishes"),
    ("resolution_precision", "Resolution and precision"),
    ("production_speed", "Production speed"),
    ("consumables", "Consumables"),
    ("required_accessories", "Required accessories"),
    ("accessories", "Optional accessories"),
    ("material_preparation", "Material preparation"),
    ("maintenance", "Maintenance"),
    ("operating_costs", "Operating costs"),
    ("electrical", "Electrical requirements"),
    ("ventilation", "Ventilation requirements"),
    ("safety", "Safety requirements"),
    ("limitations", "Manufacturing limitations"),
    ("product_applications", "Potential product applications"),
    ("complementary_equipment", "Complementary equipment"),
]
