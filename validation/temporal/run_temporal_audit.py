"""Run the CTAmap cross-year invariance audit (R4-2 item 3).

Pairs: T2000->T2001 ... T2025->T2026 (26 pairs), levels county / prefecture /
province, county prioritised.

Definitions implemented (see README.md for the full protocol):

Matching
  * One-to-one only.  Primary key is the statutory 6-digit code of the same level.
  * Placeholder / not-counted records (code '0', '000000', '不统计') never participate
    in code matching; they are matched on a stable composite key
    (province, prefecture, county name, type) and, inside an ambiguous group, by a
    minimum-total-centroid-distance assignment.  No many-to-many products.
  * A code present on one side only is reported as only_old / only_new.  A same-code
    pair whose Chinese name changed is retained as a matched pair and flagged.

Geometry
  * Tiered comparison with short circuit: strict WKB bytes -> structural
    normalisation -> topological equals -> equal-area overlay.
  * Overlay is computed only when the topological test fails, and only when both raw
    inputs are valid.  Invalid inputs are reported, never repaired.
  * Strict byte equality implies zero symmetric difference and IoU = 1.

Events
  * Events are selected for transition (y -> y+1) by documented year == y, and the
    stored snapshot_year is cross-checked (mismatches are logged, never dropped).
  * Changed units are labelled rename_only / territorial / unclear from event text.
  * A geometry change with no covering event is an anomaly, never excused.

Outputs (in OUT/05_temporal_validation)
  per_pair_statistics.csv   one row per (level, pair)
  all_exceptions.csv        every changed / unmatched / invalid unit
  input_sha256.csv          SHA256 of every input layer used
  software_versions.json    interpreter and library versions, seed, timestamps
  run_summary.json          counts and runtime
  run_log.txt               progress log
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import platform
import random
import socket
import sys
import time
from typing import Dict, List, Optional

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from tvlib import events as ev
from tvlib.config import Config, ConfigError, load_config, snapshot_path
from tvlib.io_snapshots import (
    file_sha256,
    normalize_signature,
    read_layer_fast,
)
from tvlib.matching import match_frames
from tvlib.metrics import EqualAreaTransformer, compare_pair

LEVEL_FIELDS = {
    "county": {
        "code": "code_3",
        "name": "县级",
        "extra": ["省级", "地级", "地级码", "省级码", "县级类", "TYPE_3", "DOC_REF", "备注"],
        "composite": ["省级", "地级", "县级", "县级类"],
    },
    "prefecture": {
        "code": "code_2",
        "name": "地级",
        "extra": ["省级", "省级码", "地级类", "TYPE_2", "DOC_REF"],
        "composite": ["省级", "地级", "地级类"],
    },
    "province": {
        "code": "省级码",
        "name": "省",
        "extra": ["省类型", "FIRST_GID", "FIRST_TYPE", "DOC_REF"],
        "composite": ["省", "省类型"],
    },
}


def log(msg: str, fh=None) -> None:
    stamp = dt.datetime.now().strftime("%H:%M:%S")
    line = f"[{stamp}] {msg}"
    print(line, flush=True)
    if fh is not None:
        fh.write(line + "\n")
        fh.flush()


class SnapshotCache:
    """One decode per (level, year); reused by the two pairs that touch it."""

    def __init__(self):
        self.store: Dict[tuple, object] = {}

    def get(self, level: str, year: int, path: str, fields: Dict):
        key = (level, year)
        if key not in self.store:
            self.store[key] = read_layer_fast(
                path,
                code_field=fields["code"],
                name_field=fields["name"],
                extra_fields=fields["extra"],
            )
        return self.store[key]

    def clear(self):
        self.store.clear()


def unit_dict(layer, i: int, level: str, year: int) -> Dict:
    df = layer.rows
    r = df.iloc[i]
    out = {
        "level": level,
        "snapshot_year": year,
        "fid": int(r.get("fid")) if r.get("fid") is not None else None,
        "code": r.get("__code", ""),
        "name": r.get("__name", ""),
    }
    for col in ("省级", "地级", "地级码", "省级码", "县级类", "地级类", "省类型", "TYPE_3", "TYPE_2"):
        if col in df.columns:
            v = r.get(col)
            out[col] = None if v is None or (isinstance(v, float) and np.isnan(v)) else v
    out["doc_ref"] = r.get("DOC_REF") if "DOC_REF" in df.columns else None
    out["remarks"] = r.get("备注") if "备注" in df.columns else None
    return out


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    ap.add_argument("--pairs", nargs="*", default=None, help="restrict to e.g. 2000-2001")
    ap.add_argument("--levels", nargs="*", default=None, help="restrict levels")
    ap.add_argument("--out-subdir", default=None)
    ap.add_argument("--out-dir", default=None,
                    help="Output directory (default: CTAMAP_TEMPORAL_OUT or ./output)")
    args = ap.parse_args(argv)

    t_start = time.time()
    random.seed(20261112)
    np.random.seed(20261112)

    out_root = os.path.abspath(
        args.out_dir
        or os.environ.get("CTAMAP_TEMPORAL_OUT")
        or os.path.join(HERE, "output")
    )
    if args.out_subdir:
        out_root = os.path.join(out_root, args.out_subdir)
    os.makedirs(out_root, exist_ok=True)
    runlog = open(os.path.join(out_root, "run_log.txt"), "w", encoding="utf-8")

    log(f"platform={platform.platform()}", runlog)
    log(f"python={sys.version.replace(chr(10), ' ')}", runlog)
    log(f"out_root={out_root}", runlog)

    try:
        cfg = load_config(args.config)
    except ConfigError as e:
        log(f"NOT_RUN: {e}", runlog)
        runlog.close()
        with open(os.path.join(out_root, "NOT_RUN.json"), "w", encoding="utf-8") as f:
            json.dump({"status": "NOT_RUN", "reason": str(e)}, f, ensure_ascii=False, indent=2)
        return 2

    import shapely
    import pyproj

    versions = {
        "python": sys.version,
        "executable": sys.executable,
        "numpy": np.__version__,
        "pandas": pd.__version__,
        "shapely": shapely.__version__,
        "pyproj": pyproj.__version__,
        "platform": platform.platform(),
        "equal_area_crs": cfg.equal_area_crs,
        "random_seed": 20261112,
        "started_utc": dt.datetime.utcnow().isoformat() + "Z",
    }
    try:
        import pyogrio
        versions["pyogrio"] = pyogrio.__version__
    except Exception:
        versions["pyogrio"] = "not_imported"
    with open(os.path.join(out_root, "software_versions.json"), "w", encoding="utf-8") as f:
        json.dump(versions, f, indent=2, ensure_ascii=False)
    log(
        "versions: python=%s shapely=%s pyproj=%s pandas=%s"
        % (sys.version.split()[0], shapely.__version__, pyproj.__version__, pd.__version__),
        runlog,
    )

    ev_index = None
    if cfg.events is not None:
        evdf = pd.read_csv(cfg.events.path, encoding=cfg.events.encoding, dtype=str)
        ev_index = ev.build_event_index(evdf, cfg.events.level_value_map)
        log(f"events loaded: n={len(ev_index.records)}", runlog)
    else:
        log("WARNING: no events table; event labelling will be unavailable", runlog)

    transformer = EqualAreaTransformer(cfg.equal_area_crs)
    cache = SnapshotCache()

    pairs = list(cfg.pairs)
    if args.pairs:
        wanted = set(args.pairs)
        pairs = [p for p in pairs if f"{p[0]}-{p[1]}" in wanted]
    levels = list(cfg.levels)
    if args.levels:
        levels = [l for l in levels if l in set(args.levels)]

    input_manifest: Dict[tuple, Dict] = {}
    stats_rows: List[Dict] = []
    exception_rows: List[Dict] = []

    for level in levels:
        fields = LEVEL_FIELDS[level]
        log(f"=== level {level}: {len(pairs)} pairs", runlog)
        for (y0, y1) in pairs:
            p0 = snapshot_path(cfg, level, y0)
            p1 = snapshot_path(cfg, level, y1)
            for yr, p in ((y0, p0), (y1, p1)):
                if (level, yr) not in input_manifest:
                    input_manifest[(level, yr)] = {
                        "level": level, "year": yr, "path": p, "sha256": file_sha256(p)
                    }

            t_pair = time.time()
            a = cache.get(level, y0, p0, fields)
            b = cache.get(level, y1, p1, fields)
            res = match_frames(
                a.rows, b.rows,
                code_col="__code",
                name_col="__name",
                composite_cols=fields["composite"],
                placeholders=cfg.placeholder_codes,
                old_geom_fn=a.geom,
                new_geom_fn=b.geom,
            )
            log(
                f"{level} {y0}->{y1}: n_old={len(a)} n_new={len(b)} matched={len(res.pairs)} "
                f"only_old={len(res.only_old)} only_new={len(res.only_new)} "
                f"placeholder_old={len(res.placeholder_old)} placeholder_new={len(res.placeholder_new)}",
                runlog,
            )

            events_this: List = []
            if ev_index is not None:
                events_this = ev_index.events_for_transition(y0, y1)
                mism = [e for e in events_this if e.snapshot_year not in (None, y1)]
                if mism:
                    log(
                        f"  note: {len(mism)} event(s) documented in {y0} carry snapshot_year != {y1}: "
                        + ", ".join(f"{e.event_id}:{e.snapshot_year}" for e in mism[:8]),
                        runlog,
                    )

            counts = {
                "level": level,
                "pair": f"{y0}-{y1}",
                "year_from": y0,
                "year_to": y1,
                "n_features_old": len(a),
                "n_features_new": len(b),
                "n_matched": len(res.pairs),
                "n_only_old": len(res.only_old),
                "n_only_new": len(res.only_new),
                "n_placeholder_old": len(res.placeholder_old),
                "n_placeholder_new": len(res.placeholder_new),
                "n_dup_key_old": len(res.duplicates_old),
                "n_dup_key_new": len(res.duplicates_new),
                "n_strict_equal": 0,
                "n_normalize_equal": 0,
                "n_topological_equal": 0,
                "n_vertex_jitter": 0,
                "n_geometry_changed": 0,
                # explicit, mutually exclusive tier counts; they must sum to n_matched
                "n_tier_strict": 0,
                "n_tier_normalize_only": 0,
                "n_tier_topological_only": 0,
                "n_tier_vertex_jitter": 0,
                "n_tier_overlay": 0,
                "n_tier_invalid_skipped": 0,
                "n_tier_unaccounted": 0,
                "n_within_tolerance": 0,
                "n_administrative_consistent": 0,
                "n_administrative_inconsistent": 0,
                "n_expected_change_excluded": 0,
                "n_crosscode_pairs": len(res.cross_pairs),
                "n_invalid_old": 0,
                "n_invalid_new": 0,
                "n_invalid_in_matched": 0,
                "n_overlay_computed": 0,
                "n_name_changed": 0,
                "n_parent_changed": 0,
                "n_same_code_same_name": 0,
                "n_same_code_name_changed": 0,
                "n_same_code_parent_changed": 0,
                "n_changed_with_event": 0,
                "n_changed_no_recorded_adjustment": 0,
                "n_rename_only": 0,
                "n_territorial": 0,
                "n_unclear": 0,
                "n_rename_label_but_geom_changed": 0,
                "n_neighbour_explained_by_event": 0,
                "max_jitter_delta_m": None,
                "max_jitter_delta_deg": None,
                "max_overlay_vertex_delta_m": None,
                "median_sym_diff_m2": None,
                "median_iou": None,
                "sum_sym_diff_area_m2": None,
                "events_documented_in_year": len(events_this),
                "runtime_s": None,
            }

            # validity of every raw feature in both layers (never repaired)
            for i in range(len(a)):
                v, _ = a.validity(i)
                if v is False:
                    counts["n_invalid_old"] += 1
                    row = unit_dict(a, i, level, y0)
                    row.update({"pair": f"{y0}-{y1}", "change_label": "invalid_input",
                                "label_reason": "raw_geometry_invalid_old",
                                "validity_old": a.validity(i)[1]})
                    exception_rows.append(row)
            for j in range(len(b)):
                v, _ = b.validity(j)
                if v is False:
                    counts["n_invalid_new"] += 1
                    row = {}
                    row.update(unit_dict(b, j, level, y1))
                    row.update({"pair": f"{y0}-{y1}", "change_label": "invalid_input",
                                "label_reason": "raw_geometry_invalid_new",
                                "validity_new": b.validity(j)[1]})
                    exception_rows.append(row)

            sym_vals: List[float] = []
            iou_vals: List[float] = []
            changed_rows: List[Dict] = []

            for (i, j) in res.pairs:
                ra = a.rows.iloc[i]
                rb = b.rows.iloc[j]

                # event knowledge for this unit, computed before the metrics so the
                # administrative-consistency axis can exclude expected changes
                name_changed = a.rows.at[i, "__name"] != b.rows.at[j, "__name"]
                parent_changed = False
                if level == "county":
                    parent_changed = (
                        str(ra.get("地级码")) != str(rb.get("地级码"))
                        or str(ra.get("省级码")) != str(rb.get("省级码"))
                    )
                elif level == "prefecture":
                    parent_changed = str(ra.get("省级码")) != str(rb.get("省级码"))

                label, eids, reason = "n/a", "", ""
                if ev_index is not None:
                    label, eids, reason = ev.classify_change(
                        events_this,
                        str(ra["__code"]), str(rb["__code"]),
                        str(a.rows.at[i, "__name"]), str(b.rows.at[j, "__name"]),
                    )
                has_recorded = bool(eids)

                m = compare_pair(
                    a.wkb(i),
                    b.wkb(j),
                    geom_old_fn=lambda i=i: a.geom(i),
                    geom_new_fn=lambda j=j: b.geom(j),
                    sig_fn=lambda i=i, j=j: (normalize_signature(a.geom(i)), normalize_signature(b.geom(j))),
                    validity_fn=lambda k, i=i, j=j: (a.validity(i) if k == 0 else b.validity(j)),
                    transformer=transformer,
                    has_recorded_change=has_recorded,
                )
                if m.strict_wkb_equal:
                    counts["n_strict_equal"] += 1
                if m.normalize_equal:
                    counts["n_normalize_equal"] += 1
                if m.topological_equals:
                    counts["n_topological_equal"] += 1
                elif m.tier == "vertex_jitter":
                    counts["n_vertex_jitter"] += 1
                else:
                    counts["n_geometry_changed"] += 1
                if m.within_tolerance:
                    counts["n_within_tolerance"] += 1
                if m.administrative_consistent:
                    counts["n_administrative_consistent"] += 1
                elif has_recorded:
                    counts["n_expected_change_excluded"] += 1
                else:
                    counts["n_administrative_inconsistent"] += 1
                if m.tier == "overlay":
                    counts["n_overlay_computed"] += 1
                    counts["n_tier_overlay"] += 1
                elif m.tier == "vertex_jitter":
                    counts["n_tier_vertex_jitter"] += 1
                elif m.tier == "invalid_skipped_overlay":
                    counts["n_tier_invalid_skipped"] += 1
                elif m.tier == "topological":
                    counts["n_tier_topological_only"] += 1
                elif m.tier == "normalize":
                    counts["n_tier_normalize_only"] += 1
                elif m.tier == "strict_wkb":
                    counts["n_tier_strict"] += 1
                else:
                    counts["n_tier_unaccounted"] += 1
                if m.valid_old is False or m.valid_new is False:
                    counts["n_invalid_in_matched"] += 1
                if m.sym_diff_area_m2 is not None:
                    sym_vals.append(m.sym_diff_area_m2)
                if m.iou is not None:
                    iou_vals.append(m.iou)
                if m.tier == "vertex_jitter" and m.max_vertex_delta_m is not None:
                    cur = counts["max_jitter_delta_m"]
                    counts["max_jitter_delta_m"] = (
                        m.max_vertex_delta_m if cur is None else max(cur, m.max_vertex_delta_m)
                    )
                    curd = counts["max_jitter_delta_deg"]
                    counts["max_jitter_delta_deg"] = (
                        m.max_vertex_delta_deg if curd is None else max(curd, m.max_vertex_delta_deg)
                    )
                elif m.tier in ("overlay", "invalid_skipped_overlay") and m.max_vertex_delta_m is not None:
                    cur2 = counts["max_overlay_vertex_delta_m"]
                    counts["max_overlay_vertex_delta_m"] = (
                        m.max_vertex_delta_m if cur2 is None else max(cur2, m.max_vertex_delta_m)
                    )

                if name_changed:
                    counts["n_name_changed"] += 1
                if parent_changed:
                    counts["n_parent_changed"] += 1
                if name_changed:
                    counts["n_same_code_name_changed"] += 1
                elif parent_changed:
                    counts["n_same_code_parent_changed"] += 1
                else:
                    counts["n_same_code_same_name"] += 1

                geom_changed = not m.topological_equals and m.tier != "vertex_jitter"
                if geom_changed or name_changed or parent_changed:
                    if ev_index is not None:
                        if label == "rename_only":
                            counts["n_rename_only"] += 1
                            if geom_changed:
                                counts["n_rename_label_but_geom_changed"] += 1
                        elif label == "territorial":
                            counts["n_territorial"] += 1
                        else:
                            counts["n_unclear"] += 1
                        if eids:
                            counts["n_changed_with_event"] += 1
                        else:
                            counts["n_changed_no_recorded_adjustment"] += 1

                    row = unit_dict(a, i, level, y0)
                    newvals = unit_dict(b, j, level, y1)
                    for k, v in newvals.items():
                        row["new_" + k] = v
                    row.update({
                        "pair": f"{y0}-{y1}",
                        "match_mode": res.key_mode.get(i, ""),
                        "name_changed": name_changed,
                        "parent_changed": parent_changed,
                        "geometry_changed": geom_changed,
                        "strict_wkb_equal": m.strict_wkb_equal,
                        "normalize_equal": m.normalize_equal,
                        "topological_equals": m.topological_equals,
                        "within_tolerance": m.within_tolerance,
                        "administrative_consistent": m.administrative_consistent,
                        "tier": m.tier,
                        "max_vertex_delta_deg": m.max_vertex_delta_deg,
                        "max_vertex_delta_m": m.max_vertex_delta_m,
                        "valid_old": m.valid_old,
                        "valid_new": m.valid_new,
                        "validity_old": m.validity_old,
                        "validity_new": m.validity_new,
                        "sym_diff_area_m2": m.sym_diff_area_m2,
                        "iou": m.iou,
                        "area_old_m2": m.area_old_m2,
                        "area_new_m2": m.area_new_m2,
                        "rel_area_change": m.rel_area_change,
                        "hausdorff_m": m.hausdorff_m,
                        "n_vertices_old": m.n_vertices_old,
                        "n_vertices_new": m.n_vertices_new,
                        "change_label": label,
                        "evidence_event_ids": eids,
                        "label_reason": reason,
                    })
                    changed_rows.append(row)

            # Neighbour explanation pass.
            # A changed unit that is NOT named by any event may still be explained when
            # an event of this transition names a unit that is spatially adjacent to it
            # (a real territorial transfer whose counterpart is recorded; the unnamed
            # neighbour loses/gains area as a consequence).  Adjacency is tested on the
            # actual geometries, not on administrative grouping, because grouping alone
            # excused unrelated units in an earlier version of this script.
            # Rows keep their own label and gain neighbour_explained plus the evidence,
            # so the exclusion is explicit and its denominator is auditable.
            if ev_index is not None and changed_rows:
                named_codes = ev.event_index_codes(events_this)
                named_units = ev.event_index_units(events_this)
                # candidate event-named features in the OLD layer
                cand_idx = []
                for k in range(len(a)):
                    code = str(a.rows.iloc[k]["__code"])
                    nm = str(a.rows.iloc[k]["__name"])
                    if code in named_codes or nm in named_units:
                        cand_idx.append(k)
                tol = 1e-6
                for row in changed_rows:
                    if row.get("evidence_event_ids"):
                        row["neighbour_explained"] = False
                        row["neighbour_reason"] = "own_event"
                        continue
                    if row.get("geometry_changed") is not True:
                        row["neighbour_explained"] = False
                        row["neighbour_reason"] = "no_geometry_change_to_explain"
                        continue
                    target_fid = row.get("fid")
                    hit = None
                    if target_fid is not None and cand_idx:
                        tgt = None
                        for k, r in a.rows.iterrows():
                            if int(r["fid"]) == int(target_fid):
                                tgt = a.geom(k)
                                break
                        if tgt is not None:
                            for k in cand_idx:
                                gk = a.geom(k)
                                if gk is None:
                                    continue
                                if str(a.rows.iloc[k]["__code"]) == str(row.get("code")):
                                    continue
                                if gk.distance(tgt) <= tol and not gk.equals(tgt):
                                    # the explaining unit must belong to the same province;
                                    # a cross-province touch (e.g. Hebei next to Tianjin) is
                                    # not evidence that this county's own boundary moved.
                                    p_tgt = str(row.get("省级码"))
                                    p_cand = str(a.rows.iloc[k].get("省级码"))
                                    if p_tgt and p_cand and p_tgt != p_cand:
                                        continue
                                    hit = (str(a.rows.iloc[k]["__code"]), str(a.rows.iloc[k]["__name"]))
                                    break
                    if hit:
                        row["neighbour_explained"] = True
                        row["neighbour_reason"] = f"adjacent_event_named_unit={hit[0]}:{hit[1]}"
                        counts["n_neighbour_explained_by_event"] += 1
                    else:
                        row["neighbour_explained"] = False
                        row["neighbour_reason"] = "no_adjacent_event_named_unit"
            exception_rows.extend(changed_rows)

            # cross-code pairs (same province, same Chinese name, new statutory code):
            # listed separately with their geometric comparison, never merged into the
            # matched-unchanged set.
            for (i, j) in res.cross_pairs:
                m = compare_pair(
                    a.wkb(i),
                    b.wkb(j),
                    geom_old_fn=lambda i=i: a.geom(i),
                    geom_new_fn=lambda j=j: b.geom(j),
                    sig_fn=lambda i=i, j=j: (normalize_signature(a.geom(i)), normalize_signature(b.geom(j))),
                    validity_fn=lambda k, i=i, j=j: (a.validity(i) if k == 0 else b.validity(j)),
                    transformer=transformer,
                )
                row = unit_dict(a, i, level, y0)
                for k, v in unit_dict(b, j, level, y1).items():
                    row["new_" + k] = v
                row.update({
                    "pair": f"{y0}-{y1}",
                    "match_mode": "province_name_crosscode",
                    "name_changed": False,
                    "parent_changed": False,
                    "geometry_changed": not m.topological_equals and m.tier != "vertex_jitter",
                    "strict_wkb_equal": m.strict_wkb_equal,
                    "normalize_equal": m.normalize_equal,
                    "topological_equals": m.topological_equals,
                    "within_tolerance": m.within_tolerance,
                    "administrative_consistent": None,
                    "tier": m.tier,
                    "max_vertex_delta_deg": m.max_vertex_delta_deg,
                    "max_vertex_delta_m": m.max_vertex_delta_m,
                    "valid_old": m.valid_old,
                    "valid_new": m.valid_new,
                    "validity_old": m.validity_old,
                    "validity_new": m.validity_new,
                    "sym_diff_area_m2": m.sym_diff_area_m2,
                    "iou": m.iou,
                    "area_old_m2": m.area_old_m2,
                    "area_new_m2": m.area_new_m2,
                    "rel_area_change": m.rel_area_change,
                    "hausdorff_m": m.hausdorff_m,
                    "n_vertices_old": m.n_vertices_old,
                    "n_vertices_new": m.n_vertices_new,
                    "change_label": "crosscode_renumber",
                    "evidence_event_ids": "",
                    "label_reason": "same_province_same_name_new_code",
                })
                exception_rows.append(row)

            for idx, side in ((res.only_old, "old"), (res.only_new, "new")):
                for i in idx:
                    layer = a if side == "old" else b
                    yr = y0 if side == "old" else y1
                    row = unit_dict(layer, i, level, yr)
                    row.update({
                        "pair": f"{y0}-{y1}",
                        "match_mode": "none",
                        "name_changed": None,
                        "parent_changed": None,
                        "geometry_changed": None,
                        "strict_wkb_equal": None,
                        "normalize_equal": None,
                        "topological_equals": None,
                        "tier": "unmatched",
                        "valid_old": layer.validity(i)[0] if side == "old" else None,
                        "valid_new": layer.validity(i)[0] if side == "new" else None,
                        "validity_old": layer.validity(i)[1] if side == "old" else "",
                        "validity_new": layer.validity(i)[1] if side == "new" else "",
                        "sym_diff_area_m2": None,
                        "iou": None,
                        "area_old_m2": None,
                        "area_new_m2": None,
                        "rel_area_change": None,
                        "hausdorff_m": None,
                        "n_vertices_old": None,
                        "n_vertices_new": None,
                        "change_label": "only_" + side,
                        "evidence_event_ids": "",
                        "label_reason": "unit_present_on_one_side_only",
                    })
                    exception_rows.append(row)

            counts["median_sym_diff_m2"] = float(np.median(sym_vals)) if sym_vals else None
            counts["median_iou"] = float(np.median(iou_vals)) if iou_vals else None
            counts["sum_sym_diff_area_m2"] = float(np.sum(sym_vals)) if sym_vals else None

            # Conservation check: every matched pair must land in exactly one tier.
            tier_sum = (
                counts["n_tier_strict"]
                + counts["n_tier_normalize_only"]
                + counts["n_tier_topological_only"]
                + counts["n_tier_vertex_jitter"]
                + counts["n_tier_overlay"]
                + counts["n_tier_invalid_skipped"]
                + counts["n_tier_unaccounted"]
            )
            counts["tier_conservation_gap"] = counts["n_matched"] - tier_sum
            if counts["tier_conservation_gap"] != 0:
                log(
                    f"  WARNING tier conservation gap = {counts['tier_conservation_gap']} "
                    f"(matched={counts['n_matched']}, tiers={tier_sum})",
                    runlog,
                )
            counts["runtime_s"] = round(time.time() - t_pair, 2)
            stats_rows.append(counts)
            log(
                f"  -> changed={counts['n_geometry_changed']} "
                f"topological_equal={counts['n_topological_equal']} "
                f"overlay={counts['n_overlay_computed']} "
                f"rename={counts['n_rename_only']} terr={counts['n_territorial']} "
                f"unclear={counts['n_unclear']} no_event={counts['n_changed_no_recorded_adjustment']} "
                f"admin_ok={counts['n_administrative_consistent']} "
                f"admin_bad={counts['n_administrative_inconsistent']} "
                f"({counts['runtime_s']}s)",
                runlog,
            )
        cache.clear()

    # ---- write outputs ----
    stats = pd.DataFrame(stats_rows)
    stats.to_csv(os.path.join(out_root, "per_pair_statistics.csv"), index=False, encoding="utf-8-sig")

    exc = pd.DataFrame(exception_rows)
    if not exc.empty:
        sort_cols = [c for c in ("level", "pair", "change_label", "code") if c in exc.columns]
        exc = exc.sort_values(sort_cols, na_position="last")
    exc.to_csv(os.path.join(out_root, "all_exceptions.csv"), index=False, encoding="utf-8-sig")

    rows = sorted(input_manifest.values(), key=lambda r: (r["level"], r["year"]))
    with open(os.path.join(out_root, "input_sha256.csv"), "w", encoding="utf-8-sig") as f:
        f.write("level,year,path,sha256\n")
        for r in rows:
            f.write(f"{r['level']},{r['year']},{r['path']},{r['sha256']}\n")

    summary = {
        "status": "RUN_OK",
        "n_pairs": len(pairs),
        "levels": levels,
        "n_exception_rows": int(len(exc)),
        "n_input_layers_hashed": len(rows),
        "runtime_s": round(time.time() - t_start, 2),
        "finished_utc": dt.datetime.utcnow().isoformat() + "Z",
    }
    with open(os.path.join(out_root, "run_summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
    log(f"done: {summary}", runlog)
    runlog.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
