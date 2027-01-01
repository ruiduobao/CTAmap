"""End-to-end smoke test on a tiny synthetic CTAmap-like GeoPackage tree.

This does not read CTAmap data. It verifies that the entrypoint, config loader,
GeoPackage reader, matching, tiered comparison, event classification, and the
aggregate/partition/qualification scripts run together and preserve the
documented conservation relations.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import geopandas as gpd
from shapely.geometry import Polygon

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
TEMPORAL = ROOT / "temporal"


def _poly(x0, y0, dx=0.1, dy=0.1, nudge=0.0):
    return Polygon([
        (x0 + nudge, y0 + nudge),
        (x0 + dx + nudge, y0 + nudge),
        (x0 + dx + nudge, y0 + dy + nudge),
        (x0 + nudge, y0 + dy + nudge),
        (x0 + nudge, y0 + nudge),
    ])


def _write_gpkg(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    gpd.GeoDataFrame(rows, crs="EPSG:4326").to_file(path, driver="GPKG", layer=path.stem)


def build_tree(tmp_path: Path):
    root = tmp_path / "gpkg"
    # county: one unchanged unit, one jitter unit, one real-change unit, one placeholder
    for year in (2000, 2001):
        nudge = 9e-10 if year == 2001 else 0.0
        rows = [
            {"fid": 1, "地名": "Alpha", "区划码": "110101", "县级": "Alpha",
             "县级码": "110101", "code_3": "110101", "县级类": "市辖区", "地级": "P", "地级码": "110100",
             "地级类": "地级市", "省级": "Prov", "省级码": "110000", "code_2": "110100", "code_3": "110101", "省级类": "省",
             "DOC_REF": "", "备注": "", "geometry": _poly(100, 30)},
            {"fid": 2, "地名": "Beta", "区划码": "110102", "县级": "Beta",
             "县级码": "110102", "code_3": "110102", "县级类": "市辖区", "地级": "P", "地级码": "110100",
             "地级类": "地级市", "省级": "Prov", "省级码": "110000", "code_2": "110100", "code_3": "110101", "省级类": "省",
             "DOC_REF": "", "备注": "", "geometry": _poly(100.2, 30, nudge=nudge)},
            {"fid": 3, "地名": "Gamma", "区划码": "110103", "县级": "Gamma",
             "县级码": "110103", "code_3": "110103", "县级类": "市辖区", "地级": "P", "地级码": "110100",
             "地级类": "地级市", "省级": "Prov", "省级码": "110000", "code_2": "110100", "code_3": "110101", "省级类": "省",
             "DOC_REF": "", "备注": "",
             "geometry": _poly(100.4, 30, dx=(0.1 if year == 2000 else 0.112))},
            {"fid": 4, "地名": "不统计", "区划码": "0", "县级": "不统计",
             "县级码": "0", "code_3": "0", "县级类": "不统计", "地级": "不统计", "地级码": "0",
             "地级类": "不统计", "省级": "Prov", "省级码": "110000", "code_2": "110100", "code_3": "110101", "省级类": "省",
             "DOC_REF": "", "备注": "", "geometry": _poly(100.7, 30)},
        ]
        _write_gpkg(root / str(year) / "county" / f"T{year}_county.gpkg", rows)
        # prefecture / province: one unchanged feature each
        _write_gpkg(root / str(year) / "prefecture" / f"T{year}_prefecture.gpkg", [
            {"地名": "P", "地级码": "110100", "code_2": "110100", "地级": "P", "地级类": "地级市",
             "省级": "Prov", "省级码": "110000", "code_2": "110100", "code_3": "110101", "DOC_REF": "",
             "geometry": _poly(100, 30, dx=0.4, dy=0.2)},
        ])
        _write_gpkg(root / str(year) / "province" / f"T{year}_province.gpkg", [
            {"省": "Prov", "省级码": "110000", "code_2": "110100", "code_3": "110101", "省类型": "省", "DOC_REF": "",
             "geometry": _poly(100, 30, dx=0.4, dy=0.2)},
        ])
    events = tmp_path / "change_events_v2.csv"
    events.write_text(
        "event_id,year,snapshot_year,level,event_type,old_unit,new_unit,region,method_text\n"
        "E1,2000,2001,county,撤销设立,Gamma,Gamma,Prov,Gamma unchanged name\n",
        encoding="utf-8",
    )
    return root, events


def run(cmd):
    env = dict(os.environ)
    env["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    proc = subprocess.run(
        [cmd[0], '-X', 'utf8', *cmd[1:]], cwd=str(TEMPORAL),
        capture_output=True, encoding='utf-8', env=env,
    )
    assert proc.returncode == 0, f"{cmd}\nstdout={proc.stdout}\nstderr={proc.stderr}"
    return proc


def test_cross_year_pipeline_smoke(tmp_path):
    root, events = build_tree(tmp_path)
    cfg = {
        "out_dir": str(tmp_path / "out"),
        "snapshots": {
            "root": str(root), "years": [2000, 2001],
            "path_template": "{root}/{year}/{level}/T{year}_{level}.gpkg",
            "levels": {
                "county": {"code_field": "code_3", "name_field": "县级"},
                "prefecture": {"code_field": "code_2", "name_field": "地级"},
                "province": {"code_field": "省级码", "name_field": "省"},
            },
        },
        "levels_expected": ["county", "prefecture", "province"],
        "events": {"path": str(events), "encoding": "utf-8",
                   "level_value_map": {"county": "county"}},
        "crs": {"equal_area": "EPSG:6933"},
        "placeholder_codes": ["0", "000000", "不统计"],
    }
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
    out = tmp_path / "out"
    py = sys.executable
    run([py, "-I", str(TEMPORAL / "run_temporal_audit.py"), "--config", str(cfg_path),
         "--out-dir", str(out), "--pairs", "2000-2001"])
    run([py, "-I", str(TEMPORAL / "aggregate.py"), "--out-dir", str(out)])
    run([py, "-I", str(TEMPORAL / "aggregate_partitions.py"), "--out-dir", str(out)])
    run([py, "-I", str(TEMPORAL / "no_adjustment_denominator.py"),
         "--config", str(cfg_path), "--out-dir", str(out)])
    run([py, "-I", str(TEMPORAL / "county_qualification.py"), "--out-dir", str(out)])

    import pandas as pd
    stats = pd.read_csv(out / "per_pair_statistics.csv")
    assert set(stats["level"]) == {"county", "prefecture", "province"}
    county = stats[stats["level"] == "county"].iloc[0]
    # tiers must conserve matched pairs
    tier_sum = (county["n_tier_strict"] + county["n_tier_normalize_only"]
                + county["n_tier_topological_only"] + county["n_tier_vertex_jitter"]
                + county["n_tier_overlay"] + county["n_tier_invalid_skipped"]
                + county["n_tier_unaccounted"])
    assert tier_sum == county["n_matched"]
    assert county["tier_conservation_gap"] == 0
    # all four county features matched: three codes plus one composite-key placeholder
    assert county["n_matched"] == 4
    # at least one jitter pair and one real change were detected
    assert county["n_tier_vertex_jitter"] >= 1
    assert county["n_tier_overlay"] >= 1
    # partition is conserved
    pm = pd.read_csv(out / "partition_membership_audit.csv")
    assert bool(pm["conserved"].all())
    # outputs needed by S8-S11 exist
    for name in ("overall_summary.csv", "partition_membership_audit.csv",
                 "no_adjustment_denominator_pooled.csv", "above_tolerance_anomalies.csv"):
        assert (out / name).is_file()
