# -*- coding: utf-8 -*-
"""Build verified event metadata and append DOC_REF to DBF without rewriting old bytes."""
import csv,glob,html,os,re,shapefile,struct
from collections import defaultdict
from datetime import date

ROOT=r"Z:\Mywork\论文\CTAmap"
OUT=os.path.join(ROOT,"CTAmap","CTAmapV2.0_2026.05.16","修复输出_20260817_DOCREF")
ANNUAL=os.path.join(ROOT,"CTAmap","每年更新文档")
OFF=os.path.join(ROOT,"行政区划代码数据")
EVENTS=os.path.join(OUT,"change_events.csv")
INDEX=os.path.join(OUT,"approval_document_index.csv")
TODAY=str(date.today())
DOC_RE=re.compile(r"(?:国函|民函)\s*[〔\[（(]\s*\d{4}\s*[〕\]）)]\s*\d+\s*号?")
DATE_RE=re.compile(r"(?:19|20)\d{2}\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*日")
GENERIC={"郊区","城区","新区","市辖区","县","市","地区","自治州","盟"}

def clean(s): return re.sub(r"\s+"," ",html.unescape(s or "")).strip()
def norm_doc(s):
 s=re.sub(r"\s+","",clean(s)).replace("[","〔").replace("]","〕").replace("(","〔").replace(")","〕")
 return s if not s or s.endswith("号") else s+"号"
def source_path(src):
 for p in [os.path.join(ANNUAL,src),os.path.join(OFF,"2024年",src),os.path.join(OFF,"2025年",src)]:
  if os.path.exists(p): return p
 return ""
def source_rel(p): return os.path.relpath(p,ROOT).replace("\\","/") if p else ""
def source_lines(p):
 if not p:return []
 raw=open(p,"rb").read()
 if p.lower().endswith(".mhtml"):
  import quopri; return quopri.decodestring(raw).decode("utf-8",errors="replace").splitlines()
 return raw.decode("utf-8",errors="replace").splitlines()
def event_text(e): return " ".join(str(e.get(k) or "") for k in ("old_unit","new_unit","region","method_text"))
def tokens(e):
 out=[]
 for k in ("old_unit","new_unit"):
  for x in re.split(r"[；;、,，]|\s+",str(e.get(k) or "")):
   x=x.strip()
   if len(x)>=2 and x not in GENERIC:out.append(x)
 return list(dict.fromkeys(out))
def context(e):
 p=source_path(e.get("source","")); lines=source_lines(p)
 if not lines:return p,"","","",[]
 ts=tokens(e); line_no=0
 for i,line in enumerate(lines,1):
  s=clean(line)
  if any(t in s for t in ts):line_no=i;break
 if not line_no:return p,"","","",[]
 lo=max(1,line_no-8);hi=min(len(lines),line_no+8)
 ctxt="\n".join(clean(x) for x in lines[lo-1:hi] if clean(x))
 quote=clean(lines[line_no-1])[:4000]
 sec=""
 for x in lines[:line_no]:
  if re.match(r"^#{1,6}\s+",x.strip()):sec=x.strip()
 docs=[]
 for m in DOC_RE.finditer(ctxt):
  z=norm_doc(m.group(0))
  if z not in docs:docs.append(z)
 return p,str(line_no),sec,quote,docs

def getindex():
 rows=list(csv.DictReader(open(INDEX,encoding="utf-8-sig")))
 bydoc=defaultdict(list);bysource=defaultdict(list)
 for r in rows:
  bydoc[r.get("normalized_reference","")].append(r);bysource[r.get("source_path","")].append(r)
 return rows,bydoc,bysource

def web_for(docs,source,b,bs):
 cand=[]
 for d in docs:
  cand += [r for r in b.get(d,[]) if r.get("official_url")]
 if not cand:cand=[r for r in bs.get(source,[]) if r.get("official_url")]
 if not cand:return "","not_found",""
 cand.sort(key=lambda r:r.get("web_verification_status")!="verified")
 r=cand[0];return r.get("official_url","") or "",r.get("web_verification_status","") or "partially_verified",r.get("web_verified_title","") or ""

def feature_code(d):
 for k in ("区划码","code","code_3","code_2","code_1","省级码"):
  v=str(d.get(k) or "").strip()
  if re.fullmatch(r"\d{6}",v):return v
 return ""

def clean_name(x):
 return re.sub(r"[（(].*?[)）]","",x).strip()

def tokens_field(s):
 out=[]
 for x in re.split(r"[；;、,，]|\s+",str(s or "")):
  x=clean_name(x.strip())
  if len(x)>=2 and x not in GENERIC:out.append(x)
 return list(dict.fromkeys(out))

