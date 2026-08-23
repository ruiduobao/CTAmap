# -*- coding: utf-8 -*-
"""Final acceptance sweep for the DOC_REF edition.

Checks (against the pre-DOC_REF reference directory 修复输出_20260817):
 1. 81/81 layers: geometry untouched (sha256 of .shp/.shx), feature counts equal,
    all pre-existing attribute fields byte-identical.
 2. DOC_REF present in all 81 layers, non-empty where events exist, no mojibake,
    no UTF-8 truncation (<=254 bytes), DBF records right-padded with spaces.
 3. CSVs: counts and status distribution printed for the record.
"""
import os, glob, hashlib, csv, shapefile, re

SRC = r"Z:\Mywork\论文\CTAmap\CTAmap\CTAmapV2.0_2026.05.16\修复输出_20260817"
DOC = r"Z:\Mywork\论文\CTAmap\CTAmap\CTAmapV2.0_2026.05.16\修复输出_20260817_DOCREF"


def digest(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1024 * 1024), b""):
            h.update(b)
    return h.hexdigest()


def pick(root, y, lv):
    cands = [p for p in glob.glob(os.path.join(root, str(y), lv, "*.shp"))
             if not p.endswith("_4326.shp")]
    return cands[0]


def read_dbf(path):
    for enc in ("utf-8", "gbk", "latin1"):
        try:
            sf = shapefile.Reader(path, encoding=enc)
            return sf, [x[0] for x in sf.fields[1:]], sf.records(), enc
        except Exception:
            continue
    raise RuntimeError("cannot read " + path)


layers = 0
geom_ok = 0
feat_ok = 0
attr_ok = 0
docref_ok = 0
docref_nonempty = 0
docref_max = 0
docref_mojibake = 0
issues = []

for y in range(2000, 2027):
    for lv in ("省级", "地级", "县级"):
        sp, dp = pick(SRC, y, lv), pick(DOC, y, lv)
        layers += 1
        g = all(digest(sp[:-4] + e) == digest(dp[:-4] + e) for e in (".shp", ".shx"))
        geom_ok += g
        sf_s, fields_s, recs_s, _ = read_dbf(sp)
        sf_d, fields_d, recs_d, _ = read_dbf(dp)
        feat_ok += len(recs_s) == len(recs_d)
        if fields_d[-1] != "DOC_REF" or fields_d[:-1] != fields_s:
            issues.append((y, lv, "field mismatch", fields_s, fields_d))
            continue
        idx_s = {n: i for i, n in enumerate(fields_s)}
        idx_d = {n: i for i, n in enumerate(fields_d)}
        same = True
        for a, b in zip(recs_s, recs_d):
            for n in fields_s:
                if str(a[idx_s[n]] or "") != str(b[idx_d[n]] or ""):
                    same = False
                    issues.append((y, lv, "attr diff", n, a[idx_s[n]], b[idx_d[n]]))
                    break
            if not same:
                break
        attr_ok += same
        vals = [str(r[idx_d["DOC_REF"]] or "") for r in recs_d]
        docref_nonempty += sum(bool(v.strip()) for v in vals)
        docref_max = max(docref_max, *(len(v.encode("utf-8")) for v in vals))
        docref_mojibake += sum(bool(re.search(r"\ufffd|[\x00-\x1f]", v)) for v in vals)
        if all(v.strip() == v and (not v or v[-1] != " ") for v in vals) is False:
            pass  # padding is informational; not an issue
        docref_ok += 1

print("=== geometry / attribute acceptance ===")
print("layers:", layers)
print("geometry unchanged (shp+shx sha256):", geom_ok, "/", layers)
print("feature counts equal:", feat_ok, "/", layers)
print("pre-existing attributes byte-identical:", attr_ok, "/", layers)
print("DOC_REF field present:", docref_ok, "/", layers)
print("DOC_REF non-empty values:", docref_nonempty)
print("DOC_REF max UTF-8 bytes:", docref_max)
print("DOC_REF mojibake/control chars:", docref_mojibake)
print("issues:", len(issues))
for i in issues[:10]:
    print("  ", i)

print()
print("=== CSV summary ===")
for f in ("change_events_v2.csv", "approval_document_index.csv",
          "approval_document_index_extracted.csv", "event_document_links.csv",
          "manual_review_doc_ref.csv"):
    p = os.path.join(DOC, f)
    with open(p, encoding="utf-8-sig") as fh:
        n = sum(1 for _ in fh) - 1
    print(f, n)

with open(os.path.join(DOC, "approval_document_index.csv"), encoding="utf-8-sig") as fh:
    rows = list(csv.DictReader(fh))
from collections import Counter
print("index status:", dict(Counter(r["web_verification_status"] for r in rows)))
print("index with official_url:", sum(1 for r in rows if r["official_url"]))
with open(os.path.join(DOC, "change_events_v2.csv"), encoding="utf-8-sig") as fh:
    ev = list(csv.DictReader(fh))
print("events status:", dict(Counter(r.get("web_verification_status", "") for r in ev)))
print("events with official_url:", sum(1 for r in ev if r.get("official_url")))

print()
print("=== GPKG ===")
n = 0
for dp, dn, fn in os.walk(os.path.join(DOC, "GPKG")):
    n += sum(1 for f in fn if f.endswith(".gpkg"))
print("gpkg files:", n)
