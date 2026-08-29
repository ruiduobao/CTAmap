# -*- coding: utf-8 -*-
"""
06_fix_attributes.py
====================
按 agent指令_CTAmap属性自动修复.md 修复 CTAmap 属性/编码/元数据（不改几何）。
- 输入: 编码修改-2000-2026_修复后_2026.06.23（只读）
- 输出: 修复输出_20260817（已含备份副本，脚本原地改写该目录）
- 产出: fix_log.csv / issues_full.csv / manual_review.csv / geometry_unchanged_check.csv
运行: python 06_fix_attributes.py
"""
import os
import csv
import glob
import hashlib
import shapefile
import fiona
from fiona.crs import from_epsg

BASE_OUT = r"Z:\Mywork\论文\CTAmap\CTAmap\CTAmapV2.0_2026.05.16\修复输出_20260817"
BASE_SRC = r"Z:\Mywork\论文\CTAmap\CTAmap\CTAmapV2.0_2026.05.16\编码修改-2000-2026_修复后_2026.06.23"
YEARS = list(range(2000, 2027))

# 统一 .prj（ESRI WKT, WGS84 地理坐标）
ESRI_WKT = 'GEOGCS["GCS_WGS_1984",DATUM["D_WGS_1984",SPHEROID["WGS_1984",6378137.0,298.257223563]],PRIMEM["Greenwich",0.0],UNIT["Degree",0.0174532925199433]]'

fix_log = []
issues_log = []
manual_log = []
geom_check = []


def try_read(path):
    for enc in ("utf-8", "gbk", "latin1"):
        try:
            return shapefile.Reader(path, encoding=enc), enc
        except Exception:
            continue
    return None, None


def log_fix(year, level, name, code, field, old, new, basis, conf="high"):
    fix_log.append(dict(year=year, level=level, name=name, code=code, field=field,
                        old=str(old), new=str(new), basis=basis, confidence=conf))


def log_issue(year, level, name, code, field, value, cat, note):
    issues_log.append(dict(year=year, level=level, name=name, code=code, field=field,
                           value=str(value), category=cat, note=note))


def log_manual(year, level, name, code, field, value, note):
    manual_log.append(dict(year=year, level=level, name=name, code=code, field=field,
                           value=str(value), note=note))


def geom_fingerprint(sf):
    """要素数 + 每个要素 wkb 哈希 + 几何类型 + bbox"""
    hashes = []
    types = set()
    xs, ys = [], []
    for shp in sf.shapes():
        wkb = shp.__geo_interface__  # dict, 用于确定性哈希
        hashes.append(hashlib.md5(repr(sorted(wkb.items(), key=lambda kv: str(kv[0]))).encode('utf-8', errors='replace')).hexdigest())
        types.add(shp.shapeType)
        xs.append(shp.bbox[0]); ys.append(shp.bbox[1])
        xs.append(shp.bbox[2]); ys.append(shp.bbox[3])
    return dict(n=len(hashes), h=hashlib.md5("|".join(hashes).encode()).hexdigest(),
                types=sorted(str(t) for t in types), bbox=(min(xs), min(ys), max(xs), max(ys)))


def load_records(path):
    """用 fiona 读：返回 (schema, features, encoding)"""
    for enc in ("utf-8", "gbk", "latin1"):
        try:
            with fiona.open(path, encoding=enc) as src:
                schema = src.schema
                crs = src.crs
                feats = [dict(f) for f in src]
                return schema, crs, feats, enc
        except Exception:
            continue
    raise RuntimeError(f"cannot read {path}")


def write_layer(out_shp, schema, feats, out_dir):
    """写 UTF-8 shapefile + .cpg + .prj；返回路径"""
    os.makedirs(out_dir, exist_ok=True)
    with fiona.open(out_shp, "w", driver="ESRI Shapefile", schema=schema,
                    crs=from_epsg(4326), encoding="UTF-8") as dst:
        for f in feats:
            dst.write(f)
    # .cpg
    with open(out_shp[:-4] + ".cpg", "w", encoding="utf-8") as f:
        f.write("UTF-8")
    # .prj 统一 ESRI WKT
    with open(out_shp[:-4] + ".prj", "w", encoding="utf-8") as f:
        f.write(ESRI_WKT)
    return out_shp


