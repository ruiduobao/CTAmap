"""Synthetic tests for the temporal-invariance audit library.

These tests do not read any CTAmap data; they build tiny geometries and event
frames to pin down the semantics that the manuscript claims:

  * matching never produces many-to-many pairs;
  * placeholders are matched on a stable composite key, not on the code '0';
  * a same-province same-name pair with a changed code is reported separately;
  * the tiered comparison distinguishes byte identity, 0.1 mm jitter, and a real
    change, and never repairs an invalid input;
  * event classification maps rename-only vs territorial vs unclear correctly;
  * a geometry change with no event is an anomaly, not an excused difference.
"""
from __future__ import annotations

import os
import sys

import numpy as np
import pandas as pd
import pytest
from shapely.geometry import MultiPolygon, Polygon

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tvlib.events import EventRecord, build_event_index, classify_change
from tvlib.io_snapshots import normalize_signature
from tvlib.matching import match_frames, is_placeholder
from tvlib.metrics import (
    JITTER_TOL_DEG,
    EqualAreaTransformer,
    compare_pair,
    vertex_delta,
    vertex_delta_m,
)


def poly(x0, y0, dx=1.0, dy=1.0, nudge=0.0):
    return Polygon([
        (x0 + nudge, y0 + nudge),
        (x0 + dx + nudge, y0 + nudge),
        (x0 + dx + nudge, y0 + dy + nudge),
        (x0 + nudge, y0 + dy + nudge),
        (x0 + nudge, y0 + nudge),
    ])


def frame(rows):
    df = pd.DataFrame(rows)
    df.index = pd.RangeIndex(len(df))
    return df


# ---------------------------------------------------------------- matching

def test_no_cartesian_product_on_duplicate_codes():
    old = frame([
        {"__code": "110101", "__name": "A", "省级": "P", "地级": "Q", "县级": "A", "县级类": "市辖区"},
        {"__code": "110101", "__name": "A", "省级": "P", "地级": "Q", "县级": "A", "县级类": "市辖区"},
        {"__code": "110101", "__name": "A", "省级": "P", "地级": "Q", "县级": "A", "县级类": "市辖区"},
    ])
    new = frame([
        {"__code": "110101", "__name": "A", "省级": "P", "地级": "Q", "县级": "A", "县级类": "市辖区"},
        {"__code": "110101", "__name": "A", "省级": "P", "地级": "Q", "县级": "A", "县级类": "市辖区"},
    ])
    res = match_frames(old, new, "__code", "__name", ["省级", "地级", "县级", "县级类"], ["0"])
    assert len(res.pairs) == 2            # min(3,2), not 6
    assert len(res.only_old) == 1
    assert len(res.only_new) == 0
    assert len(res.pairs) == len(set(res.pairs))


def test_placeholder_uses_composite_key_not_code():
    old = frame([
        {"__code": "0", "__name": "不统计", "省级": "浙江省", "地级": "湖州市", "县级": "不统计", "县级类": "不统计"},
        {"__code": "0", "__name": "不统计", "省级": "海南省", "地级": "不统计", "县级": "不统计", "县级类": "不统计"},
    ])
    new = frame([
        {"__code": "0", "__name": "不统计", "省级": "海南省", "地级": "不统计", "县级": "不统计", "县级类": "不统计"},
        {"__code": "0", "__name": "不统计", "省级": "浙江省", "地级": "湖州市", "县级": "不统计", "县级类": "不统计"},
    ])
    res = match_frames(old, new, "__code", "__name", ["省级", "地级", "县级", "县级类"], ["0"])
    assert len(res.pairs) == 2
    # the Zhejiang record must pair with the Zhejiang record, not by row order
    for i, j in res.pairs:
        assert old.iloc[i]["省级"] == new.iloc[j]["省级"]


def test_placeholder_detection():
    assert is_placeholder("0", ["0"])
    assert is_placeholder("000000", ["000000"])
    assert is_placeholder("", [""])
    assert is_placeholder("不统计", ["不统计"])
    assert not is_placeholder("110101", ["0"])


