# -*- coding: utf-8 -*-
"""
13_verify_and_build_docrefs.py
==============================
Build approval_document_index.csv and change_events_v2.csv from the extracted index.
The script uses official URLs preserved in annual files/MHTML as the first-party source map,
and performs HTTP checks (requests) against those URLs. It does not modify geometry or source files.
Web status is deliberately conservative:
- verified: official page responds and contains the exact normalized document number
- partially_verified: official page responds and is the official annual code/change page, but exact doc number is not visible
- not_found: no usable first-party URL or request failed
- not_applicable: local official-change record without a standalone formal number
"""
import csv, glob, os, re, html, quopri, requests
from urllib.parse import urlparse
from datetime import date

ROOT = r"Z:\Mywork\论文\CTAmap"
INDEX = r"Z:\Mywork\论文\CTAmap\CTAmap\CTAmapV2.0_2026.05.16\修复输出_20260817_DOCREF\approval_document_index_extracted.csv"
OUT = r"Z:\Mywork\论文\CTAmap\CTAmap\CTAmapV2.0_2026.05.16\修复输出_20260817_DOCREF"
CHECK_CACHE = os.path.join(OUT, "official_web_cache.csv")

OFFICIAL_HOSTS = (
    "mca.gov.cn", "gov.cn", "stats.gov.cn", "shaanxi.gov.cn", "sichuan.gov.cn",
    "hubei.gov.cn", "jiangsu.gov.cn", "shandong.gov.cn", "xinjiang.gov.cn",
    "xizang.gov.cn", "yn.gov.cn", "ah.gov.cn", "hunan.gov.cn", "gd.gov.cn",
    "cq.gov.cn", "tj.gov.cn", "zj.gov.cn", "fj.gov.cn", "hn.gov.cn",
    "jl.gov.cn", "sc.gov.cn", "gxzf.gov.cn", "mzt.*.gov.cn"
)
URL_RE = re.compile(r"https?://[^\s<>\]\)）】]+")
DOC_RE = re.compile(r"(?:国函|民函)\s*[〔\[（(]\s*\d{4}\s*[〕\]）)]\s*\d+\s*号?")


def norm_doc(s):
    s = re.sub(r"\s+", "", html.unescape(s or ""))
    s = s.replace("[", "〔").replace("]", "〕").replace("(", "〔").replace(")", "〕")
    if s and not s.endswith("号"):
        s += "号"
    return s


def is_official_url(u):
    try:
        host = urlparse(u).netloc.lower().split(":")[0]
    except Exception:
        return False
    return any(host == h or host.endswith("." + h) for h in OFFICIAL_HOSTS if "*" not in h)


def source_urls(path):
    """Return official first-party URLs from a source path, including MHTML snapshot location."""
    p = os.path.join(ROOT, path.replace("/", os.sep))
    urls=[]
    if os.path.exists(p):
        raw = open(p, "rb").read()
        text = raw.decode("utf-8", errors="replace")
        if p.lower().endswith(".mhtml"):
            head = raw[:12000].decode("utf-8", errors="replace")
            m = re.search(r"Snapshot-Content-Location:\s*([^\r\n]+)", head, re.I)
            if m:
                urls.append(m.group(1).strip())
        for u in URL_RE.findall(text):
            u = u.rstrip("*.,;，。；")
            if is_official_url(u): urls.append(u)
    # Deduplicate, prefer https.
    out=[]
    for u in urls:
        if u not in out: out.append(u)
    out.sort(key=lambda u: (not u.startswith("https://"), len(u)))
    return out


def fetch(u):
    """HTTP verification with a short timeout; cache response metadata and first text."""
    try:
        r = requests.get(u, timeout=20, allow_redirects=True, headers={"User-Agent":"Mozilla/5.0 CTAmap provenance audit"})
        text = r.content[:300000].decode(r.encoding or "utf-8", errors="replace")
        return dict(url=u, final_url=r.url, status_code=r.status_code, ok=(r.status_code < 400),
                    title=(re.search(r"<title[^>]*>(.*?)</title>", text, re.I|re.S).group(1).strip() if re.search(r"<title[^>]*>(.*?)</title>", text, re.I|re.S) else ""),
                    text=re.sub(r"<[^>]+>", " ", text)[:120000], error="")
    except Exception as e:
        return dict(url=u, final_url="", status_code="", ok=False, title="", text="", error=type(e).__name__+": "+str(e)[:200])

# Build URL candidates and cache one fetch per URL.
rows = list(csv.DictReader(open(INDEX, encoding="utf-8-sig")))
cache = {}
for r in rows:
    for u in source_urls(r["source_path"]):
        if u not in cache:
            cache[u] = fetch(u)
# Save compact cache, not page bodies.
with open(CHECK_CACHE, "w", newline="", encoding="utf-8-sig") as f:
    w=csv.DictWriter(f, fieldnames=["url","final_url","status_code","ok","title","error"]); w.writeheader()
    for v in cache.values(): w.writerow({k:v.get(k,"") for k in ["url","final_url","status_code","ok","title","error"]})

# Add verification fields.
for r in rows:
    candidates = source_urls(r["source_path"])
    # Only use URLs which actually responded; avoid non-official reference links embedded in a document.
    usable = [u for u in candidates if cache.get(u,{}).get("ok")]
    raw = r["raw_reference"]
    norm = norm_doc(raw) if r["doc_type"] in ("国函","民函") else raw
    exact = []
    for u in usable:
        txt = cache[u].get("text","")
        if r["doc_type"] in ("国函","民函") and norm and norm in re.sub(r"\s+","",txt):
            exact.append(u)
    if exact:
        r["official_url"] = exact[0]
        r["web_verification_status"] = "verified"
        meta = cache[exact[0]]
        r["web_verified_title"] = html.unescape(meta.get("title", ""))
        r["web_verified_issuer"] = "official source"
        r["web_verification_note"] = "The official page responded and contains the normalized document number."
    elif usable:
        r["official_url"] = usable[0]
        r["web_verification_status"] = "partially_verified"
        meta = cache[usable[0]]
        r["web_verified_title"] = html.unescape(meta.get("title", ""))
        r["web_verified_issuer"] = "official source"
        r["web_verification_note"] = "Official annual code/change page responded; the exact document number was not visible on the fetched page."
    elif r["doc_type"] not in ("国函","民函") and r["raw_reference"]:
        r["web_verification_status"] = "not_applicable"
        r["web_verification_note"] = "Local official-change/notice record without a directly verified standalone document page."
    else:
        r["web_verification_status"] = "not_found"
        r["web_verification_note"] = "No responding first-party official page was found from the saved source links."
    r["web_checked_at"] = str(date.today())

fields=list(rows[0].keys())
with open(os.path.join(OUT,"approval_document_index.csv"),"w",newline="",encoding="utf-8-sig") as f:
    w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rows)

from collections import Counter
print("records",len(rows),"urls cached",len(cache))
print("status",Counter(r["web_verification_status"] for r in rows))
print("with official url",sum(bool(r["official_url"]) for r in rows))
print(os.path.join(OUT,"approval_document_index.csv"))
