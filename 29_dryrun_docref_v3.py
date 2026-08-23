# -*- coding: utf-8 -*-
"""Full dry-run of v3 matching over all 81 layers. Reports coverage, multi-ref
features, overflow, and samples of multi-ref features to spot false positives."""
import sys, os, csv, glob
import shapefile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from collections import Counter, defaultdict
from docref_match_v3 import candidates_v3

CT_ROOT = r"Z:\Mywork\论文\CTAmap\CTAmap\CTAmapV2.0_2026.05.16\修复输出_20260817_DOCREF"
EVENTS = os.path.join(CT_ROOT, "change_events_v2.csv")
v2 = list(csv.DictReader(open(EVENTS, encoding="utf-8-sig")))

total_doc = 0
multi = 0
overflow = 0
samples = []
per_lv = Counter()
ambiguous = []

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
            res = candidates_v3(d, y, v2)
            refs = []
            ev_ids = []
            for score, e, why in res:
                ref = e.get("approval_no_norm") or e.get("approval_no_raw")
                if not ref:
                    continue
                if ref not in refs:
                    refs.append(ref)
                ev_ids.append((e["event_id"], why))
            if refs:
                total_doc += 1
                per_lv[lv] += 1
                if len(refs) > 1:
                    multi += 1
                packed = []
                for ref in refs:
                    cand = ";".join(packed + [ref])
                    if len(cand.encode("utf-8")) <= 254:
                        packed.append(ref)
                    else:
                        overflow += 1
                # record features with >=3 distinct doc refs (potential ambiguity)
                if len(refs) >= 3 and len(samples) < 15:
                    nm = d.get("地名") or d.get("省")
                    samples.append((y, lv, nm, refs, ev_ids))

print("features with DOC_REF:", total_doc)
print("by level:", dict(per_lv))
print("multi-ref features:", multi)
print("overflowing refs:", overflow)
print("\nsamples with >=3 distinct refs:")
for s in samples:
    print("  ", s)
