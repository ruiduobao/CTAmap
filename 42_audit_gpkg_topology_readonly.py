# -*- coding: utf-8 -*-
"""Read-only topology audit for the Zenodo GeoPackage package."""
import csv
import glob
import hashlib
import os
import statistics
from collections import Counter

import fiona
from shapely.geometry import shape
from shapely.ops import unary_union

ROOT = r"Z:\Mywork\论文\CTAmap\SCI论文\数据\CTAmap_2026.08.20\zenodo\gpkg"
OUT_DIR = r"Z:\Mywork\论文\CTAmap\SCI论文\数据\CTAmap_2026.08.20\zenodo\tables"
REPORT = os.path.join(OUT_DIR, "gpkg_topology_audit_readonly.csv")
DETAIL = os.path.join(OUT_DIR, "gpkg_invalid_geometry_detail_readonly.csv")


def geom_hash(g):
    try:
        return hashlib.sha256(g.wkb).hexdigest()
    except Exception:
        return ""


rows = []
details = []
gpkg_files = sorted(glob.glob(os.path.join(ROOT, "*", "*", "*.gpkg")))

for path in gpkg_files:
    rel = os.path.relpath(path, ROOT).replace("\\", "/")
    parts = rel.split("/")
    year = parts[0] if len(parts) > 0 else ""
    level = parts[1] if len(parts) > 1 else ""
    layer_name = ""
    try:
        with fiona.open(path, "r") as src:
            layer_name = src.name
            crs = str(src.crs)
            schema_geom = src.schema.get("geometry", "")
            features = []
            for fid, feat in enumerate(src):
                geom_obj = None
                raw_geom = feat.get("geometry")
                if raw_geom is not None:
                    try:
                        geom_obj = shape(raw_geom)
                    except Exception as exc:
                        details.append({
                            "file": rel,
                            "fid": fid,
                            "issue": "geometry_parse_error",
                            "detail": str(exc),
                        })
                features.append((fid, geom_obj))

        n = len(features)
        empty = [(fid, g) for fid, g in features if g is None or g.is_empty]
        invalid = [(fid, g) for fid, g in features if g is not None and not g.is_valid]
        non_polygon = [
            (fid, g) for fid, g in features
            if g is not None and not g.is_empty and g.geom_type not in ("Polygon", "MultiPolygon")
        ]
        geom_types = Counter(g.geom_type if g is not None else "NULL" for _, g in features)
        hashes = [geom_hash(g) for _, g in features if g is not None and not g.is_empty]
        duplicate_count = len(hashes) - len(set(hashes))

        total_area = sum(g.area for _, g in features if g is not None and not g.is_empty)
        union_area = 0.0
        overlap_ratio = 0.0
        union_error = ""
        if features:
            try:
                valid_geoms = [g for _, g in features if g is not None and not g.is_empty]
                union_area = unary_union(valid_geoms).area if valid_geoms else 0.0
                overlap_ratio = (total_area - union_area) / total_area if total_area else 0.0
            except Exception as exc:
                union_error = str(exc)

        for fid, g in invalid:
            try:
                reason = "; ".join(g.explain_validity().split("[", 1))
            except Exception:
                reason = "invalid geometry"
            details.append({
                "file": rel,
                "fid": fid,
                "issue": "invalid_geometry",
                "detail": reason,
            })
        for fid, g in empty:
            details.append({
                "file": rel,
                "fid": fid,
                "issue": "empty_geometry",
                "detail": "NULL or empty geometry",
            })
        for fid, g in non_polygon:
            details.append({
                "file": rel,
                "fid": fid,
                "issue": "unexpected_geometry_type",
                "detail": g.geom_type,
            })

        rows.append({
            "file": rel,
            "year": year,
            "level": level,
            "layer_name": layer_name,
            "feature_count": n,
            "schema_geometry": schema_geom,
            "crs": crs,
            "geometry_types": ";".join(f"{k}:{v}" for k, v in sorted(geom_types.items())),
            "invalid_count": len(invalid),
            "empty_count": len(empty),
            "unexpected_geometry_count": len(non_polygon),
            "duplicate_geometry_count": duplicate_count,
            "total_area_degree2": total_area,
            "union_area_degree2": union_area,
            "overlap_ratio": overlap_ratio,
            "union_error": union_error,
        })
    except Exception as exc:
        rows.append({
            "file": rel,
            "year": year,
            "level": level,
            "layer_name": layer_name,
            "feature_count": "",
            "schema_geometry": "",
            "crs": "",
            "geometry_types": "",
            "invalid_count": "",
            "empty_count": "",
            "unexpected_geometry_count": "",
            "duplicate_geometry_count": "",
            "total_area_degree2": "",
            "union_area_degree2": "",
            "overlap_ratio": "",
            "union_error": f"open_or_audit_error: {exc}",
        })

os.makedirs(OUT_DIR, exist_ok=True)
with open(REPORT, "w", newline="", encoding="utf-8-sig") as f:
    writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()) if rows else ["file"])
    writer.writeheader()
    writer.writerows(rows)
with open(DETAIL, "w", newline="", encoding="utf-8-sig") as f:
    fields = ["file", "fid", "issue", "detail"]
    writer = csv.DictWriter(f, fieldnames=fields)
    writer.writeheader()
    writer.writerows(details)

print("GPKG files:", len(gpkg_files))
print("Audited layers:", len(rows))
print("Detail issues:", len(details))
print("Invalid geometries:", sum(int(r["invalid_count"] or 0) for r in rows))
print("Empty geometries:", sum(int(r["empty_count"] or 0) for r in rows))
print("Unexpected geometry types:", sum(int(r["unexpected_geometry_count"] or 0) for r in rows))
print("Duplicate geometry records:", sum(int(r["duplicate_geometry_count"] or 0) for r in rows))
print("Max abs overlap ratio:", max((abs(float(r["overlap_ratio"])) for r in rows if r["overlap_ratio"] != ""), default=0.0))
print("Report:", REPORT)
print("Detail:", DETAIL)
