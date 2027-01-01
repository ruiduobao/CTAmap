"""Fast, byte-faithful GeoPackage reading for the temporal audit.

Why not geopandas/pyogrio here
------------------------------
The audit's strictness tier is "the stored WKB bytes are identical".  Reading a
layer through OGR and re-serialising the geometry can change byte order or ring
order even when nothing changed, which would create false negatives.  We therefore
read the GeoPackage container directly with sqlite3, strip the GeoPackage binary
header (which carries a bounding box that is not part of the geometry) and keep the
remaining WKB payload verbatim.

Metric tiers:
  strict      : raw WKB payload byte equality
  normalize   : same point set after deterministic ring closing / part ordering
  topological : shapely equals() on the decoded geometry
  validity    : shapely is_valid + explain_validity on the raw input (never repaired)
"""
from __future__ import annotations

import hashlib
import os
import sqlite3
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Tuple

import numpy as np
import pandas as pd
from shapely import wkb
from shapely.geometry import MultiPolygon, Polygon
from shapely.geometry.base import BaseGeometry
from shapely.validation import explain_validity

GPKG_ENVELOPE_BYTES = {0: 0, 1: 32, 2: 48, 3: 48, 4: 64}


class SnapshotError(RuntimeError):
    pass


def file_sha256(path: str, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            b = fh.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def gpkg_wkb_payload(blob: bytes) -> bytes:
    """Return the WKB payload of a GeoPackage geometry blob."""
    if blob is None:
        return b""
    if len(blob) < 8:
        raise SnapshotError("geometry blob shorter than GeoPackage header")
    if blob[0:2] != b"GP":
        raise SnapshotError("not a GeoPackage geometry blob")
    flags = blob[3]
    env = (flags >> 1) & 0x07
    if env not in GPKG_ENVELOPE_BYTES:
        raise SnapshotError(f"unsupported envelope indicator {env}")
    off = 8 + GPKG_ENVELOPE_BYTES[env]
    return blob[off:]


def normalise_code(value) -> str:
    if value is None:
        return ""
    s = str(value).strip()
    if s.endswith(".0") and s[:-2].isdigit():
        s = s[:-2]
    return s


def _canonical_ring(coords) -> tuple:
    """Ring-level canonical form used ONLY for comparison.

    The ring is closed, its duplicated closing vertex dropped, and the vertex
    sequence is rotated to start at the lexicographically smallest vertex.  The
    orientation is normalised by choosing, between the ring and its reversal, the
    lexicographically smaller sequence.  No coordinate is modified, so the point set
    is unchanged; this removes arbitrary start-point and winding differences that a
    re-serialisation may introduce.
    """
    pts = [(round(float(x), 12), round(float(y), 12)) for x, y in coords]
    if pts and pts[0] == pts[-1]:
        pts = pts[:-1]
    if not pts:
        return ()
    k = min(range(len(pts)), key=lambda i: pts[i])
    rot = pts[k:] + pts[:k]
    rev = tuple([rot[0]] + list(reversed(rot[1:])))
    fwd = tuple(rot)
    return fwd if fwd <= rev else rev


def normalize_signature(geom: Optional[BaseGeometry]) -> bytes:
    """Deterministic structural signature.

    Rings are canonicalised (start vertex and winding) and polygon parts are sorted.
    No vertex is moved, added or removed, so a signature match proves that both
    geometries consist of the same rings; a mismatch is then escalated to the
    topological and overlay tiers.
    """
    if geom is None or geom.is_empty:
        return b""
    if isinstance(geom, Polygon):
        polys = [geom]
    elif isinstance(geom, MultiPolygon):
        polys = list(geom.geoms)
    else:
        try:
            return wkb.dumps(geom, byte_order=1)
        except Exception:
            return b""
    parts = []
    for p in polys:
        if p.is_empty:
            continue
        shell = _canonical_ring(p.exterior.coords)
        holes = tuple(sorted(_canonical_ring(r.coords) for r in p.interiors))
        parts.append((shell, holes))
    parts.sort(key=lambda t: (len(t[0]), t[0][:2] if t[0] else ()))
    h = hashlib.sha256()
    for shell, holes in parts:
        h.update(repr(shell).encode("ascii"))
        h.update(b"|")
        for hole in holes:
            h.update(repr(hole).encode("ascii"))
            h.update(b";")
        h.update(b"\n")
    return h.digest()


@dataclass
class Layer:
    path: str
    table: str
    rows: pd.DataFrame           # attributes + 'fid' + '__code' + '__name' + '__wkb'
    crs_id: int
    fields: List[str]

    def __len__(self) -> int:
        return len(self.rows)

    def wkb(self, i: int) -> bytes:
        return self.rows.at[i, "__wkb"]

    def geom(self, i: int) -> Optional[BaseGeometry]:
        cache = self.rows.at[i, "__geom"] if "__geom" in self.rows.columns else None
        if cache is not None:
            return cache
        b = self.rows.at[i, "__wkb"]
        if not b:
            return None
        g = wkb.loads(b)
        if "__geom" not in self.rows.columns:
            self.rows["__geom"] = None
        self.rows.at[i, "__geom"] = g
        return g

    def validity(self, i: int) -> Tuple[Optional[bool], str]:
        g = self.geom(i)
        if g is None:
            return None, ""
        return bool(g.is_valid), explain_validity(g)


def read_layer_fast(
    path: str,
    code_field: str,
    name_field: str,
    extra_fields: Iterable[str] = (),
    fid_as_index: bool = True,
) -> Layer:
    if not os.path.isfile(path):
        raise SnapshotError(f"layer not found: {path}")
    uri = f"file:{path}?mode=ro"
    con = sqlite3.connect(uri, uri=True)
    try:
        row = con.execute(
            "SELECT table_name, srs_id FROM gpkg_geometry_columns"
        ).fetchone()
        if row is None:
            raise SnapshotError(f"no geometry column in {path}")
        table, srs_id = row[0], int(row[1])
        cols = [r[1] for r in con.execute(f'PRAGMA table_info("{table}")')]
        geom_col = None
        for c in cols:
            if c.lower() in ("geom", "geometry"):
                geom_col = c
                break
        if geom_col is None:
            raise SnapshotError("geometry column not found")
        want = []
        for c in [code_field, name_field] + list(extra_fields):
            if c in cols and c not in want:
                want.append(c)
        sel = ", ".join([f'"{c}"' for c in want])
        cur = con.execute(f'SELECT fid, "{geom_col}", {sel} FROM "{table}" ORDER BY fid')
        data = cur.fetchall()
    finally:
        con.close()

    records = []
    for r in data:
        fid = r[0]
        blob = r[1]
        payload = gpkg_wkb_payload(blob) if blob is not None else b""
        rec = {"fid": fid, "__wkb": payload}
        for k, c in enumerate(want):
            rec[c] = r[2 + k]
        records.append(rec)
    df = pd.DataFrame.from_records(records)
    if fid_as_index:
        # positional index is required by the matcher; the file fid is kept as a column
        df.index = pd.RangeIndex(len(df))
    df["__code"] = [normalise_code(v) for v in df[code_field]]
    df["__name"] = ["" if v is None else str(v).strip() for v in df[name_field]]
    return Layer(path=path, table=table, rows=df, crs_id=srs_id, fields=cols)


def fields_in_file(path: str) -> List[str]:
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        table = con.execute("SELECT table_name FROM gpkg_geometry_columns").fetchone()[0]
        return [r[1] for r in con.execute(f'PRAGMA table_info("{table}")')]
    finally:
        con.close()
