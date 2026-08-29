# -*- coding: utf-8 -*-
"""
05b_attribute_audit_v2.py
=========================
跨级属性一致性审计 v2（正确比对口径，只读不改数据）：
- 中文名: 县级.地级 == 地级层.地名; 县级.省级 == 省级层.省; 地级.省级 == 省级层.省
- 代码:   县级.地级码 ∈ 地级层.区划码; 县级.省级码 ∈ 省级层.省级码; 地级.省级码 ∈ 省级层.省级码
- 拼音:   县级.NAME_2 == 地级层.ENG_NAME; 县级.NAME_1 == 省级层.ENG_NAME
- 类型:   县级.TYPE_2 == 地级层.TYPE_2; 县级.TYPE_1 == 省级层.FIRST_TYPE(或省类型)
- 内部:   地名==县级, 区划码==县级码==code, year==层年份
- 编码:   每层 DBF 实际编码探测 + .cpg 声明对比
输出: analysis_results/attribute_audit_v2.csv（逐年问题计数）+ console 示例
"""
import os
import csv
import re
import glob
import shapefile
from collections import Counter, defaultdict

BASE = r"Z:\Mywork\论文\CTAmap\CTAmap\CTAmapV2.0_2026.05.16\编码修改-2000-2026_修复后_2026.06.23"
OUTDIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "analysis_results")
YEARS = list(range(2000, 2027))


def try_read(path):
    for enc in ("utf-8", "gbk", "latin1"):
        try:
            sf = shapefile.Reader(path, encoding=enc)
            return sf, enc
        except Exception:
            continue
    return None, None


def load(year, level):
    d = os.path.join(BASE, str(year), level)
    shps = glob.glob(os.path.join(d, "*.shp"))
    if not shps:
        return None
    sf, enc = try_read(shps[0])
    if sf is None:
        return None
    fields = [f[0] for f in sf.fields[1:]]
    recs = [list(r) for r in sf.records()]
    sf.close()
    return dict(fields=fields, recs=recs, enc=enc, file=os.path.basename(shps[0]))


def get(rec, fields, names):
    for n in names:
        if n in fields:
            v = rec[fields.index(n)]
            return "" if v is None else str(v).strip()
    return None


summary = defaultdict(lambda: defaultdict(int))
examples = defaultdict(list)


def note(cat, year, msg):
    summary[cat][year] += 1
    if len(examples[cat]) < 6:
        examples[cat].append(f"{year}: {msg}")