def candidates(d,year,v2):
 """Match events to a feature for DOC_REF.

 Two windows:
  - current-year: event year in REMARKS years (if any) else {year-1, year};
    matched by name overlap with old/new units, or 6-digit code.
  - historical (any earlier year): matched only when the feature's current or
    former name appears in the event's NEW units (the event established/renamed
    this unit), with province/prefecture disambiguation.
 Disambiguation: when the feature has a distinct prefecture (地级), the event's
 region must contain it; otherwise (province-level features, municipalities) the
 region must contain the province name. Region-less events pass only for the
 current-year window.
 """
 code=feature_code(d)
 cur=str(d.get("地名") or d.get("省") or "").strip()
 former=str(d.get("曾用名") or "").strip()
 remark=str(d.get("备注") or "").strip()
 prov=str(d.get("省级") or "").strip()
 pre=str(d.get("地级") or "").strip()
 rmarks={int(x) for x in re.findall(r"(?:19|20)\d{2}",remark)}
 ys=rmarks if rmarks else {year-1,year}
 ns=[x for x in (cur,former) if x and len(x)>=2 and x not in GENERIC]
 prov_tok=""
 if prov:
  m=re.match(r"([\u4e00-\u9fff]{2,4}?)(省|市|自治区|特别行政区)",prov)
  if m:prov_tok=m.group(0)
 pre_tok=""
 if pre:
  m=re.match(r"([\u4e00-\u9fff]{2,4}?)(市|地区|自治州|盟|县|区)",pre)
  if m:pre_tok=m.group(0)
 out=[]
 for e in v2:
  ey=int(e.get("year") or 0)
  if ey<=0:continue
  txt=event_text(e); region=str(e.get("region") or "").strip()
  new_units=tokens_field(e.get("new_unit")); old_units=tokens_field(e.get("old_unit"))
  is_current=ey in ys
  if region:
   if pre_tok and pre_tok!=prov_tok:
    if pre_tok not in region:continue
   else:
    if not (prov_tok and prov_tok in region) and not (prov and prov in region):continue
  else:
   if not is_current:continue
  score=0;why=[]
  if is_current:
   if any(n in new_units or n in old_units for n in ns):score+=30;why.append("name")
   if code and code in re.findall(r"\b\d{6}\b",txt):score+=100;why.append("code")
   if any(n in remark for n in ns):score+=15;why.append("remark")
   if score>=30:out.append((score,e,";".join(sorted(set(why)))))
  else:
   if any(n in new_units for n in ns):
    score+=25;why.append("history_new")
    if code and code in re.findall(r"\b\d{6}\b",txt):score+=100;why.append("code")
    if score>=25:out.append((score,e,";".join(sorted(set(why)))))
 out.sort(key=lambda x:-x[0]);return out

def append_dbf_field(dbf_path, values):
 """Append DOC_REF to an existing DBF while preserving all old bytes."""
 data=open(dbf_path,"rb").read()
 if data[0x0b] != 0x03 and data[0x00] not in (0x03,0x30,0x31,0x32,0x43,0x63):
  raise RuntimeError("unsupported DBF version")
 old_records=struct.unpack_from("<I",data,4)[0]
 old_header_len=struct.unpack_from("<H",data,8)[0]
 old_record_len=struct.unpack_from("<H",data,10)[0]
 if len(values)!=old_records:raise RuntimeError((dbf_path,old_records,len(values)))
 # Existing header includes 0x0d terminator. Add one 32-byte field descriptor.
 descriptor=bytearray(32)
 descriptor[0:8]=b"DOC_REF\x00"
 descriptor[11]=ord("C")
 descriptor[16]=254
 descriptor[17]=0
 new_header_len=old_header_len+32
 new_record_len=old_record_len+254
 header=bytearray(data[:old_header_len-1])+descriptor+b"\r"
 struct.pack_into("<H",header,8,new_header_len)
 struct.pack_into("<H",header,10,new_record_len)
 body=data[old_header_len:]
 out=bytearray(header)
 for i in range(old_records):
  start=i*old_record_len; rec=body[start:start+old_record_len]
  if len(rec)!=old_record_len:raise RuntimeError((dbf_path,i,"short record"))
  val=str(values[i] or "")
  encoded=val.encode("utf-8",errors="replace")[:254]
  # DBF character fields are space padded (0x20), not NUL padded.
  encoded=encoded+b" "*(254-len(encoded))
  out.extend(rec+encoded)
 # Preserve EOF marker if present.
 if len(body)>=old_records*old_record_len and body[old_records*old_record_len:old_records*old_record_len+1]==b"\x1a":out.extend(b"\x1a")
 tmp=dbf_path+".docref_tmp"
 open(tmp,"wb").write(out)
 os.replace(tmp,dbf_path)

