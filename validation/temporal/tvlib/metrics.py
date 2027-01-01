"""Tiered geometric comparison with short-circuit evaluation.

Metrics are reported on three separate axes, which the manuscript must not conflate:

  exact           strict WKB payload bytes identical between the two snapshots.
  tolerance       structurally identical after deterministic ring canonicalisation
                  (tier normalize), or every corresponding vertex within the stated
                  tolerance (tier vertex_jitter).  The tolerance is a *test*
                  threshold chosen at 1e-7 degrees (~1.1 cm at the equator); it is
                  not derived from, and does not imply, any particular processing
                  step in the production chain.
  topological     shapely equals() on the raw decoded geometries.
  administrative  the unit was not subject to any recorded administrative change in
                  the transition and the geometry is exact, normalised or within
                  tolerance.  Units with a recorded change are excluded from this
                  axis because they are expected to differ.

Tiers, cheapest first; the comparison stops at the first tier that resolves a pair:

  tier 0  strict_wkb       WKB payload bytes identical.
  tier 1  normalize        ring-canonical structural identity (no vertex changed).
  tier 2  topological      shapely equals() on the raw decoded geometries.
  tier 3  vertex_jitter    same ring/vertex structure, max |delta| <= tolerance.
  tier 4  overlay          equal-area projection, symmetric difference, IoU,
                           Hausdorff distance.  Only for pairs surviving tiers 0-3.

Validity is always evaluated on the raw input geometry and is never repaired.
Invalid inputs are reported in their own columns; overlay metrics are left empty
rather than computed on silently fixed geometry.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import numpy as np
from pyproj import Geod, Transformer
from shapely.geometry import MultiPolygon, Polygon
from shapely.geometry.base import BaseGeometry
from shapely.ops import transform as shapely_transform

# Test threshold for "coordinate identical up to numerical noise".  1e-7 degree is
# ~1.1 cm at the equator.  Reported explicitly so a reader can re-run at another
# threshold; it is a comparison parameter, not a property of the data.
JITTER_TOL_DEG = 1e-7


@dataclass
class PairMetrics:
    strict_wkb_equal: bool
    normalize_equal: bool
    topological_equals: bool
    within_tolerance: bool
    administrative_consistent: bool
    tier: str
    max_vertex_delta_deg: Optional[float]
    max_vertex_delta_m: Optional[float]
    valid_old: Optional[bool]
    valid_new: Optional[bool]
    validity_old: str
    validity_new: str
    sym_diff_area_m2: Optional[float]
    iou: Optional[float]
    area_old_m2: Optional[float]
    area_new_m2: Optional[float]
    rel_area_change: Optional[float]
    hausdorff_m: Optional[float]
    n_vertices_old: int
    n_vertices_new: int


class EqualAreaTransformer:
    def __init__(self, equal_area_crs: str):
        self.to_area = Transformer.from_crs("EPSG:4326", equal_area_crs, always_xy=True)

    def project(self, geom: BaseGeometry) -> BaseGeometry:
        if geom is None or geom.is_empty:
            return geom
        try:
            import shapely

            return shapely.transform(geom, self._xy, interleaved=False)
        except Exception:
            return shapely_transform(self.to_area.transform, geom)

    def _xy(self, coords):
        arr = np.asarray(coords)
        if arr.size == 0:
            return arr
        nx, ny = self.to_area.transform(arr[:, 0], arr[:, 1])
        return np.column_stack([nx, ny])


def _parts(geom: Optional[BaseGeometry]):
    if geom is None or geom.is_empty:
        return []
    if isinstance(geom, Polygon):
        return [geom]
    if isinstance(geom, MultiPolygon):
        return list(geom.geoms)
    geoms = getattr(geom, "geoms", None)
    return list(geoms) if geoms else []


def count_vertices(geom: Optional[BaseGeometry]) -> int:
    n = 0
    for p in _parts(geom):
        if isinstance(p, Polygon):
            n += len(p.exterior.coords)
            for r in p.interiors:
                n += len(r.coords)
    return n


def _rings(geom: Optional[BaseGeometry]):
    out = []
    for p in _parts(geom):
        if isinstance(p, Polygon):
            out.append(np.asarray(p.exterior.coords, dtype=float))
            for r in p.interiors:
                out.append(np.asarray(r.coords, dtype=float))
    return out


def vertex_delta(geom_old: Optional[BaseGeometry], geom_new: Optional[BaseGeometry]):
    """Max coordinate difference between corresponding vertices.

    Returns (delta_deg, exact_correspondence) where exact_correspondence is False
    when the ring/vertex structure differs, in which case no vertex correspondence
    exists and the value is None.  This guard is what prevents two unrelated polygons
    of equal vertex count from being reported as a small offset.
    """
    ra = _rings(geom_old)
    rb = _rings(geom_new)
    if len(ra) != len(rb) or not ra:
        return None, False
    worst = 0.0
    for a, b in zip(ra, rb):
        if a.shape != b.shape:
            return None, False
        d = float(np.abs(a - b).max())
        if d > worst:
            worst = d
    return worst, True


_GEOD = Geod(ellps="WGS84")


def vertex_delta_m(geom_old: Optional[BaseGeometry], geom_new: Optional[BaseGeometry]) -> Optional[float]:
    """Great-circle distance in metres for the worst corresponding vertex pair."""
    ra = _rings(geom_old)
    rb = _rings(geom_new)
    if len(ra) != len(rb) or not ra:
        return None
    worst = 0.0
    for a, b in zip(ra, rb):
        if a.shape != b.shape:
            return None
        # exclude the duplicated closing vertex to halve the work
        _, _, d = _GEOD.inv(a[:, 0], a[:, 1], b[:, 0], b[:, 1])
        m = float(np.max(d))
        if m > worst:
            worst = m
    return worst


def compare_pair(
    wkb_old: bytes,
    wkb_new: bytes,
    geom_old_fn,
    geom_new_fn,
    sig_fn,
    validity_fn,
    transformer: EqualAreaTransformer,
    has_recorded_change: bool = False,
) -> PairMetrics:
    """Compare one matched pair with tiered short-circuiting.

    has_recorded_change is supplied by the caller after the event lookup, so that the
    administrative-consistency axis can exclude units whose boundary is expected to
    differ.
    """
    strict = bool(wkb_old) and wkb_old == wkb_new

    if strict:
        g_old = geom_old_fn()
        g_new = geom_new_fn()
        v_old, s_old = validity_fn(0)
        v_new, s_new = validity_fn(1)
        return PairMetrics(
            strict_wkb_equal=True,
            normalize_equal=True,
            topological_equals=True,
            within_tolerance=True,
            administrative_consistent=not has_recorded_change,
            tier="strict_wkb",
            max_vertex_delta_deg=0.0,
            max_vertex_delta_m=0.0,
            valid_old=v_old,
            valid_new=v_new,
            validity_old=s_old,
            validity_new=s_new,
            sym_diff_area_m2=0.0,
            iou=1.0,
            area_old_m2=None,
            area_new_m2=None,
            rel_area_change=0.0,
            hausdorff_m=0.0,
            n_vertices_old=count_vertices(g_old),
            n_vertices_new=count_vertices(g_new),
        )

    sig_old, sig_new = sig_fn()
    norm_eq = bool(sig_old) and sig_old == sig_new

    g_old = geom_old_fn()
    g_new = geom_new_fn()
    v_old, s_old = validity_fn(0)
    v_new, s_new = validity_fn(1)

    base = dict(
        strict_wkb_equal=False,
        normalize_equal=norm_eq,
        valid_old=v_old,
        valid_new=v_new,
        validity_old=s_old,
        validity_new=s_new,
        n_vertices_old=count_vertices(g_old),
        n_vertices_new=count_vertices(g_new),
    )

    if norm_eq:
        return PairMetrics(
            topological_equals=True,
            within_tolerance=True,
            administrative_consistent=not has_recorded_change,
            tier="normalize",
            max_vertex_delta_deg=0.0,
            max_vertex_delta_m=0.0,
            sym_diff_area_m2=0.0,
            iou=1.0,
            area_old_m2=None,
            area_new_m2=None,
            rel_area_change=0.0,
            hausdorff_m=0.0,
            **base,
        )

    try:
        topo = bool(g_old is not None and g_new is not None and g_old.equals(g_new))
    except Exception:
        topo = False

    if topo:
        return PairMetrics(
            topological_equals=True,
            within_tolerance=True,
            administrative_consistent=not has_recorded_change,
            tier="topological",
            max_vertex_delta_deg=0.0,
            max_vertex_delta_m=0.0,
            sym_diff_area_m2=0.0,
            iou=1.0,
            area_old_m2=None,
            area_new_m2=None,
            rel_area_change=0.0,
            hausdorff_m=0.0,
            **base,
        )

    delta, corresponded = vertex_delta(g_old, g_new)
    delta_m = vertex_delta_m(g_old, g_new) if corresponded else None
    if corresponded and delta is not None and delta <= JITTER_TOL_DEG:
        return PairMetrics(
            topological_equals=False,
            within_tolerance=True,
            administrative_consistent=not has_recorded_change,
            tier="vertex_jitter",
            max_vertex_delta_deg=delta,
            max_vertex_delta_m=delta_m,
            sym_diff_area_m2=None,
            iou=None,
            area_old_m2=None,
            area_new_m2=None,
            rel_area_change=None,
            hausdorff_m=None,
            **base,
        )

    if v_old and v_new and g_old is not None and g_new is not None and not g_old.is_empty and not g_new.is_empty:
        po = transformer.project(g_old)
        pn = transformer.project(g_new)
        a_old = float(po.area)
        a_new = float(pn.area)
        inter = po.intersection(pn)
        union = po.union(pn)
        sym = float(po.symmetric_difference(pn).area)
        denom = float(union.area)
        iou = float(inter.area / denom) if denom > 0 else None
        rel = float((a_new - a_old) / a_old) if a_old > 0 else None
        try:
            haus = float(po.hausdorff_distance(pn))
        except Exception:
            haus = None
        return PairMetrics(
            topological_equals=False,
            within_tolerance=False,
            administrative_consistent=False,
            tier="overlay",
            max_vertex_delta_deg=delta,
            max_vertex_delta_m=delta_m,
            sym_diff_area_m2=sym,
            iou=iou,
            area_old_m2=a_old,
            area_new_m2=a_new,
            rel_area_change=rel,
            hausdorff_m=haus,
            **base,
        )

    return PairMetrics(
        topological_equals=False,
        within_tolerance=False,
        administrative_consistent=False,
        tier="invalid_skipped_overlay",
        max_vertex_delta_deg=delta,
        max_vertex_delta_m=delta_m,
        sym_diff_area_m2=None,
        iou=None,
        area_old_m2=None,
        area_new_m2=None,
        rel_area_change=None,
        hausdorff_m=None,
        **base,
    )
