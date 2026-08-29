# -*- coding: utf-8 -*-
"""
11_temporal_reconcile.py
========================
最终时序检查：比较 CTAmap(Y) -> CTAmap(Y+1)，并与 Y 年变更文档做证据关联。
只读，不修改数据。
输出：
- temporal_reconciliation.csv：每个代码/名称/父级/类型变化
- temporal_unmatched.csv：变化未在对应年度文档关键词中找到的候选项
- temporal_summary.csv：逐年统计
"""
import os, glob, re, csv, shapefile
from collections import defaultdict, Counter

BASE = r"Z:\Mywork\论文\CTAmap\CTAmap\CTAmapV2.0_2026.05.16\修复输出_20260817"
DOCS = r"Z:\Mywork\论文\CTAmap\CTAmap\每年更新文档"
OUTDIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "analysis_results")
os.makedirs(OUTDIR, exist_ok=True)


def load(year):
    p = glob.glob(os.path.join(BASE, str(year), "县级", "*.shp"))
    if not p: return {}
    for enc in ("utf-8", "gbk", "latin1"):
        try:
            sf = shapefile.Reader(p[0], encoding=enc); break
        except Exception: continue
    fl = [x[0] for x in sf.fields[1:]]
    out = {}
    for r in sf.records():
        d = dict(zip(fl, r))
        code = str(d.get("区划码") or d.get("code") or "").strip()
        if re.fullmatch(r"\d{6}", code):
            out[code] = d
    sf.close()
    return out


def doc_text(year):
    # CTAmap Y+1 layer corresponds primarily to Y change records.
    paths = [os.path.join(DOCS, f"{year}年初省市县行政区划数据.md"),
             os.path.join(DOCS, f"{year+1}年初省市县行政区划数据.md")]
    chunks=[]
    for p in paths:
        if os.path.exists(p):
            chunks.append(open(p, encoding="utf-8", errors="replace").read())
    return "\n".join(chunks)


def names(d):
    return "|".join(str(d.get(k) or "").strip() for k in ("地名","县级","ENG_NAME","NAME_3","地级","省级"))

records=[]
unmatched=[]
summary=[]
for y in range(2000, 2026):
    a, b = load(y), load(y+1)
    if not a or not b: continue
    txt = doc_text(y)
    ca, cb = set(a), set(b)
    added = cb-ca; removed = ca-cb; common=ca&cb
    name_changes=[]; parent_changes=[]; type_changes=[]; silent=[]
    for c in sorted(common):
        da, db = a[c], b[c]
        changes=[]
        for field in ("地名","县级","ENG_NAME","NAME_3","VAR_NAME","VAR_NAME3","县级类","TYPE_3","code_2","地级码","地级","NAME_2","TYPE_2","code_1","省级码","省级"):
            va=str(da.get(field) or "").strip(); vb=str(db.get(field) or "").strip()
            if va != vb: changes.append((field,va,vb))
        if changes:
            cats=set()
            if any(f in {"地名","县级","ENG_NAME","NAME_3","VAR_NAME","VAR_NAME3"} for f,_,_ in changes): cats.add("name")
            if any(f in {"code_2","地级码","地级","NAME_2","TYPE_2"} for f,_,_ in changes): cats.add("parent")
            if any(f in {"县级类","TYPE_3"} for f,_,_ in changes): cats.add("type")
            row=dict(change_year=y, snapshot_from=y, snapshot_to=y+1, change_kind="same_code_attribute",
                     code=c, old_name=names(da), new_name=names(db), categories=";".join(sorted(cats)),
                     changes=" || ".join(f"{f}:{x}->{z}" for f,x,z in changes), documented="", evidence="")
            records.append(row)
            # match any Chinese old/new names to change docs
            terms=[str(da.get("地名") or ""),str(db.get("地名") or ""),str(da.get("县级") or ""),str(db.get("县级") or "")]
            hit=any(t and len(t)>=2 and t in txt for t in terms)
            row["documented"]="yes" if hit else "not_found"
            if not hit: unmatched.append(row.copy())
    for c in sorted(added):
        d=b[c]; row=dict(change_year=y,snapshot_from=y,snapshot_to=y+1,change_kind="code_added",code=c,
            old_name="",new_name=names(d),categories="creation",changes="",documented="",evidence="")
        hit=any(t and len(t)>=2 and t in txt for t in (str(d.get("地名") or ""),str(d.get("县级") or "")))
        row["documented"]="yes" if hit else "not_found"; records.append(row)
        if not hit: unmatched.append(row.copy())
    for c in sorted(removed):
        d=a[c]; row=dict(change_year=y,snapshot_from=y,snapshot_to=y+1,change_kind="code_removed",code=c,
            old_name=names(d),new_name="",categories="abolition",changes="",documented="",evidence="")
        hit=any(t and len(t)>=2 and t in txt for t in (str(d.get("地名") or ""),str(d.get("县级") or "")))
        row["documented"]="yes" if hit else "not_found"; records.append(row)
        if not hit: unmatched.append(row.copy())
    summary.append(dict(year=y,from_layer=y,to_layer=y+1,code_added=len(added),code_removed=len(removed),
                        same_code_changed=sum(1 for r in records if r["change_year"]==y and r["change_kind"]=="same_code_attribute"),
                        unmatched=sum(1 for r in unmatched if r["change_year"]==y)))

fields=["change_year","snapshot_from","snapshot_to","change_kind","code","old_name","new_name","categories","changes","documented","evidence"]
for fn, data in (("temporal_reconciliation.csv",records),("temporal_unmatched.csv",unmatched)):
    with open(os.path.join(OUTDIR,fn),"w",newline="",encoding="utf-8-sig") as f:
        w=csv.DictWriter(f,fieldnames=fields); w.writeheader(); w.writerows(data)
with open(os.path.join(OUTDIR,"temporal_summary.csv"),"w",newline="",encoding="utf-8-sig") as f:
    w=csv.DictWriter(f,fieldnames=list(summary[0].keys())); w.writeheader(); w.writerows(summary)
print("records",len(records),"unmatched candidates",len(unmatched))
print("summary")
for r in summary: print(r)
print("outputs written to",OUTDIR)
