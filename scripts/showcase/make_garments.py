"""Build the garment maps for the Front + Back product showcase (ADR 0027).

Draws an oversized, drop-shoulder tee seen from the front and from the back, as maps the
browser combines with any colour and any artwork:

  tee_front.png / tee_back.png  RGBA: R = light and shadow (128 = flat), G and B = how far
                                a print shifts sideways and up/down to follow the folds
                                (128 = no shift), A = the garment's outline.
  wash.png                      grey mineral-wash mottling and knit grain (128 = average).
  backdrop.jpg                  neutral textured studio backdrop with soft light.
  garments.json                 sizes, inches per pixel and both print areas.

Everything is drawn from geometry and seeded noise: no photographs, so there is nothing
of anyone else's in the pictures. Re-run after changing the shape:

    python scripts/showcase/make_garments.py interface/public/garments
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

PPI = 40  # pixels per inch in the maps
W_IN, H_IN = 40.0, 33.0
W, H = int(W_IN * PPI), int(H_IN * PPI)
SS = 3  # supersampling for the outline

# Print areas in garment inches (left, top, width, height).
FRONT_AREA = (14.0, 6.2, 12.0, 14.0)
BACK_AREA = (14.0, 4.6, 12.0, 16.0)


def rng(seed: int) -> np.random.Generator:
    return np.random.default_rng(seed)


def blur(a: np.ndarray, radius: float) -> np.ndarray:
    """Gaussian blur of a float array (via PIL, mode F)."""
    if radius <= 0:
        return a
    # three box blurs ~ a Gaussian with sigma = radius
    r = max(1, int(round(math.sqrt(12 * radius * radius / 3 + 1) / 2)))
    out = a.astype(np.float32)
    for axis in (0, 1):
        for _ in range(3):
            pad = [(0, 0), (0, 0)]
            pad[axis] = (r + 1, r)
            p = np.pad(out, pad, mode="edge")
            c = np.cumsum(p, axis=axis, dtype=np.float64)
            if axis == 0:
                out = ((c[2 * r + 1 :] - c[: -2 * r - 1]) / (2 * r + 1)).astype(np.float32)
            else:
                out = ((c[:, 2 * r + 1 :] - c[:, : -2 * r - 1]) / (2 * r + 1)).astype(np.float32)
    return out


def noise(seed: int, scale: float, shape: tuple[int, int] = (H, W)) -> np.ndarray:
    """Smooth value noise, zero mean, unit-ish spread, features about `scale` px big."""
    h, w = shape
    sh, sw = max(2, int(h / scale) + 3), max(2, int(w / scale) + 3)
    small = rng(seed).standard_normal((sh, sw)).astype(np.float32)
    im = Image.fromarray(small, mode="F").resize(
        (int(sw * scale), int(sh * scale)), Image.Resampling.BICUBIC
    )
    a = np.asarray(im, dtype=np.float32)[:h, :w]
    a = a - a.mean()
    return a / (a.std() + 1e-6)


def pnoise(seed: int, cells: int, size: int) -> np.ndarray:
    """Tileable smooth noise: a wrapped random grid, upsampled."""
    g = rng(seed).standard_normal((cells, cells)).astype(np.float32)
    big = np.tile(g, (3, 3))
    im = Image.fromarray(big, mode="F").resize((size * 3, size * 3), Image.Resampling.BICUBIC)
    a = np.asarray(im, dtype=np.float32)[size : 2 * size, size : 2 * size]
    a = a - a.mean()
    return a / (a.std() + 1e-6)


def pfbm(seed: int, cells: int, octaves: int, size: int) -> np.ndarray:
    out = np.zeros((size, size), np.float32)
    amp, tot = 1.0, 0.0
    for o in range(octaves):
        out += amp * pnoise(seed + o * 7, cells * 2**o, size)
        tot += amp
        amp *= 0.55
    return out / tot


def fbm(seed: int, base: float, octaves: int, shape: tuple[int, int] = (H, W)) -> np.ndarray:
    out = np.zeros(shape, np.float32)
    amp, s, tot = 1.0, base, 0.0
    for o in range(octaves):
        out += amp * noise(seed + o * 101, s, shape)
        tot += amp
        amp *= 0.55
        s /= 2.0
    return out / tot


def P(x: float, y: float) -> tuple[float, float]:
    return (x * PPI * SS, y * PPI * SS)


def bezier(p0, p1, p2, p3, n=24):
    pts = []
    for i in range(n + 1):
        t = i / n
        a = (1 - t) ** 3
        b = 3 * (1 - t) ** 2 * t
        c = 3 * (1 - t) * t**2
        d = t**3
        pts.append(
            (
                a * p0[0] + b * p1[0] + c * p2[0] + d * p3[0],
                a * p0[1] + b * p1[1] + c * p2[1] + d * p3[1],
            )
        )
    return pts


def mirror(pts):
    return [(W_IN - x, y) for x, y in pts]


def outline(view: str):
    """Right half of the tee (x >= 20) in inches, from the collar to the hem centre,
    clockwise; the left half is its mirror image."""
    neck_y = 1.55 if view == "back" else 1.75
    half = []
    # collar edge to the shoulder point (drop shoulder: the seam sits low on the arm)
    half += bezier((24.4, neck_y), (27.2, 2.0), (29.9, 2.75), (32.1, 4.05), 16)
    # sleeve top, angled down and out to the cuff
    half += bezier((32.1, 4.05), (34.4, 5.5), (36.6, 7.4), (38.7, 9.75), 14)[1:]
    # cuff, slightly rounded
    half += bezier((38.7, 9.75), (37.75, 11.6), (36.15, 13.65), (34.3, 15.25), 10)[1:]
    # sleeve underside to the underarm
    half += bezier((34.3, 15.25), (33.55, 14.75), (32.8, 14.15), (32.05, 13.7), 8)[1:]
    # side seam down (boxy, a touch of flare) to the hem
    half += bezier((32.05, 13.7), (32.2, 19.5), (32.35, 25.5), (32.3, 31.2), 18)[1:]
    # hem across to the centre, with a slight sag
    half += bezier((32.3, 31.2), (28.5, 31.45), (24.0, 31.55), (20.0, 31.5), 14)[1:]
    left = mirror(half)[::-1]
    return half + left[1:]


def neck_shapes(view: str):
    """Outer edge of the rib collar and the opening inside it, in inches."""
    if view == "front":
        outer = bezier((15.6, 1.75), (16.2, 5.15), (23.8, 5.15), (24.4, 1.75), 30)
        inner = bezier((16.45, 1.45), (17.0, 4.05), (23.0, 4.05), (23.55, 1.45), 30)
        back_rim = bezier((16.45, 1.45), (18.0, 0.55), (22.0, 0.55), (23.55, 1.45), 20)
        return outer, inner, back_rim
    outer = bezier((15.6, 1.55), (16.5, 2.65), (23.5, 2.65), (24.4, 1.55), 30)
    inner = bezier((16.5, 1.35), (17.4, 1.85), (22.6, 1.85), (23.5, 1.35), 30)
    top = bezier((16.5, 1.35), (18.0, 0.85), (22.0, 0.85), (23.5, 1.35), 20)
    return outer, inner, top


def poly_mask(pts, extra=None) -> np.ndarray:
    im = Image.new("L", (W * SS, H * SS), 0)
    d = ImageDraw.Draw(im)
    d.polygon([P(*p) for p in pts], fill=255)
    if extra:
        for e in extra:
            d.polygon([P(*p) for p in e], fill=255)
    im = im.resize((W, H), Image.Resampling.LANCZOS)
    return np.asarray(im, dtype=np.float32) / 255.0


def line_map(segs, width_in: float, soft: float = 0.6) -> np.ndarray:
    im = Image.new("L", (W * SS, H * SS), 0)
    d = ImageDraw.Draw(im)
    for seg in segs:
        d.line([P(*p) for p in seg], fill=255, width=max(1, int(width_in * PPI * SS)))
    im = im.resize((W, H), Image.Resampling.LANCZOS)
    a = np.asarray(im, dtype=np.float32) / 255.0
    return blur(a, soft)


def dashed(seg, dash_in=0.16, gap_in=0.09):
    """Split a polyline into stitches."""
    out, cur, acc, on = [], [seg[0]], 0.0, True
    for a, b in zip(seg, seg[1:], strict=False):
        L = math.dist(a, b)
        t = 0.0
        while t < L:
            left = (dash_in if on else gap_in) - acc
            step = min(left, L - t)
            t += step
            acc += step
            p = (a[0] + (b[0] - a[0]) * t / L, a[1] + (b[1] - a[1]) * t / L)
            if on:
                cur.append(p)
            if acc >= (dash_in if on else gap_in) - 1e-9:
                if on and len(cur) > 1:
                    out.append(cur)
                on, acc, cur = not on, 0.0, [p]
    if on and len(cur) > 1:
        out.append(cur)
    return out


def offset_poly(seg, d):
    """Offset a polyline sideways by d inches (positive = to the left of travel)."""
    out = []
    for i, p in enumerate(seg):
        a = seg[max(0, i - 1)]
        b = seg[min(len(seg) - 1, i + 1)]
        dx, dy = b[0] - a[0], b[1] - a[1]
        n = math.hypot(dx, dy) or 1.0
        out.append((p[0] - dy / n * d, p[1] + dx / n * d))
    return out


def ridge(xx, yy, p0, p1, width, amp, taper=True):
    """A soft fold along the segment p0->p1 (inches): raised in the middle, fading at ends."""
    ax, ay = p0[0] * PPI, p0[1] * PPI
    bx, by = p1[0] * PPI, p1[1] * PPI
    vx, vy = bx - ax, by - ay
    L2 = vx * vx + vy * vy
    t = ((xx - ax) * vx + (yy - ay) * vy) / L2
    tc = np.clip(t, 0, 1)
    px, py = ax + tc * vx, ay + tc * vy
    d = np.hypot(xx - px, yy - py) / (width * PPI)
    prof = np.exp(-(d**2))
    along = np.sin(np.pi * tc) ** 0.8 if taper else np.ones_like(tc)
    outside = np.exp(-(((t - tc) * math.sqrt(L2)) / (width * PPI * 2)) ** 2)
    return amp * prof * along * outside


def build(view: str, out: Path) -> dict:
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    body = outline(view)
    mask = poly_mask(body)
    outer, inner, rim = neck_shapes(view)
    # the opening of the collar (front: you see the inside back of the neck)
    opening = poly_mask(inner + rim[::-1][1:-1]) if view == "front" else poly_mask(inner + rim[::-1][1:-1])
    collar_band = np.clip(poly_mask(outer + inner[::-1]) , 0, 1)
    if view == "front":
        mask = np.clip(mask + opening + collar_band, 0, 1)
    else:
        mask = np.clip(mask + collar_band + opening, 0, 1)

    # --- height field (in pixels): puffy body, drape folds, sleeve creases ----------------
    inside = blur(mask, 18) * mask
    dome = blur(mask, 60)
    hgt = 70.0 * dome**0.8 + 10.0 * inside
    hgt += 10.0 * fbm(11 if view == "front" else 12, 300, 2)
    hgt += 0.5 * fbm(21 if view == "front" else 22, 60, 2)
    r = rng(5 if view == "front" else 6)
    folds = []
    for side in (-1, 1):
        # long drape folds from the underarms to the hem
        folds.append(((20 + side * 10.6, 14.2), (20 + side * 9.0, 30.6), 0.95, 13.0))
        folds.append(((20 + side * 11.5, 17.0), (20 + side * 11.3, 30.9), 0.55, 7.0))
        folds.append(((20 + side * 6.2, 20.5), (20 + side * 7.0, 31.0), 1.2, 6.0))
        folds.append(((20 + side * 8.4, 15.6), (20 + side * 7.6, 22.0), 0.7, -5.0))
        # diagonal pull from the drop shoulder towards the chest
        folds.append(((20 + side * 11.6, 5.2), (20 + side * 7.4, 11.0), 0.85, 7.0))
        folds.append(((20 + side * 11.9, 8.2), (20 + side * 9.4, 12.6), 0.6, -4.0))
        # sleeve creases
        folds.append(((20 + side * 12.8, 6.0), (20 + side * 14.9, 13.2), 0.55, 8.0))
        folds.append(((20 + side * 14.6, 6.4), (20 + side * 16.9, 11.4), 0.45, 6.0))
        folds.append(((20 + side * 13.9, 8.6), (20 + side * 15.6, 13.9), 0.5, -5.0))
        # valley at the underarm
        folds.append(((20 + side * 11.2, 12.4), (20 + side * 12.8, 15.4), 0.75, -9.0))
    folds.append(((19.2, 22.5), (18.4, 31.0), 1.3, 5.0))
    folds.append(((21.9, 25.5), (22.6, 31.1), 0.9, -4.0))
    folds.append(((15.0, 27.0), (24.5, 29.5), 1.4, -3.5))
    for p0, p1, wdt, amp in folds:
        j = r.normal(0, 0.25, 4)
        hgt += ridge(xx, yy, (p0[0] + j[0], p0[1] + j[1]), (p1[0] + j[2], p1[1] + j[3]), wdt, amp * 2.2)
    # hem and cuff bands sit slightly proud
    hem_band = mask * (1 - np.clip((30.0 * PPI - yy) / (0.15 * PPI), 0, 1))
    hgt += 4.0 * blur(hem_band, 3)
    hgt = hgt * mask

    # --- lighting -------------------------------------------------------------------------
    gy, gx = np.gradient(blur(hgt, 2.5))
    k = 1.0
    nx, ny, nz = -gx * k, -gy * k, np.ones_like(gx)
    n = np.sqrt(nx * nx + ny * ny + nz * nz)
    nx, ny, nz = nx / n, ny / n, nz / n
    L = np.array([-0.42, -0.55, 0.72])
    L = L / np.linalg.norm(L)
    diff = nx * L[0] + ny * L[1] + nz * L[2]
    flat = L[2]
    shade = 1.0 + 1.6 * (diff - flat)
    # soft big light falloff (upper left brighter)
    shade *= 1.04 - 0.10 * ((xx / W) * 0.6 + (yy / H) * 0.8)
    # ambient occlusion near the edges and in valleys
    ao = blur(mask, 10)
    shade *= 0.78 + 0.22 * np.clip(ao * 1.6 - 0.25, 0, 1)
    cav = blur(hgt, 14) - hgt
    shade *= 1.0 - np.clip(cav * 0.02, 0, 0.18)

    # --- construction details ------------------------------------------------------------
    sh_r = bezier((24.4, 1.85), (27.2, 2.1), (29.9, 2.85), (32.1, 4.15), 16)
    arm_r = bezier((32.1, 4.05), (31.75, 7.3), (31.75, 10.6), (32.05, 13.7), 16)
    seams = [arm_r, mirror(arm_r)]
    if view == "back":
        seams += []
    shoulder = [sh_r, mirror(sh_r)]
    seam_line = line_map(seams, 0.045, 0.7)
    shade *= 1 - 0.38 * seam_line
    shade *= 1 + 0.16 * (line_map([offset_poly(s, -0.08) for s in seams], 0.06, 1.0))
    sh_line = line_map(shoulder, 0.04, 0.8)
    shade *= 1 - (0.22 if view == "back" else 0.12) * sh_line
    # stitching: sleeve hems, bottom hem, collar
    cuff_r = bezier((38.7, 9.75), (37.75, 11.6), (36.15, 13.65), (34.3, 15.25), 10)
    cuff_st = [offset_poly(cuff_r, d) for d in (-0.95, -1.15)]
    cuff_st += [mirror(s) for s in cuff_st]
    hem = [(x, 30.15 + 0.12 * math.sin(x * 0.9)) for x in np.linspace(7.9, 32.1, 140)]
    hem2 = [(x, y + 0.2) for x, y in hem]
    stitches = []
    for s in [*cuff_st, hem, hem2]:
        stitches += dashed(s)
    st = line_map(stitches, 0.035, 0.5)
    shade *= 1 - 0.30 * st
    # the fold line at the cuff and the hem edge
    cuff_fold = [offset_poly(cuff_r, -1.35)]
    cuff_fold += [mirror(s) for s in cuff_fold]
    hem_fold = [[(x, 30.0 + 0.12 * math.sin(x * 0.9)) for x in np.linspace(7.9, 32.1, 140)]]
    shade *= 1 - 0.16 * line_map(cuff_fold + hem_fold, 0.06, 1.6)

    # rib collar
    cy = (5.1 if view == "front" else 2.6) * PPI
    ang = np.arctan2(yy - cy, xx - 20 * PPI)
    ribs = 0.5 + 0.5 * np.sin(ang * 160)
    band = collar_band
    shade = shade * (1 - band) + band * (0.92 + 0.14 * ribs) * (1.0 - 0.10 * (yy / (6 * PPI)))
    edge = line_map([outer], 0.05, 0.8)
    shade *= 1 - 0.30 * edge * mask
    st_c = []
    for s in dashed(offset_poly(outer, -0.12 if view == "front" else -0.10), 0.13, 0.07):
        st_c.append(s)
    shade *= 1 - 0.20 * line_map(st_c, 0.03, 0.4)
    if view == "front":
        # inside of the back neck: in shadow
        inside_dark = opening * (1 - band)
        g = np.clip((yy - 0.6 * PPI) / (3.6 * PPI), 0, 1)
        shade = shade * (1 - inside_dark) + inside_dark * (0.42 + 0.22 * (1 - g))
        rim_line = line_map([inner], 0.07, 1.2)
        shade *= 1 - 0.35 * rim_line
        # inner back-neck tape
        tape = line_map([bezier((16.9, 1.25), (18.3, 0.75), (21.7, 0.75), (23.1, 1.25), 20)], 0.28, 1.0)
        shade = shade * (1 - 0.6 * tape * inside_dark) + 0.62 * tape * inside_dark * 0.6
    else:
        shade = shade * (1 - opening * (1 - band)) + opening * (1 - band) * 0.9

    shade = np.clip(shade, 0.05, 1.98)

    # --- wear: mineral wash fades most along seams, folds' crests, edges, hem and collar ----
    crest = np.clip(blur(hgt, 2) - blur(hgt, 16), 0, None)
    edge_w = np.clip(1 - blur(mask, 6) * 1.25, 0, 1) * mask
    wear = (
        0.55 * blur(np.clip(seam_line + sh_line + st + band * 0.6, 0, 1), 4)
        + 0.5 * edge_w
        + 0.35 * np.clip(crest / 4.0, 0, 1)
    )
    wear = np.clip(wear * mask, 0, 1)
    Image.fromarray((wear * 255).astype(np.uint8), "L").save(out / f"tee_{view}_wear.png", optimize=True)

    # --- displacement for the print: follows folds, not the overall dome --------------------
    fold_h = hgt - 70.0 * dome**0.8 - 10.0 * inside
    fold_h = blur(fold_h, 2.0)
    dgy, dgx = np.gradient(fold_h)
    dx = np.clip(dgx * 8.0, -40, 40)
    dy = np.clip(dgy * 8.0, -40, 40)
    # mild barrel toward the body edges so a big back print wraps a little
    cx = (xx - 20 * PPI) / (13 * PPI)
    dx += 6.0 * cx * np.abs(cx)

    rgba = np.zeros((H, W, 4), np.uint8)
    rgba[..., 0] = np.clip(shade * 128, 0, 255).astype(np.uint8)
    rgba[..., 1] = np.clip(128 + dx, 0, 255).astype(np.uint8)
    rgba[..., 2] = np.clip(128 + dy, 0, 255).astype(np.uint8)
    rgba[..., 3] = np.clip(mask * 255, 0, 255).astype(np.uint8)
    Image.fromarray(rgba, "RGBA").save(out / f"tee_{view}.png", optimize=True)
    # a quick look in mid grey, for checking by eye
    prev = np.clip(shade * 0.55, 0, 1)
    pv = (np.dstack([prev] * 3) * 255).astype(np.uint8)
    pv[mask < 0.5] = 220
    return {"shade_preview": pv}


def wash(out: Path) -> None:
    """Tileable mineral-wash texture: soft clouds plus crinkled lighter veins and grain."""
    s = 1024
    clouds = np.tanh(pfbm(31, 5, 4, s) * 1.2)
    veins = np.exp(-np.abs(pfbm(41, 9, 4, s)) * 4.0)
    veins2 = np.exp(-np.abs(pfbm(43, 16, 3, s)) * 5.0)
    grain = pnoise(51, 300, s)
    xx = np.arange(s)[None, :].repeat(s, 0)
    knit = np.sin(xx * 2 * np.pi / 4.0)
    v = 0.45 * clouds + 0.45 * veins + 0.25 * veins2 + 0.16 * grain + 0.05 * knit
    v = (v - v.mean()) / (v.std() + 1e-6)
    img = np.clip(128 + v * 40, 0, 255).astype(np.uint8)
    Image.fromarray(img, "L").save(out / "wash.png", optimize=True)


def backdrop(out: Path) -> None:
    s = 1600
    shp = (s, s)
    yy, xx = np.mgrid[0:s, 0:s].astype(np.float32)
    base = np.full(shp, 0.80, np.float32)
    light = 1.06 - 0.16 * np.hypot((xx - 0.30 * s) / s, (yy - 0.22 * s) / s)
    plaster = 0.025 * fbm(71, 260, 4, shp) + 0.018 * fbm(81, 30, 3, shp) + 0.012 * fbm(91, 3, 2, shp)
    v = base * light + plaster
    rgb = np.dstack([v * 1.0, v * 0.995, v * 0.985])
    img = Image.fromarray(np.clip(rgb * 255, 0, 255).astype(np.uint8), "RGB")
    img.save(out / "backdrop.jpg", quality=90)


def main() -> None:
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "interface/public/garments")
    out.mkdir(parents=True, exist_ok=True)
    looks = []
    for view in ("front", "back"):
        looks.append(build(view, out)["shade_preview"])
    wash(out)
    backdrop(out)
    meta = {
        "version": 1,
        "width": W,
        "height": H,
        "ppi": PPI,
        "cut": "oversized_drop_shoulder",
        "front": {"print_area": dict(zip(("x_in", "y_in", "width_in", "height_in"), FRONT_AREA, strict=True))},
        "back": {"print_area": dict(zip(("x_in", "y_in", "width_in", "height_in"), BACK_AREA, strict=True))},
    }
    (out / "garments.json").write_text(json.dumps(meta, indent=2) + "\n")
    if len(sys.argv) > 2:
        Image.fromarray(np.hstack(looks)).save(sys.argv[2])


if __name__ == "__main__":
    main()
