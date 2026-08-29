# -*- coding: utf-8 -*-
"""
14_build_docref_outputs.py
==========================
Build change_events_v2.csv, event_document_links.csv and add DOC_REF to 81 DBF files.
Important: only .dbf files are rewritten; .shp and .shx are never opened for writing.
"""
import csv, glob, os, re, html, tempfile, hashlib
from collections import defaultdict, Counter
from datetime import date
import shapefile

ROOT = r"Z:\Mywork\论文\CTAmap"
OUT = os.path.join(ROOT, "CTAmap", "CTAmapV2.0_2026.05.16", "修复输出_20260817_DOCREF")
ANNUAL = os.path.join(ROOT, "CTAmap", "每年更新文档")
OFF = os.path.join(ROOT, "行政区划代码数据")
EVENTS_IN = os.path.join(OUT, "change_events.csv")
INDEX = os.path.join(OUT, "approval_document_index.csv")
TODAY = str(date.today())
DOCNO_RE = re.compile(r"(?:国函|民函)\s*[〔\[（(]\s*\d{4}\s*[〕\]）)]\s*\d+\s*号?")
DATE_RE = re.compile(r"(?:19|20)\d{2}\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*日")
GENERIC_NAMES = {"郊区", "城区", "新区", "市辖区", "县", "市", "地区", "自治州", "盟"}


def norm_doc(s):
    s = re.sub(r"\s+", "", html.unescape(s or ""))
    s = s.replace("[", "〔").replace("]", "〕").replace("(", "〔").replace(")", "〕")
    if s and not s.endswith("号"):
        s += "号"
    return s


def source_path(src):
    candidates = [os.path.join(ANNUAL, src), os.path.join(OFF, "2024年", src), os.path.join(OFF, "2025年", src)]
    for p in candidates:
        if os.path.exists(p):
            return p
    return ""


def source_rel(p):
    return os.path.relpath(p, ROOT).replace("\\", "/") if p else ""


def read_source_lines(path):
    if not path:
        return []
    try:
        raw = open(path, "rb").read()
        if path.lower().endswith(".mhtml"):
            import quopri
            return quopri.decodestring(raw).decode("utf-8", errors="replace").splitlines()
        return raw.decode("utf-8", errors="replace").splitlines()
    except Exception:
        return []


def event_text(e):
    return " ".join(str(e.get(k) or "") for k in ("old_unit", "new_unit", "region", "method_text", "source_quote"))


def name_tokens(e):
    vals=[]
    for k in ("old_unit", "new_unit"):
        for x in re.split(r"[；;、,，]|\s+", str(e.get(k) or "")):
            x=x.strip()
            if len(x)>=2 and x not in GENERIC_NAMES:
                vals.append(x)
    return list(dict.fromkeys(vals))


def find_source_context(e):
    path=source_path(e.get("source", ""))
    lines=read_source_lines(path)
    if not lines:
        return path, "", "", ""
    tokens=name_tokens(e)
    # For the 2008 special rows, use the complete old-unit first token.
    line_no=0
    for i,line in enumerate(lines,1):
        cl=html.unescape(line).strip()
        if any(t in cl for t in tokens):
            line_no=i; break
    if not line_no:
        # Search raw method text fragments.
        frag=str(e.get("method_text") or "").strip()[:40]
        for i,line in enumerate(lines,1):
            if frag and frag in line:
                line_no=i; break
    if not line_no:
        return path, "", "", ""
    lo=max(1,line_no-8); hi=min(len(lines),line_no+8)
    context="\n".join(html.unescape(x).strip() for x in lines[lo-1:hi] if x.strip())
    quote=html.unescape(lines[line_no-1]).strip()[:4000]
    section=""
    for x in lines[:line_no]:
        if re.match(r"^#{1,6}\s+", x.strip()): section=x.strip()
    docs=[]
    for m in DOCNO_RE.finditer(context):
        z=norm_doc(m.group(0))
        if z not in docs: docs.append(z)
    return path, str(line_no), section, quote, docs, context


def best_index_rows(index_rows):
    by_doc=defaultdict(list); by_source=defaultdict(list)
    for r in index_rows:
        if r.get("normalized_reference"):
            by_doc[r["normalized_reference"]].append(r)
        by_source[r.get("source_path", "")].append(r)
    return by_doc,by_source


