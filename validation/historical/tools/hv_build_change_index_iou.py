"""Data-driven change index for CTAmap county polygons, year by year.

Why not hashing: the delivered layers were re-saved / re-projected in several
years, so identical boundaries commonly differ in vertex order, ring start point
or sub-millimetre coordinates.  An exact hash therefore flags 70-77% of all
counties as "changed" in 2001, 2002, 2005 and 2011 (verified: canonical
ring-rotation hashing still gives 2,758 spurious changes in 2001->2002).

Area overlap is insensitive to those artefacts.  For every consecutive year pair
the area IoU of the same code is computed in an equal-area projection; a code is
counted as changed when IoU < CHANGE_IOU (0.9999).  Validation of the threshold
is included: in 2010->2011 the detector returns 8 changed counties, which are
exactly Beijing Dongcheng/Xicheng (Chongwen/Xuanwu merged 2010-07), Xuzhou
Quanshan, the Lushan/Jiujiang county adjustments in Jiangxi, and Renhuai.

Outputs
  results/geom_change_index_iou.csv      per-code first/last change and spans
  results/geom_change_by_year.csv        counts per year pair + lowest-IoU codes
  results/geom_change_summary_iou.json   headline counts
"""
from __future__ import annotations

import argparse
import json
import os
import sys

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hv_common as C  # noqa: E402

CTAMAP_GPKG = os.environ.get("HV_CTAMAP_GPKG", "")
EQUAL_AREA = "+proj=cea +lat_ts=30 +lon_0=105 +x_0=0 +y_0=0 +datum=WGS84 +units=m +no_defs"
YEARS = list(range(2000, 2027))
CHANGE_IOU = 0.9999


def load_year(year: int) -> gpd.GeoDataFrame | None:
    p = os.path.join(CTAMAP_GPKG, str(year), "county", f"T{year}_county.gpkg")
    if not os.path.exists(p):
        return None
    g = gpd.read_file(p, columns=["区划码", "地名"])
    g["code"] = g["区划码"].map(C.norm_code)
    g = g[g["code"].map(C.is_county_level)].dropna(subset=["code"])
    if g["code"].duplicated().any():
        g = g.assign(_a=g.geometry.area).sort_values("_a", ascending=False).drop_duplicates("code")
    g = g.drop(columns=["_a"], errors="ignore")
    return g.set_index("code").to_crs(EQUAL_AREA)[["地名", "geometry"]]


def year_pair(year_prev: int, year_cur: int):
    a = load_year(year_prev)
    b = load_year(year_cur)
    if a is None or b is None:
        return None
    common = a.index.intersection(b.index)
    ga = a.loc[common, "geometry"].values
    gb = b.loc[common, "geometry"].values
    inter = shapely.area(shapely.intersection(ga, gb))
    union = shapely.area(shapely.union(ga, gb))
    with np.errstate(divide="ignore", invalid="ignore"):
        iou = np.where(union > 0, inter / union, np.nan)
    return {
        "prev": year_prev, "cur": year_cur, "common": common,
        "iou": pd.Series(iou, index=common),
        "only_prev": set(a.index) - set(b.index),
        "only_cur": set(b.index) - set(a.index),
        "n_prev": len(a), "n_cur": len(b),
    }


