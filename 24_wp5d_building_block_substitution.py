# -*- coding: utf-8 -*-
"""WP5d(ii): building-block substitution robustness.

Two independent building-block sources overlap in the CTAmap reconstruction:
  - township boundaries, reference year 2020 (43,206 features, 12-digit codes)
  - village boundaries, reference year ~2021 (640,597 features, 12-digit codes)
Both carry the 12-digit statistical code whose first six digits are the county
code, so we can aggregate each source to the county level and compare the county
geometry produced from the township blocks against the county geometry produced
from the village blocks.

Metrics (per county, for all counties present in both aggregations):
  - mean boundary displacement of the township-derived county boundary relative
    to the village-derived county boundary
  - symmetric-difference area ratio
  - IoU
This quantifies how much the choice of building-block source changes the
reconstructed county boundary at the same administrative state.
"""
import glob, os, csv, statistics, fiona
from collections import defaultdict
from shapely.geometry import shape
from shapely.ops import unary_union

TOWNSHIP = r"Z:\Mywork\论文\CTAmap\对比数据\参考数据\全国乡镇边界2020sinanditu\全国乡镇边界2020.shp"
VILLAGE_ROOT = r"Z:\Mywork\论文\CTAmap\对比数据\参考数据\2021年全国村界数据"
OUT = r"Z:\Mywork\论文\CTAmap\CTAmap\CTAmapV2.0_2026.05.16\修复输出_20260817_DOCREF\wp5d_building_block_substitution.csv"


def agg_county(path, code_field="area_code", field_prefix=""):
    d = defaultdict(list)
    with fiona.open(path) as src:
        for f in src:
            ad = str(f["properties"].get(code_field) or "")
            if len(ad) >= 6:
                d[ad[:6]].append(shape(f["geometry"]))
    out = {}
    for c, geoms in d.items():
        try:
            out[c] = unary_union(geoms)
        except Exception:
            continue
    return out


def agg_village():
    d = defaultdict(list)
    for g in glob.glob(os.path.join(VILLAGE_ROOT, "**", "*.gdb"), recursive=True):
        try:
            with fiona.open(g) as src:
                for f in src:
                    ad = str(f["properties"].get("adcode") or "")
                    if len(ad) >= 6:
                        d[ad[:6]].append(shape(f["geometry"]))
        except Exception:
            continue
    out = {}
    for c, geoms in d.items():
        try:
            out[c] = unary_union(geoms)
        except Exception:
            continue
    return out


def measure(a, b):
    """Metrics comparing polygon a (township-derived) to b (village-derived)."""
    if a.is_empty or b.is_empty:
        return None
    inter = a.intersection(b)
    sym = a.symmetric_difference(b)
    iou = inter.area / a.union(b).area if a.union(b).area > 0 else 0
    sym_ratio = sym.area / b.area if b.area > 0 else float("nan")
    # mean boundary displacement: sample vertices of b's boundary -> distance to a
    from shapely.geometry import Point
    b_bound = b.boundary
    verts = []
    polys = b.geoms if hasattr(b, "geoms") else [b]
    for p in polys:
        verts.extend(p.exterior.coords)
    step = max(1, len(verts) // 200)
    ds = []
    for v in verts[::step]:
        try:
            ds.append(Point(v).distance(a.boundary))
        except Exception:
            continue
    if not ds:
        return None
    ds.sort()
    return {
        "mean_displacement_m": statistics.mean(ds) * 110540,
        "hausdorff95_m": ds[int(0.95 * len(ds))] * 110540,
        "sym_diff_ratio": sym_ratio,
        "iou": iou,
    }


def main():
    tw = agg_county(TOWNSHIP)
    print("township-derived counties:", len(tw))
    vl = agg_village()
    print("village-derived counties:", len(vl))
    common = set(tw) & set(vl)
    print("common counties:", len(common))

    rows = []
    for c in common:
        m = measure(tw[c], vl[c])
        if m is None:
            continue
        m.update({"code": c})
        rows.append(m)

    with open(OUT, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=["code", "mean_displacement_m",
                                           "hausdorff95_m", "sym_diff_ratio", "iou"])
        w.writeheader()
        w.writerows(rows)

    def q(key, p):
        vals = sorted(r[key] for r in rows)
        return vals[min(len(vals) - 1, int(p * len(vals)))]

    print(f"\n=== building-block substitution (n={len(rows)}) ===")
    print(f"  mean displacement (m): median {q('mean_displacement_m',.5):.0f}  "
          f"p75 {q('mean_displacement_m',.75):.0f}  p95 {q('mean_displacement_m',.95):.0f}")
    print(f"  Hausdorff95 (m):       median {q('hausdorff95_m',.5):.0f}  "
          f"p95 {q('hausdorff95_m',.95):.0f}")
    print(f"  symmetric diff (%):    median {q('sym_diff_ratio',.5)*100:.2f}  "
          f"p95 {q('sym_diff_ratio',.95)*100:.2f}")
    print(f"  IoU:                   median {q('iou',.5):.4f}  "
          f"p95 {q('iou',.95):.4f}")
    print("saved", OUT)


if __name__ == "__main__":
    main()
