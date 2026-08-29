# -*- coding: utf-8 -*-
"""WP5c: Geometric accuracy assessment of CTAmap against the official standard
administrative map (GS (2024) 0650, Tianditu/NGCC, released 2024-05 and 2025-09).

The standard map is an independent, government-reviewed vector product in EPSG:4326
with unique 6-digit county codes (the 'gb' field stores '156'+code). We compare it
county-by-county with the CTAmap snapshot of the same administrative state
(2024-05 edition <-> CTAmap 2024 slice; 2025-09 edition <-> CTAmap 2025 slice),
excluding counties whose boundaries changed in the preceding year(s) (from
change_events_v2.csv), because those legitimately differ.

Metrics per county (computed on equal-area-ish degree coordinates, reported in m
and %):
  - mean boundary displacement (mean distance of CTAmap boundary vertices to the
    reference boundary)
  - Hausdorff distance (95th percentile used to limit outlier sensitivity)
  - symmetric difference area / CTAmap area (%)
  - intersection-over-union (IoU)
  - relative area error ((A_ct - A_ref) / A_ref)
Plus an overall summary by region (east/central/west) and by terrain proxy.
"""
import csv, glob, math, os, statistics, json
import fiona
from shapely.geometry import shape
from shapely.ops import unary_union
from shapely import affinity

CT_ROOT = r"Z:\Mywork\论文\CTAmap\CTAmap\CTAmapV2.0_2026.05.16\修复输出_20260817_DOCREF"
STD_2024 = r"Z:\Mywork\论文\CTAmap\对比数据\参考数据\中国标准地图\中国标准行政区划数据GS（2024）0650号_2024年5月版\中国标准行政区划数据GS（2024）0650号_2024年5月版\shp格式\中国_县.shp"
STD_2025 = r"Z:\Mywork\论文\CTAmap\对比数据\参考数据\中国标准地图\中国标准行政区划数据GS（2024）0650号_2025年9月版\中国标准行政区划数据GS（2024）0650号_2025年9月版\shp数据\中国_县.shp"
EVENTS = os.path.join(CT_ROOT, "change_events_v2.csv")
OUT = os.path.join(CT_ROOT, "wp5c_standard_map_validation.csv")

# --- provinces by region (east/central/west, standard grouping) ---
EAST = set("京 津 冀 辽 沪 苏 浙 闽 鲁 粤 琼".split())
CENTRAL = set("晋 吉 黑 皖 赣 豫 鄂 湘".split())
WEST = set("蒙 桂 渝 川 黔 滇 藏 陕 甘 青 宁 新".split())

def province_of(code):
    # GB/T 2260 first two digits -> province; direct mapping not needed for
    # region assignment: use the official province code table embedded below
    return code[:2]

PROV_REGION = {}
# 11-digit style not needed; map 2-digit codes
REGION_BY_PROV = {
    "11": "east", "12": "east", "13": "east", "21": "east", "31": "east", "32": "east",
    "33": "east", "35": "east", "37": "east", "44": "east", "46": "east",
    "14": "central", "22": "central", "23": "central", "34": "central", "36": "central",
    "41": "central", "42": "central", "43": "central",
    "15": "west", "45": "west", "50": "west", "51": "west", "52": "west", "53": "west",
    "54": "west", "61": "west", "62": "west", "63": "west", "64": "west", "65": "west",
}

def load_std(path):
    d = {}
    with fiona.open(path) as src:
        for f in src:
            code = f["properties"]["gb"][3:]
            d[code] = shape(f["geometry"])
    return d

def load_ct(year):
    shp = [p for p in glob.glob(os.path.join(CT_ROOT, str(year), "县级", "*.shp"))
           if not p.endswith("_4326.shp")][0]
    d = {}
    with fiona.open(shp) as src:
        props = src.schema["properties"]
        for f in src:
            p = f["properties"]
            code = str(p["code_3"]) if "code_3" in p else str(p.get("区划码", ""))
            d[code] = shape(f["geometry"])
    return d

def changed_codes(snapshot_year):
    """County codes whose boundary changed before this snapshot (per events table).
    We return codes mentioned in events with snapshot_year <= target."""
    changed = set()
    with open(EVENTS, encoding="utf-8-sig") as fh:
        for r in csv.DictReader(fh):
            sy = r.get("snapshot_year") or r.get("year")
            if sy and int(sy) <= snapshot_year:
                for c in (r.get("old_unit") or "", r.get("new_unit") or ""):
                    for tok in c.replace("；", ";").replace("、", ";").split(";"):
                        tok = tok.strip()
                        # keep 6-digit numeric tokens
                        if tok.isdigit() and len(tok) == 6:
                            changed.add(tok)
    return changed

def boundary_vertices(geom):
    verts = []
    g = geom
    polys = g.geoms if hasattr(g, "geoms") else [g]
    for poly in polys:
        for ring in poly.exterior.coords:
            verts.append(ring)
    return verts

