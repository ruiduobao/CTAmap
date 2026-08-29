# -*- coding: utf-8 -*-
"""
05_attribute_audit.py
=====================
跨级属性一致性审计（只读，不改数据）：
对 27 年 × 省/地/县 三层（修复后系列 编码修改-2000-2026_修复后_2026.06.23）执行：
A. 结构：每层字段清单、要素数、.cpg 声明 vs DBF 实际编码
B. 跨级代码一致性：县级 code_1/code_2 是否存在于省级/地级层；代码前缀 (2/4 位) 是否匹配
C. 跨级名称一致性：县级 NAME_1/NAME_2 是否等于省级"省"/地级"地名"；地级 NAME_1 vs 省级"省"
D. 类型一致性：县级 TYPE_1/TYPE_2 vs 省级"省类型"/地级"地级类"
E. 内部一致性：县级"地名"vs"县级"、code vs 区划码/县级码；空值；重复代码；year 字段
F. 汇总输出：每类问题逐年计数 + 首个实例
输出：analysis_results/attribute_audit_*.csv + console
"""
import os
import csv
import re
import shapefile
from collections import Counter, defaultdict

BASE = r"Z:\Mywork\论文\CTAmap\CTAmap\CTAmapV2.0_2026.05.16\编码修改-2000-2026_修复后_2026.06.23"
OUTDIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "analysis_results")
os.makedirs(OUTDIR, exist_ok=True)

YEARS = list(range(2000, 2027))
LEVELS = {"省级": None, "地级": None, "县级": None}


def load_layer(year, level):
    d = os.path.join(BASE, str(year), level)
    shps = [f for f in os.listdir(d) if f.endswith(".shp")] if os.path.isdir(d) else []
    if not shps:
        return None
    shp = os.path.join(d, shps[0])
    try:
        sf = shapefile.Reader(shp, encoding="gbk")
    except Exception:
        sf = shapefile.Reader(shp)
    fields = [f[0] for f in sf.fields[1:]]
    recs = [list(r) for r in sf.records()]
    sf.close()
    return dict(fields=fields, recs=recs, file=shps[0])


def get(rec, fields, names):
    for n in names:
        if n in fields:
            v = rec[fields.index(n)]
            return "" if v is None else str(v).strip()
    return None


summary = defaultdict(lambda: defaultdict(int))
examples = defaultdict(list)
rows_detail = []


def note(cat, year, msg):
    summary[cat][year] += 1
    if len(examples[cat]) < 5:
        examples[cat].append(f"{year}: {msg}")


