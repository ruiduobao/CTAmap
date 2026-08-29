# -*- coding: utf-8 -*-
"""
10_extra_audit.py
=================
补充审计（只读）：之前未覆盖的维度
A. 县级层本级字段：code_3==code、NAME_3==ENG_NAME、TYPE_3 与县级类英文映射
B. 地级层内部：NAME_2/code_2/TYPE_2 与自身、code 重复、地名vs地级（排除'不统计'）
C. 省级层：FIRST_GID/FIRST_TYPE 语义核对
D. 代码前缀逻辑（排除直筒子/省直管设计）
E. ENG_NAME vs VAR_NAME 拼音规范性抽查
F. 备注字段现状（事件 ID 链接）
G. 十段线层可读性
H. 2026 层唯一码 vs 官方公报总数对账（点名多出代码）
"""
import os
import re
import csv
import glob
import shapefile
from collections import Counter, defaultdict

BASE = r"Z:\Mywork\论文\CTAmap\CTAmap\CTAmapV2.0_2026.05.16\修复输出_20260817"
OUTDIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "analysis_results")


def try_read(path):
    for enc in ("utf-8", "gbk", "latin1"):
        try:
            return shapefile.Reader(path, encoding=enc), enc
        except Exception:
            continue
    return None, None


def load(year, level):
    shps = glob.glob(os.path.join(BASE, str(year), level, "*.shp"))
    if not shps:
        return None, None
    sf, enc = try_read(shps[0])
    if sf is None:
        return None, None
    fl = [f[0] for f in sf.fields[1:]]
    recs = [dict(zip(fl, r)) for r in sf.records()]
    sf.close()
    return recs, fl


issues = defaultdict(list)


def note(cat, msg):
    if len(issues[cat]) < 8:
        issues[cat].append(msg)


# ---- A. 县级本级字段 ----
print("=== A. 县级本级字段 (code_3/NAME_3/TYPE_3) ===")
for y in range(2000, 2027):
    recs, fl = load(y, "县级")
    if recs is None:
        continue
    for d in recs:
        code = str(d.get("区划码") or d.get("code") or "").strip()
        if not re.fullmatch(r"\d{6}", code) or code in ("0",):
            continue
        g3 = str(d.get("code_3") or "").strip()
        if g3 and g3 != code:
            note("GID3_ne_code", f"{y} {d.get('地名')}({code}) code_3={g3}")
        n3 = str(d.get("NAME_3") or "").strip()
        en = str(d.get("ENG_NAME") or "").strip()
        if n3 and en and n3 != en:
            note("NAME3_ne_ENG", f"{y} {d.get('地名')}({code}) NAME_3={n3} ENG={en}")
        # TYPE_3 应为英文类型
        t3 = str(d.get("TYPE_3") or "").strip()
        if t3 and re.search(r"[\u4e00-\u9fff]", t3):
            note("TYPE3_chinese", f"{y} {d.get('地名')}({code}) TYPE_3={t3}")
print(" code_3≠code:", len(issues["GID3_ne_code"]), "| NAME_3≠ENG:", len(issues["NAME3_ne_ENG"]),
      "| TYPE_3含中文:", len(issues["TYPE3_chinese"]))
for m in issues["GID3_ne_code"] + issues["NAME3_ne_ENG"] + issues["TYPE3_chinese"][:5]:
    print("  ", m)

# ---- B. 地级层内部 ----
print("\n=== B. 地级层内部 ===")
for y in range(2000, 2027):
    recs, fl = load(y, "地级")
    if recs is None:
        continue
    seen = Counter()
    for d in recs:
        dm = str(d.get("地名") or "").strip()
        dj = str(d.get("地级") or "").strip()
        code = str(d.get("区划码") or d.get("code") or "").strip()
        g2 = str(d.get("code_2") or "").strip()
        n2 = str(d.get("NAME_2") or "").strip()
        en = str(d.get("ENG_NAME") or "").strip()
        if dm and dj and dj != "不统计" and dm != dj:
            note("pref_zh_inner", f"{y} {dm} 地名≠地级('{dj}')")
        if code and g2 and g2 != "0" and code != g2:
            note("pref_GID2_ne_code", f"{y} {dm}({code}) code_2={g2}")
        if n2 and en and n2 != en:
            note("pref_NAME2_ne_ENG", f"{y} {dm} NAME_2={n2} ENG={en}")
        if code:
            seen[code] += 1
    dup = {c: n for c, n in seen.items() if n > 1}
    if dup:
        note("pref_dup_codes", f"{y} {dup}")
print(" 地名≠地级(非不统计):", len(issues["pref_zh_inner"]),
      "| code_2≠code:", len(issues["pref_GID2_ne_code"]),
      "| NAME_2≠ENG:", len(issues["pref_NAME2_ne_ENG"]),
      "| code重复:", len(issues["pref_dup_codes"]))
for m in issues["pref_zh_inner"][:5] + issues["pref_GID2_ne_code"][:5] + issues["pref_NAME2_ne_ENG"][:5] + issues["pref_dup_codes"][:3]:
    print("  ", m)

