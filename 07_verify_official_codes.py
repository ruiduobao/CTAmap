# -*- coding: utf-8 -*-
"""
07_verify_official_codes.py
===========================
最终综合检查 A：CTAmap 各年县级层 vs 官方年度代码表（mhtml）逐层比对。
对应关系：官方「Y年代码表（截至Y-12-31）」 ↔ CTAmap「Y+1层（=Y+1-01-01=Y年末状态）」
比对内容：① 代码集合差异（CTAmap多/官方多）② 同代码名称一致性 ③ 同代码类型一致性（按名称后缀推断）
只读，不改任何数据。输出: analysis_results/official_codes_compare_*.csv + console
"""
import os
import re
import csv
import glob
import quopri
import shapefile

BASE_CODES = r"Z:\Mywork\论文\CTAmap\行政区划代码数据"
BASE_CTA = r"Z:\Mywork\论文\CTAmap\CTAmap\CTAmapV2.0_2026.05.16\修复输出_20260817"
OUTDIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "analysis_results")
os.makedirs(OUTDIR, exist_ok=True)

TYPE_SUFFIX = {
    "区": "市辖区", "县": "县", "市": "县级市", "自治县": "自治县", "旗": "旗",
    "自治旗": "自治旗", "特区": "特区", "林区": "林区", "矿区": "市辖区",
}
SPECIAL = {"香港特别行政区", "澳门特别行政区", "台湾省"}


def parse_official(year):
    """解析官方 Y 年代码表 -> {code: name}；返回 (codes, err)"""
    files = glob.glob(os.path.join(BASE_CODES, f"{year}年", "*代码*.mhtml"))
    if not files:
        return None, "无代码表"
    raw = open(files[0], "rb").read()
    d = quopri.decodestring(raw).decode("utf-8", errors="replace")
    txt = re.sub(r"<[^>]+>", " ", d)
    txt = re.sub(r"&nbsp;?", " ", txt)
    txt = re.sub(r"\s+", " ", txt)
    # 提取 6 位代码+名称 对（排除 00 结尾的地级/省级码）
    pairs = re.findall(r"(\d{6})\s+([^\d\s][\u4e00-\u9fff]{1,20}?)(?=\s+\d{6}|\s*$)", txt)
    codes = {}
    for c, n in pairs:
        if c.endswith("00"):
            continue
        codes[c] = n.strip()
    return codes, None


def type_of(name):
    if name in SPECIAL:
        return "特殊"
    if name == "神农架林区":
        return "林区"
    if name.endswith("特区"):
        return "特区"
    # 注意顺序：先匹配“区”（市辖区），避免“万柏林区/西林区/北林区/杏林区/碑林区”误判为林区
    if name.endswith("区"):
        return "市辖区"
    for suf, t in sorted(TYPE_SUFFIX.items(), key=lambda x: -len(x[0])):
        if name.endswith(suf):
            return t
    return "其他"


def load_cta(year):
    shps = glob.glob(os.path.join(BASE_CTA, str(year), "县级", "*.shp"))
    if not shps:
        return None
    for enc in ("utf-8", "gbk", "latin1"):
        try:
            sf = shapefile.Reader(shps[0], encoding=enc)
            break
        except Exception:
            continue
    fl = [f[0] for f in sf.fields[1:]]
    out = {}
    for r in sf.records():
        d = dict(zip(fl, r))
        code = str(d.get("区划码") or d.get("code") or "").strip()
        if re.fullmatch(r"\d{6}", code):
            out[code] = dict(name=str(d.get("地名") or "").strip(),
                             type=str(d.get("县级类") or "").strip())
    sf.close()
    return out


rows = []
for off_year in range(2000, 2023):
    cta_year = off_year + 1
    official, err = parse_official(off_year)
    cta = load_cta(cta_year)
    if official is None:
        print(f"官方{off_year}年: {err}")
        continue
    if cta is None:
        print(f"CTAmap {cta_year}: 缺层")
        continue
    # 排除 CTAmap 设计占位（县级码 0/不统计 已在 load 里排除，因非 6 位数字）
    cta_codes = set(cta)
    off_codes = set(official)
    extra = sorted(cta_codes - off_codes)      # CTAmap 有、官方无
    missing = sorted(off_codes - cta_codes)    # 官方有、CTAmap 无
    name_diff = []
    type_diff = []
    for c in sorted(cta_codes & off_codes):
        cn = cta[c]["name"]
        on = official[c]
        if cn != on:
            name_diff.append((c, cn, on))
        ct, ot = cta[c]["type"], type_of(on)
        if ct and ot and ct != ot and ot != "其他":
            type_diff.append((c, cn, ct, ot, on))
    rows.append(dict(off_year=off_year, cta_year=cta_year,
                     cta_n=len(cta_codes), off_n=len(off_codes),
                     extra=len(extra), missing=len(missing),
                     name_diff=len(name_diff), type_diff=len(type_diff),
                     extra_list=";".join(f"{c}:{cta[c]['name']}" for c in extra[:10]),
                     missing_list=";".join(f"{c}:{official[c]}" for c in missing[:10]),
                     name_diff_list=";".join(f"{c}:{a}->{b}" for c, a, b in name_diff[:10]),
                     type_diff_list=";".join(f"{c}:{cta[c]['name']}({a})->{b}({o})" for c, a, b, u, o in type_diff[:10])))
    flag = "OK" if not (extra or missing or name_diff or type_diff) else "DIFF"
    print(f"官方{off_year}表[{len(official)}] vs CTA{cta_year}层[{len(cta)}]: "
          f"CTA多{len(extra)} 官方多{len(missing)} 名异{len(name_diff)} 型异{len(type_diff)}  {flag}")
    for c in extra[:8]:
        print(f"    CTA多: {c} {cta[c]['name']}")
    for c in missing[:8]:
        print(f"    官方多: {c} {official[c]}")
    for c, a, b in name_diff[:8]:
        print(f"    名异: {c} CTA'{a}' vs 官方'{b}'")
    for c, a, b, _, o in type_diff[:8]:
        print(f"    型异: {c} {cta[c]['name']} CTA'{a}' vs 官方'{b}'({o})")

with open(os.path.join(OUTDIR, "official_codes_compare.csv"), "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=["off_year", "cta_year", "cta_n", "off_n", "extra", "missing",
                                      "name_diff", "type_diff", "extra_list", "missing_list",
                                      "name_diff_list", "type_diff_list"])
    w.writeheader()
    w.writerows(rows)
print("\n输出: official_codes_compare.csv")