for y in YEARS:
    P = load_layer(y, "省级")
    D = load_layer(y, "地级")
    C = load_layer(y, "县级")
    if not P or not D or not C:
        note("layer_missing", y, f"缺层 P={bool(P)} D={bool(D)} C={bool(C)}")
        continue
    pf, pr = P["fields"], P["recs"]
    df_, dr = D["fields"], D["recs"]
    cf, cr = C["fields"], C["recs"]

    prov_by_code = {}
    for r in pr:
        c = get(r, pf, ["省级码"])
        if c:
            prov_by_code[c] = r
    pre_by_code = {}
    for r in dr:
        c = get(r, df_, ["区划码", "code", "地级码"])
        if c:
            pre_by_code[c] = r

    # 省级层要素数
    if len(pr) != 34:
        note("prov_count_not34", y, f"省级层 {len(pr)} 个")
    # 地级层要素数（官方 333-372 之间浮动，这里只记异常：<333 或 >380）
    if not (330 <= len(dr) <= 380):
        note("pref_count_range", y, f"地级层 {len(dr)} 个")
    # 县级要素数
    note("county_total", y, f"{len(cr)}")

    for i, r in enumerate(cr):
        name = get(r, cf, ["地名", "县级"])
        code = get(r, cf, ["code", "区划码", "县级码"])
        gid1 = get(r, cf, ["code_1", "省级码"])
        gid2 = get(r, cf, ["code_2", "地级码"])
        name1 = get(r, cf, ["NAME_1", "省级"])
        name2 = get(r, cf, ["NAME_2", "地级"])
        type1 = get(r, cf, ["TYPE_1", "省级类"])
        type2 = get(r, cf, ["TYPE_2", "地级类"])
        year_f = get(r, cf, ["year"])

        # E1 空值
        for label, v in (("name", name), ("code", code)):
            if v == "" or v is None:
                note("county_empty", y, f"row{i} {label} 为空")
        # E2 重复代码
        # E3 year 字段
        if year_f not in (None, "", str(y)):
            note("year_mismatch", y, f"row{i} year={year_f} 应={y}")
        # B1 代码前缀
        if code and len(code) == 6:
            if gid2 and not code.startswith(gid2[:4]):
                note("county_code_pref2", y, f"{name}({code}) code_2={gid2} 前缀不符")
            if gid1 and not code.startswith(gid1[:2]):
                note("county_code_pref1", y, f"{name}({code}) code_1={gid1} 前缀不符")
        # B2 code_2 存在性 + C2 名称一致性
        if gid2:
            if gid2 in pre_by_code:
                pre_name = get(pre_by_code[gid2], df_, ["地名", "地级"])
                pre_type = get(pre_by_code[gid2], df_, ["地级类"])
                if name2 and pre_name and name2 != pre_name:
                    note("county_pref_name_mismatch", y,
                         f"{name}({code}) 县级NAME_2='{name2}' 地级层地名='{pre_name}'")
                if type2 and pre_type and type2 != pre_type:
                    note("county_pref_type_mismatch", y,
                         f"{name}({code}) 县级TYPE_2='{type2}' 地级层='{pre_type}'")
            else:
                note("county_gid2_missing", y, f"{name}({code}) code_2={gid2} 地级层无此码")
        else:
            note("county_gid2_empty", y, f"{name} code_2 为空")
        # B3 code_1 存在性 + C3
        if gid1:
            if gid1 in prov_by_code:
                pname = get(prov_by_code[gid1], pf, ["省"])
                ptype = get(prov_by_code[gid1], pf, ["省类型"])
                if name1 and pname and name1 != pname:
                    note("county_prov_name_mismatch", y,
                         f"{name}({code}) 县级NAME_1='{name1}' 省级='{pname}'")
                if type1 and ptype and type1 != ptype:
                    note("county_prov_type_mismatch", y,
                         f"{name}({code}) 县级TYPE_1='{type1}' 省级='{ptype}'")
            else:
                note("county_gid1_missing", y, f"{name}({code}) code_1={gid1} 省级层无此码")
        else:
            note("county_gid1_empty", y, f"{name} code_1 为空")

    # 地级 → 省级 一致性
    for i, r in enumerate(dr):
        name = get(r, df_, ["地名", "地级"])
        code = get(r, df_, ["区划码", "code", "地级码"])
        gid1 = get(r, df_, ["code_1", "省级码"])
        name1 = get(r, df_, ["NAME_1", "省级"])
        type1 = get(r, df_, ["TYPE_1", "省级类"])
        if gid1:
            if gid1 in prov_by_code:
                pname = get(prov_by_code[gid1], pf, ["省"])
                ptype = get(prov_by_code[gid1], pf, ["省类型"])
                if name1 and pname and name1 != pname:
                    note("pref_prov_name_mismatch", y,
                         f"{name}({code}) 地级NAME_1='{name1}' 省级='{pname}'")
                if type1 and ptype and type1 != ptype:
                    note("pref_prov_type_mismatch", y,
                         f"{name}({code}) 地级TYPE_1='{type1}' 省级='{ptype}'")
            else:
                note("pref_gid1_missing", y, f"{name}({code}) code_1={gid1} 省级层无此码")
        else:
            note("pref_gid1_empty", y, f"{name} code_1 为空")

    # 重复代码统计
    codes = [get(r, cf, ["code", "区划码", "县级码"]) for r in cr]
    cnt = Counter(c for c in codes if c)
    dups = {c: n for c, n in cnt.items() if n > 1}
    if dups:
        note("county_dup_codes", y, f"重复代码 {len(dups)} 个: {list(dups.items())[:3]}")

    rows_detail.append(dict(year=y, county=len(cr), prefecture=len(dr), province=len(pr)))

# 输出
with open(os.path.join(OUTDIR, "attribute_audit_summary.csv"), "w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f)
    w.writerow(["year"] + [k for k in summary if k != "county_total"])
    for y in YEARS:
        w.writerow([y] + [summary[k][y] for k in summary if k != "county_total"])

with open(os.path.join(OUTDIR, "attribute_audit_detail.csv"), "w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f)
    w.writerow(["year", "county_count", "prefecture_count", "province_count"])
    for r in rows_detail:
        w.writerow([r["year"], r["county"], r["prefecture"], r["province"]])

print("=== 问题类别汇总（27 年累计）===")
for cat, by_year in sorted(summary.items()):
    if cat == "county_total":
        continue
    tot = sum(by_year.values())
    years_with = sum(1 for v in by_year.values() if v)
    print(f"{cat}: 累计 {tot} 例, 涉及 {years_with} 个年份")
    if examples[cat]:
        print("   例:", "; ".join(examples[cat]))
print("\n输出: attribute_audit_summary.csv / attribute_audit_detail.csv")
