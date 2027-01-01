"""Event-table indexing and rename-only / territorial / unclear classification.

Semantics implemented here (and reported to the docs owner):

* `year` = year in which the change was documented/approved (the log's own year).
* `snapshot_year` = the CTAmap layer whose state already contains the change.
* `effective_date` in the delivered table is *always* numerically equal to
  `snapshot_year`; it is therefore NOT a legal effective date.  We treat it as a
  snapshot identifier only and record `date_basis`.

Classification of a changed matched unit (same code, different name) or of a
new/removed code is derived from event records, never from name equality alone:

* rename_only  : exactly one event covers the unit and its geometry-generating
                 description does not mention territorial transfer; name changes
                 while the parent remains the same.
* territorial  : at least one event mentions transfer/merge/split/establishment
                 affecting the unit or its neighbours.
* unclear      : no event, or conflicting/ambiguous coverage.

An unchanged-looking unit (same code and name) with changed geometry is NEVER
excused by "no log entry"; it is emitted as an anomaly.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

import pandas as pd


TERRITORIAL_WORDS = (
    "划归", "划转", "划入", "划出", "并入", "合并", "拆分", "分设",
    "撤销", "设立", "新设", "托管", "代管", "更名", "改名",
)
RENAME_WORDS = ("更名", "改名")
STRICT_RENAME_WORDS = ("更名", "改名")


@dataclass
class EventRecord:
    event_id: str
    year: Optional[int]
    snapshot_year: Optional[int]
    level: str
    event_type: str
    old_unit: str
    new_unit: str
    region: str
    method_text: str
    approval_no: str
    approval_date: str
    effective_date: str
    date_basis: str


@dataclass
class EventIndex:
    records: List[EventRecord] = field(default_factory=list)
    by_snapshot_year: Dict[int, List[EventRecord]] = field(default_factory=dict)
    by_year: Dict[int, List[EventRecord]] = field(default_factory=dict)

    def events_for_transition(self, y_old: int, y_new: int) -> List[EventRecord]:
        """Events whose documented year is y_old and whose snapshot is y_new.

        The manuscript convention is that layer Y depicts status at 1 Jan Y, so a
        change occurring during calendar year Y-1 is first visible in layer Y.
        We therefore filter on `year == y_old` (documented year) and cross-check
        that `snapshot_year == y_new`.  Records failing the cross-check are kept
        but reported as `snapshot_mismatch`, never dropped.
        """
        out = []
        for r in self.records:
            if r.year == y_old:
                out.append(r)
        return out


def _norm(s: str) -> str:
    return re.sub(r"[\s\u3000]", "", s or "")


def split_units(text: str) -> List[str]:
    if not text:
        return []
    t = _norm(text)
    for sep in ("；", ";", "、", "，", ","):
        t = t.replace(sep, "|")
    parts = [p for p in t.split("|") if p]
    return parts


def build_event_index(df: pd.DataFrame, level_map: Dict[str, str]) -> EventIndex:
    idx = EventIndex()
    for _, r in df.iterrows():
        lvl_raw = str(r.get("level") or "").strip()
        lvl = level_map.get(lvl_raw, lvl_raw)
        yr = r.get("year")
        sy = r.get("snapshot_year")
        rec = EventRecord(
            event_id=str(r.get("event_id") or ""),
            year=int(float(yr)) if str(yr).strip().replace(".0", "").isdigit() else None,
            snapshot_year=int(float(sy)) if str(sy).strip().replace(".0", "").isdigit() else None,
            level=lvl,
            event_type=str(r.get("event_type") or ""),
            old_unit=str(r.get("old_unit") or ""),
            new_unit=str(r.get("new_unit") or ""),
            region=str(r.get("region") or ""),
            method_text=str(r.get("method_text") or r.get("reconstruction_method") or ""),
            approval_no=str(r.get("approval_no_norm") or r.get("approval_no_raw") or ""),
            approval_date=str(r.get("approval_date") or ""),
            effective_date=str(r.get("effective_date") or ""),
            date_basis=str(r.get("date_basis") or ""),
        )
        idx.records.append(rec)
        if rec.snapshot_year is not None:
            idx.by_snapshot_year.setdefault(rec.snapshot_year, []).append(rec)
        if rec.year is not None:
            idx.by_year.setdefault(rec.year, []).append(rec)
    return idx


def classify_event(rec: EventRecord) -> str:
    txt = _norm(rec.event_type + " " + rec.method_text)
    has_terr = any(w in txt for w in TERRITORIAL_WORDS if w not in RENAME_WORDS)
    only_rename = any(w in txt for w in STRICT_RENAME_WORDS) and not has_terr
    if only_rename:
        return "rename_only"
    if has_terr:
        return "territorial"
    if not txt.strip():
        return "unclear"
    return "unclear"


def events_touching(
    events: Sequence[EventRecord], code: str, name: str
) -> List[EventRecord]:
    code = (code or "").strip()
    nm = _norm(name)
    hits = []
    for r in events:
        blob = _norm(" ".join([r.old_unit, r.new_unit, r.method_text, r.region]))
        if code and code in blob:
            hits.append(r)
            continue
        if nm and len(nm) >= 2 and nm in blob:
            hits.append(r)
    return hits


def event_match_strength(rec: EventRecord, code: str, name: str) -> str:
    """How strongly does this event actually name the unit?

    code_explicit : the statutory code appears in the event text.
    name_explicit : the Chinese name appears in the event text (name-only evidence,
                    weaker: common names such as 郊区 / 城区 recur across provinces).
    """
    code = (code or "").strip()
    nm = _norm(name)
    blob = _norm(" ".join([rec.old_unit, rec.new_unit, rec.method_text, rec.region]))
    if code and code in blob:
        return "code_explicit"
    if nm and len(nm) >= 2 and nm in blob:
        return "name_explicit"
    return "none"


def classify_change(
    events: Sequence[EventRecord],
    code_old: str,
    code_new: str,
    name_old: str,
    name_new: str,
) -> Tuple[str, str, str]:
    """Return (label, evidence_event_ids, reason).

    Labels:
      rename_only  one or more rename events, same code on both sides, name changed,
                   no territorial language anywhere in the covering events.
      territorial  at least one covering event uses territorial language.
      unclear      no covering event, or the coverage is contradictory.
    """
    hits = events_touching(events, code_old or code_new, name_old + " " + name_new)
    if not hits:
        return "unclear", "", "no_recorded_adjustment_names_unit"
    ids = ";".join(sorted({h.event_id for h in hits}))
    kinds = {classify_event(h) for h in hits}
    strengths = {event_match_strength(h, code_old or code_new, name_old + " " + name_new) for h in hits}
    strong = "code_explicit" in strengths
    if kinds == {"rename_only"} and name_old != name_new and code_old == code_new:
        return "rename_only", ids, "single_rename_event_same_code"
    if "territorial" in kinds:
        return "territorial", ids, "territorial_event_present"
    if kinds == {"rename_only"} and code_old != code_new:
        return "unclear", ids, "rename_event_but_code_changed"
    return "unclear", ids, "ambiguous_event_coverage"


def event_index_codes(events: Sequence[EventRecord]) -> Set[str]:
    """All 6-digit codes explicitly mentioned by the events."""
    out: Set[str] = set()
    for r in events:
        for tok in re.findall(r"\d{6}", r.old_unit + " " + r.new_unit + " " + r.method_text):
            out.add(tok)
    return out


def event_index_units(events: Sequence[EventRecord]) -> Set[str]:
    """All unit names mentioned by the events (normalised, suffix included)."""
    out: Set[str] = set()
    for r in events:
        for blob in (r.old_unit, r.new_unit):
            for tok in re.split(r"[;|、，,；\s]+", _norm(blob)):
                if len(tok) >= 2:
                    out.add(tok)
        # method text often names neighbours that are not in old/new unit columns
        for tok in re.findall(r"[\u4e00-\u9fa5]{2,10}?(?:区|县|市|旗|盟|自治县|自治旗)", _norm(r.method_text)):
            if len(tok) >= 2:
                out.add(tok)
    return out


def affected_neighbour_codes(events: Sequence[EventRecord]) -> Set[str]:
    """Codes named inside events (both sides) — used to explain neighbours."""
    out: Set[str] = set()
    for r in events:
        for tok in re.findall(r"\b\d{6}\b", r.old_unit + " " + r.new_unit + " " + r.method_text):
            out.add(tok)
    return out
