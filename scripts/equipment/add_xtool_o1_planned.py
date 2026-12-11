"""Add Stephan's PLANNED xTool O1 Omni DT+UV "Print and Press Deluxe" bundle to the Idea
Factory (local app on 127.0.0.1:8766). Requested by Stephan 2026-12-10 23:56 UTC.
Nothing is marked owned or verified; specs are 'sourced' (xTool pages) or 'estimate'.
Safe to re-run: existing machines, holdings and the preset are reused / updated."""
import json
import sys
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:8766/api/equipment"
H = {"Content-Type": "application/json", "X-Factory-Client": "command-center"}
ACTOR = "Stephan"
O1 = "https://www.xtool.com/pages/the-worlds-first-4-in-1-xtool-o1-omni-printer"
O1B = "https://www.xtool.com/products/the-worlds-first-4-in-1-xtool-o1-omni-printer"
LMRF = ("https://www.xtool.com/collections/accessories-except-p2/products/"
        "xtool-lm1-laminator-and-rf1-roll-feeder-for-o1-omni-printer")
WP = "https://support.xtool.com/article/3206"
WPP = ("https://www.xtool.com/collections/heat-press-series/products/"
       "xtool-wonderpress-modular-auto-heat-press-for-2d-transfers-and-3d-creations")
NOTE = "Planned purchase (Print and Press Deluxe bundle). Not bought yet; added at Stephan's request 2026-12-10."


def call(method, path, body=None):
    req = urllib.request.Request(BASE + path, method=method, headers=H,
                                 data=json.dumps(body).encode() if body is not None else None)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        sys.exit(f"{method} {path} -> {e.code}: {e.read().decode()[:500]}")


def s(value, evidence, source=None, note=None):
    out = {"value": value, "evidence": evidence}
    if source:
        out["source"] = source
    if note:
        out["note"] = note
    return out


# The baking chamber is not a size limit for DTF film (the checker reads
# max_object_dimensions as a limit for every process), so it is kept in the text.
OVEN_TECH = ("Heats from the WonderPress plate; max baking chamber 397 x 157 x 79 mm (crafts, "
             "not DTF film); 465 x 465 x 141 mm; 4.33 kg; temperature range not published")

