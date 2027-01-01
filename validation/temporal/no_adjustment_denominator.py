"""Build the conditional no-recorded-adjustment denominator (rework-2 item C).

The exception table only contains rows that changed, so it cannot supply a denominator
of "units that should not have changed".  This script therefore re-reads the layers, but
performs identity tests only:

  * code match (as in the audit),
  * name and parent comparison,
  * WKB byte equality,
  * ring-canonical structural signature equality.

It deliberately does NOT project, intersect or compute any area.  For a pair that is
byte-identical the tier is `strict_wkb`; for a pair that is structurally identical the
tier is `normalize`; otherwise the pair is marked `needs_overlay` and its tier is taken
from the audit's exception table when available.  This keeps the cost to one pass over
the layers and makes the conditional denominator measurable without redoing overlays.

Condition (C): same code, same Chinese name, same parent code(s), and no event of the
transition names the unit.  The tier distribution on that set answers the reviewer's
question directly.

Output: no_adjustment_denominator_full.csv, no_adjustment_denominator_full.json
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Dict, List

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from tvlib.config import load_config, snapshot_path
from tvlib.io_snapshots import (
    file_sha256,
    normalize_signature,
    read_layer_fast,
)
from tvlib.matching import match_frames
from tvlib import events as ev

from tvlib.metrics import JITTER_TOL_DEG, vertex_delta

OUT = os.path.abspath(os.environ.get("CTAMAP_TEMPORAL_OUT", os.path.join(HERE, "output")))

LEVEL_FIELDS = {
    "county": {"code": "code_3", "name": "县级",
               "extra": ["省级", "地级", "地级码", "省级码", "县级类", "TYPE_3"],
               "composite": ["省级", "地级", "县级", "县级类"]},
    "prefecture": {"code": "code_2", "name": "地级",
                   "extra": ["省级", "省级码", "地级类", "TYPE_2"],
                   "composite": ["省级", "地级", "地级类"]},
    "province": {"code": "省级码", "name": "省",
                 "extra": ["省类型"],
                 "composite": ["省", "省类型"]},
}


def _s(v) -> str:
    if v is None:
        return ""
    s = str(v).strip()
    return "" if s.lower() in ("nan", "none") else s


def main(argv=None) -> int:
    global OUT
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=os.path.normpath(
        os.path.join(HERE, "..", "config", "temporal_config.example.json")))
    ap.add_argument("--out-dir", default=None)
    args = ap.parse_args(argv)
    if args.out_dir:
        OUT = os.path.abspath(args.out_dir)
    os.makedirs(OUT, exist_ok=True)
    cfg = load_config(args.config)
    evdf = pd.read_csv(cfg.events.path, encoding=cfg.events.encoding, dtype=str)
    ev_index = ev.build_event_index(evdf, cfg.events.level_value_map)

    rows: List[Dict] = []
    for level in ("county", "prefecture", "province"):
        f = LEVEL_FIELDS[level]
        for (y0, y1) in cfg.pairs:
            a = read_layer_fast(snapshot_path(cfg, level, y0), f["code"], f["name"],
                                extra_fields=f["extra"])
            b = read_layer_fast(snapshot_path(cfg, level, y1), f["code"], f["name"],
                                extra_fields=f["extra"])
            res = match_frames(a.rows, b.rows, "__code", "__name", f["composite"],
                               cfg.placeholder_codes, a.geom, b.geom)
            e_this = ev_index.events_for_transition(y0, y1)
            named_units = ev.event_index_units(e_this)
            named_codes = ev.event_index_codes(e_this)

            counts = {"strict_wkb": 0, "normalize": 0, "vertex_jitter": 0,
                      "above_tolerance": 0, "structure_mismatch_above": 0}
            for (i, j) in res.pairs:
                ra, rb = a.rows.iloc[i], b.rows.iloc[j]
                if _s(ra["__code"]) != _s(rb["__code"]):
                    continue
                if _s(ra["__name"]) != _s(rb["__name"]):
                    continue
                if level == "county":
                    if (_s(ra.get("省级码")) != _s(rb.get("省级码"))
                            or _s(ra.get("地级码")) != _s(rb.get("地级码"))):
                        continue
                elif level == "prefecture":
                    if _s(ra.get("省级码")) != _s(rb.get("省级码")):
                        continue
                # no recorded event naming this unit
                code = _s(ra["__code"])
                nm = _s(ra["__name"])
                if code and code in named_codes:
                    continue
                if nm and nm in named_units:
                    continue

                if a.wkb(i) == b.wkb(j):
                    counts["strict_wkb"] += 1
                else:
                    sa = normalize_signature(a.geom(i))
                    sb = normalize_signature(b.geom(j))
                    if sa and sa == sb:
                        counts["normalize"] += 1
                    else:
                        d, ok = vertex_delta(a.geom(i), b.geom(j))
                        if ok and d is not None and d <= JITTER_TOL_DEG:
                            counts["vertex_jitter"] += 1
                        elif ok and d is not None:
                            counts["above_tolerance"] += 1
                        else:
                            # ring/vertex structure differs, so the pair is a real
                            # geometric change and cannot be a coordinate offset
                            counts["structure_mismatch_above"] += 1

            rows.append({
                "level": level,
                "pair": f"{y0}-{y1}",
                **counts,
                "above_tolerance_total": counts["above_tolerance"]
                + counts["structure_mismatch_above"],
                "total_no_adjustment": (counts["strict_wkb"] + counts["normalize"]
                                        + counts["vertex_jitter"]
                                        + counts["above_tolerance"]
                                        + counts["structure_mismatch_above"]),
                "events_in_transition": len(e_this),
            })

    df = pd.DataFrame(rows)
    df.to_csv(os.path.join(OUT, "no_adjustment_denominator_full.csv"),
              index=False, encoding="utf-8-sig")

    pooled = (df.groupby("level")[["strict_wkb", "normalize", "vertex_jitter",
                                   "above_tolerance", "structure_mismatch_above",
                                   "above_tolerance_total",
                                   "total_no_adjustment"]].sum().reset_index())
    pooled["pct_strict"] = (100 * pooled["strict_wkb"]
                            / pooled["total_no_adjustment"]).round(2)
    pooled["pct_normalize"] = (100 * pooled["normalize"]
                               / pooled["total_no_adjustment"]).round(2)
    pooled["pct_jitter"] = (100 * pooled["vertex_jitter"]
                            / pooled["total_no_adjustment"]).round(2)
    pooled["pct_above_tolerance"] = (100 * pooled["above_tolerance_total"]
                                     / pooled["total_no_adjustment"]).round(2)
    pooled["pct_exact_or_normalize"] = (
        100 * (pooled["strict_wkb"] + pooled["normalize"])
        / pooled["total_no_adjustment"]).round(2)
    pooled.to_csv(os.path.join(OUT, "no_adjustment_denominator_pooled.csv"),
                  index=False, encoding="utf-8-sig")

    summary = {
        "pooled": pooled.to_dict("records"),
        "condition": ("same statutory code, same Chinese name, same parent code(s), "
                      "and no event of the transition names the unit; events from the "
                      "published 450-row table only"),
        "note": ("Tiers are mutually exclusive: strict_wkb, normalize, vertex_jitter "
                 "(<=1e-7 deg), above_tolerance (<= same structure), and "
                 "structure_mismatch_above (ring/vertex structure differs, so a real "
                 "geometric change). No overlay area is recomputed here."),
    }
    with open(os.path.join(OUT, "no_adjustment_denominator_full.json"), "w",
              encoding="utf-8") as fh:
        json.dump(summary, fh, indent=2, ensure_ascii=False)
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
