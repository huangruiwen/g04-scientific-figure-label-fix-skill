#!/usr/bin/env python3
"""Audit /input and render a coordinate-grid preview for precise box picking.

Usage:
  python inspect_input.py --input-dir /input --work-dir /app/work [--step 100]

Prints every input contract, rule file and sha256 verification result, and
writes <work-dir>/grid_preview.png (coordinate labels overlay on original.png).
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


def load_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except Exception as e:
        return f"[unreadable: {e}]"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input-dir", default="/input")
    ap.add_argument("--work-dir", default="/app/work")
    ap.add_argument("--step", type=int, default=100)
    args = ap.parse_args()
    inp, work = Path(args.input_dir), Path(args.work_dir)
    work.mkdir(parents=True, exist_ok=True)

    case = {}
    cp = inp / "case.json"
    if cp.exists():
        case = json.loads(load_text(cp))
        print("=== case.json ===")
        print(json.dumps(case, ensure_ascii=False, indent=2))
    print("=== input files (sha256 check) ===")
    for entry in case.get("input_files", []):
        p = inp / Path(entry["path"]).name
        if p.exists():
            h = hashlib.sha256(p.read_bytes()).hexdigest()
            print(f"{p.name:28s} {p.stat().st_size:9d} bytes  sha256={'OK' if h == entry.get('sha256') else 'MISMATCH'}")
        else:
            print(f"{p.name:28s} MISSING")
    for p in sorted(inp.iterdir()):
        if p.is_file() and p.suffix.lower() in (".json", ".md", ".txt", ".yaml", ".yml"):
            print(f"\n=== {p.name} ===")
            print(load_text(p)[:12000])

    orig = inp / "original.png"
    if orig.exists():
        im = Image.open(orig).convert("RGB")
        w, h = im.size
        print(f"\n=== original.png: {w} x {h} ===")
        grid = im.copy()
        d = ImageDraw.Draw(grid, "RGBA")
        try:
            font = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", 16)
        except Exception:
            try:
                font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 16)
            except Exception:
                font = ImageFont.load_default()
        step = max(20, args.step)
        for x in range(0, w, step):
            d.line([(x, 0), (x, h)], fill=(255, 0, 0, 90), width=1)
            d.rectangle([x + 1, 1, x + 46, 20], fill=(255, 255, 255, 200))
            d.text((x + 3, 2), str(x), fill=(200, 0, 0, 255), font=font)
        for y in range(0, h, step):
            d.line([(0, y), (w, y)], fill=(255, 0, 0, 90), width=1)
            d.rectangle([1, y + 1, 46, y + 20], fill=(255, 255, 255, 200))
            d.text((3, y + 2), str(y), fill=(200, 0, 0, 255), font=font)
        out = work / "grid_preview.png"
        grid.save(out)
        print(f"grid preview saved: {out}  (step={step}px)")


if __name__ == "__main__":
    main()