MACHINES = [
    {"key": "o1", "type": "flatbed_uv_printer", "manufacturer": "xTool", "model": "O1 Omni",
     "variant": "DT+UV",
     "summary": "4-in-1 desktop printer: UV printing on rigid objects, UV DTF transfers (with LM1), "
                "DTF transfers and DTG on garments (UV + DT Fabric edition, two Epson F1080 heads).",
     "processes": ["uv_printing", "uv_dtf_transfer", "dtf_transfer", "dtg_printing"],
     "specs": {
         "technical_specifications": s("UV + DT Fabric edition; 2x Epson F1080 heads; inks CMYKWV (UV) "
                                       "and CMYKWW (DT fabric); vision system 1440x1200 dpi; ceramic heater "
                                       "30 C (UV) / 25 C (DT); HEPA + carbon air purifier", "sourced", O1),
         "working_area": s("330 x 420 mm", "sourced", O1,
                           "Large print bed 13 x 16.5 in; standard bed 330 x 122 mm; DTG platen 300 x 390 mm"),
         "max_object_dimensions": s("330 x 420 mm", "estimate", O1,
                                    "Bed size; maximum object height is not published (embossed print height 7 mm)"),
         "resolution_precision": s("720 x 1440 dpi; positioning +/-0.2 mm; min text 1 mm", "sourced", O1),
         "supported_colors_finishes": s(["CMYK", "white", "3-in-1 varnish (matte, gloss, foil effect)"],
                                        "sourced", O1),
         "compatible_materials": s(["acrylic", "wood", "metal", "cotton", "polyester"], "sourced", O1,
                                   "As listed for the UV + DT Fabric edition ('etc.')"),
         "consumables": s(["UV ink CMYKWV 125 ml", "DT fabric ink CMYKWW (high-capacity white 290 ml)",
                           "DTF film", "UV DTF A/B film"], "sourced", O1),
         "accessories": s(["OR1 Rotary", "LM1 Laminator", "RF1 Roll Feeder", "Garment tray (DTG platen)"],
                          "sourced", O1),
         "complementary_equipment": s(["xTool WonderPress heat press", "Craft Oven Module (DTF curing)",
                                       "xTool lasers (P3, P2, P2S, S1, M2, M1 Ultra) for print-then-cut"],
                                      "sourced", O1),
         "supported_file_formats": s("xTool Studio (Windows, macOS)", "sourced", O1),
         "production_speed": s(None, "unknown", note="Not published by xTool"),
         "safety": s("Inks GREENGUARD Gold and OEKO-TEX certified; built-in air purifier", "sourced", O1),
         "limitations": s("UV ink is not for food-contact surfaces; DTG/DTF need curing and pressing",
                          "estimate"),
         "purchase_price": s(None, "unknown", note="Bundle price not shown on xTool page when checked"),
     },
     "documentation": [{"title": "xTool O1 Omni overview", "url": O1, "kind": "manufacturer"},
                       {"title": "xTool O1 Omni bundles", "url": O1B, "kind": "manufacturer"}]},
    {"key": "or1", "type": "rotary_uv_printer", "manufacturer": "xTool", "model": "OR1 Rotary",
     "variant": "for O1", "summary": "Rotary attachment for the O1: 360 degree printing on cups, cans and spheres.",
     "processes": ["uv_printing"],
     "specs": {
         "technical_specifications": s("Jaw chuck; auto-levels across a -8 to 12 degree taper", "sourced", O1),
         "max_object_dimensions": s("Cup opening inner diameter 46-100 mm (1.83-3.94 in)", "sourced", O1),
         "required_accessories": s(["xTool O1 Omni"], "sourced", O1),
         "product_applications": s(["tumblers", "mugs", "cans", "bottles", "spheres"], "estimate"),
     },
     "documentation": [{"title": "xTool O1 Omni overview", "url": O1, "kind": "manufacturer"}]},
    {"key": "lm1", "type": "uv_dtf_laminator", "manufacturer": "xTool", "model": "LM1 Laminator",
     "variant": "for O1", "summary": "Laminator that finishes UV DTF decals and applies gold, silver and "
                                     "holographic foil to press-flat items.",
     "processes": ["uv_dtf_transfer"],
     "specs": {
         "max_object_dimensions": s("Press-flat items up to 8 mm (0.31 in) thick for foil", "sourced", LMRF),
         "supported_colors_finishes": s(["gold foil", "silver foil", "holographic foil"], "sourced", LMRF),
         "compatible_materials": s(["coated metal", "acrylic", "leather", "sealed wood", "PVC board",
                                    "resin stone", "cards"], "sourced", LMRF, "Foil finishing targets"),
         "required_accessories": s(["xTool O1 Omni"], "sourced", LMRF),
     },
     "documentation": [{"title": "LM1 Laminator and RF1 Roll Feeder", "url": LMRF, "kind": "manufacturer"}]},
    {"key": "rf1", "type": "uv_dtf_laminator", "manufacturer": "xTool", "model": "RF1 Roll Feeder",
     "variant": "for O1", "summary": "Roll feeder for long runs and batch printing; roll-to-finish with LM1.",
     "processes": ["uv_dtf_transfer"],
     "specs": {
         "technical_specifications": s("UV DTF rolls up to 15 m (49.2 ft); canvas/vinyl rolls up to 13 m "
                                       "(42.7 ft), 11.8 m printable; 3rd-party media 99-310 mm wide, "
                                       "0.1-0.6 mm thick, 3 in core, max 3.5 in roll", "sourced", LMRF),
         "compatible_materials": s(["UV DTF A film", "static film", "white vinyl", "clear vinyl",
                                    "cotton canvas", "PVC canvas"], "sourced", LMRF),
         "required_accessories": s(["xTool O1 Omni", "LM1 Laminator (for roll-to-finish)"], "sourced", LMRF),
     },
     "documentation": [{"title": "LM1 Laminator and RF1 Roll Feeder", "url": LMRF, "kind": "manufacturer"}]},
    {"key": "wp", "type": "auto_heat_press", "manufacturer": "xTool", "model": "WonderPress",
     "variant": "Heat Press Module", "summary": "Smart auto heat press, 15 x 15 in, 100 kg pressure; "
                                                "modular (craft oven and 3D form modules).",
     "processes": ["heat_pressing", "dtf_transfer", "sublimation", "htv_application"],
     "specs": {
         "working_area": s("380 x 380 mm", "sourced", WP, "15 x 15 in platen"),
         "max_object_dimensions": s("380 x 380 x 75 mm", "sourced", WP, "Max thickness 75 mm (3 in)"),
         "technical_specifications": s("80-210 C; pressure 20-100 kg adjustable; 1.8 in screen; xTool "
                                       "Studio app; 418 x 549 x 410 mm; 22 kg", "sourced", WP),
         "compatible_materials": s(["cotton", "polyester", "blends", "canvas", "felt",
                                    "sublimation-coated acrylic, wood, metal and ceramic"], "sourced", WP),
         "electrical": s("US 1850 W, 100-120 V, 50/60 Hz", "sourced", WP),
         "accessories": s(["Craft Oven Module", "3D Form Module"], "sourced", WPP),
     },
     "documentation": [{"title": "WonderPress FAQs", "url": WP, "kind": "manufacturer"},
                       {"title": "WonderPress product page", "url": WPP, "kind": "manufacturer"}]},
    {"key": "oven", "type": "dtf_curing_oven", "manufacturer": "xTool", "model": "WonderPress Craft Oven Module",
     "variant": "", "summary": "WonderPress module for DTF film curing and craft baking, with 3-stage "
                               "filtration (F8, carbon, H13 HEPA).",
     "processes": ["dtf_transfer"],
     "specs": {
         "working_area": s("432 x 432 mm", "sourced", WP, "Max DTF film 17 x 17 in"),
         "technical_specifications": s(OVEN_TECH, "sourced", WP),
         "ventilation": s("Built-in 3-stage filter (F8 pre-filter, activated carbon, H13 HEPA)", "sourced", WP),
         "required_accessories": s(["xTool WonderPress"], "sourced", WP),
         "product_applications": s(["DTF film curing", "acrylic heat bending", "polymer clay",
                                    "shrink plastic", "dried flowers"], "sourced", WP),
     },
     "documentation": [{"title": "WonderPress FAQs", "url": WP, "kind": "manufacturer"}]},
]
EXTRAS = ("Bundle also includes (per Stephan): Garment Tray (DTG platen 300 x 390 mm, sourced) "
          "and Starter Inks (UV CMYKWV + DT fabric CMYKWW; exact starter set contents not published).")

