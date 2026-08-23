# -*- coding: utf-8 -*-
"""
00b_verify_county_repair.py
用途：验证 CTAmapV2.0_2026.05.16\每年县级修复 的 27 个县级图层：
  - 要素数（与官方公报数量对照：2018=2851, 2024=2844, 2026=2845 等）
  - .prj 声明
并对比 v2_online 中 2018/2019 目录下可疑的 T2002_County_level.shp（判断是否为陈旧副本）。
只读，不修改任何数据文件。
"""
import os
import shapefile

REPAIR = r"Z:\Mywork\论文\CTAmap\CTAmap\CTAmapV2.0_2026.05.16\每年县级修复"
ONLINE = r"Z:\Mywork\论文\CTAmap\CTAmap\CTAmap_v2_online"

print("=== 每年县级修复 27 年要素数与 CRS ===")
for y in range(2000, 2027):
    shp = os.path.join(REPAIR, f"T{y}年初县级_4326.shp")
    if not os.path.exists(shp):
        print(y, "MISSING", shp)
        continue
    try:
        sf = shapefile.Reader(shp)
        n = len(sf)
        sf.close()
        prj_path = shp[:-4] + ".prj"
        prj = ""
        if os.path.exists(prj_path):
            with open(prj_path, encoding="utf-8", errors="replace") as f:
                prj = f.read().strip()
        print(f"{y}: n={n}  prj={'WGS84' if 'WGS_1984' in prj or 'WGS 84' in prj else prj[:60]}")
    except Exception as e:
        print(y, "ERROR", e)

print()
print("=== v2_online 可疑文件对比 ===")
for y in (2002, 2018, 2019):
    shp = os.path.join(ONLINE, "shp", str(y), "county_level", f"T2002_County_level.shp")
    if os.path.exists(shp):
        sf = shapefile.Reader(shp)
        n = len(sf)
        sf.close()
        print(f"shp/{y}/county_level/T2002_County_level.shp: n={n}")
    else:
        print(f"shp/{y}/county_level/: (no T2002 file)")

# 对照：正确年份文件
for y in (2002, 2018, 2019):
    shp = os.path.join(REPAIR, f"T{y}年初县级_4326.shp")
    sf = shapefile.Reader(shp)
    n = len(sf)
    sf.close()
    print(f"repair T{y}年初县级_4326.shp: n={n}")
