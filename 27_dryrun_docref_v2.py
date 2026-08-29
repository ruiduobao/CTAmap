# -*- coding: utf-8 -*-
"""Dry-run the redesigned DOC_REF matching over all 81 layers without writing.
Reports: per-layer match counts, number of features whose refs exceed 254 bytes,
sample of multi-event features (to spot false positives)."""
import csv, glob, os, re, sys
import shapefile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from collections import Counter, defaultdict

CT_ROOT = r"Z:\Mywork\论文\CTAmap\CTAmap\CTAmapV2.0_2026.05.16\修复输出_20260817_DOCREF"
EVENTS = os.path.join(CT_ROOT, "change_events_v2.csv")
v2 = list(csv.DictReader(open(EVENTS, encoding="utf-8-sig")))

GENERIC = {"郊区", "城区", "新区", "市辖区", "县", "市", "地区", "自治州", "盟",
           "无", "同上", "同上。"}


def clean_name(x):
    return re.sub(r"[（(].*?[)）]", "", x).strip()


def tokens_field(s):
    out = []
    for x in re.split(r"[；;、,，]|\s+", str(s or "")):
        x = clean_name(x.strip())
        if len(x) >= 2 and x not in GENERIC:
            out.append(x)
    return list(dict.fromkeys(out))


def event_text(e):
    return " ".join(str(e.get(k) or "") for k in ("old_unit", "new_unit", "region", "method_text"))


def candidates_v2(d, year):
    code = str(d.get("区划码") or d.get("code_3") or d.get("code") or "").strip()
    cur = str(d.get("地名") or d.get("省") or "").strip()
    former = str(d.get("曾用名") or "").strip()
    remark = str(d.get("备注") or "").strip()
    rmarks = {int(x) for x in re.findall(r"(?:19|20)\d{2}", remark)}
    current_ys = rmarks if rmarks else {year - 1, year}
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
        else:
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


def main():
    total_doc = 0
    total_hist = 0
    overflow = 0
    multi = 0
    per_year = Counter()
    samples = []
    for y in range(2000, 2027):
        for lv in ("省级", "地级", "县级"):
            shps = [p for p in glob.glob(os.path.join(CT_ROOT, str(y), lv, "*.shp"))
                    if not p.endswith("_4326.shp")]
            if not shps:
                continue
            sf = None
            for enc in ("utf-8", "gbk", "latin1"):
                try:
                    sf = shapefile.Reader(shps[0], encoding=enc)
                    break
                except Exception:
                    continue
            fields = [x[0] for x in sf.fields[1:]]
            recs = [dict(zip(fields, r)) for r in sf.records()]
            sf.close()
            for d in recs:
                res = candidates_v2(d, y)
                refs = []
                n_hist = 0
                for score, e, why in res:
                    ref = e.get("approval_no_norm") or e.get("approval_no_raw")
                    if not ref:
                        continue
                    if ref not in refs:
                        refs.append(ref)
                    if "history_new" in why:
                        n_hist += 1
                if refs:
                    total_doc += 1
                    total_hist += n_hist
                    if n_hist:
                        multi += 1
                    # packed length check
                    packed = []
                    for ref in refs:
                        cand = ";".join(packed + [ref])
                        if len(cand.encode("utf-8")) <= 254:
                            packed.append(ref)
                        else:
                            overflow += 1
                    per_year[y] += 1
                    if len(refs) >= 2 and len(samples) < 8:
                        name = d.get("地名") or d.get("省")
                        samples.append((y, lv, name, refs, why))
    print("features with DOC_REF:", total_doc)
    print("features with historical (beyond current-year) refs:", multi)
    print("historical refs total:", total_hist)
    print("overflowing refs:", overflow)
    print("per-year doc features (top):", per_year.most_common(5))
    print("\nmulti-ref samples:")
    for s in samples:
        print("  ", s)

if __name__ == "__main__":
    main()
