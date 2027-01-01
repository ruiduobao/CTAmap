"""Unit matching between consecutive CTAmap snapshots.

Design notes (carried into the manuscript methods):

* The matching key for a *candidate identity* is the tuple
  (snapshot layer level, statutory code, Chinese name at the same level).
  Code alone is not trusted because some 6-digit codes are recycled; name alone
  is not trusted because names repeat across provinces or are reused.
* Placeholder codes (not-counted map records such as '0', '000000',
  '不统计') never take part in code-based matching.  For such records a stable
  composite key (province name, prefecture name, county name, type) is used so
  that they are still compared, never silently dropped.
* Matching is strictly one-to-one inside a group.  A group is formed by a key
  value; if a key occurs n times on one side and m times on the other, only
  min(n, m) pairs are formed (ordered deterministically), and the surplus is
  reported.  This prevents many-to-many Cartesian products.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import pandas as pd


@dataclass
class MatchResult:
    pairs: List[Tuple[int, int]] = field(default_factory=list)
    only_old: List[int] = field(default_factory=list)
    only_new: List[int] = field(default_factory=list)
    duplicates_old: List[Tuple[str, int]] = field(default_factory=list)
    duplicates_new: List[Tuple[str, int]] = field(default_factory=list)
    key_mode: Dict[int, str] = field(default_factory=dict)  # index -> code|composite
    placeholder_old: List[int] = field(default_factory=list)
    placeholder_new: List[int] = field(default_factory=list)
    # second pass: same Chinese name, different statutory code, same province
    cross_pairs: List[Tuple[int, int]] = field(default_factory=list)
    cross_only_old: List[int] = field(default_factory=list)
    cross_only_new: List[int] = field(default_factory=list)


def _s(v) -> str:
    if v is None:
        return ""
    s = str(v).strip()
    if s.lower() in ("none", "nan"):
        return ""
    return s


def is_placeholder(code: str, placeholders: List[str]) -> bool:
    c = _s(code)
    if c in placeholders:
        return True
    if c == "":
        return True
    if set(c) <= {"0"}:
        return True
    return False


def composite_key(row: pd.Series, cols: List[str]) -> str:
    return "\x1f".join(_s(row.get(c)) for c in cols)


def _centroid_xy(geom):
    if geom is None or geom.is_empty:
        return (float("inf"), float("inf"))
    c = geom.centroid
    return (c.x, c.y)


def _assign_min_distance(a: List[int], b: List[int], old_centroids, new_centroids):
    """One-to-one assignment minimising total centroid distance (Hungarian).

    Used only inside an identical composite-key group of placeholder records where
    codes are deliberately absent.  It never produces many-to-many pairs and it is
    deterministic; a large geometry change inside such a group surfaces as an
    unmatched record instead of an arbitrary pairing.
    """
    n = min(len(a), len(b))
    if n == 0:
        return []
    if n == 1:
        return [(a[0], b[0])]
    if not old_centroids or not new_centroids:
        # No geometry available (attribute-only call): deterministic positional pairing.
        return [(a[k], b[k]) for k in range(n)]
    import numpy as np
    from scipy.optimize import linear_sum_assignment

    cost = np.zeros((len(a), len(b)), dtype=float)
    for ii, i in enumerate(a):
        xo, yo = old_centroids[i]
        for jj, j in enumerate(b):
            xn, yn = new_centroids[j]
            cost[ii, jj] = ((xo - xn) ** 2 + (yo - yn) ** 2) ** 0.5
    rows, cols = linear_sum_assignment(cost)
    order = sorted(zip(rows, cols), key=lambda rc: (rc[0], rc[1]))
    return [(a[r], b[c]) for r, c in order[:n]]


def match_frames(
    old: pd.DataFrame,
    new: pd.DataFrame,
    code_col: str,
    name_col: str,
    composite_cols: List[str],
    placeholders: List[str],
    old_geom_fn=None,
    new_geom_fn=None,
) -> MatchResult:
    res = MatchResult()
    if not old.index.equals(pd.RangeIndex(len(old))) or not new.index.equals(pd.RangeIndex(len(new))):
        raise ValueError("match_frames requires RangeIndex frames (positional identity)")
    old = old.reset_index(drop=True)
    new = new.reset_index(drop=True)

    old_centroids = {}
    new_centroids = {}
    if old_geom_fn is not None and new_geom_fn is not None:
        old_centroids = {i: _centroid_xy(old_geom_fn(i)) for i in range(len(old))}
        new_centroids = {j: _centroid_xy(new_geom_fn(j)) for j in range(len(new))}

    old_keys: Dict[str, List[int]] = {}
    new_keys: Dict[str, List[int]] = {}

    for i, row in old.iterrows():
        code = _s(row.get(code_col))
        if is_placeholder(code, placeholders):
            res.placeholder_old.append(i)
            key = "P\x1f" + composite_key(row, composite_cols)
            res.key_mode[i] = "composite"
        else:
            key = "C\x1f" + code
            res.key_mode[i] = "code"
        old_keys.setdefault(key, []).append(i)

    for j, row in new.iterrows():
        code = _s(row.get(code_col))
        if is_placeholder(code, placeholders):
            res.placeholder_new.append(j)
            key = "P\x1f" + composite_key(row, composite_cols)
            res.key_mode[j] = "composite"
        else:
            key = "C\x1f" + code
            res.key_mode[j] = "code"
        new_keys.setdefault(key, []).append(j)

    paired_old = set()
    paired_new = set()
    for key in sorted(set(old_keys) | set(new_keys)):
        a = sorted(old_keys.get(key, []))
        b = sorted(new_keys.get(key, []))
        if key.startswith("P\x1f") and len(a) > 1 and len(b) > 1:
            local = _assign_min_distance(a, b, old_centroids, new_centroids)
        else:
            n = min(len(a), len(b))
            local = [(a[k], b[k]) for k in range(n)]
        for i, j in local:
            res.pairs.append((i, j))
            paired_old.add(i)
            paired_new.add(j)
        for x in a:
            if x not in paired_old:
                res.only_old.append(x)
                if len(a) > 1:
                    res.duplicates_old.append((key, x))
        for y in b:
            if y not in paired_new:
                res.only_new.append(y)
                if len(b) > 1:
                    res.duplicates_new.append((key, y))
    res.pairs.sort()
    res.only_old.sort()
    res.only_new.sort()

    # ------------------------------------------------------------------
    # Second pass: same level, same province, same Chinese name, different code.
    # This is the "rename across codes" case required by the protocol: after the
    # 2000-2001 GB/T 2260 renumbering many counties keep their name and province but
    # receive a new 6-digit code.  Such pairs are recorded separately (cross_pairs)
    # so that they are never confused with an unchanged unit, and they are only formed
    # when the (province, name) key is unique on both sides — no many-to-many pairing.
    # ------------------------------------------------------------------
    old_left = [i for i in res.only_old if res.key_mode.get(i) == "code"]
    new_left = [j for j in res.only_new if res.key_mode.get(j) == "code"]
    prov_col = composite_cols[0] if composite_cols else None
    if prov_col and old_left and new_left:
        def pn_key(row):
            return _s(row.get(prov_col)) + "\x1f" + _s(row.get(name_col))

        old_by_key: Dict[str, List[int]] = {}
        new_by_key: Dict[str, List[int]] = {}
        for i in old_left:
            old_by_key.setdefault(pn_key(old.iloc[i]), []).append(i)
        for j in new_left:
            new_by_key.setdefault(pn_key(new.iloc[j]), []).append(j)

        used_old, used_new = set(), set()
        for key in sorted(set(old_by_key) & set(new_by_key)):
            a = old_by_key[key]
            b = new_by_key[key]
            if len(a) == 1 and len(b) == 1:
                i, j = a[0], b[0]
                res.cross_pairs.append((i, j))
                used_old.add(i)
                used_new.add(j)
                res.key_mode[i] = "province_name_crosscode"
        # Keep the cross-code pairs OUT of the ordinary matched set: a name-preserving
        # code change is an administrative renumbering, not an unchanged unit, and the
        # protocol requires it to be listed separately.
        res.only_old = sorted(i for i in res.only_old if i not in used_old)
        res.only_new = sorted(j for j in res.only_new if j not in used_new)
    res.cross_only_old = list(res.only_old)
    res.cross_only_new = list(res.only_new)
    return res
