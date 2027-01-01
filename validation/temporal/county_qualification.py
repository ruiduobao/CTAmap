"""Statutory-county qualification mask and the manuscripts' two denominators.

The audit compares *features*, and the county layer contains records that are not
statutory county-level units: not-counted placeholders (code 0 / 000000, name 不统计,
type 不统计) which are used for map representation, plus a few SAR-level records.  Those
records must not be counted in a sentence about "statutory counties".

This script defines the mask, reports both populations, and produces the exact numbers
used in the manuscript text.  It does not modify the data.

Mask (county level):
  qualified  <=>  code matches ^\\d{6}$ and code not in placeholder set
              AND name is non-empty and not in {不统计}
              AND county type is non-empty and not in {不统计}

Outputs:
  county_qualification.csv        counts and exclusion reasons
  county_qualified_tiers.csv      tier distribution on the qualified subset
  allfeature_vs_qualified.csv     side-by-side of the two denominators
"""
from __future__ import annotations

import argparse
import json
import os
import sys

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.abspath(os.environ.get("CTAMAP_TEMPORAL_OUT", os.path.join(HERE, "output")))

PLACEHOLDER_CODES = {"0", "000000", ""}
NOT_COUNTED = {"不统计", "", "nan", "None", "none"}


def _s(v) -> pd.Series:
    return v.fillna("").astype(str).str.strip()


def _apply_out_dir() -> None:
    global OUT
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", default=None)
    args = ap.parse_args()
    if args.out_dir:
        OUT = os.path.abspath(args.out_dir)
    os.makedirs(OUT, exist_ok=True)


def main() -> int:
    _apply_out_dir()
    exc = pd.read_csv(os.path.join(OUT, "all_exceptions.csv"), low_memory=False)
    stats = pd.read_csv(os.path.join(OUT, "per_pair_statistics.csv"))

    c = exc[exc["level"] == "county"].copy()
    code = _s(c["code"])
    name = _s(c["name"])
    typ = _s(c["TYPE_3"]) if "TYPE_3" in c.columns else _s(c["县级类"])

    bad_code = code.isin(PLACEHOLDER_CODES) | ~code.str.fullmatch(r"\d{6}")
    bad_name = name.isin(NOT_COUNTED)
    bad_type = typ.isin(NOT_COUNTED)
    any_bad = bad_code | bad_name | bad_type

    qualified = c[~any_bad].copy()
    matched_q = qualified[qualified["tier"] != "unmatched"]
    tiers = matched_q["tier"].value_counts()

    # all-feature vs qualified summary
    county_stats = stats[stats["level"] == "county"]
    all_feature_matched = int(county_stats["n_matched"].sum())
    n_excluded_matched = int((c[any_bad]["tier"] != "unmatched").sum())
    qualified_matched = all_feature_matched - n_excluded_matched

    rows = [
        {"item": "county_exception_rows", "n": int(len(c))},
        {"item": "excluded_because_code_placeholder", "n": int(bad_code.sum())},
        {"item": "excluded_because_name_not_counted", "n": int(bad_name.sum())},
        {"item": "excluded_because_type_not_counted", "n": int(bad_type.sum())},
        {"item": "excluded_any_reason", "n": int(any_bad.sum())},
        {"item": "qualified_exception_rows", "n": int(len(qualified))},
        {"item": "all_feature_matched_pairs", "n": all_feature_matched},
        {"item": "excluded_matched_pairs", "n": n_excluded_matched},
        {"item": "qualified_matched_pairs", "n": qualified_matched},
    ]
    pd.DataFrame(rows).to_csv(os.path.join(OUT, "county_qualification.csv"),
                              index=False, encoding="utf-8-sig")

    trows = []
    for tier in ("strict_wkb", "normalize", "topological", "vertex_jitter", "overlay"):
        n = int(tiers.get(tier, 0))
        trows.append({
            "population": "qualified_matched_with_any_change_record_or_otherwise",
            "tier": tier,
            "n": n,
            "pct_of_qualified_matched": round(100.0 * n / qualified_matched, 2)
            if qualified_matched else None,
        })
    pd.DataFrame(trows).to_csv(os.path.join(OUT, "county_qualified_tiers.csv"),
                               index=False, encoding="utf-8-sig")

    side = pd.DataFrame([
        {"denominator": "all_feature_pairs", "n_matched": all_feature_matched,
         "note": "includes not-counted placeholder records and SAR-level rows"},
        {"denominator": "statutory_county_pairs", "n_matched": qualified_matched,
         "note": "placeholder code/name/type rows excluded"},
    ])
    side.to_csv(os.path.join(OUT, "allfeature_vs_qualified.csv"),
                index=False, encoding="utf-8-sig")

    print(side.to_string(index=False))
    print("exclusion reasons:", json.dumps({r["item"]: r["n"] for r in rows}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