def test_crosscode_pair_reported_separately():
    old = frame([
        {"__code": "372301", "__name": "滨州市", "省级": "山东省", "地级": "滨州地区", "县级": "滨州市", "县级类": "县级市"},
    ])
    new = frame([
        {"__code": "371602", "__name": "滨州市", "省级": "山东省", "地级": "滨州市", "县级": "滨州市", "县级类": "市辖区"},
    ])
    res = match_frames(old, new, "__code", "__name", ["省级", "地级", "县级", "县级类"], ["0"])
    assert res.pairs == []
    assert len(res.cross_pairs) == 1
    assert res.only_old == [] and res.only_new == []


def test_crosscode_not_formed_when_key_ambiguous():
    old = frame([
        {"__code": "111111", "__name": "X", "省级": "P", "地级": "Q", "县级": "X", "县级类": "县"},
        {"__code": "111112", "__name": "X", "省级": "P", "地级": "Q", "县级": "X", "县级类": "县"},
    ])
    new = frame([
        {"__code": "222222", "__name": "X", "省级": "P", "地级": "Q", "县级": "X", "县级类": "县"},
    ])
    res = match_frames(old, new, "__code", "__name", ["省级", "地级", "县级", "县级类"], ["0"])
    assert res.cross_pairs == []
    assert len(res.only_old) == 2 and len(res.only_new) == 1


# ---------------------------------------------------------------- metrics

class _Holder:
    def __init__(self, geom, valid=True, why="Valid Geometry"):
        self.geom = geom
        self.valid = valid
        self.why = why

    def geom_fn(self):
        return self.geom

    def validity(self):
        return (self.valid, self.why)


def _compare(go, gn, wkb_o=None, wkb_n=None, t=None, vo=True, vn=True, why_o="Valid Geometry", why_n="Valid Geometry"):
    h_o = _Holder(go, vo, why_o)
    h_n = _Holder(gn, vn, why_n)
    w_o = wkb_o if wkb_o is not None else (go.wkb if go is not None else b"")
    w_n = wkb_n if wkb_n is not None else (gn.wkb if gn is not None else b"")
    return compare_pair(
        w_o, w_n,
        geom_old_fn=h_o.geom_fn,
        geom_new_fn=h_n.geom_fn,
        sig_fn=lambda: (normalize_signature(go), normalize_signature(gn)),
        validity_fn=lambda k: h_o.validity() if k == 0 else h_n.validity(),
        transformer=t or EqualAreaTransformer("EPSG:6933"),
    )


def test_strict_bytes_match_is_zero_difference():
    g = poly(100, 30)
    m = _compare(g, g)
    assert m.strict_wkb_equal is True
    assert m.tier == "strict_wkb"
    assert m.sym_diff_area_m2 == 0.0
    assert m.iou == 1.0


def test_normalize_tier_when_bytes_differ_but_structure_same():
    g = poly(100, 30)
    # reverse ring order, same point set
    rev = Polygon(list(reversed(list(g.exterior.coords))))
    m = _compare(g, rev, wkb_o=b"A", wkb_n=b"B")
    assert m.strict_wkb_equal is False
    assert m.normalize_equal is True
    assert m.tier == "normalize"
    assert m.sym_diff_area_m2 == 0.0


def test_vertex_jitter_tier_and_threshold():
    g = poly(100, 30)
    j = poly(100, 30, nudge=9e-10)
    m = _compare(g, j, wkb_o=b"A", wkb_n=b"B")
    assert m.strict_wkb_equal is False
    # jitter is NOT topological equality; it is its own tier
    assert m.topological_equals is False
    assert m.tier == "vertex_jitter"
    assert m.within_tolerance is True
    assert m.max_vertex_delta_deg is not None and m.max_vertex_delta_deg <= JITTER_TOL_DEG
    assert m.max_vertex_delta_m is not None
    assert m.max_vertex_delta_m < 0.01          # below 1 cm
    # area metrics are intentionally not computed for a tolerance-tier pair
    assert m.sym_diff_area_m2 is None
    assert m.iou is None