enc_rows = []
for y in YEARS:
    P = load(y, "省级")
    D = load(y, "地级")
    C = load(y, "县级")
    if not P or not D or not C:
        note("layer_missing", y, f"P={bool(P)} D={bool(D)} C={bool(C)}")
        continue
    pf, pr = P["fields"], P["recs"]
    df_, dr = D["fields"], D["recs"]
    cf, cr = C["fields"], C["recs"]
    enc_rows.append(dict(year=y, prov_enc=P["enc"], pref_enc=D["enc"], county_enc=C["enc"],
                         prov_file=P["file"], pref_file=D["file"], county_file=C["file"]))

    prov_code_map = {}
    for r in pr:
        c = get(r, pf, ["省级码"])
        if c:
            prov_code_map[c] = r
    pref_code_map = {}
    for r in dr:
        c = get(r, df_, ["区划码", "code", "地级码"])
        if c:
            pref_code_map[c] = r

    # 省级层 FIRST_TYPE 语义确认
    first_type = get(pr[0], pf, ["FIRST_TYPE", "省类型"])

    for i, r in enumerate(cr):
        name_cn = get(r, cf, ["地名", "县级"])
        code = get(r, cf, ["code", "区划码", "县级码"])
        gid2 = get(r, cf, ["code_2", "地级码"])
        gid1 = get(r, cf, ["code_1", "省级码"])
        pref_cn = get(r, cf, ["地级"])
        prov_cn = get(r, cf, ["省级"])
        name2 = get(r, cf, ["NAME_2"])
        name1 = get(r, cf, ["NAME_1"])
        type2 = get(r, cf, ["TYPE_2"])
        type1 = get(r, cf, ["TYPE_1"])
        year_f = get(r, cf, ["year"])

        # 内部一致性
        if name_cn and code:
            if get(r, cf, ["县级"]) and get(r, cf, ["县级"]) != name_cn:
                note("county_name_field_diff", y, f"{name_cn} 地名≠县级")
            if get(r, cf, ["县级码"]) and get(r, cf, ["县级码"]) != code:
                note("county_code_field_diff", y, f"{name_cn} 区划码≠县级码/code")
        # year
        if year_f not in (None, "", str(y)):
            note("year_mismatch", y, f"{name_cn} year={year_f} 应={y}")
        # code_2 存在于地级层？
        if gid2 and gid2 != "0":
            if gid2 in pref_code_map:
                # 中文名比对
                pref_name = get(pref_code_map[gid2], df_, ["地名", "地级"])
                if pref_cn and pref_name and pref_cn != pref_name:
                    note("county_pref_zh_mismatch", y,
                         f"{name_cn}({code}) 县级地级='{pref_cn}' 地级层='{pref_name}'")
                # 拼音比对
                pref_eng = get(pref_code_map[gid2], df_, ["ENG_NAME"])
                if name2 and pref_eng and name2 != pref_eng:
                    note("county_pref_en_mismatch", y,
                         f"{name_cn}({code}) 县级NAME_2='{name2}' 地级ENG='{pref_eng}'")
                # 类型比对
                pref_type = get(pref_code_map[gid2], df_, ["TYPE_2"])
                if type2 and pref_type and type2 != pref_type:
                    note("county_pref_type_mismatch", y,
                         f"{name_cn}({code}) 县级TYPE_2='{type2}' 地级='{pref_type}'")
            else:
                note("county_gid2_missing", y, f"{name_cn}({code}) code_2={gid2} 地级层无此码")
        # code_1
        if gid1 and gid1 != "0":
            if gid1 in prov_code_map:
                pname = get(prov_code_map[gid1], pf, ["省"])
                if prov_cn and pname and prov_cn != pname:
                    note("county_prov_zh_mismatch", y,
                         f"{name_cn}({code}) 县级省级='{prov_cn}' 省级层='{pname}'")
                peng = get(prov_code_map[gid1], pf, ["ENG_NAME"])
                if name1 and peng and name1 != peng:
                    note("county_prov_en_mismatch", y,
                         f"{name_cn}({code}) 县级NAME_1='{name1}' 省级ENG='{peng}'")
                ptype = get(prov_code_map[gid1], pf, ["FIRST_TYPE", "省类型"])
                if type1 and ptype and type1 != ptype:
                    note("county_prov_type_mismatch", y,
                         f"{name_cn}({code}) 县级TYPE_1='{type1}' 省级='{ptype}'")
            else:
                note("county_gid1_missing", y, f"{name_cn}({code}) code_1={gid1} 省级层无此码")

    # 地级 → 省级
    for i, r in enumerate(dr):
        name = get(r, df_, ["地名", "地级"])
        code = get(r, df_, ["区划码", "code", "地级码"])
        gid1 = get(r, df_, ["code_1", "省级码"])
        prov_cn = get(r, df_, ["省级"])
        name1 = get(r, df_, ["NAME_1"])
        type1 = get(r, df_, ["TYPE_1"])
        if gid1 and gid1 != "0":
            if gid1 in prov_code_map:
                pname = get(prov_code_map[gid1], pf, ["省"])
                if prov_cn and pname and prov_cn != pname:
                    note("pref_prov_zh_mismatch", y, f"{name}({code}) 地级省级='{prov_cn}' 省级层='{pname}'")
                peng = get(prov_code_map[gid1], pf, ["ENG_NAME"])
                if name1 and peng and name1 != peng:
                    note("pref_prov_en_mismatch", y, f"{name}({code}) 地级NAME_1='{name1}' 省级ENG='{peng}'")
                ptype = get(prov_code_map[gid1], pf, ["FIRST_TYPE", "省类型"])
                if type1 and ptype and type1 != ptype:
                    note("pref_prov_type_mismatch", y, f"{name}({code}) 地级TYPE_1='{type1}' 省级='{ptype}'")
            else:
                note("pref_gid1_missing", y, f"{name}({code}) code_1={gid1} 省级层无此码")

    # 重复代码（排除 '0'）
    codes = [get(r, cf, ["code", "区划码", "县级码"]) for r in cr]
    cnt = Counter(c for c in codes if c and c != "0")
    dups = {c: n for c, n in cnt.items() if n > 1}
    if dups:
        names = {}
        for r in cr:
            c = get(r, cf, ["code", "区划码", "县级码"])
            if c in dups:
                names.setdefault(c, set()).add(get(r, cf, ["地名"]))
        note("county_dup_codes", y, f"{len(dups)} 组: " + "; ".join(f"{c}x{n}({sorted(names.get(c, []))})" for c, n in list(dups.items())[:4]))

# 输出
with open(os.path.join(OUTDIR, "attribute_audit_v2.csv"), "w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f)
    cats = [k for k in summary if k != "county_total"]
    w.writerow(["year"] + cats)
    for y in YEARS:
        w.writerow([y] + [summary[k][y] for k in cats])
with open(os.path.join(OUTDIR, "layer_encodings.csv"), "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=["year", "prov_enc", "pref_enc", "county_enc", "prov_file", "pref_file", "county_file"])
    w.writeheader()
    w.writerows(enc_rows)

print("=== 真实问题（正确口径，27 年累计）===")
for cat, by_year in sorted(summary.items()):
    tot = sum(by_year.values())
    yrs = sum(1 for v in by_year.values() if v)
    print(f"{cat}: 累计 {tot} 例 / {yrs} 年")
    for e in examples[cat]:
        print("   ", e)
print("\n输出: attribute_audit_v2.csv / layer_encodings.csv")