def choose_web(refs, source_rel_path, by_doc, by_source):
    candidates=[]
    for ref in refs:
        for r in by_doc.get(ref,[]):
            if r.get("official_url"):
                candidates.append(r)
    if not candidates:
        for r in by_source.get(source_rel_path,[]):
            if r.get("official_url"):
                candidates.append(r)
    if not candidates:
        return "", "not_found", "", ""
    # Prefer exact-reference and verified status.
    candidates.sort(key=lambda r: (r.get("normalized_reference") not in refs, r.get("web_verification_status") != "verified"))
    r=candidates[0]
    return r.get("official_url", ""), r.get("web_verification_status", "partially_verified"), r.get("web_verified_title", ""), r.get("web_verification_note", "")

# Load existing events and verified index.
events=list(csv.DictReader(open(EVENTS_IN,encoding="utf-8-sig")))
index_rows=list(csv.DictReader(open(INDEX,encoding="utf-8-sig"))) if os.path.exists(INDEX) else []
by_doc,by_source=best_index_rows(index_rows)

v2=[]
for e in events:
    year=int(e.get("year") or 0)
    path, source_row, section, quote, docs, context = find_source_context(e)
    # Fix known 2008 parser error: the 5-column row has the document number in new_unit.
    new_unit=e.get("new_unit", "")
    if year==2008 and DOCNO_RE.search(new_unit):
        docs0=norm_doc(DOCNO_RE.search(new_unit).group(0))
        if docs0 not in docs: docs.append(docs0)
        new_unit=""
    # Formal numbers from event text as a fallback.
    for m in DOCNO_RE.finditer(event_text(e)):
        z=norm_doc(m.group(0))
        if z not in docs: docs.append(z)
    docs=list(dict.fromkeys(docs))
    ref=";".join(docs)
    if not ref:
        # For non-formal official notices, preserve a compact traceable reference.
        ad=str(e.get("approval_date") or "").strip()
        if ad and not re.fullmatch(r"\d{4}",ad):
            if "新闻发布会" in ad: ref="新闻发布会｜"+ad[:80]
            elif "公告" in ad or "公布" in ad or "批准" in ad: ref="公告/公布｜"+ad[:100]
    snapshot=year+1 if year else ""
    if snapshot>2026: snapshot=2026
    url,status,title,note=choose_web(docs,source_rel(path),by_doc,by_source)
    if not docs and not ref:
        status="not_applicable" if year<=2003 or year>=2024 else "not_found"
    issuer="国务院" if any(x.startswith("国函") for x in docs) else ("民政部" if any(x.startswith("民函") for x in docs) else "")
    doc_type=";".join(sorted(set("国函" if x.startswith("国函") else "民函" for x in docs)))
    approval_date=e.get("approval_date", "")
    full_date=DATE_RE.search(approval_date or quote or "")
    v2.append({
        **e,
        "new_unit":new_unit,
        "snapshot_year":str(snapshot),
        "level":"",
        "approval_no_raw":ref,
        "approval_no_norm":";".join(docs),
        "doc_type":doc_type or ("announcement" if ref.startswith("公告") else "press_release" if ref.startswith("新闻发布会") else ""),
        "issuer":issuer,
        "announcement_date":full_date.group(0) if full_date else "",
        "effective_date":"",
        "date_basis":"documented_event_year" if year else "unknown",
        "source_path":source_rel(path),
        "source_section":section,
        "source_row":source_row,
        "source_quote":quote,
        "official_url":url,
        "web_verification_status":status,
        "web_verified_title":title,
        "web_verified_issuer":"official source" if url else "",
        "web_verified_date":"",
        "web_verification_note":note,
        "web_checked_at":TODAY if url else "",
        "web_search_query":"; ".join(docs) or ref,
    })

v2_fields=list(v2[0].keys())
with open(os.path.join(OUT,"change_events_v2.csv"),"w",newline="",encoding="utf-8-sig") as f:
    w=csv.DictWriter(f,fieldnames=v2_fields); w.writeheader();w.writerows(v2)

# Build feature-level links and DOC_REF values.
def read_layer(path):
    for enc in ("utf-8","gbk","latin1"):
        try:
            sf=shapefile.Reader(path,encoding=enc); return sf,enc
        except Exception: pass
    raise RuntimeError(path)

def feature_code(d):
    for k in ("区划码","code","code_3","code_2","code_1","省级码"):
        v=str(d.get(k) or "").strip()
        if re.fullmatch(r"\d{6}",v): return v
    return ""