def metrics(ct, ref):
    """ct: CTAmap geometry, ref: standard map geometry.
    Returns dict of metrics. Areas computed on the fly (degree^2, then converted)."""
    # buffer tolerance for distance computation: use 0.02 deg (~2 km) to cap cost
    try:
        ct_buf = ct.buffer(0.0)
        ref_buf = ref.buffer(0.0)
        inter = ct_buf.intersection(ref_buf)
        sym = ct_buf.symmetric_difference(ref_buf)
        iou = inter.area / (ct_buf.union(ref_buf).area) if ct_buf.union(ref_buf).area > 0 else 0
        sym_ratio = sym.area / ct_buf.area if ct_buf.area > 0 else float("nan")
        rel_area = (ct_buf.area - ref_buf.area) / ref_buf.area if ref_buf.area > 0 else float("nan")
    except Exception:
        return None
    # boundary displacement: mean distance from each CTAmap boundary vertex to ref boundary
    ref_bound = ref_buf.boundary
    if ref_bound.is_empty:
        return None
    verts = boundary_vertices(ct_buf)
    if not verts:
        return None
    from shapely.geometry import Point
    # sample every 5th vertex for speed on large polygons
    step = max(1, len(verts) // 200)
    ds = []
    for v in verts[::step]:
        try:
            ds.append(Point(v).distance(ref_bound))
        except Exception:
            continue
    if not ds:
        return None
    ds.sort()
    mean_d = statistics.mean(ds)
    haus_d = ds[int(0.95 * len(ds))]
    return {
        "mean_displacement_deg": mean_d,
        "hausdorff95_deg": haus_d,
        "sym_diff_ratio": sym_ratio,
        "iou": iou,
        "rel_area_error": rel_area,
        "n_vertices_sampled": len(ds),
    }

def main():
    # Compare: 2024 edition vs CT2024, 2025 edition vs CT2025
    results = []
    changed24 = changed_codes(2024)
    changed25 = changed_codes(2025)
    for edition, std_path, ct_year, changed in [
        ("2024-05", STD_2024, 2024, changed24),
        ("2025-09", STD_2025, 2025, changed25),
    ]:
        std = load_std(std_path)
        ct = load_ct(ct_year)
        common = set(std) & set(ct) - changed
        # per-county metrics
        for code in common:
            c, r = ct[code], std[code]
            m = metrics(c, r)
            if m is None:
                continue
            region = REGION_BY_PROV.get(code[:2], "unknown")
            m.update({
                "edition": edition, "ct_year": ct_year, "code": code,
                "region": region,
            })
            results.append(m)
        print(f"{edition}: compared {len(common)} unchanged counties")

    # summaries
    rows_out = []
    for r in results:
        m = r["mean_displacement_deg"] * 110540  # meters (lat proxy; lon slightly less)
        rows_out.append({
            "edition": r["edition"], "ct_year": r["ct_year"], "code": r["code"],
            "region": r["region"],
            "mean_displacement_m": m,
            "hausdorff95_m": r["hausdorff95_deg"] * 110540,
            "sym_diff_ratio_pct": r["sym_diff_ratio"] * 100,
            "iou": r["iou"],
            "rel_area_error_pct": r["rel_area_error"] * 100,
            "n_vertices_sampled": r["n_vertices_sampled"],
        })
    with open(OUT, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows_out[0].keys()))
        w.writeheader()
        w.writerows(rows_out)

    # print summary stats
    for edition in ("2024-05", "2025-09"):
        sub = [r for r in rows_out if r["edition"] == edition]
        if not sub:
            continue
        def q(key, p):
            vals = sorted(r[key] for r in sub)
            return vals[min(len(vals) - 1, int(p * len(vals)))]
        print(f"\n=== {edition} (n={len(sub)}) ===")
        print(f"  mean displacement (m): median {q('mean_displacement_m',.5):.0f}  "
              f"p75 {q('mean_displacement_m',.75):.0f}  p95 {q('mean_displacement_m',.95):.0f}")
        print(f"  Hausdorff95 (m):       median {q('hausdorff95_m',.5):.0f}  "
              f"p95 {q('hausdorff95_m',.95):.0f}")
        print(f"  symmetric diff (%):    median {q('sym_diff_ratio_pct',.5):.2f}  "
              f"p95 {q('sym_diff_ratio_pct',.95):.2f}")
        print(f"  IoU:                   median {q('iou',.5):.4f}  "
              f"p95 {q('iou',.95):.4f}")
        print(f"  rel area err (%):      median {q('rel_area_error_pct',.5):.2f}  "
              f"p95 {q('rel_area_error_pct',.95):.2f}")
        # by region
        for reg in ("east", "central", "west"):
            rs = [r for r in sub if r["region"] == reg]
            if rs:
                vals = sorted(r["mean_displacement_m"] for r in rs)
                print(f"  region {reg:8s} n={len(rs):4d}  median disp {vals[len(vals)//2]:.0f} m")

if __name__ == "__main__":
    main()
