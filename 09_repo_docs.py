# -*- coding: utf-8 -*-
"""
09_repo_docs.py
===============
WP2 仓库文档包生成（数据侧全部可自动部分）：
- README.md（数据字典/命名规则/CRS/许可/引用格式/使用说明）
- data_dictionary.csv（字段定义，含中文字段+英文字段，取自实际图层 schema）
- file_inventory.csv（逐年×级×文件清单+大小）
- feature_counts.csv（逐年×级要素数）
- checksums.txt（全部文件 SHA-256）
输出到 修复输出_20260817\ 下。
"""
import os
import csv
import glob
import hashlib

BASE = r"Z:\Mywork\论文\CTAmap\CTAmap\CTAmapV2.0_2026.05.16\修复输出_20260817"


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


# ---- 1) 文件清单 + 校验和 ----
inventory = []
checksum_lines = []
for y in range(2000, 2027):
    for lv in ("省级", "地级", "县级"):
        d = os.path.join(BASE, str(y), lv)
        if not os.path.isdir(d):
            continue
        for fn in sorted(os.listdir(d)):
            fp = os.path.join(d, fn)
            if os.path.isfile(fp):
                size = os.path.getsize(fp)
                inventory.append(dict(year=y, level=lv, file=fn, size=size))
                if fn.lower().endswith((".shp", ".dbf", ".shx", ".prj", ".cpg")):
                    checksum_lines.append(f"{sha256(fp)}  {y}/{lv}/{fn}")

with open(os.path.join(BASE, "file_inventory.csv"), "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=["year", "level", "file", "size"])
    w.writeheader()
    w.writerows(inventory)
with open(os.path.join(BASE, "checksums.txt"), "w", encoding="utf-8") as f:
    f.write("# SHA-256 checksums of CTAmap v2.1 shapefile components\n")
    f.write("\n".join(checksum_lines) + "\n")
print(f"file_inventory.csv: {len(inventory)} 文件 | checksums.txt: {len(checksum_lines)} 行")

# ---- 2) 要素数表 ----
import shapefile
fcount = []
for y in range(2000, 2027):
    for lv in ("省级", "地级", "县级"):
        shps = glob.glob(os.path.join(BASE, str(y), lv, "*.shp"))
        if not shps:
            continue
        for enc in ("utf-8", "gbk", "latin1"):
            try:
                sf = shapefile.Reader(shps[0], encoding=enc)
                break
            except Exception:
                continue
        fcount.append(dict(year=y, level=lv, features=len(sf)))
        sf.close()
with open(os.path.join(BASE, "feature_counts.csv"), "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=["year", "level", "features"])
    w.writeheader()
    w.writerows(fcount)
tot = sum(r["features"] for r in fcount)
print(f"feature_counts.csv: {len(fcount)} 行, 总要素 {tot}")

# ---- 3) 数据字典（从 2026 县级层实际字段 + Table 3 语义）----
schema_rows = [
    ["地名", "NAME", "Chinese name of the current administrative unit"],
    ["区划码", "code", "6-digit statutory administrative code (GB/T 2260)"],
    ["县级", "-", "County-level name in Chinese (直筒子市/特殊单元为 '不统计')"],
    ["县级码", "-", "County-level 6-digit code (直筒子市为 '0')"],
    ["县级类", "TYPE_3", "County-level administrative type in Chinese"],
    ["地级", "-", "Prefecture name in Chinese (parent)"],
    ["地级码", "-", "Prefecture 6-digit code (parent)"],
    ["地级类", "-", "Prefecture type in Chinese (parent)"],
    ["省级", "-", "Province name in Chinese (parent)"],
    ["省级码", "-", "Province 6-digit code (parent)"],
    ["省级类", "-", "Province type in Chinese (parent)"],
    ["曾用名", "FORMER_NM", "Former name prior to administrative adjustments"],
    ["备注", "REMARKS", "Logs of administrative boundary changes (event IDs prefixed [EVT-xxxx])"],
    ["ENG_NAME", "ENG_NAME", "English name of the current unit"],
    ["VAR_NAME", "VAR_NAME", "Standardized Pinyin of the current unit"],
    ["NAME_3", "NAME_3", "English name of the county (self level, county layer)"],
    ["VAR_NAME3", "VAR_NAME3", "Pinyin of the county (self level)"],
    ["code_3", "code_3", "6-digit code of the county"],
    ["TYPE_3", "TYPE_3", "English administrative type of the county"],
    ["NAME_2", "NAME_2", "English name of the parent prefecture"],
    ["VAR_NAME2", "VAR_NAME2", "Pinyin of the parent prefecture"],
    ["code_2", "code_2", "6-digit code of the parent prefecture"],
    ["TYPE_2", "TYPE_2", "English administrative type of the parent prefecture"],
    ["NAME_1", "NAME_1", "English name of the parent province"],
    ["VAR_NAME1", "VAR_NAME1", "Pinyin of the parent province"],
    ["code_1", "code_1", "6-digit code of the parent province"],
    ["TYPE_1", "TYPE_1", "English administrative type of the parent province"],
    ["year", "year", "Snapshot year (layer Y = status at 00:00 1 Jan Y = end of Y-1)"],
]
with open(os.path.join(BASE, "data_dictionary.csv"), "w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f)
    w.writerow(["Chinese field", "English field", "Description"])
    w.writerows(schema_rows)
print(f"data_dictionary.csv: {len(schema_rows)} 字段")

# ---- 4) README.md ----
readme = """# CTAmap v2.1 — China Temporal-sequence Administrative Map (2000–2026)

Annual vector dataset of China's provincial-, prefectural- and county-level administrative
divisions, 27 snapshots (2000–2026). Each year-Y layer represents the administrative status
at 00:00 on 1 January of year Y, i.e. the end of year Y−1 (per the annual MCA bulletins).

## Data organization
- Folder: `YYYY/县级|地级|省级/` — Shapefile (UTF-8, .cpg sidecar) with EPSG:4326 (WGS 84).
- File naming: `T{YYYY}年初{县级|地级|省级}.shp` (v2.1 series; also `_4326` variant for county layers).
- GeoPackage (primary format per v2.1 policy) is provided alongside in the Zenodo deposit.

## Coordinate reference system
All layers: WGS 84 geographic coordinates (EPSG:4326). GCJ-02 offsets removed by iterative
inverse transformation; CGCS2000 treated as equivalent to WGS 84 at the nominal 1:1,000,000 scale.
See Methods ("Coordinate reference systems and georeferencing") in the companion paper.

## Fields
See `data_dictionary.csv`. Hierarchy fields: own level no suffix; ancestors suffixed
`_1` (province), `_2` (prefecture), `_3` (county). Chinese legacy fields (地名/区划码/县级/…)
retained for compatibility.

## Feature counts / file inventory / checksums
`feature_counts.csv`, `file_inventory.csv`, `checksums.txt` (SHA-256).

## Change events
`change_events.csv` — machine-readable event/provenance table (event ID, year, approval date,
event type, affected units, source document). Polygon REMARKS fields carry `[EVT-xxxx]` links.

## Licence
Creative Commons Attribution 4.0 International (CC BY 4.0). Raw township/village building-block
layers used in reconstruction are NOT redistributed.

## Citation
Cheng, R. et al. CTAmap: a continuous vector dataset of Chinese administrative divisions from
2000 to 2026. Scientific Data (in revision). Zenodo: https://doi.org/10.5281/zenodo.20234673
(updated v2.1 record).
"""
with open(os.path.join(BASE, "README.md"), "w", encoding="utf-8") as f:
    f.write(readme)
print("README.md 已生成")
