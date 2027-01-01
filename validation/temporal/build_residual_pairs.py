"""Rebuild the follow-up annotations for the initial Table S11 residual pairs."""
from __future__ import annotations

import argparse
import re
import sys

import pandas as pd

def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--anomalies", required=True, help="Initial above_tolerance_anomalies.csv")
    parser.add_argument("--all-exceptions", required=True, help="Initial all_exceptions.csv")
    parser.add_argument("--events", required=True, help="The deposited change_events_v2.csv")
    parser.add_argument("--out", required=True, help="Output path for the annotated pair list")
    return parser.parse_args()


NOT_COUNTED = {"不统计", "", "nan", "None", "none"}


def norm(s):
    return re.sub(r"[\s\u3000]", "", str(s if s is not None else ""))


def province_consistent(province, region):
    """True when an event's region string places it in the unit's province."""
    p, r = str(province or ""), str(region or "")
    if not p or not r:
        return False
    return p[:3] in r or r in p or p[:2] in r


def event_blob(row):
    return norm(" ".join(str(row.get(c) or "") for c in
                         ("old_unit", "new_unit", "method_text", "region")))


def main():
    args = parse_args()
    anomalies = pd.read_csv(args.anomalies, encoding="utf-8-sig")
    exc = pd.read_csv(args.all_exceptions, low_memory=False)
    events = pd.read_csv(args.events, encoding="utf-8-sig")

    for d in (anomalies, exc):
        d["code_s"] = d["code"].astype(str).str.replace(r"\.0+$", "", regex=True)

    n_anom = len(anomalies)
    if n_anom != 396:
        raise SystemExit(f"expected 396 anomaly rows, got {n_anom}")

    # --- join anomaly metrics to audit internals on (level, pair, code) -------
    merged = exc.merge(
        anomalies[["level", "pair", "code_s"]],
        on=["level", "pair", "code_s"], how="inner")
    merged = merged.reset_index(drop=True)
    if len(merged) != n_anom:
        raise SystemExit(f"join lost rows: {len(merged)} vs {n_anom}")
    if merged.duplicated(["level", "pair", "code_s"]).any():
        raise SystemExit("duplicate (level, pair, code) keys in joined set")

    merged["same_structure"] = merged["max_vertex_delta_deg"].notna()
    # The not-counted mask is defined for the county layer only (county type
    # column). It is applied only there; prefecture rows are never placeholders.
    is_county = merged["level"].eq("county")
    merged["not_counted"] = is_county & (
        ~merged["code_s"].str.fullmatch(r"\d{6}")
        | merged["code_s"].isin(["0"])
        | merged["name"].astype(str).isin(NOT_COUNTED)
        | merged["TYPE_3"].astype(str).isin(NOT_COUNTED))
    # These four rows were checked against the two reciprocal geometries.
    merged["reciprocal_swap"] = (
        merged["code_s"].isin(["440203", "440204"])
        & merged["pair"].isin(["2000-2001", "2003-2004"]))

    # --- scoped event-link re-check: same transition, same province ----------
    ev_index = {}
    for y, sub in events.groupby(events["year"].astype(int)):
        ev_index[int(y)] = sub

    rows = []
    for _, r in merged.iterrows():
        y0 = int(str(r["pair"]).split("-")[0])
        same = ev_index.get(y0, events.iloc[0:0])
        nm = norm(r["name"])
        code = str(r["code_s"])
        unit_hits, lead_hits, cross_hits = [], [], []
        for _, e in same.iterrows():
            blob = event_blob(e)
            if not ((code and code in blob) or (len(nm) >= 2 and nm in blob)):
                continue
            in_unit = nm in norm(e["old_unit"]) or nm in norm(e["new_unit"])
            prov_ok = province_consistent(r["省级"], e["region"])
            if in_unit and prov_ok:
                unit_hits.append(str(e["event_id"]))
            elif in_unit and not prov_ok:
                cross_hits.append(str(e["event_id"]))
            else:
                lead_hits.append(str(e["event_id"]))
        rows.append({
            "check_event_named_same_province": "Y" if unit_hits else "N",
            "check_event_ids_unit_named": ";".join(sorted(set(unit_hits))),
            "check_event_named_method_or_region_only": "Y" if lead_hits else "N",
            "check_event_ids_lead_only": ";".join(sorted(set(lead_hits))),
            "check_event_named_other_province": "Y" if cross_hits else "N",
            "check_event_ids_other_province": ";".join(sorted(set(cross_hits))),
        })
    checker = pd.DataFrame(rows)
    merged = pd.concat([merged.reset_index(drop=True), checker], axis=1)

    # --- mutually exclusive diagnostic category ------------------------------
    # Ordered: documented/verifiable structural artefacts first, then event
    # evidence strength, then geometry-only categories.
    def category(r):
        if r["not_counted"]:
            return "placeholder_record"
        if r["reciprocal_swap"]:
            return "reciprocal_swap"
        if r["code_s"] == "500110" and r["pair"] == "2011-2012":
            return "documented_missing_event"
        if r["check_event_named_same_province"] == "Y":
            return "event_named_same_province"
        if r["check_event_named_other_province"] == "Y":
            return "event_name_other_province_lead"
        if r["check_event_named_method_or_region_only"] == "Y":
            return "event_method_or_region_lead"
        if r["name_changed"]:
            return "name_change_no_event"
        if r["same_structure"]:
            return "same_structure_vertex_offset"
        return "structure_changed_no_event"

    merged["diagnostic_category"] = merged.apply(category, axis=1)

    # --- English-schema output ------------------------------------------------
    out = pd.DataFrame({
        "level": merged["level"],
        "transition": merged["pair"],
        "code": merged["code_s"],
        "name": merged["name"],
        "new_code": merged["new_code"].astype(str).str.replace(r"\.0+$", "", regex=True),
        "new_name": merged["new_name"],
        "province": merged["省级"],
        "prefecture": merged["地级"],
        "sym_diff_area_m2": merged["sym_diff_area_m2"].astype(float).round(3),
        "iou": merged["iou"].astype(float).round(9),
        "rel_area_change": merged["rel_area_change"].astype(float).round(9),
        "hausdorff_m": merged["hausdorff_m"].astype(float).round(3),
        "n_vertices_old": merged["n_vertices_old"].astype(int),
        "n_vertices_new": merged["n_vertices_new"].astype(int),
        "max_vertex_delta_deg": merged["max_vertex_delta_deg"].astype(float).round(12),
        "max_vertex_delta_m": merged["max_vertex_delta_m"].astype(float).round(3),
        "geometry_structure": merged["same_structure"].map(
            {True: "same_ring_vertex_structure", False: "structure_differs"}),
        "match_mode": merged["match_mode"],
        "name_changed": merged["name_changed"].astype(bool).map({True: "Y", False: "N"}),
        "frozen_partition_membership": "neither",
        "frozen_event_named": "N",
        "frozen_adjacent_only": "N",
        "check_event_named_same_province": merged["check_event_named_same_province"],
        "check_event_ids_unit_named": merged["check_event_ids_unit_named"],
        "check_event_named_method_or_region_only":
            merged["check_event_named_method_or_region_only"],
        "check_event_ids_lead_only": merged["check_event_ids_lead_only"],
        "check_event_named_other_province": merged["check_event_named_other_province"],
        "check_event_ids_other_province": merged["check_event_ids_other_province"],
        "diagnostic_category": merged["diagnostic_category"],
    })

    # county rows first, then prefecture; within level, chronological then code
    out["_lv"] = out["level"].map({"county": 0, "prefecture": 1})
    out = out.sort_values(["_lv", "transition", "code"], kind="stable").drop(
        columns="_lv").reset_index(drop=True)

    out.to_csv(args.out, index=False, encoding="utf-8-sig", lineterminator="\n")

    # console summary (ASCII-safe; the CSV itself is UTF-8 with BOM)
    print("rows written:", len(out))
    print(out.groupby(["level", "diagnostic_category"]).size().to_string())
    print()
    print("structure x level:")
    print(pd.crosstab(out["level"], out["geometry_structure"]).to_string())
    print()
    print("same-province unit-name hits by level:",
          out.groupby("level")["check_event_named_same_province"]
          .apply(lambda s: (s == "Y").sum()).to_dict())
    print("lead-only hits by level:",
          out.groupby("level")["check_event_named_method_or_region_only"]
          .apply(lambda s: (s == "Y").sum()).to_dict())
    print("other-province hits:", (out["check_event_named_other_province"] == "Y").sum())


if __name__ == "__main__":
    sys.exit(main())