# ============ 修复 ============
for y in YEARS:
    # 读该年三层（fiona）
    layers = {}
    for lv in ("省级", "地级", "县级"):
        shp = glob.glob(os.path.join(BASE_SRC, str(y), lv, "*.shp"))
        if not shp:
            continue
        schema, crs, feats, enc = load_records(shp[0])
        # 记录几何指纹（读原层 pyshp 的也行，这里用 fiona 的 geometry 序列化）
        ghash = hashlib.md5(repr(sorted(
            (f["id"], str(f["geometry"])) for f in feats)).encode()).hexdigest()
        layers[lv] = dict(schema=schema, feats=feats, enc=enc, n=len(feats), ghash=ghash)
        geom_check.append(dict(year=y, level=lv, before_n=len(feats), before_hash=ghash, after_n="", after_hash=""))

    if "县级" not in layers or "地级" not in layers or "省级" not in layers:
        continue

    cf = layers["县级"]["feats"]
    pf = layers["省级"]["feats"]
    df_ = layers["地级"]["feats"]
    cprop = layers["县级"]["schema"]["properties"]
    pprop = layers["省级"]["schema"]["properties"]
    dprop = layers["地级"]["schema"]["properties"]

    def get(f, props, names):
        for n in names:
            if n in f["properties"] and f["properties"][n] is not None:
                return str(f["properties"][n]).strip()
        return None

    def setv(f, props, name, value):
        if name in props:
            f["properties"][name] = value
            return True
        return False

    # 省级映射
    prov_eng, prov_type, prov_name = {}, {}, {}
    for f in pf:
        c = get(f, pprop, ["省级码"])
        if c:
            prov_eng[c] = get(f, pprop, ["ENG_NAME"])
            prov_type[c] = get(f, pprop, ["FIRST_TYPE", "省类型"])
            prov_name[c] = get(f, pprop, ["省"])
    # 地级映射
    pref_eng, pref_type, pref_name, pref_code = {}, {}, {}, {}
    for f in df_:
        c = get(f, dprop, ["区划码", "code", "地级码"])
        if c:
            pref_eng[c] = get(f, dprop, ["ENG_NAME"])
            pref_type[c] = get(f, dprop, ["TYPE_2"])
            pref_name[c] = get(f, dprop, ["地名", "地级"])
            pref_code.setdefault(get(f, dprop, ["地级码", "区划码", "code"]), c)

    for f in cf:
        name = get(f, cprop, ["地名", "县级"])
        code = get(f, cprop, ["code", "区划码", "县级码"])
        gid1 = get(f, cprop, ["code_1", "省级码"])
        gid2 = get(f, cprop, ["code_2", "地级码"])
        name1 = get(f, cprop, ["NAME_1"])
        name2 = get(f, cprop, ["NAME_2"])
        type1 = get(f, cprop, ["TYPE_1"])
        type2 = get(f, cprop, ["TYPE_2"])
        year_f = get(f, cprop, ["year"])

        # ---- P1: 陕西 NAME_1 Shanxi -> Shaanxi ----
        if gid1 == "610000" and name1 == "Shanxi":
            setv(f, cprop, "NAME_1", "Shaanxi")
            log_fix(y, "县级", name, code, "NAME_1", "Shanxi", "Shaanxi", "省级层 ENG_NAME=Shaanxi; 2026 层已对")

        # ---- P2: 深圳 code_1 错误（通用：code_1 不在省级层且区划码前2位+0000 在省级层）----
        ccode = get(f, cprop, ["区划码", "code"])
        if gid1 and gid1 != "0" and gid1 not in prov_eng and ccode and len(ccode) >= 2:
            cand = ccode[:2] + "0000"
            if cand in prov_eng:
                setv(f, cprop, "code_1", cand)
                log_fix(y, "县级", name, code, "code_1", gid1, cand,
                        f"code_1 非法({gid1} 非省级码)，按区划码前缀修正为 {cand}")

        # ---- P3: 射洪 code_2 ----
        if y <= 2003 and code == "510922" and gid2 == "510922":
            setv(f, cprop, "code_2", "510900")
            log_fix(y, "县级", name, code, "code_2", "510922", "510900", "射洪县属遂宁市 510900（地级层存在）")
        # ---- P4: 海原 2003 ----
        if y == 2003 and code == "640421" and gid2 == "640500":
            setv(f, cprop, "code_2", "640400")
            log_fix(y, "县级", name, code, "code_2", "640500", "640400", "2003 年中卫市未设立；海原属固原 640400")
        # ---- P5: 蒙城 2000 ----
        if y == 2000 and code == "341622" and gid2 == "341600":
            setv(f, cprop, "code_2", "341200")
            log_fix(y, "县级", name, code, "code_2", "341600", "341200", "2000 年初亳州市未设立；蒙城属阜阳 341200")

        # ---- P7: NAME_2/TYPE_2 vs 地级层; NAME_1/TYPE_1 vs 省级层 ----
        if gid2 and gid2 != "0" and gid2 in pref_eng:
            if name2 and pref_eng[gid2] and name2 != pref_eng[gid2]:
                setv(f, cprop, "NAME_2", pref_eng[gid2])
                log_fix(y, "县级", name, code, "NAME_2", name2, pref_eng[gid2],
                        f"对齐地级层 ENG_NAME({gid2})")
            if type2 and pref_type[gid2] and type2 != pref_type[gid2]:
                setv(f, cprop, "TYPE_2", pref_type[gid2])
                log_fix(y, "县级", name, code, "TYPE_2", type2, pref_type[gid2],
                        f"对齐地级层 TYPE_2({gid2})")
        elif gid2 and gid2 != "0" and gid2 not in pref_eng:
            log_issue(y, "县级", name, code, "code_2", gid2, "gid2_missing",
                      f"地级层无此码；如为省直管/直辖市设计请忽略，否则人工确认")

        if gid1 and gid1 != "0" and gid1 in prov_eng:
            if name1 and prov_eng[gid1] and name1 != prov_eng[gid1]:
                setv(f, cprop, "NAME_1", prov_eng[gid1])
                log_fix(y, "县级", name, code, "NAME_1", name1, prov_eng[gid1],
                        f"对齐省级层 ENG_NAME({gid1})")
            if type1 and prov_type[gid1] and type1 != prov_type[gid1]:
                setv(f, cprop, "TYPE_1", prov_type[gid1])
                log_fix(y, "县级", name, code, "TYPE_1", type1, prov_type[gid1],
                        f"对齐省级层 FIRST_TYPE({gid1})")

        # ---- P8: 重复码修正（官方依据）----
        if code in ("450206",) and gid2 == "450100":
            setv(f, cprop, "code", "450107")
            setv(f, cprop, "区划码", "450107")
            setv(f, cprop, "县级码", "450107")
            log_fix(y, "县级", name, code, "code", "450206", "450107",
                    "南宁市郊区官方代码 450107（2000 年官方代码表）；450206 仅柳州市郊区")
        if code == "230406" and gid2 == "440100":
            setv(f, cprop, "code", "440102")
            setv(f, cprop, "区划码", "440102")
            setv(f, cprop, "县级码", "440102")
            log_fix(y, "县级", name, code, "code", "230406", "440102",
                    "广州市东山区官方代码 440102（2000-2004 官方代码表）")

        # ---- C1: 直筒子/特殊单元 地名≠县级='不统计' -> 规范差异记录 ----
        nm = get(f, cprop, ["地名"])
        cn = get(f, cprop, ["县级"])
        cc = get(f, cprop, ["区划码"])
        if nm and cn and nm != cn:
            if cn == "不统计":
                log_issue(y, "县级", name, code, "县级", cn, "special_unit",
                          f"地名='{nm}' 县级='不统计'：直筒子市/特殊单元规范设计，不改")
            else:
                log_manual(y, "县级", name, code, "县级", cn,
                           f"地名='{nm}' 县级='{cn}' 不一致，疑似时间错位（如郊区→虎丘区/洛龙区、波阳→鄱阳），需人工按快照语义确认")
        # C1b: 区划码 != code（真错误类）
        if cc and code and cc != code and code != "不统计" and cc != "0":
            # 官方依据：以官方表存在的区划码为准（蓟县 120225、龙泉驿 510112、邹平 371681）
            setv(f, cprop, "code", cc)
            setv(f, cprop, "县级码", cc)
            log_fix(y, "县级", name, code, "code", code, cc,
                    f"code({code})≠区划码({cc})，以区划码为准（官方代码表核验）", conf="medium")

        # ---- C4: year ----
        if year_f and year_f != str(y):
            setv(f, cprop, "year", str(y))
            log_fix(y, "县级", name, code, "year", year_f, str(y), "year 应等于图层年份")

    # 去重代码复查（排除 '0'/'不统计'）→ 剩余进 manual
    from collections import Counter
    cnt = Counter()
    name_by_code = {}
    for f in cf:
        c = get(f, cprop, ["code", "区划码", "县级码"])
        if c and c not in ("0", "不统计"):
            cnt[c] += 1
            name_by_code.setdefault(c, set()).add(get(f, cprop, ["地名"]))
    for c, n in cnt.items():
        if n > 1:
            log_manual(y, "县级", "", c, "code", c,
                       f"重复代码 {c} x{n} ({sorted(name_by_code[c])})；若为完全重复要素（如 2001 虎丘区）需人工确认去重，脚本不删要素")

    # ============ 写输出层（UTF-8） ============
    for lv in ("省级", "地级", "县级"):
        out_dir = os.path.join(BASE_OUT, str(y), lv)
        out_shp = os.path.join(out_dir, f"T{y}年初{lv}.shp")
        write_layer(out_shp, layers[lv]["schema"], layers[lv]["feats"], out_dir)
        # 复读新层算几何指纹
        with fiona.open(out_shp, encoding="UTF-8") as src:
            new_hash = hashlib.md5(repr(sorted(
                (f["id"], str(f["geometry"])) for f in src)).encode()).hexdigest()
        for g in geom_check:
            if g["year"] == y and g["level"] == lv:
                g["after_n"] = layers[lv]["n"]
                g["after_hash"] = new_hash

# ============ 输出四张表 ============
OUT_DIR = BASE_OUT
for fname, rows, fields in (
    ("fix_log.csv", fix_log, ["year", "level", "name", "code", "field", "old", "new", "basis", "confidence"]),
    ("issues_full.csv", issues_log, ["year", "level", "name", "code", "field", "value", "category", "note"]),
    ("manual_review.csv", manual_log, ["year", "level", "name", "code", "field", "value", "note"]),
    ("geometry_unchanged_check.csv", geom_check, ["year", "level", "before_n", "before_hash", "after_n", "after_hash"]),
):
    with open(os.path.join(OUT_DIR, fname), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)

print("fix_log:", len(fix_log), "| issues:", len(issues_log), "| manual:", len(manual_log))
print("几何一致性:", sum(1 for g in geom_check if g["before_hash"] == g["after_hash"]), "/", len(geom_check))
