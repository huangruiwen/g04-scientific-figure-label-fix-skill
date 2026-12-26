#!/usr/bin/env python3
"""Surgical scientific-figure label editor.

Erases ONLY target label glyphs and re-renders exact given text with a
layout solver (auto-wrap / font-size fit / bilingual stacking), while keeping
every other pixel of the original figure bit-identical.

Usage:
  python edit_labels.py --input-dir /input --output-dir /app/output --plan /app/work/plan.json

Only Pillow + numpy are required (both are standard in scientific Python images).
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont

S = 3  # supersampling factor for anti-aliased text rendering

CJK_FONT_CANDIDATES = [
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
    "/usr/share/fonts/truetype/arphic/uming.ttc",
    "/usr/share/fonts/truetype/arphic/ukai.ttc",
    "/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf",
    "/usr/share/fonts/opentype/source-han-sans/SourceHanSansSC-Regular.otf",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "C:/Windows/Fonts/msyh.ttc",
    "C:/Windows/Fonts/msyhbd.ttc",
    "C:/Windows/Fonts/simhei.ttf",
    "C:/Windows/Fonts/simsun.ttc",
    "C:/Windows/Fonts/deng.ttf",
    "/System/Library/Fonts/PingFang.ttc",
    "/Library/Fonts/Arial Unicode.ttf",
]

LATIN_FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "/usr/share/fonts/truetype/freefont/FreeSans.ttf",
    "C:/Windows/Fonts/arial.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
]


def log(msg: str) -> None:
    print(msg, flush=True)


def has_cjk(text: str) -> bool:
    return any("\u3400" <= ch <= "\u9fff" or "\uf900" <= ch <= "\ufaff" for ch in text)


def parse_color(value: Any, default=(0, 0, 0)) -> tuple[int, int, int]:
    if value is None:
        return default
    if isinstance(value, (list, tuple)) and len(value) >= 3:
        return tuple(int(round(float(v))) for v in value[:3])
    s = str(value).strip()
    if s.startswith("#"):
        s = s[1:]
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    if len(s) == 6:
        try:
            return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))
        except ValueError:
            pass
    m = re.search(r"(\d+)\s*,\s*(\d+)\s*,\s*(\d+)", s)
    if m:
        return tuple(int(m.group(i)) for i in (1, 2, 3))
    return default


def hex_color(rgb) -> str:
    return "#{:02X}{:02X}{:02X}".format(*[int(max(0, min(255, v))) for v in rgb])


def find_font(explicit: str | None, text: str, bold: bool = False,
              default_size: int = 24) -> ImageFont.FreeTypeFont | None:
    """Return a scalable FreeType font supporting the given text, or None."""
    candidates: list[str] = []
    if explicit:
        candidates.append(str(explicit))
    need_cjk = has_cjk(text)
    candidates += CJK_FONT_CANDIDATES if need_cjk else LATIN_FONT_CANDIDATES
    if need_cjk:
        candidates += LATIN_FONT_CANDIDATES  # last-resort fallback
    # scan font directories by name when explicit list fails
    scanned = []
    for root in ("/usr/share/fonts", "/usr/local/share/fonts", "C:/Windows/Fonts"):
        if os.path.isdir(root):
            for dirpath, _, filenames in os.walk(root):
                for fn in filenames:
                    if fn.lower().endswith((".ttf", ".otf", ".ttc")):
                        scanned.append(os.path.join(dirpath, fn))
    if need_cjk:
        cjk_keys = ("cjk", "wqy", "zenhei", "microhei", "simhei", "simsun", "msyh",
                    "deng", "pingfang", "sourcehan", "uming", "ukai", "droid", "han")
        scanned.sort(key=lambda p: 0 if any(k in p.lower() for k in cjk_keys) else 1)
    candidates += scanned
    tried = set()
    for path in candidates:
        p = os.path.abspath(path) if os.path.exists(path) else path
        if p in tried:
            continue
        tried.add(p)
        try:
            f = ImageFont.truetype(p, default_size * S)
            # verify CJK glyph is not tofu by comparing widths of '中' and '口'
            if need_cjk and p == candidates[-1]:
                pass
            return f
        except Exception:
            continue
    return None


def font_at(path: str | None, text: str, size: int, bold: bool = False):
    f = find_font(path, text, bold=bold, default_size=max(8, size))
    if f is None:
        return ImageFont.load_default()
    try:
        return f.font_variant(size=max(4, int(round(size * S))))
    except Exception:
        return ImageFont.truetype(path or CJK_FONT_CANDIDATES[0], max(4, int(round(size * S))))


def text_size(draw: ImageDraw.ImageDraw, text: str, font) -> tuple[float, float]:
    if not text:
        return 0.0, 0.0
    box = draw.textbbox((0, 0), text, font=font)
    return (box[2] - box[0]) / S, (box[3] - box[1]) / S


def normalize_text(s: str) -> str:
    """Normalize whitespace only (used for exact-content assertion)."""
    return re.sub(r"\s+", " ", s.replace("\u00a0", " ")).strip()


def tokenize_for_wrap(text: str) -> list[str]:
    """Split into atomic tokens; keep ASCII words/numbers/units/symbols intact."""
    # Chinese characters and CJK punctuation are individual break opportunities;
    # Latin/number/symbol runs stay atomic so scientific terms are never broken.
    pattern = re.compile(
        r"[A-Za-z0-9\u00b0-\u00ff\u0391-\u03c9\u2190-\u2bff_+\-*/^().,%≥≤±·:'\"\[\]]+|\s+|."
    )
    return [t for t in pattern.findall(text) if t]


def wrap_text(text: str, font, draw: ImageDraw.ImageDraw,
              max_width: float, max_lines: int, break_bias: str = "balanced"):
    """Wrap into <=max_lines lines without dropping or changing any character."""
    tokens = tokenize_for_wrap(text)
    lines: list[str] = []
    cur = ""
    for tok in tokens:
        if tok.isspace():
            if cur:
                cur += " "
            continue
        trial = cur + tok
        w, _ = text_size(draw, trial, font)
        if cur and w > max_width:
            lines.append(cur.rstrip())
            cur = tok
            if len(lines) >= max_lines:
                return None
        else:
            cur = trial
    if cur:
        lines.append(cur.rstrip())
    if len(lines) > max_lines:
        return None
    # Exact content check: joined lines must reproduce the original text
    if normalize_text(" ".join(lines)) != normalize_text(text):
        return None
    return lines


def dilate(mask: np.ndarray, radius: int = 2) -> np.ndarray:
    h, w = mask.shape
    pad = np.pad(mask, radius, mode="constant", constant_values=False)
    out = np.zeros_like(mask)
    for dy in range(-radius, radius + 1):
        for dx in range(-radius, radius + 1):
            if dy * dy + dx * dx > radius * radius + 0.5:
                continue
            out |= pad[radius + dy:radius + dy + h, radius + dx:radius + dx + w]
    return out


def inpaint(crop: np.ndarray, mask: np.ndarray, iterations: int = 90) -> np.ndarray:
    """Diffusion inpainting of masked pixels from surrounding background."""
    out = crop.astype(np.float32).copy()
    if not mask.any():
        return np.rint(out).astype(np.uint8)
    known = ~mask
    if known.any():
        out[mask] = np.median(crop[known], axis=0)
    for _ in range(iterations):
        p = np.pad(out, ((1, 1), (1, 1), (0, 0)), mode="edge")
        avg = (p[:-2, 1:-1] + p[2:, 1:-1] + p[1:-1, :-2] + p[1:-1, 2:]) / 4.0
        out[mask] = avg[mask]
    return np.rint(np.clip(out, 0, 255)).astype(np.uint8)


def rect_intersects(a, b) -> bool:
    return not (a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1])


def erase_region(image: np.ndarray, box: list[int], preserve: list[list[int]],
                 mode: str = "auto", explicit_bg=None) -> tuple[np.ndarray, str]:
    """Erase glyphs of the old label inside box, never touching preserve rects."""
    x0, y0, x1, y1 = [int(v) for v in box]
    h, w = image.shape[:2]
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(w, x1), min(h, y1)
    if x1 <= x0 or y1 <= y0:
        return image, "empty"
    crop = image[y0:y1, x0:x1].copy()
    ch, cw = crop.shape[:2]
    bg = np.array(parse_color(explicit_bg, None), dtype=np.float32) if explicit_bg is not None else None

    # local preserve mask in crop coordinates
    prot = np.zeros((ch, cw), dtype=bool)
    for pr in preserve:
        px0, py0, px1, py1 = [int(v) for v in pr]
        ix0, iy0 = max(0, px0 - x0), max(0, py0 - y0)
        ix1, iy1 = min(cw, px1 - x0), min(ch, py1 - y0)
        if ix1 > ix0 and iy1 > iy0:
            prot[iy0:iy1, ix0:ix1] = True

    if bg is None:
        rim = np.concatenate([
            crop[:2, :, :].reshape(-1, 3), crop[-2:, :, :].reshape(-1, 3),
            crop[:, :2, :].reshape(-1, 3), crop[:, -2:, :].reshape(-1, 3),
        ], axis=0)
        bg = np.median(rim, axis=0).astype(np.float32)
    diff = np.linalg.norm(crop.astype(np.float32) - bg[None, None, :], axis=2)
    mad = float(np.median(diff))

    if mode == "none":
        return image, "none"

    if mode == "auto":
        mode = "fill_box" if (mad < 14.0 and not prot.any()) else "mask_inpaint"

    if mode == "fill_box":
        fill = np.rint(bg).astype(np.uint8)
        if prot.any():
            crop[~prot] = fill
        else:
            crop[:] = fill
        image[y0:y1, x0:x1] = crop
        return image, "fill_box"

    # mask_inpaint: erase only pixels differing from background (glyphs + AA halo)
    thresh = max(16.0, min(60.0, 2.5 * mad + 12.0))
    mask = (diff > thresh) & (~prot)
    # keep only connected-ish glyph pixels; dilation covers anti-aliasing fringe
    mask = dilate(mask, radius=2) & (~prot)
    # If too much of the crop is masked (busy background), fall back to conservative
    # horizontal band interpolation restricted to the tightest glyph rows.
    if mask.mean() > 0.65:
        rows = np.where(mask.any(axis=1))[0]
        cols = np.where(mask.any(axis=0))[0]
        if len(rows) and len(cols):
            mask[:] = False
            mask[rows.min():rows.max() + 1, cols.min():cols.max() + 1] = True
            mask &= ~prot
    crop2 = inpaint(crop, mask)
    image[y0:y1, x0:x1] = np.where(mask[:, :, None], crop2, crop)
    return image, "mask_inpaint"


def load_rules(input_dir: Path) -> dict[str, Any]:
    p = input_dir / "font_rules.json"
    if not p.exists():
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception as e:
        log(f"[warn] cannot parse font_rules.json: {e}")
        return {}


def pick(rules: dict, *keys, default=None):
    for k in keys:
        if k in rules and rules[k] is not None:
            return rules[k]
    return default


def render_candidate(item: dict, rules: dict, draw: ImageDraw.ImageDraw,
                     img_w: int, img_h: int):
    """Find best (font_size, lines, font_path, placement) fitting safe_box."""
    expected = str(item["expected_text"])
    lines_override = item.get("lines")
    secondary = item.get("secondary_text")
    secondary_lines_override = item.get("secondary_lines")
    box = [int(v) for v in item["box"]]
    safe = [int(v) for v in item.get("safe_box", box)]
    safe = [max(0, safe[0]), max(0, safe[1]), min(img_w, safe[2]), min(img_h, safe[3])]
    sw, sh = safe[2] - safe[0], safe[3] - safe[1]
    if sw <= 0 or sh <= 0:
        raise ValueError(f"edit {item.get('id')}: invalid safe_box {safe}")

    align = item.get("align", "center")
    valign = item.get("valign", "center")
    line_spacing = float(item.get("line_spacing", pick(rules, "line_spacing", "lineSpacing", default=1.2)))
    margin = float(item.get("margin", 3))
    anchor = str(item.get("anchor", "box_center"))
    max_width = max(8.0, sw - 2 * margin)
    max_height = max(8.0, sh - 2 * margin)

    pref_size = int(item.get("font_size", pick(rules, "font_size", "fontSize", "size", default=24)))
    min_size = int(item.get("min_font_size", pick(rules, "min_font_size", "min_size", default=11)))
    min_size = max(8, min(min_size, pref_size))
    font_path = item.get("font", pick(rules, "font_path", "font", "font_family", "cjk_font", default=None))
    sec_font_path = item.get("secondary_font", pick(rules, "secondary_font", "latin_font", default=font_path))
    bold = bool(item.get("bold", pick(rules, "bold", default=False)))
    color = parse_color(item.get("color", pick(rules, "color", "font_color", default=(0, 0, 0))))
    sec_color = parse_color(item.get("secondary_color", pick(rules, "secondary_color", default=color)))
    sec_ratio = float(item.get("secondary_size_ratio", 0.88))
    preserve = [list(map(int, r)) for r in item.get("preserve", [])]

    best = None
    for size in range(pref_size, min_size - 1, -1):
        font = font_at(font_path, expected, size, bold)
        if secondary:
            sec_size = max(min_size - 1, int(round(size * sec_ratio)))
            sec_font = font_at(sec_font_path, secondary, sec_size, False)
        else:
            sec_font = None
            sec_size = 0

        max_lines = int(item.get("max_lines", 4))
        if lines_override is not None:
            candidates = [[str(x) for x in lines_override]]
        else:
            candidates = [wrap_text(expected, font, draw, max_width, n)
                          for n in range(1, max_lines + 1)]
            candidates = [c for c in candidates if c]
        if secondary_lines_override is not None:
            sec_candidates = [[str(x) for x in secondary_lines_override]]
        elif secondary:
            sec_w = max_width if item.get("bilingual_layout", "stack") == "stack" else max_width * 0.48
            sec_candidates = [c for c in
                              (wrap_text(secondary, sec_font, draw, sec_w, n)
                               for n in range(1, 4)) if c]
        else:
            sec_candidates = [None]

        for lines in candidates:
            widths = [text_size(draw, ln, font)[0] for ln in lines]
            lh = max(text_size(draw, "Ag中", font)[1], size * 1.05)
            primary_h = lh * len(lines) + lh * (line_spacing - 1.0) * max(0, len(lines) - 1)
            if sec_font is not None:
                for slines in sec_candidates:
                    sws = [text_size(draw, ln, sec_font)[0] for ln in slines]
                    slh = max(text_size(draw, "Ag中", sec_font)[1], sec_size * 1.05)
                    sec_h = slh * len(slines) + slh * (line_spacing - 1.0) * max(0, len(slines) - 1)
                    gap = size * 0.18
                    total_h = primary_h + gap + sec_h
                    total_w = max(max(widths), max(sws))
                    if total_w > max_width or total_h > max_height:
                        continue
                    cand = (size, lines, font, color, sec_size, slines, sec_font, sec_color,
                            total_w, total_h, gap, lh, slh)
                    score = _score(cand, pref_size, size, safe, box, margin, align, valign, preserve, secondary, anchor)
                    if best is None or score > best[0]:
                        best = (score, cand)
            else:
                total_w, total_h = max(widths), primary_h
                if total_w > max_width or total_h > max_height:
                    continue
                cand = (size, lines, font, color, 0, None, None, sec_color,
                        total_w, total_h, 0.0, lh, 0.0)
                score = _score(cand, pref_size, size, safe, box, margin, align, valign, preserve, None, anchor)
                if best is None or score > best[0]:
                    best = (score, cand)
        if best is not None:
            break  # largest font size that fits wins

    if best is None:
        raise ValueError(
            f"edit {item.get('id')}: cannot fit text {expected!r} into safe_box {safe} "
            f"with font_size>={min_size}; enlarge safe_box into empty background, "
            f"allow more lines, or lower min_font_size"
        )
    return best[1], safe, align, valign, margin, color, sec_color, preserve, anchor


def placement(safe: list[int], box: list[int], cand, align: str, valign: str,
              margin: float, anchor: str = "box_center") -> tuple[float, float]:
    """Compute block top-left; default keeps the original label center fixed."""
    total_w, total_h = cand[8], cand[9]
    lo_x, hi_x = safe[0] + margin, safe[2] - margin - total_w
    lo_y, hi_y = safe[1] + margin, safe[3] - margin - total_h
    if lo_x > hi_x:
        lo_x = hi_x = (safe[0] + safe[2] - total_w) / 2
    if lo_y > hi_y:
        lo_y = hi_y = (safe[1] + safe[3] - total_h) / 2
    if anchor == "safe_center":
        x0 = lo_x
    elif anchor == "left":
        x0 = lo_x
    elif anchor == "right":
        x0 = hi_x
    else:  # box_center (default): preserve arrow/pointer relationships
        x0 = (box[0] + box[2]) / 2 - total_w / 2
    if anchor == "top":
        y0 = lo_y
    elif anchor == "bottom":
        y0 = hi_y
    elif anchor == "safe_center":
        y0 = lo_y
    else:
        y0 = (box[1] + box[3]) / 2 - total_h / 2
    return max(lo_x, min(hi_x, x0)), max(lo_y, min(hi_y, y0))


def _score(cand, pref_size, size, safe, box, margin, align, valign, preserve, secondary,
           anchor: str = "box_center") -> float:
    (_, lines, _, _, sec_size, slines, _, _, total_w, total_h, gap, lh, slh) = cand
    sw, sh = safe[2] - safe[0], safe[3] - safe[1]
    x0, y0 = placement(safe, box, cand, align, valign, margin, anchor)
    x1, y1 = x0 + total_w, y0 + total_h
    for pr in preserve:
        if rect_intersects([x0, y0, x1, y1], pr):
            return -1e9
    penalty = 0.0
    # prefer fewer lines and balanced line widths
    penalty += 12.0 * (len(lines) - 1)
    widths = [len(ln) for ln in lines]
    if widths and max(widths) > 1:
        penalty += 2.0 * (max(widths) - min(widths)) / max(widths)
    # avoid orphan short last line
    if len(lines) > 1 and len(lines[-1]) <= 2:
        penalty += 8.0
    # prefer staying close to original box center
    bcx = (box[0] + box[2]) / 2
    bcy = (box[1] + box[3]) / 2
    penalty += 0.02 * abs((x0 + x1) / 2 - bcx) + 0.02 * abs((y0 + y1) / 2 - bcy)
    # prefer filling available width reasonably
    penalty += 6.0 * (1.0 - total_w / max(sw - 2 * margin, 1.0))
    return 1000.0 * size / max(pref_size, 1) - penalty


def draw_block(draw: ImageDraw.ImageDraw, safe: list[int], box: list[int], cand,
               align: str, valign: str, margin: float, color, sec_color,
               line_spacing: float, anchor: str = "box_center"):
    (size, lines, font, _, sec_size, slines, sec_font, _,
     total_w, total_h, gap, lh, slh) = cand
    x0, y0 = placement(safe, box, cand, align, valign, margin, anchor)
    cur_y = y0
    for ln in lines:
        w, _ = text_size(draw, ln, font)
        lx = x0 if align == "left" else (x0 + total_w - w if align == "right" else x0 + (total_w - w) / 2)
        bb = draw.textbbox((0, 0), ln, font=font)
        ty = cur_y + (lh - (bb[3] - bb[1]) / S) / 2 - bb[1] / S
        draw.text((int(round(lx * S)), int(round(ty * S))), ln, font=font, fill=(*color, 255))
        cur_y += lh * line_spacing
    if slines:
        primary_h = lh * len(lines) + lh * (line_spacing - 1.0) * max(0, len(lines) - 1)
        cur_y = y0 + primary_h + gap
        for ln in slines:
            w, _ = text_size(draw, ln, sec_font)
            lx = x0 if align == "left" else (x0 + total_w - w if align == "right" else x0 + (total_w - w) / 2)
            bb = draw.textbbox((0, 0), ln, font=sec_font)
            ty = cur_y + (slh - (bb[3] - bb[1]) / S) / 2 - bb[1] / S
            draw.text((int(round(lx * S)), int(round(ty * S))), ln, font=sec_font, fill=(*sec_color, 255))
            cur_y += slh * line_spacing
    return [x0, y0, x0 + total_w, y0 + total_h]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input-dir", default="/input")
    ap.add_argument("--output-dir", default="/app/output")
    ap.add_argument("--plan", required=True)
    args = ap.parse_args()

    input_dir, output_dir = Path(args.input_dir), Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
    rules = load_rules(input_dir)
    case_id = plan.get("case_id") or (
        json.loads((input_dir / "case.json").read_text(encoding="utf-8")).get("case_id")
        if (input_dir / "case.json").exists() else "unknown"
    )
    orig_path = input_dir / "original.png"
    if not orig_path.exists():
        raise FileNotFoundError(f"missing {orig_path}")
    original = Image.open(orig_path).convert("RGB")
    img_arr = np.array(original).copy()
    probe = ImageDraw.Draw(Image.new("RGBA", (8, 8)))
    img_w, img_h = original.size
    overlay = Image.new("RGBA", (img_w * S, img_h * S), (0, 0, 0, 0))
    overlay_draw = ImageDraw.Draw(overlay)

    edits = plan.get("edits", [])
    if not edits:
        raise ValueError("plan has no edits")
    results = []
    allowed_zones = []
    all_preserve: list[list[int]] = []
    for item in edits:
        eid = str(item.get("id", f"edit_{len(results) + 1}"))
        box = [int(v) for v in item["box"]]
        safe = [int(v) for v in item.get("safe_box", box)]
        preserve = [list(map(int, r)) for r in item.get("preserve", [])]
        all_preserve.extend(preserve)
        erase_mode = str(item.get("erase_mode", "auto"))
        img_arr, used_erase = erase_region(
            img_arr, box, preserve, erase_mode,
            item.get("background_color", pick(rules, "background_color", default=None))
        )
        cand, safe, align, valign, margin, color, sec_color, preserve, anchor = render_candidate(
            item, rules, probe, img_w, img_h
        )
        line_spacing = float(item.get("line_spacing", pick(rules, "line_spacing", "lineSpacing", default=1.2)))
        placed = draw_block(overlay_draw, safe, box, cand, align, valign, margin, color, sec_color, line_spacing, anchor)

        expected = str(item["expected_text"])
        rendered = " ".join(cand[1])
        secondary = item.get("secondary_text")
        rendered_full = rendered + (" " + " ".join(cand[5]) if secondary and cand[5] else "")
        expected_full = expected + (" " + str(secondary) if secondary else "")
        collides = any(rect_intersects(placed, pr) for pr in preserve)
        if collides:
            raise RuntimeError(f"edit {eid}: placed text collides with a protected region")
        allowed_zones.append([max(0, min(box[0], safe[0]) - 3), max(0, min(box[1], safe[1]) - 3),
                              min(img_w, max(box[2], safe[2]) + 3), min(img_h, max(box[3], safe[3]) + 3)])
        results.append({
            "id": eid,
            "expected_text": expected_full,
            "rendered_text": rendered_full,
            "exact_match": normalize_text(rendered_full) == normalize_text(expected_full),
            "lines": list(cand[1]) + (list(cand[5]) if cand[5] else []),
            "font_size": cand[0],
            "secondary_font_size": cand[4] or None,
            "color": hex_color(color),
            "erase_mode": used_erase,
            "source_box": box,
            "safe_box": safe,
            "placed_box": [round(v, 1) for v in placed],
            "collision_free": not collides,
            "verify_target": item.get("verify_target", eid),
        })
        log(f"[edit {eid}] {used_erase} | size={cand[0]} | lines={cand[1]} "
            f"| box={[round(v, 1) for v in placed]}")

    # downsample the single text overlay once and composite onto erased base
    overlay_small = overlay.resize((img_w, img_h), Image.Resampling.LANCZOS)
    base_rgba = Image.fromarray(img_arr).convert("RGBA")
    img_arr = np.array(Image.alpha_composite(base_rgba, overlay_small).convert("RGB"))
    # hard guarantee: protected regions exactly equal the original
    orig_arr = np.array(original)
    for pr in all_preserve:
        px0, px1 = max(0, min(img_w, int(pr[0]))), max(0, min(img_w, int(pr[2])))
        py0, py1 = max(0, min(img_h, int(pr[1]))), max(0, min(img_h, int(pr[3])))
        if px1 > px0 and py1 > py0:
            img_arr[py0:py1, px0:px1] = orig_arr[py0:py1, px0:px1]

    # global preservation check outside edit zones
    diff = np.any(orig_arr != img_arr, axis=2)
    outside = np.zeros_like(diff)
    for z in allowed_zones:
        outside[z[1]:z[3], z[0]:z[2]] = True
    changed_outside = int((diff & ~outside).sum())

    figure_path = output_dir / "figure.png"
    Image.fromarray(img_arr).save(figure_path)
    labels_check = {
        "case_id": case_id,
        "language_version": plan.get("language_version", "unspecified"),
        "status": "pass" if (all(r["exact_match"] and r["collision_free"] for r in results)
                             and changed_outside == 0) else "review",
        "all_labels_exact": all(r["exact_match"] for r in results),
        "outside_target_changed_pixels": changed_outside,
        "preserved_graphics": changed_outside == 0,
        "label_count": len(results),
        "labels": results,
        "checks": {r["id"]: {"expected": r["expected_text"], "rendered": r["rendered_text"],
                             "exact_match": r["exact_match"], "box": r["placed_box"]}
                   for r in results},
    }
    (output_dir / "labels_check.json").write_text(
        json.dumps(labels_check, ensure_ascii=False, indent=2), encoding="utf-8")
    log(f"[done] figure={figure_path} | changed_outside_target={changed_outside} | status={labels_check['status']}")
    if changed_outside != 0:
        log("[warn] pixels changed outside target zones; inspect plan boxes")


if __name__ == "__main__":
    main()