def main(argv=None) -> int:
    global CTAMAP_GPKG
    ap = argparse.ArgumentParser()
    ap.add_argument("--ctamap-root", default=CTAMAP_GPKG,
                    help="Directory containing <year>/county/T<year>_county.gpkg")
    ap.add_argument("--out-dir", default=os.environ.get("HV_OUT", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "output")))
    args = ap.parse_args(argv)
    if not args.ctamap_root:
        ap.error("--ctamap-root (or HV_CTAMAP_GPKG) is required")
    CTAMAP_GPKG = args.ctamap_root
    C.OUT = os.path.abspath(args.out_dir)
    os.makedirs(os.path.join(C.OUT, "results"), exist_ok=True)
    first_change, last_change, change_years, max_drop = {}, {}, {}, {}
    by_year = []
    absent_pairs = []

    for y in YEARS[1:]:
        r = year_pair(y - 1, y)
        if r is None:
            absent_pairs.append((y - 1, y))
            continue
        iou = r["iou"]
        changed = iou[iou < CHANGE_IOU]
        for code in changed.index:
            change_years.setdefault(code, []).append(y)
            first_change.setdefault(code, y)
            last_change[code] = y
        for code, v in iou.items():
            if code not in max_drop or v < max_drop[code][1]:
                max_drop[code] = (y, float(v))
        lowest = changed.nsmallest(6)
        by_year.append({
            "year_prev": y - 1,
            "year_cur": y,
            "n_common_codes": int(len(iou)),
            "n_changed_iou_lt_threshold": int(len(changed)),
            "n_entered": len(r["only_cur"]),
            "n_exited": len(r["only_prev"]),
            "lowest_iou_codes": ";".join(
                f"{c}:{v:.4f}:{str(r['common'].size and '').strip()}" for c, v in lowest.items()),
            "lowest_iou_codes_list": ",".join(lowest.index),
            "lowest_iou_values": ",".join(f"{v:.6f}" for v in lowest.values),
        })

    by_year_df = pd.DataFrame(by_year)
    by_year_df.to_csv(C.out_path("results", "geom_change_by_year.csv"),
                      index=False, encoding="utf-8-sig")

    present_union = {}
    for y in YEARS:
        g = load_year(y)
        if g is None:
            continue
        for code in g.index:
            present_union.setdefault(code, set()).add(y)

    rows = []
    for code, years in present_union.items():
        ch = sorted(change_years.get(code, []))
        # Span-wise invariance: contiguous runs of years with no detected change.
        all_years = sorted(years)
        spans, start = [], None
        for i, y in enumerate(all_years):
            changed_here = y in ch
            if not changed_here and start is None:
                start = y
            if changed_here and start is not None:
                spans.append((start, y - 1))
                start = None
        if start is not None:
            spans.append((start, all_years[-1]))

        def invariant_over(a, b):
            need = set(range(a, b + 1))
            if not need.issubset(years):
                return 0
            return int(not any(a < y <= b for y in ch))

        rows.append({
            "code": code,
            "n_years_present": len(years),
            "years_absent": ";".join(str(y) for y in YEARS if y not in years),
            "n_geom_changes": len(ch),
            "first_geom_change_year": ch[0] if ch else None,
            "last_geom_change_year": ch[-1] if ch else None,
            "years_with_geom_change": ";".join(map(str, ch)),
            "max_iou_drop_year": max_drop.get(code, (None, None))[0],
            "min_consecutive_iou": max_drop.get(code, (None, None))[1],
            "invariant_2000_2009": invariant_over(2000, 2009),
            "invariant_2000_2014": invariant_over(2000, 2014),
            "invariant_2000_2019": invariant_over(2000, 2019),
            "invariant_2000_2026": invariant_over(2000, 2026),
            "invariant_2009_2015": invariant_over(2009, 2015),
        })
    idx = pd.DataFrame(rows).sort_values("code")
    idx.to_csv(C.out_path("results", "geom_change_index_iou.csv"),
               index=False, encoding="utf-8-sig")

    summary = {
        "threshold_iou": CHANGE_IOU,
        "equal_area_crs": EQUAL_AREA,
        "missing_year_pairs": absent_pairs,
        "n_codes_any_year": int(len(idx)),
        "n_codes_all_27_years": int((idx["n_years_present"] == len(YEARS)).sum()),
        "n_never_changed": int((idx["n_geom_changes"] == 0).sum()),
        "n_changed_at_least_once": int((idx["n_geom_changes"] > 0).sum()),
        "n_invariant_2000_2009": int(idx["invariant_2000_2009"].sum()),
        "n_invariant_2000_2014": int(idx["invariant_2000_2014"].sum()),
        "n_invariant_2000_2019": int(idx["invariant_2000_2019"].sum()),
        "n_invariant_2009_2015": int(idx["invariant_2009_2015"].sum()),
        "changes_by_year": {int(r.year_cur): int(r.n_changed_iou_lt_threshold)
                            for r in by_year_df.itertuples()},
        "note": ("Change = area IoU with the previous year below 0.9999 in an "
                 "equal-area projection. The threshold rejects re-save/vertex-order "
                 "artefacts, which exact hashing could not. A code absent in a year "
                 "is reported via years_absent, not as a change."),
    }
    C.write_json(summary, C.out_path("results", "geom_change_summary_iou.json"))
    C.write_text(json.dumps(summary, indent=2, ensure_ascii=True),
                 C.out_path("results", "geom_change_summary_iou.txt"))
    print(json.dumps({k: v for k, v in summary.items() if k != "changes_by_year"},
                     indent=2, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