# Build v2 events.
events=list(csv.DictReader(open(EVENTS,encoding="utf-8-sig")))
_,bydoc,bysource=getindex()
v2=[]
for e in events:
 p,row,sec,quote,docs=context(e)
 # 2008 parser fix
 if e.get("year")=="2008" and DOC_RE.search(e.get("new_unit", "")):
  z=norm_doc(DOC_RE.search(e["new_unit"]).group(0)); docs.append(z);e=dict(e);e["new_unit"]=""
 for m in DOC_RE.finditer(event_text(e)+" "+quote):
  z=norm_doc(m.group(0))
  if z not in docs:docs.append(z)
 docs=list(dict.fromkeys(docs));raw_ref=";".join(docs)
 if not raw_ref:
  ad=str(e.get("approval_date") or "")
  raw_ref=("新闻发布会｜"+ad[:100] if "新闻发布会" in ad else "公告/公布｜"+ad[:100] if any(x in ad for x in ("公告","公布","批准")) else "")
 url,status,title=web_for(docs,source_rel(p),bydoc,bysource)
 v2.append({**e,"new_unit":e.get("new_unit",""),"snapshot_year":str(min(int(e.get("year") or 0)+1,2026)),"level":"","approval_no_raw":raw_ref,"approval_no_norm":";".join(docs),"doc_type":";".join(sorted(set("国函" if x.startswith("国函") else "民函" for x in docs))),"issuer":"国务院" if any(x.startswith("国函") for x in docs) else "民政部" if any(x.startswith("民函") for x in docs) else "","announcement_date":next(iter(DATE_RE.findall(e.get("approval_date","")+" "+quote)),""),"effective_date":"","date_basis":"documented_event_year","source_path":source_rel(p),"source_section":sec,"source_row":row,"source_quote":quote,"official_url":url,"web_verification_status":status,"web_verified_title":title,"web_verified_issuer":"official source" if url else "","web_verified_date":"","web_verification_note":"","web_checked_at":TODAY if url else "","web_search_query":"; ".join(docs) or raw_ref})

with open(os.path.join(OUT,"change_events_v2.csv"),"w",newline="",encoding="utf-8-sig") as f:
 fields=list(v2[0].keys());w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(v2)
# Build docref candidates by feature and append only DBF.
links=[];manual=[]
for y in range(2000,2027):
 for lv in ("省级","地级","县级"):
  shps=glob.glob(os.path.join(OUT,str(y),lv,"*.shp"));
  if not shps:continue
  shp=shps[0]; sf,enc=read_layer=read_layer=None,None
  for enc in ("utf-8","gbk","latin1"):
   try:sf=shapefile.Reader(shp,encoding=enc);break
   except:pass
  fields=[x[0] for x in sf.fields[1:]]; recs=[dict(zip(fields,r)) for r in sf.records()];sf.close()
  vals=[]
  for d in recs:
   refs=[]; scored=candidates(d,y,v2)
   for score,e,why in scored:
    ref=e.get("approval_no_norm") or e.get("approval_no_raw")
    if not ref:continue
    if ref not in refs:refs.append(ref)
    links.append({"event_id":e["event_id"],"doc_ref":ref,"snapshot_year":str(y),"level":lv,"code":feature_code(d),"side":"affected","role":"name_or_code_match","confidence":"high" if score>=100 else "medium","official_url":e.get("official_url","")})
   # Pack complete references into the 254-byte DBF field; never cut inside UTF-8.
   packed=[]; overflow=[]
   for ref in refs:
    candidate=";".join(packed+[ref])
    if len(candidate.encode("utf-8"))<=254:
     packed.append(ref)
    else:
     overflow.append(ref)
   val=";".join(packed)
   if overflow:
    manual.append({"year":y,"level":lv,"code":feature_code(d),"name":d.get("地名") or d.get("省"),"issue":"Additional document references exceed DBF 254-byte limit; full list retained in event_document_links.csv","candidates":";".join(refs)})
   vals.append(val)
  append_dbf_field(shp[:-4]+".dbf",vals)
with open(os.path.join(OUT,"event_document_links.csv"),"w",newline="",encoding="utf-8-sig") as f:
 fn=["event_id","doc_ref","snapshot_year","level","code","side","role","confidence","official_url"];w=csv.DictWriter(f,fieldnames=fn);w.writeheader();w.writerows(links)
with open(os.path.join(OUT,"manual_review_doc_ref.csv"),"w",newline="",encoding="utf-8-sig") as f:
 fn=["year","level","code","name","issue","candidates"];w=csv.DictWriter(f,fieldnames=fn);w.writeheader();w.writerows(manual)
print("events_v2",len(v2),"links",len(links),"manual",len(manual))