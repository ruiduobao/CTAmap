# -*- coding: utf-8 -*-
"""Final DOC_REF matching (v3) with province disambiguation.

Rules:
  1. current-year window: REMARKS years if any, else {year-1, year};
     historical window: any year (only when name appears in the event's NEW units).
  2. province disambiguation: the feature's 省级 (or province name from code_1)
     must appear in the event's region field; region-less events are accepted
     only for current-year matching (they describe the same-year change).
  3. name matching: current or former name appears in the event's old/new units
     (historical: new units only).
  4. code matching: if the event text carries the feature's 6-digit code.
"""
import csv, re


def clean_name(x):
    return re.sub(r"[（(].*?[)）]", "", x).strip()


def tokens_field(s):
    out = []
    for x in re.split(r"[；;、,，]|\s+", str(s or "")):
        x = clean_name(x.strip())
        if len(x) >= 2 and x not in GENERIC:
            out.append(x)
    return list(dict.fromkeys(out))


GENERIC = {"郊区", "城区", "新区", "市辖区", "县", "市", "地区", "自治州", "盟",
           "无", "同上", "同上。"}


def event_text(e):
    return " ".join(str(e.get(k) or "") for k in ("old_unit", "new_unit", "region", "method_text"))


def candidates_v3(d, year, v2):
    code = str(d.get("区划码") or d.get("code_3") or d.get("code_2") or d.get("code") or "").strip()
    cur = str(d.get("地名") or d.get("省") or "").strip()
    former = str(d.get("曾用名") or "").strip()
    remark = str(d.get("备注") or "").strip()
    prov = str(d.get("省级") or "").strip()          # e.g. 江苏省 / 北京市
    pre = str(d.get("地级") or "").strip()           # e.g. 苏州市
    rmarks = {int(x) for x in re.findall(r"(?:19|20)\d{2}", remark)}
    current_ys = rmarks if rmarks else {year - 1, year}
    ns = [x for x in (cur, former) if x and len(x) >= 2 and x not in GENERIC]
    # province tokens for matching (take up to first 4 chars, e.g. 江苏省 / 内蒙古自治区)
    prov_tok = ""
    if prov:
        m = re.match(r"([\u4e00-\u9fff]{2,4}?)(省|市|自治区|特别行政区)", prov)
        if m:
            prov_tok = m.group(0)
    # prefecture token for disambiguation (e.g. 苏州市; for municipalities it equals province)
    pre_tok = ""
    if pre:
        m = re.match(r"([\u4e00-\u9fff]{2,4}?)(市|地区|自治州|盟|县|区)", pre)
        if m:
            pre_tok = m.group(0)
    out = []
    for e in v2:
        ey = int(e.get("year") or 0)
        if ey <= 0:
            continue
        txt = event_text(e)
        region = str(e.get("region") or "").strip()
        new_units = tokens_field(e.get("new_unit"))
        old_units = tokens_field(e.get("old_unit"))
        is_current = ey in current_ys
        # disambiguation: prefecture must be in region when the feature has a
        # distinct prefecture; otherwise (province-level features, municipalities
        # where 地级==省级) fall back to the province name. Region-less events
        # pass only for current-year matching.
        if region:
            if pre_tok and pre_tok != prov_tok:
                if not (pre_tok in region):
                    continue
            else:
                if not (prov_tok and prov_tok in region) and not (prov and prov in region):
                    continue
        else:
            if not is_current:
                continue
        score = 0
        why = []
        if is_current:
            matched = any(n in new_units or n in old_units for n in ns)
            if matched:
                score += 30
                why.append("name")
            if code and code in re.findall(r"\b\d{6}\b", txt):
                score += 100
                why.append("code")
            if any(n in remark for n in ns):
                score += 15
                why.append("remark")
            if score >= 30:
                out.append((score, e, ";".join(sorted(set(why)))))
        else:
            # historical establishment/rename: name must be among NEW units
            if any(n in new_units for n in ns):
                score += 25
                why.append("history_new")
                if code and code in re.findall(r"\b\d{6}\b", txt):
                    score += 100
                    why.append("code")
                if score >= 25:
                    out.append((score, e, ";".join(sorted(set(why)))))
    out.sort(key=lambda x: -x[0])
    return out