ov = call("GET", "")
existing = {(m["manufacturer"].lower(), m["model"].lower(), (m["variant"] or "").lower()): m["id"]
            for m in ov["models"]}
ids = {}
for m in MACHINES:
    k = (m["manufacturer"].lower(), m["model"].lower(), m["variant"].lower())
    if k in existing:
        ids[m["key"]] = existing[k]
        print("exists:", m["model"])
        continue
    body = {kk: v for kk, v in m.items() if kk != "key"}
    body["actor"] = ACTOR
    ids[m["key"]] = call("POST", "/models", body)["id"]
    print("registered:", m["model"], ids[m["key"]])

# Earlier runs recorded the oven's baking chamber as its object limit; move it to the text.
oven = call("GET", f"/models/{ids['oven']}")
if "max_object_dimensions" in (oven.get("specs") or {}):
    call("PUT", f"/models/{ids['oven']}/specs",
         {"actor": ACTOR, "changes": {"max_object_dimensions": None,
                                      "technical_specifications": s(OVEN_TECH, "sourced", WP)}})
    print("oven: baking chamber moved out of the size limit")

held = {h["model_id"] for h in ov["holdings"] if h["model_id"]}
for m in MACHINES:
    mid = ids[m["key"]]
    if mid in held:
        print("holding exists:", m["model"])
        continue
    notes = NOTE + (" " + EXTRAS if m["key"] == "o1" else "")
    call("POST", "/inventory", {"actor": ACTOR, "model_id": mid,
                                "label": f"xTool {m['model']}" + (f" {m['variant']}" if m["variant"] and m["key"] == "o1" else ""),
                                "capability_class": "planned", "verified": False, "notes": notes})
    print("planned holding:", m["model"])

sel = {"strategy": "combined",
       "picks": [{"kind": "model", "ref": ids[k], "state": "include"}
                 for k in ("o1", "or1", "lm1", "rf1", "wp", "oven")],
       "ownership": [], "strict": False, "supporting_processes": [], "plan_manufacturing": True}
call("POST", "/presets", {"actor": ACTOR, "name": "xTool O1 Print and Press (planned)",
                          "description": "Planned xTool O1 Omni DT+UV Print and Press Deluxe setup: O1, "
                                         "OR1 rotary, LM1, RF1, WonderPress + Craft Oven. Planned, not owned.",
                          "selection": sel})
ov = call("GET", "")
print("holdings:", [(h["label"], h["capability_class"], h["verified_by"]) for h in ov["holdings"]])
print("presets:", [p["name"] for p in ov["presets"]])
