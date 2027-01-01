"""Reproducible aligned-date historical validation for CTAmap (R4 revision).

Read-only on all inputs.  Uses the published Round-3 protocol unchanged
(Round-3 historical validation metrics: 100 m densified bidirectional distances in local
per-county AEQD, equal-area IoU; exact six-digit code matching then one-to-one
province+name only for unmatched units) and the published event/geometry
classification protocol (hv_finalize.py).

Aligned checkpoints implemented here:
  IPUMS 2000 census layer   -> CTAmap T2001 (1 Jan 2001; nearest snapshot to
                                1 Nov 2000); T2000 retained as paired sensitivity
  Harvard census-linked map -> CTAmap T2011 (1 Jan 2011; nearest snapshot to
                                1 Nov 2010); T2010 retained as paired sensitivity;
                                reference is mixed vintage, so no day-level claim
  ABMC 2014 county layer    -> CTAmap T2015 (1 Jan 2015, state at end of 2014);
                                T2014 retained as paired sensitivity; local
                                ABMC metadata only dates the edition to 2014

Usage (example):
  python -I run_aligned_historical.py \\
    --ctamap-root <path/to/ctamap/gpkg> \\
    --harvard <County0010.shp> --abmc <2014 county layer.shp> \\
    --ipums <geo3_cn2000.shp> \\
    --change-index <geom_change_index_iou.csv> \\
    --events <change_events_v2.csv> \\
    --links <event_document_links.csv> \\
    --out-dir <results dir> --workers 8

--prior-matches-dir is optional and retained for diagnostic compatibility.

Dependencies: geopandas, shapely, pyproj, numpy, pandas, scipy.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import math
import os
import platform
import sys
from datetime import datetime, timezone

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely
from pyproj import Transformer
from scipy.spatial import cKDTree

# ---------------------------------------------------------------------------
# Published protocol constants (identical to code/historical_validation/
# engine used for the revision)
# ---------------------------------------------------------------------------
CEA = "+proj=cea +lat_ts=30 +lon_0=105 +x_0=0 +y_0=0 +datum=WGS84 +units=m +no_defs"
DENSIFY_M = 100.0
REG_GRID_M = 25.0
REG_SAMPLE = 400
CHANGE_IOU = 0.9999
TRANSFER_TOKENS = ("划转", "代管", "移交", "托管")
REGION_BY_PROV = {
    "11": "east", "12": "east", "13": "east", "21": "east", "31": "east", "32": "east",
    "33": "east", "35": "east", "37": "east", "44": "east", "46": "east",
    "14": "central", "22": "central", "23": "central", "34": "central", "36": "central",
    "41": "central", "42": "central", "43": "central",
    "15": "west", "45": "west", "50": "west", "51": "west", "52": "west", "53": "west",
    "54": "west", "61": "west", "62": "west", "63": "west", "64": "west", "65": "west",
}

# ---------------------------------------------------------------------------
# helpers copied from hv_common.py (same normalisation rules)
# ---------------------------------------------------------------------------


def norm_code(value):
    import re
    if value is None:
        return None
    if isinstance(value, float):
        if value != value:
            return None
        value = int(value)
    s = str(value).strip()
    if s.endswith(".0"):
        s = s[:-2]
    s = re.sub(r"\s+", "", s)
    if not s.isdigit() or len(s) > 6:
        return None
    s = s.zfill(6)
    if s[:2] == "00":
        return None
    return s


def province_of(code):
    return code[:2] if code else None


def is_county_level(code):
    if not code or len(code) != 6:
        return False
    return code[2:4] != "00" and code[4:] != "00"


def sanitize_name(name):
    import re
    if name is None:
        return ""
    return re.sub(r"[\s\u3000]+", "", str(name).strip())


def sha256_file(path, chunk=1 << 20):
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            b = fh.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def write_json(obj, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=2, default=str)
    return path


# ---------------------------------------------------------------------------
# loaders and matching (same logic as hv_validate_v2.py)
# ---------------------------------------------------------------------------


def _nv(g):
    if g is None or g.is_empty:
        return 0
    ps = g.geoms if g.geom_type == "MultiPolygon" else [g]
    return sum(len(p.exterior.coords) + sum(len(r.coords) for r in p.interiors) for p in ps)


def load_ct(root, year):
    p = os.path.join(root, str(year), "county", f"T{year}_county.gpkg")
    g = gpd.read_file(p)
    raw = len(g)
    g["code"] = g["区划码"].map(norm_code)
    g["name_norm"] = g["地名"].map(sanitize_name)
    keep = g["code"].map(is_county_level)
    g = g[keep].copy()
    dup = int(g["code"].duplicated().sum())
    if dup:
        g = g.assign(_a=g.geometry.area).sort_values("_a", ascending=False).drop_duplicates("code")
        g = g.drop(columns="_a")
    g["n_vertices"] = g.geometry.map(_nv)
    g["n_parts"] = g.geometry.map(lambda x: len(x.geoms) if x.geom_type == "MultiPolygon" else 1)
    return g, {
        "path": os.path.abspath(p), "sha256": sha256_file(p),
        "raw_rows": raw, "dropped_non_county_level": int((~keep).sum()),
        "duplicate_codes": dup, "county_level_rows": int(len(g)),
    }


def load_ref(path, code_field, name_field):
    g = gpd.read_file(path)
    raw = len(g)
    g["code"] = g[code_field].map(norm_code)
    g["name_norm"] = g[name_field].map(sanitize_name)
    keep = g["code"].map(is_county_level)
    g = g[keep].copy()
    dup = int(g["code"].duplicated().sum())
    if dup:
        g = g.assign(_a=g.geometry.area).sort_values("_a", ascending=False).drop_duplicates("code")
        g = g.drop(columns="_a")
    inv = int((~g.is_valid).sum())
    g["repaired_from_invalid"] = ~g.is_valid
    if inv:
        g["geometry"] = [x.buffer(0) if not x.is_valid else x for x in g.geometry]
    g["n_vertices"] = g.geometry.map(_nv)
    g["n_parts"] = g.geometry.map(lambda x: len(x.geoms) if x.geom_type == "MultiPolygon" else 1)
    return g, {
        "path": os.path.abspath(path), "sha256": sha256_file(path),
        "raw_rows": raw, "dropped_non_county_level": int((~keep).sum()),
        "duplicate_codes": dup, "county_level_rows": int(len(g)),
        "invalid_before_repair": inv,
    }


def match_units(ct, ref):
    pairs, excl = [], []
    cb, rb = {}, {}
    for i, r in ct.iterrows():
        if r["code"] is None:
            excl.append({"side": "ctamap", "code": "", "name": r["name_norm"],
                         "reason": "code_missing_or_malformed"})
        elif r["code"] in cb:
            excl.append({"side": "ctamap", "code": r["code"], "name": r["name_norm"],
                         "reason": "duplicate_code_within_layer"})
            if r.geometry.area > ct.loc[cb[r["code"]], "geometry"].area:
                cb[r["code"]] = i
        else:
            cb[r["code"]] = i
    for i, r in ref.iterrows():
        if r["code"] is None:
            excl.append({"side": "reference", "code": "", "name": r["name_norm"],
                         "reason": "code_missing_or_malformed"})
        elif r["code"] in rb:
            excl.append({"side": "reference", "code": r["code"], "name": r["name_norm"],
                         "reason": "duplicate_code_within_layer"})
            if r.geometry.area > ref.loc[rb[r["code"]], "geometry"].area:
                rb[r["code"]] = i
        else:
            rb[r["code"]] = i
    for code in sorted(set(cb) & set(rb)):
        pairs.append({"code": code, "match_route": "code", "ct_idx": cb[code], "ref_idx": rb[code]})
    uct = {p["ct_idx"] for p in pairs}
    uref = {p["ref_idx"] for p in pairs}
    key = lambda r: (province_of(r["code"]), r["name_norm"])
    cl, rl = ct[~ct.index.isin(uct)], ref[~ref.index.isin(uref)]
    ck, rk = {}, {}
    for i, r in cl.iterrows():
        ck.setdefault(key(r), []).append(i)
    for i, r in rl.iterrows():
        rk.setdefault(key(r), []).append(i)
    for k, ci in ck.items():
        ri = rk.get(k, [])
        if len(ci) == 1 and len(ri) == 1 and k[1]:
            pairs.append({"code": ct.loc[ci[0], "code"], "match_route": "province_name",
                          "ct_idx": ci[0], "ref_idx": ri[0]})
            uct.add(ci[0]); uref.add(ri[0])
    for code, i in cb.items():
        if i not in uct:
            excl.append({"side": "ctamap", "code": code, "name": ct.loc[i, "name_norm"],
                         "reason": "no_reference_counterpart"})
    for code, i in rb.items():
        if i not in uref:
            excl.append({"side": "reference", "code": code, "name": ref.loc[i, "name_norm"],
                         "reason": "no_ctamap_counterpart"})
    return pairs, pd.DataFrame(excl)


# ---------------------------------------------------------------------------
# metrics (same as hv_validate_v2.pair_metrics)
# ---------------------------------------------------------------------------


def densify(geom, step):
    line = shapely.segmentize(geom.boundary, step)
    parts = line.geoms if line.geom_type == "MultiLineString" else [line]
    coords = [np.asarray(p.coords) for p in parts if len(p.coords)]
    return np.vstack(coords) if coords else None


def aeqd_for(lon, lat):
    return f"+proj=aeqd +lat_0={lat:.6f} +lon_0={lon:.6f} +datum=WGS84 +units=m +no_defs"


def pair_metrics(ctg, refg, lon, lat):
    if ctg is None or refg is None or ctg.is_empty or refg.is_empty:
        return None
    aeqd = aeqd_for(lon, lat)
    try:
        tr = Transformer.from_crs("EPSG:4326", aeqd, always_xy=True)
        ct_m = shapely.ops.transform(tr.transform, ctg)
        ref_m = shapely.ops.transform(tr.transform, refg)
        ct_a = shapely.ops.transform(
            Transformer.from_crs("EPSG:4326", CEA, always_xy=True).transform, ctg)
        ref_a = shapely.ops.transform(
            Transformer.from_crs("EPSG:4326", CEA, always_xy=True).transform, refg)
    except Exception:
        return None
    a_ct, a_ref = ct_a.area, ref_a.area
    if a_ref <= 0:
        return None
    try:
        inter_a = ct_a.intersection(ref_a).area
        union_a = ct_a.union(ref_a).area
    except Exception:
        return None
    if union_a <= 0:
        return None
    p1 = densify(ct_m, DENSIFY_M)
    p2 = densify(ref_m, DENSIFY_M)
    d1 = None
    d2 = None
    if p1 is not None and not ref_m.boundary.is_empty:
        d1 = np.asarray(shapely.distance(ref_m.boundary, shapely.points(p1)), dtype=float)
    if p2 is not None and not ct_m.boundary.is_empty:
        d2 = np.asarray(shapely.distance(ct_m.boundary, shapely.points(p2)), dtype=float)
    if d1 is None or d2 is None:
        return None
    d = np.concatenate([d1, d2])
    m = {
        "iou": float(inter_a / union_a),
        "sym_diff_area_m2": float(union_a - inter_a),
        "sym_diff_ratio": float((union_a - inter_a) / a_ct),
        "signed_rel_area_error": float((a_ct - a_ref) / a_ref),
        "abs_rel_area_error": float(abs(a_ct - a_ref) / a_ref),
        "area_ct_m2": float(a_ct),
        "area_ref_m2": float(a_ref),
        "dist_median_m": float(np.median(d)),
        "dist_p75_m": float(np.percentile(d, 75)),
        "dist_p95_m": float(np.percentile(d, 95)),
        "hausdorff95_m": float(max(np.percentile(d1, 95), np.percentile(d2, 95))),
    }
    m.update(similarity_fit(ct_m, ref_m))
    return m


def similarity_fit(ct_m, ref_m):
    nan = {"similarity_fit_rmse_m": float("nan"), "similarity_shift_m": float("nan"),
           "similarity_rotation_deg": float("nan"), "similarity_scale": float("nan")}
    src = densify(ct_m, DENSIFY_M)
    grid = densify(ref_m, REG_GRID_M)
    if src is None or grid is None or len(src) < 3:
        return nan
    if len(src) > REG_SAMPLE:
        src = src[np.linspace(0, len(src) - 1, REG_SAMPLE).astype(int)]
    dist, near = cKDTree(grid).query(src, k=1)
    ok = np.isfinite(dist)
    s, t = src[ok], grid[near[ok]]
    if len(s) < 3:
        return nan
    ms, mt = s.mean(0), t.mean(0)
    s0, t0 = s - ms, t - mt
    var = float((s0 ** 2).sum() / len(s))
    if var <= 0:
        return nan
    U, S, Vt = np.linalg.svd(t0.T @ s0 / len(s))
    R = U @ Vt
    S = S.copy()
    if np.linalg.det(R) < 0:
        U[:, -1] *= -1
        R = U @ Vt
        S[-1] *= -1
    scale = float(S.sum() / var)
    resid = np.linalg.norm(t0 - (scale * (R @ s0.T)).T, axis=1)
    return {"similarity_fit_rmse_m": float(math.sqrt(float((resid ** 2).mean()))),
            "similarity_shift_m": float(np.linalg.norm(mt - ms)),
            "similarity_rotation_deg": float(math.degrees(math.atan2(R[1, 0], R[0, 0]))),
            "similarity_scale": scale}


# ---------------------------------------------------------------------------
# classification (same as hv_finalize.rebuild)
# ---------------------------------------------------------------------------


def composite_transfer(row):
    blob = " ".join(str(row.get(k, "")) for k in
                    ("event_type", "old_unit", "new_unit", "method_text", "note"))
    return any(t in blob for t in TRANSFER_TOKENS)


def load_links_and_events(events_path, links_path):
    ev = pd.read_csv(events_path, encoding="utf-8-sig", dtype=str)
    lk = pd.read_csv(links_path, encoding="utf-8-sig", dtype=str)
    ev["year_i"] = pd.to_numeric(ev["year"], errors="coerce")
    ev["snap_i"] = pd.to_numeric(ev["snapshot_year"], errors="coerce")
    lk["code_n"] = lk["code"].map(norm_code)
    lk = lk[lk["code_n"].notna()]
    m = lk.merge(ev, on="event_id", how="left", suffixes=("", "_ev"))
    return m, ev


def add_classification(mt, ct_year, idx, links, group=True):
    ev_le = links[links["snap_i"] <= ct_year]
    agg = {}
    for code, sub in ev_le.groupby("code_n"):
        agg[code] = {
            "n_events": int(sub["event_id"].nunique()),
            "event_ids": ";".join(sorted(sub["event_id"].unique())),
            "event_types": ";".join(sorted(set(sub["event_type"].dropna()))),
            "has_transfer": int(any(composite_transfer(r) for _, r in sub.iterrows())),
        }
    rows = []
    for code in mt["code"]:
        row = idx.loc[code] if code in idx.index else None
        absent = set() if row is None else {int(x) for x in str(row["years_absent"]).split(";") if x and str(x) != "nan"}
        changes = set() if row is None else {int(x) for x in str(row["years_with_geom_change"]).split(";") if x and str(x) != "nan"}
        entered_year = None
        if absent:
            present_years = sorted(set(range(2000, ct_year + 1)) - absent)
            if present_years and present_years[0] > 2000:
                entered_year = present_years[0]
        changes_upto = {y for y in changes if y <= ct_year}
        if entered_year is not None:
            changes_upto.add(entered_year)
        first_change = min(changes_upto) if changes_upto else None
        intact = (row is not None and not changes_upto
                  and not any(y in absent for y in range(2000, ct_year + 1)))
        e = agg.get(code, {})
        rows.append({
            "code": code,
            "geometry_change_before_checkpoint": int(bool(changes_upto)),
            "first_change_snapshot": first_change,
            "entered_snapshot": entered_year,
            "geometry_intact_since_2000": int(intact),
            "event_linked": int(bool(e)),
            "n_events_upto_checkpoint": e.get("n_events", 0),
            "event_ids": e.get("event_ids", ""),
            "event_types": e.get("event_types", ""),
            "has_partial_transfer": e.get("has_transfer", 0),
        })
    add = pd.DataFrame(rows)
    drop = [c for c in add.columns if c != "code" and c in mt.columns]
    mt = pd.concat([mt.drop(columns=drop).reset_index(drop=True), add.drop(columns=["code"])], axis=1)

    def group5(r):
        if r["has_partial_transfer"] == 1:
            return "G3_partial_transfer"
        if r["geometry_change_before_checkpoint"] == 1 and r["event_linked"] == 1:
            return "G2_reconstructed_event_linked"
        if r["event_linked"] == 1:
            return "G4_event_linked_no_detected_change"
        if r["geometry_intact_since_2000"] == 1:
            return "G1_intact_no_event"
        return "G5_changed_no_event_link"

    if group:
        mt["group5"] = mt.apply(group5, axis=1)
    mt["region"] = mt["code"].map(province_of).map(REGION_BY_PROV)
    return mt


# ---------------------------------------------------------------------------
# IPUMS screen (same as checkpoint_2000/run_ipums_checkpoint.py)
# ---------------------------------------------------------------------------
COUNTY_PATTERN = r"[1-6]\d(?!00)\d{2}(?!00)\d{2}"


def load_ipums(path):
    features = gpd.read_file(path)
    assert features.crs.to_epsg() == 4326
    codes = features.COUN2000.astype("string").str.strip()
    county_rows = features.loc[codes.str.fullmatch(COUNTY_PATTERN, na=False)].copy()
    county_rows["code"] = codes.loc[county_rows.index]
    county_rows["name"] = county_rows.ADMIN_NAME.str.strip()
    aggregated = county_rows["name"].str.contains(",", regex=False, na=False)
    named_aggregates = county_rows.loc[aggregated, ["code", "name"]].to_dict("records")
    missing_name = county_rows["name"].fillna("").eq("")
    unnamed_codes = county_rows.loc[missing_name, "code"].tolist()
    eligible = county_rows.loc[~aggregated & ~missing_name].copy()
    assert eligible.geometry.is_valid.all() and not eligible.geometry.is_empty.any()
    assert eligible.groupby("code").IPUM2000.nunique().eq(1).all()
    assert eligible.groupby("code")["name"].nunique().eq(1).all()
    multipart_codes = eligible.loc[eligible.code.duplicated(), "code"].tolist()
    reference = eligible.dissolve(by="code", aggfunc="first").sort_index()
    assert reference.geometry.is_valid.all() and not reference.geometry.is_empty.any()
    return reference, {
        "path": os.path.abspath(path), "sha256": sha256_file(path),
        "feature_rows": len(features),
        "county_code_rows": len(county_rows),
        "county_codes_before_aggregation_screen": int(county_rows.code.nunique()),
        "dissolved_multipart_codes": multipart_codes,
        "named_aggregates_excluded": named_aggregates,
        "unnamed_codes_excluded": unnamed_codes,
        "eligible_reference_codes": len(reference),
    }


# ---------------------------------------------------------------------------
# aggregation
# ---------------------------------------------------------------------------


def qstats(s):
    s = pd.Series(s).dropna()
    if not len(s):
        return {"n": 0}
    return {"n": int(len(s)), "median": round(float(s.median()), 4),
            "p25": round(float(s.quantile(.25)), 4),
            "p75": round(float(s.quantile(.75)), 4),
            "p95": round(float(s.quantile(.95)), 4),
            "mean": round(float(s.mean()), 4)}


def blk(df):
    if not len(df):
        return {"n": 0}
    return {"n": int(len(df)),
            "iou": qstats(df["iou"]),
            "abs_rel_area_error": qstats(df["abs_rel_area_error"]),
            "signed_rel_area_error": qstats(df["signed_rel_area_error"]),
            "sym_diff_area_m2": qstats(df["sym_diff_area_m2"]),
            "dist_median_m": qstats(df["dist_median_m"]),
            "dist_p75_m": qstats(df["dist_p75_m"]),
            "dist_p95_m": qstats(df["dist_p95_m"]),
            "hausdorff95_m": qstats(df["hausdorff95_m"]),
            "similarity_fit_rmse_m": qstats(df["similarity_fit_rmse_m"]),
            "similarity_shift_m": qstats(df["similarity_shift_m"])}


# ---------------------------------------------------------------------------
# one checkpoint computation
# ---------------------------------------------------------------------------


def _work(args):
    code, ctg, refg = args
    cp = ctg.representative_point()
    return code, pair_metrics(ctg, refg, cp.x, cp.y)


def run_ref(label, ref, ref_info, ct_years, primary_year, root, idx, links, group_primary, workers,
            ref_type="generic"):
    out = {"label": label, "reference": ref_info, "primary_year": primary_year,
           "paired_years": list(ct_years), "ref_type": ref_type, "years": {}}
    tables = {}
    excl_tables = {}
    for year in ct_years:
        ct, ct_info = load_ct(root, year)
        pairs, excl = match_units(ct, ref)
        tasks = []
        for p in pairs:
            tasks.append((p["code"], ct.geometry.loc[p["ct_idx"]], ref.geometry.loc[p["ref_idx"]]))
        rows = []
        if workers > 1:
            with concurrent.futures.ProcessPoolExecutor(max_workers=workers) as ex:
                results = list(ex.map(_work, tasks, chunksize=16))
        else:
            results = [_work(t) for t in tasks]
        for p, (code, m) in zip(pairs, results):
            if m is None:
                excl = pd.concat([excl, pd.DataFrame([{"side": "pair", "code": code,
                                                       "name": "", "reason": "geometry_metric_failed"}])],
                                 ignore_index=True)
                continue
            m.update({"code": code, "match_route": p["match_route"],
                      "ct_name": ct.loc[p["ct_idx"], "name_norm"],
                      "ref_name": ref.loc[p["ref_idx"], "name_norm"],
                      "ct_n_vertices": int(ct.loc[p["ct_idx"], "n_vertices"]),
                      "ref_n_vertices": int(ref.loc[p["ref_idx"], "n_vertices"]),
                      "ref_repaired_from_invalid": bool(ref.loc[p["ref_idx"], "repaired_from_invalid"])})
            rows.append(m)
        mt = pd.DataFrame(rows)
        is_primary = (year == primary_year)
        mt = add_classification(mt, year, idx, links, group=group_primary)
        excl["ct_year"] = year
        tables[year] = mt
        excl_tables[year] = excl

        summary_year = {
            "ctamap": ct_info,
            "reference": ref_info,
            "denominators": {
                "matched": int(len(mt)),
                "matched_by_code": int((mt["match_route"] == "code").sum()),
                "matched_by_province_name": int((mt["match_route"] == "province_name").sum()),
                "unmatched_record_rows_total": int(len(excl)),
                "unmatched_ctamap_rows": int((excl["side"] == "ctamap").sum()),
                "unmatched_reference_rows": int((excl["side"] == "reference").sum()),
                "unmatched_pair_failures": int((excl["side"] == "pair").sum()),
                "reference_county_level_rows": int(ref_info.get("county_level_rows", len(ref))),
                "unmatched_by_reason": excl["reason"].value_counts().to_dict() if "reason" in excl.columns else {},
            },
            "all_matched": blk(mt),
            "by_group5": {k: blk(s) for k, s in mt.groupby("group5")} if "group5" in mt.columns else {},
            "by_region": {k: blk(s) for k, s in mt.groupby("region")},
            "repaired_reference": {
                "n_repaired_rows_in_matched": int(mt["ref_repaired_from_invalid"].astype(bool).sum()),
                "exclude_repaired_sensitivity": blk(mt[~mt["ref_repaired_from_invalid"].astype(bool)]),
            },
            "vertex_density": {"ctamap_median": float(ct["n_vertices"].median()),
                               "reference_median": float(ref["n_vertices"].median())},
            "is_primary": bool(is_primary),
        }
        out["years"][str(year)] = summary_year
        print(f"[{label}] T{year}: n={len(mt)} IoU={summary_year['all_matched']['iou'].get('median')} "
              f"dist={summary_year['all_matched']['dist_median_m'].get('median')}", flush=True)

    # paired sensitivity for the non-primary year(s), same common codes
    if len(ct_years) > 1:
        base = tables[primary_year]
        base_full = base.set_index("code")
        sens = {}
        for year in ct_years:
            if year == primary_year:
                continue
            other = tables[year]
            other_full = other.set_index("code")
            common = sorted(set(base.code) & set(other.code))
            a = base_full.loc[common]
            b = other_full.loc[common]
            sens[str(year)] = {
                "common_codes_n": len(common),
                "codes_only_primary": sorted(set(base.code) - set(other.code)),
                "codes_only_other": sorted(set(other.code) - set(base.code)),
                "primary_all": blk(base_full),
                "other_all": blk(other_full),
                "primary_common": blk(a),
                "other_common": blk(b),
                "delta_iou_other_minus_primary": float((b["iou"] - a["iou"]).median()),
                "delta_dist_other_minus_primary_m": float((b["dist_median_m"] - a["dist_median_m"]).median()),
                "other_by_group5_common": {k: blk(s) for k, s in b.groupby("group5")} if "group5" in b.columns else {},
            }
            # save common-cohort paired table
            cols = [c for c in ["iou", "dist_median_m", "abs_rel_area_error", "group5"] if c in a.columns]
            pair_df = pd.DataFrame({"code": common})
            for c in ["iou", "dist_median_m", "abs_rel_area_error"]:
                if c in a.columns:
                    pair_df[f"primary_T{primary_year}_{c}"] = a[c].values
                if c in b.columns:
                    pair_df[f"other_T{year}_{c}"] = b[c].values
            if "group5" in a.columns:
                pair_df[f"group5_T{primary_year}"] = a["group5"].values
            if "group5" in b.columns:
                pair_df[f"group5_T{year}"] = b["group5"].values
            pair_df.to_csv(os.path.join(RESULTS, f"paired_common_{label}_T{primary_year}_vs_T{year}.csv"),
                           index=False, encoding="utf-8-sig")
        out["paired_sensitivity"] = sens

    for year, mt in tables.items():
        is_primary = year == primary_year
        tag = "aligned" if is_primary else "paired"
        mt.to_csv(os.path.join(RESULTS, f"{tag}_matches_{label}_T{year}.csv"), index=False, encoding="utf-8-sig")
        excl_tables[year].to_csv(os.path.join(RESULTS, f"{tag}_excluded_{label}_T{year}.csv"),
                                 index=False, encoding="utf-8-sig")
    return out


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--ctamap-root", required=True)
    ap.add_argument("--harvard", required=True)
    ap.add_argument("--abmc", required=True)
    ap.add_argument("--ipums", required=True)
    ap.add_argument("--change-index", required=True)
    ap.add_argument("--events", required=True)
    ap.add_argument("--links", required=True)
    ap.add_argument("--prior-matches-dir", default="",
                    help="Optional compatibility argument; not required/not read")
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--only", default="", help="comma-separated labels: ipums2000,harvard2010,abmc2014")
    a = ap.parse_args()

    global RESULTS
    RESULTS = os.path.abspath(a.out_dir)
    os.makedirs(RESULTS, exist_ok=True)
    os.makedirs(os.path.join(RESULTS, "_probe"), exist_ok=True)

    idx = pd.read_csv(a.change_index, encoding="utf-8-sig", dtype={"code": str})
    idx["code"] = idx["code"].str.zfill(6)
    for c in ("years_absent", "years_with_geom_change"):
        idx[c] = idx[c].fillna("").astype(str)
    idx = idx.set_index("code")
    links, events = load_links_and_events(a.events, a.links)

    env = {
        "python": sys.version, "platform": platform.platform(),
        "executable": sys.executable, "started_utc": datetime.now(timezone.utc).isoformat(),
        "geopandas": gpd.__version__, "shapely": shapely.__version__,
        "numpy": np.__version__, "pandas": pd.__version__,
    }
    try:
        import pyproj
        env["pyproj"] = pyproj.__version__
    except Exception:
        pass
    try:
        import scipy
        env["scipy"] = scipy.__version__
    except Exception:
        pass

    only = set(x.strip() for x in a.only.split(",") if x.strip())
    all_res = {"environment": env, "protocol": {
        "cea": CEA, "densify_m": DENSIFY_M, "change_iou": CHANGE_IOU,
        "ctamap_root": os.path.abspath(a.ctamap_root),
        "snapshot_convention": "00:00 1 January of year Y = administrative status at end of Y-1",
        "note": "Aligned snapshots selected by nominal reference date; paired earlier snapshots reported as sensitivity.",
    }, "checkpoints": {}}

    # ---- IPUMS: aligned T2001, paired T2000 ----
    if not only or "ipums2000" in only:
        ip_ref, ip_info = load_ipums(a.ipums)
        # IPUMS has a separate screening rule and no group classification needed
        ip_tables = {}
        for year in (2000, 2001):
            ct, ct_info = load_ct(a.ctamap_root, year)
            ct = ct.set_index("code").sort_index()
            matched = ip_ref.index.intersection(ct.index).tolist()
            rows = []
            for code in matched:
                ct_row, ref_row = ct.loc[code], ip_ref.loc[code]
                c = ct_row.geometry.representative_point()
                m = pair_metrics(ct_row.geometry, ref_row.geometry, c.x, c.y)
                assert m and np.isfinite([m[k] for k in ("iou", "dist_median_m", "abs_rel_area_error")]).all(), (year, code)
                rows.append({"code": code, "ct_name": ct_row["地名"], "ct_type": ct_row["县级类"],
                             "reference_name": ref_row["name"],
                             **{k: m[k] for k in ("iou", "dist_median_m", "dist_median_m", "abs_rel_area_error",
                                                    "area_ct_m2", "area_ref_m2")}})
            df = pd.DataFrame(rows).set_index("code")
            ip_tables[year] = df
            df.to_csv(os.path.join(RESULTS, f"{'aligned' if year == 2001 else 'paired'}_matches_ipums2000_T{year}.csv"),
                      encoding="utf-8-sig")
            stats = {"n": len(df), "iou": float(df.iou.median()),
                     "dist_median_m": float(df.dist_median_m.median()),
                     "abs_rel_area_error": float(df.abs_rel_area_error.median())}
            all_res["checkpoints"].setdefault("ipums2000", {"label": "ipums2000",
                                                             "reference": {**ip_info, "county_level_rows": len(ip_ref)},
                                                             "primary_year": 2001, "paired_years": [2000, 2001],
                                                             "ref_type": "ipums", "years": {}})["years"][str(year)] = {
                "ctamap": ct_info,
                "denominators": {"matched": len(df),
                                 "unmatched_reference_codes": len(ip_ref) - len(matched)},
                "all_matched": {"n": len(df),
                                "iou": {"median": stats["iou"]},
                                "dist_median_m": {"median": stats["dist_median_m"]},
                                "abs_rel_area_error": {"median": stats["abs_rel_area_error"]}},
                "is_primary": year == 2001,
            }
            print(f"[ipums2000] T{year}: n={len(df)} IoU={stats['iou']:.6f} dist={stats['dist_median_m']:.3f}", flush=True)
        common = ip_tables[2000].index.intersection(ip_tables[2001].index)
        all_res["checkpoints"]["ipums2000"]["paired_sensitivity"] = {
            "common_codes_n": len(common),
            "codes_only_T2000": ip_tables[2000].index.difference(common).tolist(),
            "codes_only_T2001": ip_tables[2001].index.difference(common).tolist(),
            "T2000_common": {k: float(ip_tables[2000].loc[common, k].median()) for k in ("iou", "dist_median_m", "abs_rel_area_error")},
            "T2001_common": {k: float(ip_tables[2001].loc[common, k].median()) for k in ("iou", "dist_median_m", "abs_rel_area_error")},
        }

    # ---- Harvard: aligned T2011, paired T2010 ----
    if not only or "harvard2010" in only:
        hr_ref, hr_info = load_ref(a.harvard, "GBCounty", "County_CH")
        all_res["checkpoints"]["harvard2010"] = run_ref(
            "harvard2010", hr_ref, hr_info, [2010, 2011], 2011, a.ctamap_root, idx, links,
            group_primary=True, workers=a.workers, ref_type="harvard")

    # ---- ABMC: aligned T2015, paired T2014 ----
    if not only or "abmc2014" in only:
        ab_ref, ab_info = load_ref(a.abmc, "CODE2014", "COUNTY_EN")
        all_res["checkpoints"]["abmc2014"] = run_ref(
            "abmc2014", ab_ref, ab_info, [2014, 2015], 2015, a.ctamap_root, idx, links,
            group_primary=True, workers=a.workers, ref_type="abmc")

    # provenance hashes of every input opened
    inputs = []
    for role, p in (("ipums", a.ipums), ("harvard", a.harvard), ("abmc", a.abmc),
                    ("change_index", a.change_index), ("events", a.events), ("links", a.links)):
        if os.path.exists(p):
            inputs.append({"role": role, "path": os.path.abspath(p), "sha256": sha256_file(p),
                           "size_bytes": os.stat(p).st_size})
    for y in (2000, 2001, 2010, 2011, 2014, 2015):
        p = os.path.join(a.ctamap_root, str(y), "county", f"T{y}_county.gpkg")
        if os.path.exists(p):
            inputs.append({"role": f"ctamap_T{y}", "path": os.path.abspath(p),
                           "sha256": sha256_file(p), "size_bytes": os.stat(p).st_size})
    all_res["inputs"] = inputs
    write_json(all_res, os.path.join(RESULTS, "aligned_all_summaries.json"))
    print("wrote", os.path.join(RESULTS, "aligned_all_summaries.json"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
