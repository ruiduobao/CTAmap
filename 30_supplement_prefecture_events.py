# -*- coding: utf-8 -*-
"""Supplement change_events_v2.csv with prefecture-level transitions
(地区/盟 -> 地级市) for 2000-2003, which the table-based parser missed.

These events carry no document number (2000-2003 MCA bulletins do not attach
国函/民函 numbers), so DOC_REF stays empty but the events become first-class
records with provenance (source file/line/quote), which the event table is
supposed to provide (WP4 / R5-4).
"""
import csv, os, re, html

DOCS = r"Z:\Mywork\论文\CTAmap\CTAmap\每年更新文档"
OUT = r"Z:\Mywork\论文\CTAmap\CTAmap\CTAmapV2.0_2026.05.16\修复输出_20260817_DOCREF\change_events_v2.csv"

def clean(s):
    return re.sub(r"\s+", " ", html.unescape(s or "")).strip()

# pattern: 撤销XX地区（和县级XX市/和XX县），设立地级XX市
PAT = re.compile(
    r"撤销(?P<oldpref>[^\n。；]{0,30}?地区|"
    r"[^\n。；]{0,30}?盟)[^\n。；]{0,40}?"
    r"设立地级(?P<newcity>[^\n。；]{0,15}?)市"
)

# load existing events to find max ids per year
rows = list(csv.DictReader(open(OUT, encoding="utf-8-sig")))
maxid = {}
for r in rows:
    m = re.match(r"EVT-(\d{4})-(\d{3})", r["event_id"])
    if m:
        y, n = m.group(1), int(m.group(2))
        maxid[y] = max(maxid.get(y, 0), n)

# fields to keep consistent with existing rows
KEYS = list(rows[0].keys())
new_events = []
for y in ("2000", "2001", "2002", "2003"):
    p = os.path.join(DOCS, f"{y}年初省市县行政区划数据.md")
    if not os.path.exists(p):
        continue
    lines = open(p, encoding="utf-8", errors="replace").read().split("\n")
    seen = set()
    for ln, line in enumerate(lines, 1):
        s = clean(line)
        if "撤销" not in s or "设立地级" not in s:
            continue
        m = PAT.search(s)
        if not m:
            continue
        oldpref = m.group("oldpref")
        newcity = m.group("newcity") + "市"
        key = (oldpref, newcity)
        if key in seen:
            continue
        seen.add(key)
        n = maxid.get(y, 0) + 1
        maxid[y] = n
        eid = f"EVT-{y}-{n:03d}"
        # approval date: find a date in the line
        dm = re.search(r"((?:19|20)\d{2}年)?\d{1,2}月\d{1,2}日", s)
        new_events.append({
            "event_id": eid, "year": y,
            "approval_date": dm.group(0) if dm else "",
            "event_type": "撤销设立",
            "old_unit": oldpref,
            "new_unit": newcity,
            "region": "",  # province is in the free text, not table cell
            "method_text": s[:200],
            "source": f"{y}年初省市县行政区划数据.md",
            "note": "supplemented: prefecture-level transition missed by table parser",
            "reconstruction_method": "",
            "confidence": "",
            "snapshot_year": str(min(int(y) + 1, 2026)),
            "level": "",
            "approval_no_raw": "",
            "approval_no_norm": "",
            "doc_type": "",
            "issuer": "",
            "announcement_date": dm.group(0) if dm else "",
            "effective_date": "",
            "date_basis": "documented_event_year",
            "source_path": f"CTAmap/每年更新文档/{y}年初省市县行政区划数据.md",
            "source_section": "",
            "source_row": str(ln),
            "source_quote": s[:4000],
            "official_url": "",
            "web_verification_status": "not_applicable",
            "web_verified_title": "",
            "web_verified_issuer": "",
            "web_verified_date": "",
            "web_verification_note": "2000-2003 MCA bulletins do not attach document numbers; event recorded from local change log.",
            "web_checked_at": "",
            "web_search_query": "",
        })
        print(f"  {eid} {oldpref} -> {newcity}")

print("new prefecture events:", len(new_events))
all_rows = rows + new_events
with open(OUT, "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=KEYS)
    w.writeheader()
    w.writerows(all_rows)
print("total events now:", len(all_rows))