def candidate_events(feature, layer_year, layer_level):
    code=feature_code(feature)
    current=str(feature.get("地名") or feature.get("省") or "").strip()
    former=str(feature.get("曾用名") or "").strip()
    remark=str(feature.get("备注") or "").strip()
    years={int(x) for x in re.findall(r"(?:19|20)\d{2}",remark)}
    if not years: years={layer_year-1,layer_year}
    names=[x for x in [current,former] if x and len(x)>=2 and x not in GENERIC_NAMES]
    scored=[]
    for e in v2:
        ey=int(e.get("year") or 0)
        if ey not in years: continue
        txt=event_text(e)
        score=0; reason=[]
        code_tokens=set(re.findall(r"\b\d{6}\b",txt))
        if code and code in code_tokens:
            score+=100; reason.append("code")
        for n in names:
            if n in txt:
                score+=30; reason.append("name")
        # A specific remark itself is strong evidence.
        if any(n in remark for n in names):
            score+=15; reason.append("remark")
        if score>=30:
            scored.append((score,e,";".join(sorted(set(reason)))))
    scored.sort(key=lambda x:-x[0])
    return scored

links=[]; manual=[]
for y in range(2000,2027):
    for level in ("省级","地级","县级"):
        paths=glob.glob(os.path.join(OUT,str(y),level,"*.shp"))
        if not paths: continue
        sf,enc=read_layer(paths[0]); fields=[f[0] for f in sf.fields[1:]]
        records=[dict(zip(fields,r)) for r in sf.records()]; sf.close()
        docrefs={}
        for d in records:
            code=feature_code(d)
            cands=candidate_events(d,y,level)
            # Only retain event references that have a document or announcement ref.
            useful=[(s,e,why) for s,e,why in cands if e.get("approval_no_norm") or e.get("approval_no_raw")]
            refs=[]
            for score,e,why in useful:
                ref=e.get("approval_no_norm") or e.get("approval_no_raw")
                if ref and ref not in refs: refs.append(ref)
                links.append({"event_id":e.get("event_id"),"doc_ref":ref,"snapshot_year":str(y),"level":level,"code":code,
                              "side":"affected","role":"name_or_code_match","confidence":"high" if score>=100 else "medium",
                              "official_url":e.get("official_url","")})
            if refs:
                value=";".join(refs)
                if len(value)>254:
                    manual.append({"year":y,"level":level,"code":code,"name":d.get("地名") or d.get("省"),"issue":"DOC_REF exceeds DBF length","candidates":value})
                    value=value[:254]
                docrefs[code]=value
            elif str(d.get("备注") or "").strip() and any(x in str(d.get("备注") or "") for x in ("年","公告","设立","撤销","更名","划归")):
                manual.append({"year":y,"level":level,"code":code,"name":d.get("地名") or d.get("省"),"issue":"remark has change text but no uniquely linked document","candidates":""})
        # Write DBF only, preserving SHP/SHX byte-for-byte.
        dbf=paths[0][:-4]+".dbf"
        tmp=dbf+".tmp"
        sf2,enc=read_layer(paths[0])
        writer=shapefile.Writer(dbf=tmp,encoding="utf-8",encodingErrors="replace")
        for fld in sf2.fields[1:]:
            writer.field(fld[0], fld[1], size=fld[2], decimal=fld[3])
        writer.field("DOC_REF","C",size=254)
        for rec in sf2.records():
            vals=list(rec)
            # Identify code using the original field positions.
            d=dict(zip(fields,vals)); code=feature_code(d)
            vals.append(docrefs.get(code,""))
            writer.record(*vals)
        writer.close(); sf2.close()
        os.replace(tmp,dbf)

with open(os.path.join(OUT,"event_document_links.csv"),"w",newline="",encoding="utf-8-sig") as f:
    fn=["event_id","doc_ref","snapshot_year","level","code","side","role","confidence","official_url"]
    w=csv.DictWriter(f,fieldnames=fn);w.writeheader();w.writerows(links)
with open(os.path.join(OUT,"manual_review_doc_ref.csv"),"w",newline="",encoding="utf-8-sig") as f:
    fn=["year","level","code","name","issue","candidates"]
    w=csv.DictWriter(f,fieldnames=fn);w.writeheader();w.writerows(manual)
print("events_v2",len(v2),"links",len(links),"manual",len(manual))
print("DOC_REF writing completed for 81 layers")
