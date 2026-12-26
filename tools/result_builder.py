#!/usr/bin/env python3
"""Build /app/output/result.json strictly from /input/case.json output_contract.

Usage:
  python result_builder.py --input-dir /input --output-dir /app/output
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input-dir", default="/input")
    ap.add_argument("--output-dir", default="/app/output")
    args = ap.parse_args()
    inp, out = Path(args.input_dir), Path(args.output_dir)
    case_p = inp / "case.json"
    if not case_p.exists():
        raise FileNotFoundError(case_p)
    case = json.loads(case_p.read_text(encoding="utf-8"))
    contract = case.get("output_contract", {})
    result = {"case_id": case.get("case_id")}
    for key, spec in contract.items():
        if isinstance(spec, dict) and "value" in spec:
            result[key] = spec["value"]
        else:
            result[key] = spec
    result.setdefault("figure", "figure.png")
    result.setdefault("labels_check", "labels_check.json")
    # verify each required path field actually exists
    for key, spec in contract.items():
        if isinstance(spec, dict) and spec.get("required"):
            val = result.get(key)
            if isinstance(val, str) and not (out / Path(val).name).exists():
                raise FileNotFoundError(f"required output '{key}' -> {val} not found in {out}")
    out.mkdir(parents=True, exist_ok=True)
    (out / "result.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print("result.json:", json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