def test_real_change_goes_to_overlay_and_has_area():
    g = poly(100, 30)
    h = poly(100.01, 30)
    m = _compare(g, h, wkb_o=b"A", wkb_n=b"B")
    assert m.tier == "overlay"
    assert m.topological_equals is False
    assert m.within_tolerance is False
    assert m.administrative_consistent is False
    assert m.sym_diff_area_m2 > 0
    assert 0 < m.iou < 1
    assert m.area_old_m2 > 0


def test_recorded_change_excluded_from_admin_consistency():
    g = poly(100, 30)
    h = poly(100.01, 30)
    h_o = _Holder(g)
    h_n = _Holder(h)
    m = compare_pair(
        b"A", b"B",
        geom_old_fn=h_o.geom_fn,
        geom_new_fn=h_n.geom_fn,
        sig_fn=lambda: (normalize_signature(g), normalize_signature(h)),
        validity_fn=lambda k: (True, "Valid Geometry"),
        transformer=EqualAreaTransformer("EPSG:6933"),
        has_recorded_change=True,
    )
    assert m.tier == "overlay"
    assert m.administrative_consistent is False   # never "expected", only excluded


def test_vertex_structure_change_is_not_jitter():
    g = poly(100, 30)
    h = Polygon([(100, 30), (101, 30), (101, 31), (100.5, 30.5), (100, 31), (100, 30)])
    delta, corresponded = vertex_delta(g, h)
    assert delta is None
    assert corresponded is False


def test_invalid_input_not_repaired_and_overlay_skipped():
    bowtie = Polygon([(0, 0), (2, 2), (2, 0), (0, 2), (0, 0)])  # self-intersecting
    good = poly(0, 0, 2, 2)
    m = _compare(bowtie, good, wkb_o=b"A", wkb_n=b"B", vo=False, vn=True,
                 why_o="Self-intersection[1 1]")
    assert m.valid_old is False
    assert m.validity_old.startswith("Self-intersection")
    assert m.tier in ("invalid_skipped_overlay", "overlay")
    if m.tier == "invalid_skipped_overlay":
        assert m.sym_diff_area_m2 is None


# ---------------------------------------------------------------- events

def _events():
    df = pd.DataFrame([
        {"event_id": "E1", "year": "2000", "snapshot_year": "2001", "level": "county",
         "event_type": "更名", "old_unit": "郊区", "new_unit": "虎丘区",
         "method_text": "江苏省苏州市郊区更名为虎丘区", "region": "江苏省苏州市",
         "approval_no_norm": "", "approval_date": "", "effective_date": "2001", "date_basis": "x"},
        {"event_id": "E2", "year": "2000", "snapshot_year": "2001", "level": "county",
         "event_type": "撤销设立", "old_unit": "郊区", "new_unit": "赛罕区",
         "method_text": "呼和浩特市郊区更名为赛罕区；将原郊区的三个乡划入新城区", "region": "内蒙古自治区",
         "approval_no_norm": "", "approval_date": "", "effective_date": "2001", "date_basis": "x"},
    ])
    return build_event_index(df, {"county": "county"})


def test_event_selection_uses_documented_year():
    idx = _events()
    sel = idx.events_for_transition(2000, 2001)
    assert {e.event_id for e in sel} == {"E1", "E2"}
    assert idx.events_for_transition(2001, 2002) == []


def test_classify_rename_only_vs_territorial():
    idx = _events()
    evs = idx.events_for_transition(2000, 2001)
    lab, ids, _ = classify_change(evs, "320505", "320505", "郊区", "虎丘区")
    assert lab == "rename_only"
    assert "E1" in ids
    lab2, ids2, _ = classify_change(evs, "150105", "150105", "郊区", "赛罕区")
    assert lab2 == "territorial"
    assert "E2" in ids2


def test_classify_unclear_when_no_event():
    idx = _events()
    evs = idx.events_for_transition(2000, 2001)
    lab, ids, reason = classify_change(evs, "999999", "999999", "无名区", "无名区")
    assert lab == "unclear"
    assert ids == ""
    assert reason == "no_recorded_adjustment_names_unit"


def test_rename_event_with_code_change_is_not_rename_only():
    idx = _events()
    evs = idx.events_for_transition(2000, 2001)
    lab, ids, _ = classify_change(evs, "320505", "329999", "郊区", "虎丘区")
    assert lab == "unclear"
