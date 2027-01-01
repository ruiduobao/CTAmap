"""Aggregate the per-pair audit into manuscript-ready tables.

Reads per_pair_statistics.csv and all_exceptions.csv produced by
run_temporal_audit.py and writes:

  overall_summary.csv            one row per level, pooled over all 26 transitions
  per_year_county.csv            county-level per-transition table for the manuscript
  exception_breakdown.csv        counts by change_label x level, with denominators
  above_tolerance_anomalies.csv  every above-tolerance change that has no recorded
                                 adjustment naming the unit and no adjacent explaining
                                 event — the honest residual list
  invariance_claim_check.csv     which invariance statements are supported by the data

No number in the manuscript may be quoted from anywhere else.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Dict, List

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.abspath(os.environ.get("CTAMAP_TEMPORAL_OUT", os.path.join(HERE, "output")))


def load():
    stats = pd.read_csv(os.path.join(OUT, "per_pair_statistics.csv"))
    exc = pd.read_csv(os.path.join(OUT, "all_exceptions.csv"))
    if "max_vertex_delta_m" not in stats.columns:
        # The current runner records jitter and overlay maxima in separate
        # columns; older outputs used a single max_vertex_delta_m column.
        parts = [stats[c] for c in ("max_jitter_delta_m", "max_overlay_vertex_delta_m")
                 if c in stats.columns]
        stats["max_vertex_delta_m"] = (
            pd.concat(parts, axis=1).max(axis=1) if parts else pd.NA
        )
    return stats, exc


def summarise_level(stats: pd.DataFrame, exc: pd.DataFrame, level: str) -> Dict:
    s = stats[stats["level"] == level]
    e = exc[exc["level"] == level]
    n_pairs = len(s)
    matched = int(s["n_matched"].sum())
    strict = int(s["n_strict_equal"].sum())
    topo = int(s["n_topological_equal"].sum())
    jitter = int(s["n_vertex_jitter"].sum())
    changed = int(s["n_geometry_changed"].sum())
    within = int(s["n_within_tolerance"].sum())
    admin_ok = int(s["n_administrative_consistent"].sum())
    admin_bad = int(s["n_administrative_inconsistent"].sum())
    expected = int(s["n_expected_change_excluded"].sum())

    # denominators that must stay separate
    same_code_same_name = int(s["n_same_code_same_name"].sum()) if "n_same_code_same_name" in s else None
    same_code_name_changed = int(s["n_same_code_name_changed"].sum()) if "n_same_code_name_changed" in s else None
    same_code_parent_changed = int(s["n_same_code_parent_changed"].sum()) if "n_same_code_parent_changed" in s else None
    crosscode = int(s["n_crosscode_pairs"].sum()) if "n_crosscode_pairs" in s else None

    above = e[(e["tier"] == "overlay")]
    above_no_recorded = above[above["change_label"].isin(["unclear"])]
    above_adjacent = above[above.get("neighbour_explained") == True] if "neighbour_explained" in above else above.iloc[0:0]
    residual = above_no_recorded[
        ~above_no_recorded.get("neighbour_explained", pd.Series(False, index=above_no_recorded.index)).fillna(False)
    ] if "neighbour_explained" in above_no_recorded else above_no_recorded

    return {
        "level": level,
        "n_transitions": n_pairs,
        "n_features_from": int(s["n_features_old"].sum()),
        "n_matched": matched,
        "n_matched_same_code_same_name": same_code_same_name,
        "n_matched_same_code_name_changed": same_code_name_changed,
        "n_matched_same_code_parent_changed": same_code_parent_changed,
        "n_crosscode_pairs": crosscode,
        "n_only_old": int(s["n_only_old"].sum()),
        "n_only_new": int(s["n_only_new"].sum()),
        "n_strict_wkb_equal": strict,
        "pct_strict_of_matched": round(100.0 * strict / matched, 2) if matched else None,
        "n_normalize_equal": int(s["n_normalize_equal"].sum()),
        "n_topological_equals": topo,
        "pct_topological_of_matched": round(100.0 * topo / matched, 2) if matched else None,
        "n_vertex_jitter": jitter,
        "n_within_tolerance": within,
        "pct_within_tolerance_of_matched": round(100.0 * within / matched, 2) if matched else None,
        "n_above_tolerance": changed,
        "n_administrative_consistent": admin_ok,
        "n_expected_change_excluded": expected,
        "n_administrative_inconsistent": admin_bad,
        "n_above_tolerance_with_recorded_event": int(s["n_changed_with_event"].sum()),
        "n_above_tolerance_no_recorded_adjustment": int(s["n_changed_no_recorded_adjustment"].sum()),
        "n_above_tolerance_explained_by_adjacent_event": int(s["n_neighbour_explained_by_event"].sum()),
        "n_above_tolerance_unexplained": int(len(residual)),
        "n_rename_only": int(s["n_rename_only"].sum()),
        "n_rename_label_but_geom_changed": int(s["n_rename_label_but_geom_changed"].sum()),
        "n_territorial": int(s["n_territorial"].sum()),
        "n_unclear": int(s["n_unclear"].sum()),
        "n_invalid_from": int(s["n_invalid_old"].sum()),
        "n_invalid_to": int(s["n_invalid_new"].sum()),
        "max_vertex_delta_m": float(s["max_vertex_delta_m"].max()) if s["max_vertex_delta_m"].notna().any() else None,
        "median_sym_diff_area_m2_above_tol": float(np.median(above["sym_diff_area_m2"].dropna())) if len(above) else None,
        "total_sym_diff_area_m2_above_tol": float(above["sym_diff_area_m2"].sum()) if len(above) else None,
        "median_iou_above_tol": float(np.median(above["iou"].dropna())) if len(above) else None,
        "runtime_s": float(s["runtime_s"].sum()),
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
    rows = [summarise_level(stats, exc, lv) for lv in ("county", "prefecture", "province")]
    overall = pd.DataFrame(rows)
    overall.to_csv(os.path.join(OUT, "overall_summary.csv"), index=False, encoding="utf-8-sig")

    # county per-transition table
    c = stats[stats["level"] == "county"].copy()
    c = c[[
        "pair", "n_features_old", "n_features_new", "n_matched",
        "n_only_old", "n_only_new", "n_crosscode_pairs",
        "n_strict_equal", "n_topological_equal", "n_vertex_jitter",
        "n_geometry_changed", "n_within_tolerance",
        "n_administrative_consistent", "n_expected_change_excluded",
        "n_administrative_inconsistent",
        "n_name_changed", "n_parent_changed",
        "n_changed_no_recorded_adjustment", "n_neighbour_explained_by_event",
        "max_vertex_delta_m", "events_documented_in_year",
    ]]
    c.to_csv(os.path.join(OUT, "per_year_county.csv"), index=False, encoding="utf-8-sig")

    # exception breakdown with denominators
    br = (exc.groupby(["level", "change_label"]).size()
          .reset_index(name="n").sort_values(["level", "change_label"]))
    br.to_csv(os.path.join(OUT, "exception_breakdown.csv"), index=False, encoding="utf-8-sig")

    # residual anomalies
    above = exc[exc["tier"] == "overlay"].copy()
    if "neighbour_explained" in above.columns:
        nl = above["neighbour_explained"].fillna(False).astype(bool)
    else:
        nl = pd.Series(False, index=above.index)
    res = above[(above["change_label"] == "unclear") & (~nl)]
    keep = [c for c in [
        "level", "pair", "code", "name", "new_code", "new_name", "省级", "地级",
        "sym_diff_area_m2", "iou", "rel_area_change", "hausdorff_m",
        "n_vertices_old", "n_vertices_new", "change_label", "label_reason",
        "neighbour_reason",
    ] if c in res.columns]
    res = res.sort_values("sym_diff_area_m2", ascending=False)[keep]
    res.to_csv(os.path.join(OUT, "above_tolerance_anomalies.csv"), index=False, encoding="utf-8-sig")

    # claim check table
    cc = []
    for _, r in overall.iterrows():
        lv = r["level"]
        cc.append({
            "level": lv,
            "claim_exact_byte_identity_all_pairs": "SUPPORTED" if r["n_strict_wkb_equal"] == r["n_matched"] else "NOT_SUPPORTED",
            "claim_topological_identity_all_pairs": "SUPPORTED" if r["n_topological_equals"] == r["n_matched"] else "NOT_SUPPORTED",
            "claim_no_change_above_1cm": "SUPPORTED" if r["n_above_tolerance"] == 0 else "NOT_SUPPORTED",
            "claim_all_above_tolerance_changes_have_recorded_event":
                "SUPPORTED" if r["n_above_tolerance_unexplained"] == 0 else "NOT_SUPPORTED",
            "n_strict": int(r["n_strict_wkb_equal"]),
            "n_matched": int(r["n_matched"]),
            "n_above_tolerance": int(r["n_above_tolerance"]),
            "n_unexplained": int(r["n_above_tolerance_unexplained"]),
        })
    pd.DataFrame(cc).to_csv(os.path.join(OUT, "invariance_claim_check.csv"),
                            index=False, encoding="utf-8-sig")

    with open(os.path.join(OUT, "overall_summary.json"), "w", encoding="utf-8") as fh:
        json.dump({
            "generated_from": ["per_pair_statistics.csv", "all_exceptions.csv"],
            "levels": rows,
        }, fh, indent=2, ensure_ascii=False)
    print("wrote overall_summary.csv, per_year_county.csv, exception_breakdown.csv, "
          "above_tolerance_anomalies.csv, invariance_claim_check.csv")
    return 0


if __name__ == "__main__":
    sys.exit(main())
