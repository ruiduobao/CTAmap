# -*- coding: utf-8 -*-
"""Conservatively enrich events and document index with responding MCA annual change URLs."""
import csv,os,re,requests,html
from datetime import date

ROOT=r"Z:\Mywork\论文\CTAmap\CTAmap\CTAmapV2.0_2026.05.16\修复输出_20260817_DOCREF"
EV=os.path.join(ROOT,"change_events_v2.csv")
IDX=os.path.join(ROOT,"approval_document_index.csv")
LINK=os.path.join(ROOT,"event_document_links.csv")
TODAY=str(date.today())


def text(u):
    r=requests.get(u,timeout=25,headers={"User-Agent":"Mozilla/5.0 CTAmap provenance audit"})
    r.raise_for_status()
    s=r.content.decode(r.encoding or "gbk",errors="replace")
    return re.sub(r"\s+"," ",html.unescape(re.sub(r"<[^>]+>"," ",s)))

def terms(e):
    out=[]
    for k in ("old_unit","new_unit"):
        for x in re.split(r"[；;、,，]|\s+",str(e.get(k) or "")):
            x=x.strip()
            if len(x)>=2 and x not in {"同上","无","无变化"}:out.append(x)
    return list(dict.fromkeys(out))

# Official annual pages; they are event context pages, not standalone order pages.
cache={}
for y in range(1999,2024):
    u=f"http://xzqh.mca.gov.cn/description?dcpid={y}"
    try:cache[y]=(u,text(u))
    except Exception:pass

events=list(csv.DictReader(open(EV,encoding="utf-8-sig")))
by_id={}
for e in events:
    y=int(e.get("year") or 0); ts=terms(e)
    if y in cache and ts:
        u,body=cache[y]
        hits=[t for t in ts if t in body]
        if hits:
            # Standalone exact-order pages remain verified if already present; otherwise annual context is partial.
            if not e.get("official_url") or e.get("web_verification_status") in ("not_found","not_applicable",""):
                e["official_url"]=u
                e["web_verification_status"]="partially_verified"
                e["web_verified_title"]=f"中华人民共和国{y}年县级以上行政区划变更情况"
                e["web_verified_issuer"]="中华人民共和国民政部"
                e["web_verified_date"]=""
                e["web_verification_note"]="Official MCA annual change page responded and contains unit name(s): "+";".join(hits[:6])+". It is an annual event context page, not necessarily the standalone order page."
                e["web_checked_at"]=TODAY
        elif e.get("web_verification_status")=="partially_verified" and e.get("official_url")==u:
            e["official_url"]="";e["web_verification_status"]="not_found";e["web_verification_note"]="Annual MCA page responded but the event unit name was not matched."
    by_id[e["event_id"]]=e
with open(EV,"w",newline="",encoding="utf-8-sig") as f:
    w=csv.DictWriter(f,fieldnames=list(events[0].keys()));w.writeheader();w.writerows(events)

# Synchronize links to enriched event URLs.
links=list(csv.DictReader(open(LINK,encoding="utf-8-sig")))
for r in links:
    r["official_url"]=by_id.get(r["event_id"],{}).get("official_url","")
with open(LINK,"w",newline="",encoding="utf-8-sig") as f:
    w=csv.DictWriter(f,fieldnames=list(links[0].keys()));w.writeheader();w.writerows(links)

# Update extracted document index only where its source year has a responding official page and its source quote matches unit text.
idx=list(csv.DictReader(open(IDX,encoding="utf-8-sig")))
for r in idx:
    sy=str(r.get("source_year") or "")
    if not sy.isdigit():continue
    y=int(sy)
    if y in cache:
        u,body=cache[y]
        quote=str(r.get("source_quote") or "")
        candidates=[x for x in re.findall(r"[\u4e00-\u9fff]{2,15}(?:县|市|区|旗|州|盟)",quote) if x in body]
        if candidates:
            # Do not claim standalone-order verification unless exact number appears on the official page.
            norm=re.sub(r"\s+","",r.get("normalized_reference") or "")
            exact=bool(norm and norm in re.sub(r"\s+","",body))
            r["official_url"]=u
            r["web_verification_status"]="verified" if exact else "partially_verified"
            r["web_verified_title"]=f"中华人民共和国{y}年县级以上行政区划变更情况"
            r["web_verified_issuer"]="中华人民共和国民政部"
            r["web_verification_note"]=("Official annual page contains the exact document number and event unit." if exact else "Official annual page contains event unit name(s), but the standalone document number was not displayed: "+";".join(candidates[:6]))
            r["web_checked_at"]=TODAY
        elif r.get("web_verification_status")=="partially_verified":
            r["official_url"]="";r["web_verification_status"]="not_found";r["web_verification_note"]="No matching event unit was found on the official annual page."
with open(IDX,"w",newline="",encoding="utf-8-sig") as f:
    w=csv.DictWriter(f,fieldnames=list(idx[0].keys()));w.writeheader();w.writerows(idx)

from collections import Counter
print("events",Counter(e["web_verification_status"] for e in events),"with_url",sum(bool(e["official_url"]) for e in events))
print("index",Counter(r["web_verification_status"] for r in idx),"with_url",sum(bool(r["official_url"]) for r in idx))
