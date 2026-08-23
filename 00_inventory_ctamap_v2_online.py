# -*- coding: utf-8 -*-
"""
00_inventory_ctamap_v2_online.py
================================
用途：盘点 CTAmap_v2_online 数据仓库的完整性与坐标系声明（任务 D / WP1 前置）。
- 遍历 27 年 × 3 级（省/地/县）× shp/gpkg 两套格式
- 记录：文件名、是否存在、.prj 声明的 CRS、要素数量（仅 SHP 用 pyshp 读）
- 输出：
  1) console 汇总
  2) 本目录下 inventory_ctamap_v2_online.csv（逐年×分级×格式清单）
  3) 本目录下 crs_declarations.csv（每个 .prj 的声明内容去重表）
运行方式：python 00_inventory_ctamap_v2_online.py
输入：Z:\Mywork\论文\CTAmap\CTAmap\CTAmap_v2_online（只读，不修改任何数据文件）
"""
import os
import csv
import glob
from collections import OrderedDict

BASE = r"Z:\Mywork\论文\CTAmap\CTAmap\CTAmap_v2_online"
OUT_DIR = os.path.dirname(os.path.abspath(__file__))

YEARS = [str(y) for y in range(2000, 2027)]  # 2000..2026
LEVEL_DIRS = {
    "province": ["Provincial_level"],
    "prefecture": ["Prefectural_level"],
    "county": ["county_level", "County_level"],
    "nine_dash": ["Nine-Dash_Line"],
}


def find_level_dir(year_root, candidates):
    for c in candidates:
        p = os.path.join(year_root, c)
        if os.path.isdir(p):
            return p
    return None


def read_shp_feature_count(shp_path):
    """pyshp 读要素数；失败返回 -1"""
    try:
        import shapefile
        sf = shapefile.Reader(shp_path)
        n = len(sf)
        sf.close()
        return n
    except Exception:
        return -1


def read_prj_text(prj_path):
    try:
        with open(prj_path, "r", encoding="utf-8", errors="replace") as f:
            return f.read().strip()
    except Exception as e:
        return f"<read error: {e}>"


def main():
    rows = []          # 每层一行
    prj_set = OrderedDict()  # prj 文本 -> 出现次数
    issues = []

    for year in YEARS:
        for fmt in ("shp", "gpkg"):
            root = os.path.join(BASE, fmt, year)
            if not os.path.isdir(root):
                rows.append(dict(year=year, fmt=fmt, level="(root missing)", file="", n=0, prj=""))
                issues.append(f"{fmt}/{year}: root missing")
                continue
            for level, dirs in LEVEL_DIRS.items():
                d = find_level_dir(root, dirs)
                if d is None:
                    rows.append(dict(year=year, fmt=fmt, level=level, file="(missing)", n=0, prj=""))
                    issues.append(f"{fmt}/{year}/{level}: level dir missing")
                    continue
                files = sorted(os.listdir(d))
                main_files = [f for f in files if f.lower().endswith((".shp", ".gpkg"))]
                if not main_files:
                    rows.append(dict(year=year, fmt=fmt, level=level, file="(no .shp/.gpkg)", n=0, prj=""))
                    issues.append(f"{fmt}/{year}/{level}: no main file, contents={files[:6]}")
                    continue
                for mf in main_files:
                    full = os.path.join(d, mf)
                    n = 0
                    prj = ""
                    if mf.lower().endswith(".shp"):
                        n = read_shp_feature_count(full)
                        prj_path = full[:-4] + ".prj"
                        if os.path.exists(prj_path):
                            prj = read_prj_text(prj_path)
                        else:
                            prj = "(no .prj file)"
                            issues.append(f"{fmt}/{year}/{level}/{mf}: no .prj")
                    else:
                        # gpkg：不解析，只记录存在
                        n = "gpkg"
                    if prj:
                        prj_set.setdefault(prj, []).append(f"{fmt}/{year}/{level}/{mf}")
                    rows.append(dict(year=year, fmt=fmt, level=level, file=mf, n=n, prj=prj[:80] + ("..." if len(prj) > 80 else "")))

    # 写清单 CSV
    inv_csv = os.path.join(OUT_DIR, "inventory_ctamap_v2_online.csv")
    with open(inv_csv, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["year", "fmt", "level", "file", "n", "prj"])
        w.writeheader()
        w.writerows(rows)

    # 写 CRS 声明去重表
    prj_csv = os.path.join(OUT_DIR, "crs_declarations.csv")
    with open(prj_csv, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["prj_text", "count", "first_occurrence"])
        for prj, occ in prj_set.items():
            w.writerow([prj, len(occ), occ[0]])

    # 汇总
    print(f"rows={len(rows)}  issues={len(issues)}")
    print(f"\n=== 唯一 .prj 声明（{len(prj_set)} 种）===")
    for prj, occ in prj_set.items():
        print(f"[{len(occ)} 次] {prj[:200]}")
    if issues:
        print(f"\n=== 异常（{len(issues)} 条）===")
        for i in issues:
            print(" -", i)
    print(f"\n输出: {inv_csv}\n      {prj_csv}")


if __name__ == "__main__":
    main()