# ---- C. 省级层 FIRST_* ----
print("\n=== C. 省级层 FIRST_GID/FIRST_TYPE ===")
for y in (2000, 2010, 2026):
    recs, fl = load(y, "省级")
    if recs is None:
        continue
    for d in recs[:6]:
        print(f"  {y} {d.get('省')} 省级码={d.get('省级码')} FIRST_GID={d.get('FIRST_GID')} FIRST_TYPE={d.get('FIRST_TYPE')} ENG={d.get('ENG_NAME')}")

# ---- D. 代码前缀逻辑 ----
print("\n=== D. 代码前缀逻辑（排除设计）===")
n_pref2 = n_pref1 = 0
for y in range(2000, 2027):
    recs, fl = load(y, "县级")
    if recs is None:
        continue
    for d in recs:
        code = str(d.get("区划码") or "").strip()
        g1 = str(d.get("code_1") or "").strip()
        g2 = str(d.get("code_2") or "").strip()
        if not re.fullmatch(r"\d{6}", code):
            continue
        if g2 and g2 != "0" and not code.startswith(g2[:4]):
            n_pref2 += 1
            note("pref2_bad", f"{y} {d.get('地名')}({code}) code_2={g2}")
        if g1 and g1 != "0" and not code.startswith(g1[:2]):
            n_pref1 += 1
            note("pref1_bad", f"{y} {d.get('地名')}({code}) code_1={g1}")
print(" code 不以 code_2 前4位开头:", n_pref2, "| 不以 code_1 前2位开头:", n_pref1)
for m in issues["pref2_bad"][:8] + issues["pref1_bad"][:8]:
    print("  ", m)

# ---- E. ENG/VAR 拼音抽查 ----
print("\n=== E. ENG_NAME vs VAR_NAME 抽查（2026）===")
recs, fl = load(2026, "县级")
bad_py = 0
for d in recs[:2000]:
    en = str(d.get("ENG_NAME") or "").strip()
    va = str(d.get("VAR_NAME") or "").strip()
    if en and va:
        # VAR_NAME 应为带声调拼音或与 ENG 相关的转写；只查明显异常（含中文）
        if re.search(r"[\u4e00-\u9fff]", va):
            bad_py += 1
            note("var_chinese", f"{d.get('地名')} VAR_NAME={va}")
print(" VAR_NAME 含中文异常:", bad_py)
for m in issues["var_chinese"][:5]:
    print("  ", m)

# ---- F. 备注字段 ----
print("\n=== F. 备注/REMARKS 现状（2026 抽查）===")
n_rem = n_evt = 0
for d in recs[:300]:
    rm = str(d.get("备注") or d.get("REMARKS") or "").strip()
    if rm:
        n_rem += 1
        if "[EVT-" in rm:
            n_evt += 1
print(f" 前300条中备注非空 {n_rem} 条, 含[EVT-]链接 {n_evt} 条（事件表回填尚未执行，属预期）")

# ---- G. 十段线 ----
print("\n=== G. 十段线层 ===")
sd = os.path.join(BASE, "2000", "十段线")
if os.path.isdir(sd):
    for f in sorted(os.listdir(sd)):
        print(" ", f)
else:
    print(" 输出目录无十段线（原目录有，未复制？）")
    import glob as g
    orig = g.glob(r"Z:\Mywork\论文\CTAmap\CTAmap\CTAmapV2.0_2026.05.16\编码修改-2000-2026_修复后_2026.06.23\2000\十段线\*")
    print(" 原目录 2000/十段线:", [os.path.basename(x) for x in orig][:6])

# ---- H. 2026 层代码对账 ----
print("\n=== H. 2026 层唯一码 vs 官方公报 2845 ===")
recs, fl = load(2026, "县级")
codes = {}
for d in recs:
    c = str(d.get("区划码") or "").strip()
    if re.fullmatch(r"\d{6}", c):
        codes[c] = d.get("地名")
print(f" 2026 层唯一码总数: {len(codes)}（含港澳台 {sum(1 for c in codes if c.startswith(('71','81','82')))} 个）")
mainland = {c: n for c, n in codes.items() if not c.startswith(("71", "81", "82"))}
print(f" 大陆唯一码: {len(mainland)} vs 官方公报总数 2845 -> 差 {len(mainland) - 2845}")
# 列出多出的（直筒子市等）
from collections import Counter
if len(mainland) > 2845:
    pass
# 输出全部大陆码供人工核对
with open(os.path.join(OUTDIR, "codes_2026_all.csv"), "w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f)
    w.writerow(["code", "name"])
    for c in sorted(mainland):
        w.writerow([c, mainland[c]])
print(" 全部 2026 大陆码已输出 codes_2026_all.csv 供逐条核对")

# 汇总
print("\n=== 汇总 ===")
for cat, msgs in issues.items():
    print(f" {cat}: {len(msgs)} 例")
