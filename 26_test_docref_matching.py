# -*- coding: utf-8 -*-
"""Test the redesigned candidates() matching for DOC_REF (history + current-year)."""
import csv, re

EVENTS = r"Z:\Mywork\论文\CTAmap\CTAmap\CTAmapV2.0_2026.05.16\修复输出_20260817_DOCREF\change_events_v2.csv"
v2 = list(csv.DictReader(open(EVENTS, encoding="utf-8-sig")))

GENERIC = {"郊区", "城区", "新区", "市辖区", "县", "市", "地区", "自治州", "盟",
           "无", "同上", "同上。"}
PROV_SUFFIX = ("省", "市", "自治区", "特别行政区", "兵团")


def clean_name(x):
    x = re.sub(r"[（(].*?[)）]", "", x).strip()  # strip parenthetical qualifiers
    return x


def event_text(e):
    return " ".join(str(e.get(k) or "") for k in ("old_unit", "new_unit", "region", "method_text"))


def tokens_field(s):
    out = []
    for x in re.split(r"[；;、,，]|\s+", str(s or "")):
        x = clean_name(x.strip())
        if len(x) >= 2 and x not in GENERIC:
            out.append(x)
    return list(dict.fromkeys(out))


def candidates_v2(d, year):
    """Redesigned matching.

    Returns list of (score, event, why) with:
      - current-year events (event year in {year-1, year} or REMARKS year window):
        matched by name overlap with old/new units (existing behaviour).
      - historical-establishment events (any year < year-1): matched when the
        feature's current or former name appears in the event's NEW units
        (i.e. this event created/renamed the unit). This captures e.g.
        Qujiang district (established 2004) whose 2004 approval document is
        part of its provenance.
    """
    code = str(d.get("区划码") or d.get("code_3") or d.get("code") or "").strip()
    cur = str(d.get("地名") or d.get("省") or "").strip()
    former = str(d.get("曾用名") or "").strip()
    remark = str(d.get("备注") or "").strip()
    # current-year window: REMARKS years if any, else {year-1, year}
    rmarks = {int(x) for x in re.findall(r"(?:19|20)\d{2}", remark)}
    if rmarks:
        current_ys = rmarks
    else:
        current_ys = {year - 1, year}
    ns = [x for x in (cur, former) if x and len(x) >= 2 and x not in GENERIC]
    out = []
    for e in v2:
        ey = int(e.get("year") or 0)
        if ey <= 0:
            continue
        txt = event_text(e)
        new_units = tokens_field(e.get("new_unit"))
        old_units = tokens_field(e.get("old_unit"))
        score = 0
        why = []
        is_current = ey in current_ys
        if is_current:
            # name overlap with either old or new units
            if any(n in new_units or any(n in u for u in new_units) for n in ns):
                pass
            matched = False
            for n in ns:
                if n in new_units or n in old_units:
                    matched = True
                    break
            if matched:
                score += 30
                why.append("name")
            if code and code in re.findall(r"\b\d{6}\b", txt):
                score += 100
                why.append("code")
            if any(n in remark for n in ns):
                score += 15
                why.append("remark")
        else:
            # historical: only when current/former name is among NEW units
            matched_new = any(n in new_units for n in ns)
            if matched_new:
                score += 25
                why.append("history_new")
                # code check also helps
                if code and code in re.findall(r"\b\d{6}\b", txt):
                    score += 100
                    why.append("code")
        if score >= 25:
            out.append((score, e, ";".join(sorted(set(why)))))
    out.sort(key=lambda x: -x[0])
    return out


if __name__ == "__main__":
    tests = [
        # (code, name, former, remark, year) -> expected event ids
        ("440205", "曲江区", "", "", 2020, ["EVT-2004-004"]),
        ("411103", "郾城区", "", "", 2020, ["EVT-2004-005"]),
        ("610304", "陈仓区", "", "2003年撤销宝鸡县，设立陈仓区", 2020, ["EVT-2003-006"]),
        ("410108", "惠济区", "", "2003年邙山区更名为惠济区", 2020, ["EVT-2003-012"]),
        ("640205", "惠农区", "", "2003年撤销惠农县和石嘴山区，设立惠农区", 2020, ["EVT-2003-014"]),
        ("441303", "惠阳区", "", "2003年撤销惠阳市，设立惠阳区", 2020, ["EVT-2003-005"]),
        ("440511", "金平区", "", "2003年撤销升平区，设立金平区", 2020, ["EVT-2003-004"]),
        ("320903", "盐都区", "", "2003年撤销盐都县，设立盐都区", 2020, ["EVT-2003-011"]),
    ]
    for code, name, former, remark, year, expected in tests:
        d = {"区划码": code, "地名": name, "曾用名": former, "备注": remark}
        res = candidates_v2(d, year)
        got = [r[1]["event_id"] for r in res]
        got_docs = [(r[1]["event_id"], r[1].get("approval_no_norm", "")) for r in res]
        status = "OK" if any(ev in got for ev in expected) else "MISS"
        print(f"{status} {name:6s} -> {got_docs}")
