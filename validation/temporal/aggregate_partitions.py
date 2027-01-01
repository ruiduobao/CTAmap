"""Rework-2 aggregation: mutually exclusive partitions and conditional denominators.

This script does NOT recompute any geometry.  It reads the per-pair statistics and the
exception table produced by run_temporal_audit.py and derives the tables that the
manuscript is allowed to quote, with every partition asserted to be exhaustive and
non-overlapping.

Definitions enforced here
-------------------------
A. `above_tolerance_same_code`  = tier == overlay AND change_label != crosscode_renumber.
   This is the only population that may be partitioned by documentation status, because
   a cross-code pair is a renumbering candidate, not an unchanged unit whose boundary
   moved.  (Cross-code pairs that also changed area are reported separately, with their
   areas, in `crosscode_area_evidence.csv`.)

B. The partition of `above_tolerance_same_code` is, in this order:
     1. `event_named`     — at least one event of this transition names the unit
                            (evidence_event_ids non-empty).
     2. `adjacent_only`   — not named, but a unit named by an event of the same
                            transition is spatially adjacent within 1e-6 deg and in the
                            same province.
     3. `neither`         — not named and not adjacent to a named unit.
   The three sets are asserted disjoint and their union is asserted equal to the whole.

C. `no_recorded_adjustment` conditional denominator =
   matched pairs that (i) carry the same code on both sides, (ii) have the same Chinese
   name, (iii) have the same parent code(s), and (iv) are named by no event of the
   transition.  Only on this set is "the geometry should not have changed" a
   well-posed question.  Tier distribution is reported on it.

D. `statutory county` qualification mask (county level only):
   valid 6-digit code_3, Chinese county name present and not a not-counted marker,
   Chinese county type present and not a not-counted marker.  Both the all-feature
   audit and the qualified subset are reported; exclusions are counted by reason.

Outputs (OUT/05_temporal_validation):
  partition_above_tolerance.csv      per level: event_named / adjacent_only / neither
  partition_membership_audit.csv     per level: set sizes, overlap sizes, union check
  no_adjustment_denominator.csv      conditional denominator with tier distribution
  crosscode_area_evidence.csv        cross-code pairs that also changed area
  county_qualification.csv           all-feature vs statutory-county subset
  aggregation_checks.json            every conservation assertion and its outcome
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Dict, List

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.abspath(os.environ.get("CTAMAP_TEMPORAL_OUT", os.path.join(HERE, "output")))

NOT_COUNTED = {"不统计", "", "nan", "None", "none"}
PLACEHOLDER_CODES = {"0", "000000", ""}


def _s(series: pd.Series) -> pd.Series:
    return series.fillna("").astype(str).str.strip()


def _b(series: pd.Series) -> pd.Series:
    return series.fillna(False).astype(bool)


def load():
    stats = pd.read_csv(os.path.join(OUT, "per_pair_statistics.csv"))
    exc = pd.read_csv(os.path.join(OUT, "all_exceptions.csv"), low_memory=False)
    return stats, exc


# ---------------------------------------------------------------- A + B

def partition(exc: pd.DataFrame, level: str) -> Dict:
    e = exc[(exc["level"] == level) & (exc["tier"] == "overlay")].copy()
    crosscode = e["change_label"].astype(str) == "crosscode_renumber"
    same = e[~crosscode].copy()
    ev = _s(same["evidence_event_ids"]).ne("")
    adj = _b(same["neighbour_explained"])

    named = same[ev]
    adjacent_only = same[(~ev) & adj]
    neither = same[(~ev) & (~adj)]

    names_named = set(named.index)
    names_adj = set(adjacent_only.index)
    names_neither = set(neither.index)

    audit = {
        "level": level,
        "n_overlay_all": int(len(e)),
        "n_crosscode_with_area_change": int(crosscode.sum()),
        "n_same_code_above_tolerance": int(len(same)),
        "n_event_named": int(len(named)),
        "n_adjacent_only": int(len(adjacent_only)),
        "n_neither": int(len(neither)),
        "sum_of_three": int(len(named) + len(adjacent_only) + len(neither)),
        "overlap_named_adjacent": int(len(names_named & names_adj)),
        "overlap_named_neither": int(len(names_named & names_neither)),
        "overlap_adjacent_neither": int(len(names_adj & names_neither)),
        "union_equals_whole": bool(
            len(names_named | names_adj | names_neither) == len(same)
        ),
        "conserved": bool(
            len(named) + len(adjacent_only) + len(neither) == len(same)
            and len(names_named & names_adj) == 0
            and len(names_named & names_neither) == 0
            and len(names_adj & names_neither) == 0
        ),
    }
    return audit


# ---------------------------------------------------------------- C

def no_adjustment_denominator(exc: pd.DataFrame, level: str) -> List[Dict]:
    """Conditional denominator: same code, same name, same parent, no event."""
    e = exc[exc["level"] == level].copy()
    # matched rows only (exclude only_old / only_new / crosscode / invalid)
    matched = e[e["tier"].isin(
        ["strict_wkb", "normalize", "topological", "vertex_jitter", "overlay",
         "invalid_skipped_overlay"]
    )].copy()

    code_same = _s(matched["code"]) == _s(matched["new_code"]).str.replace(r"\.0$", "", regex=True)
    name_same = _s(matched["name"]) == _s(matched["new_name"])
    if level == "county":
        parent_same = (_s(matched["省级码"]) == _s(matched["new_省级码"])) & (
            _s(matched["地级码"]) == _s(matched["new_地级码"]))
    elif level == "prefecture":
        parent_same = _s(matched["省级码"]) == _s(matched["new_省级码"])
    else:
        parent_same = pd.Series(True, index=matched.index)
    no_event = _s(matched["evidence_event_ids"]).eq("")

    sub = matched[code_same & name_same & parent_same & no_event]
    tiers = sub["tier"].value_counts()
    rows = []
    total = len(sub)
    for tier in ("strict_wkb", "normalize", "topological", "vertex_jitter",
                 "overlay", "invalid_skipped_overlay"):
        n = int(tiers.get(tier, 0))
        rows.append({
            "level": level,
            "condition": "same_code+same_name+same_parent+no_recorded_event",
            "tier": tier,
            "n": n,
            "pct": round(100.0 * n / total, 2) if total else None,
        })
    rows.append({
        "level": level,
        "condition": "same_code+same_name+same_parent+no_recorded_event",
        "tier": "TOTAL",
        "n": total,
        "pct": 100.0 if total else None,
    })
    return rows


# ---------------------------------------------------------------- D

def county_qualification(exc: pd.DataFrame, stats: pd.DataFrame) -> Dict:
    c = exc[exc["level"] == "county"].copy()
    code = _s(c["code"])
    name = _s(c["name"])
    typ = _s(c["TYPE_3"]) if "TYPE_3" in c.columns else _s(c["县级类"])

    bad_code = code.isin(PLACEHOLDER_CODES) | ~code.str.fullmatch(r"\d{6}")
    bad_name = name.isin(NOT_COUNTED)
    bad_type = typ.isin(NOT_COUNTED)
    qualified = ~(bad_code | bad_name | bad_type)

    n_all = len(c)
    n_qual = int(qualified.sum())
    # tier distribution on the qualified subset (matched rows only)
    m = c[qualified]
    matched = m[m["tier"] != "unmatched"]
    tiers = matched["tier"].value_counts()

    return {
        "n_exception_rows_county": n_all,
        "n_qualified": n_qual,
        "n_excluded": n_all - n_qual,
        "excluded_bad_code": int(bad_code.sum()),
        "excluded_bad_name": int(bad_name.sum()),
        "excluded_bad_type": int(bad_type.sum()),
        "excluded_any": int((bad_code | bad_name | bad_type).sum()),
        "qualified_matched_rows": int(len(matched)),
        "qualified_tier_counts": {k: int(v) for k, v in tiers.items()},
    }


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
    stats, exc = load()
    checks: Dict[str, object] = {"partitions": [], "denominators": [], "qualification": None}

    part_rows: List[Dict] = []
    audit_rows: List[Dict] = []
    for level in ("county", "prefecture", "province"):
        a = partition(exc, level)
        audit_rows.append(a)
        for label, key in (("event_named", "n_event_named"),
                           ("adjacent_only", "n_adjacent_only"),
                           ("neither", "n_neither")):
            part_rows.append({"level": level, "partition": label, "n": a[key]})
        checks["partitions"].append(a)

    pd.DataFrame(audit_rows).to_csv(
        os.path.join(OUT, "partition_membership_audit.csv"), index=False, encoding="utf-8-sig")
    pd.DataFrame(part_rows).to_csv(
        os.path.join(OUT, "partition_above_tolerance.csv"), index=False, encoding="utf-8-sig")

    den_rows: List[Dict] = []
    for level in ("county", "prefecture", "province"):
        den_rows.extend(no_adjustment_denominator(exc, level))
    pd.DataFrame(den_rows).to_csv(
        os.path.join(OUT, "no_adjustment_denominator.csv"), index=False, encoding="utf-8-sig")

    # cross-code pairs that also changed area
    x = exc[(exc["tier"] == "overlay") & (exc["change_label"] == "crosscode_renumber")].copy()
    keep = [c for c in ["pair", "code", "name", "new_code", "new_name", "sym_diff_area_m2",
                        "iou", "rel_area_change", "省级"] if c in x.columns]
    x = x.sort_values("sym_diff_area_m2", ascending=False)[keep]
    x.to_csv(os.path.join(OUT, "crosscode_area_evidence.csv"), index=False, encoding="utf-8-sig")

    q = county_qualification(exc, stats)
    checks["qualification"] = q
    pd.DataFrame([{"metric": k, "value": json.dumps(v, ensure_ascii=False) if isinstance(v, dict) else v}
                  for k, v in q.items()]).to_csv(
        os.path.join(OUT, "county_qualification.csv"), index=False, encoding="utf-8-sig")

    all_ok = all(c["conserved"] for c in checks["partitions"])
    checks["all_partitions_conserved"] = all_ok
    with open(os.path.join(OUT, "aggregation_checks.json"), "w", encoding="utf-8") as fh:
        json.dump(checks, fh, indent=2, ensure_ascii=False)

    print("partition audit:")
    for a in checks["partitions"]:
        print(f"  {a['level']}: {a['n_event_named']}+{a['n_adjacent_only']}+{a['n_neither']}"
              f"={a['sum_of_three']} vs same_code_above_tol={a['n_same_code_above_tolerance']}"
              f" conserved={a['conserved']} (crosscode w/ area={a['n_crosscode_with_area_change']})")
    print("no-adjustment denominator totals:",
          {r["level"]: r["n"] for r in den_rows if r["tier"] == "TOTAL"})
    print("county qualification:", json.dumps(q, ensure_ascii=False))
    print("ALL PARTITIONS CONSERVED:", all_ok)
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
