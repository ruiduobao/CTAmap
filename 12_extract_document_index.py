# -*- coding: utf-8 -*-
"""Extract local administrative-document references before web verification.
Read-only with respect to source files.
"""
import csv, glob, os, re, html
from datetime import date

ROOT = r"Z:\Mywork\论文\CTAmap"
ANNUAL = os.path.join(ROOT, "CTAmap", "每年更新文档")
OFFICIAL = os.path.join(ROOT, "行政区划代码数据")
OUT = r"Z:\Mywork\论文\CTAmap\CTAmap\CTAmapV2.0_2026.05.16\修复输出_20260817_DOCREF"

# Full-width/ASCII variants: retain raw text and normalize separately.
DOCNO_RE = re.compile(r"(?P<raw>(?:国函|民函)\s*(?:[〔\[（(]\s*\d{4}\s*[〕\]）)]|\s*\d{4}\s*)\s*\d+\s*号?)")
NOTICE_RE = re.compile(r"(?P<raw>(?:[^\n。；;]{0,80}(?:人民政府|民政厅|民政局|兵团民政局|新闻发布会)[^\n。；;]{0,100}(?:公告|公布|批准|发布|召开新闻发布会公布)))")
DATE_RE = re.compile(r"(?:19|20)\d{2}\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*日")


def clean(s):
    return re.sub(r"\s+", " ", html.unescape(s or "")).strip()


def normalize_docno(raw):
    s = clean(raw)
    s = s.replace("[", "〔").replace("]", "〕").replace("(", "〔").replace(")", "〕")
    s = re.sub(r"\s*", "", s)
    s = s.replace("〔", "〔").replace("〕", "〕")
    if not s.endswith("号"):
        s += "号"
    return s


def infer_type(raw):
    if re.search(r"国函", raw):
        return "国函"
    if re.search(r"民函", raw):
        return "民函"
    if re.search(r"新闻发布会", raw):
        return "press_release"
    if re.search(r"公告", raw):
        return "announcement"
    if re.search(r"公布", raw):
        return "publication_notice"
    if re.search(r"批准", raw):
        return "approval_notice"
    return "official_change_record"


def extract_file(path, source_year, source_root):
    ext = os.path.splitext(path)[1].lower()
    try:
        raw = open(path, "r", encoding="utf-8-sig", errors="replace").read()
    except Exception:
        raw = open(path, "rb").read().decode("utf-8", errors="replace")
    # MHTML often has quoted-printable HTML. Keep text fallback and decode if useful.
    if ext == ".mhtml":
        import quopri
        decoded = quopri.decodestring(open(path, "rb").read()).decode("utf-8", errors="replace")
        raw = decoded
    lines = raw.splitlines()
    records = []
    for line_no, line in enumerate(lines, 1):
        line_clean = clean(line)
        if not line_clean:
            continue
        doc_matches = list(DOCNO_RE.finditer(line_clean))
        notice_matches = list(NOTICE_RE.finditer(line_clean))
        # Keep one record per distinct formal number on a line; for notices keep the line once.
        seen = set()
        for m in doc_matches:
            raw_ref = clean(m.group("raw"))
            norm = normalize_docno(raw_ref)
            key = ("docno", norm, line_no)
            if key in seen:
                continue
            seen.add(key)
            dates = DATE_RE.findall(line_clean)
            records.append({
                "source_year": str(source_year),
                "source_path": os.path.relpath(path, ROOT),
                "source_file": os.path.basename(path),
                "source_line": line_no,
                "source_section": "",
                "source_quote": line_clean[:2000],
                "raw_reference": raw_ref,
                "normalized_reference": norm,
                "doc_type": infer_type(raw_ref),
                "issuer": "国务院" if raw_ref.startswith("国函") else "民政部",
                "date_raw": dates[0] if dates else "",
                "official_url": "",
                "web_verification_status": "pending",
                "web_verified_title": "",
                "web_verified_issuer": "",
                "web_verified_date": "",
                "web_verification_note": "",
                "web_checked_at": "",
                "web_search_query": f"{norm} {line_clean[:80]}",
            })
        if not doc_matches and notice_matches:
            # Avoid treating generic prose as a document unless it includes a concrete date or event verb.
            if any(x in line_clean for x in ("公告", "公布", "新闻发布会公布", "批准")):
                raw_ref = clean(notice_matches[0].group("raw"))
                dates = DATE_RE.findall(line_clean)
                records.append({
                    "source_year": str(source_year),
                    "source_path": os.path.relpath(path, ROOT),
                    "source_file": os.path.basename(path),
                    "source_line": line_no,
                    "source_section": "",
                    "source_quote": line_clean[:2000],
                    "raw_reference": raw_ref,
                    "normalized_reference": raw_ref,
                    "doc_type": infer_type(raw_ref),
                    "issuer": re.search(r"(国务院|[^，,。；;]{0,40}(?:人民政府|民政厅|民政局|兵团民政局))", raw_ref).group(1) if re.search(r"(国务院|[^，,。；;]{0,40}(?:人民政府|民政厅|民政局|兵团民政局))", raw_ref) else "",
                    "date_raw": dates[0] if dates else "",
                    "official_url": "",
                    "web_verification_status": "pending",
                    "web_verified_title": "",
                    "web_verified_issuer": "",
                    "web_verified_date": "",
                    "web_verification_note": "",
                    "web_checked_at": "",
                    "web_search_query": line_clean[:160],
                })
    return records

files = []
for path in glob.glob(os.path.join(ANNUAL, "*.md")):
    m = re.search(r"(19|20)\d{2}", os.path.basename(path))
    files.append((path, int(m.group(0)) if m else ""))
for path in glob.glob(os.path.join(OFFICIAL, "**", "*"), recursive=True):
    if os.path.isfile(path) and os.path.splitext(path)[1].lower() in (".mhtml", ".md", ".csv", ".xlsx"):
        m = re.search(r"(19|20)\d{2}", os.path.basename(path))
        files.append((path, int(m.group(0)) if m else ""))

all_records = []
for path, y in files:
    all_records.extend(extract_file(path, y, ROOT))

# Deduplicate exact source occurrences, then sort.
unique = {}
for r in all_records:
    key = (r["source_path"], r["source_line"], r["normalized_reference"], r["raw_reference"])
    unique[key] = r
all_records = sorted(unique.values(), key=lambda r: (str(r["source_year"]), r["source_path"], r["source_line"]))

fields = list(all_records[0].keys()) if all_records else [
    "source_year", "source_path", "source_file", "source_line", "source_section", "source_quote",
    "raw_reference", "normalized_reference", "doc_type", "issuer", "date_raw", "official_url",
    "web_verification_status", "web_verified_title", "web_verified_issuer", "web_verified_date",
    "web_verification_note", "web_checked_at", "web_search_query"
]
out_path = os.path.join(OUT, "approval_document_index_extracted.csv")
with open(out_path, "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=fields)
    w.writeheader()
    w.writerows(all_records)
print("files scanned:", len(files))
print("records:", len(all_records))
print("formal document numbers:", sum(1 for r in all_records if r["doc_type"] in ("国函", "民函")))
print("notices/announcements:", sum(1 for r in all_records if r["doc_type"] not in ("国函", "民函")))
print(out_path)
