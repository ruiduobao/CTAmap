# -*- coding: utf-8 -*-
"""
03_ctamap_analysis.py
=====================
二审修改实证分析（只读，不改任何数据文件）：
A. 官方县级总数提取（行政区划代码数据 每年 统计表.mhtml，quoted-printable→gbk）
B. 变更事件统计（每年更新文档：事件表行数 + 批复时间去重数 + 变更方式分类）
C. 修复版县级数据按唯一 6 位代码计数（县级码/code 字段），与官方总数比对
D. CRS 实测比对：v2_online 县级层 vs 修复版(_4326) 同名单元质心偏移
E. 拓扑检查（修复版县级，样本年份）：无效几何/自重叠
输出：analysis_results/ 下各 CSV + console 汇总
"""
import os
import re
import csv
import quopri
import glob

BASE_DOCS = r"Z:\Mywork\论文\CTAmap\CTAmap\每年更新文档"
BASE_CODES = r"Z:\Mywork\论文\CTAmap\行政区划代码数据"
REPAIR = r"Z:\Mywork\论文\CTAmap\CTAmap\CTAmapV2.0_2026.05.16\每年县级修复"
ONLINE = r"Z:\Mywork\论文\CTAmap\CTAmap\CTAmap_v2_online"
OUTDIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "analysis_results")
os.makedirs(OUTDIR, exist_ok=True)


def extract_official_table(year):
    """从 行政区划代码数据\<year>年\...统计表.mhtml 提取县级合计与截至日期"""
    folder = os.path.join(BASE_CODES, f"{year}年")
    if not os.path.isdir(folder):
        return None
    cands = glob.glob(os.path.join(folder, "*统计表*.mhtml"))
    if not cands:
        return None
    raw = open(cands[0], encoding="utf-8", errors="replace").read()
    try:
        d = quopri.decodestring(raw.encode("latin1")).decode("gbk", errors="replace")
    except Exception:
        d = raw
    txt = re.sub(r"<[^>]+>", " ", d)
    txt = re.sub(r"\s+", " ", txt)
    m_date = re.search(r"截至([〇零一二三四五六七八九十]{4})年([〇零一二三四五六七八九十]{2})月([〇零一二三四五六七八九十]{2})日", txt)
    if not m_date:
        m_date = re.search(r"截至(\d{4})年(\d{1,2})月(\d{1,2})日", txt)
    date_s = ""
    if m_date:
        date_s = f"{m_date.group(1)}-{m_date.group(2)}-{m_date.group(3)}"
    # 县级合计：' 县级 ' 后跟 合计数字 + 类别分解
    i = txt.find("县级")
    if i < 0:
        return dict(year=year, date=date_s, county_total=None, breakdown="")
    seg = txt[i:i + 260]
    m = re.search(r"县级\s+(?:乡级\s+)?合计\s+行政区划单位\s+合计\s+行政区划单位\s+(\d+)", seg)
    if not m:
        # 结构：省级 地级 县级 乡级 合计...县级列的数字在'县级'之后
        m = re.search(r"县级\s*\D{0,20}?(\d{3,4})\s", seg)
    total = int(m.group(1)) if m else None
    return dict(year=year, date=date_s, county_total=total, breakdown=seg[:120])


def count_events_from_doc(year):
    """从每年更新文档统计事件：表格行（含批复时间）、去重批复时间、变更方式分类"""
    f = os.path.join(BASE_DOCS, f"{year}年初省市县行政区划数据.md")
    if not os.path.exists(f):
        return None
    text = open(f, encoding="utf-8", errors="replace").read()
    rows = 0
    dates = set()
    methods = {}
    for line in text.split("\n"):
        if not line.strip().startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 5 or cells[0] in ("原行政单位", "---", "原行政单位" + "---"):
            continue
        if "---" in cells[0]:
            continue
        # 事件行：第3列是批复时间（如 '1月5日'）
        if re.match(r"^\d{1,2}月\d{1,2}日", cells[2]):
            rows += 1
            dates.add((cells[1], cells[2]))
            method = cells[3]
            key = "更名" if "更名" in method else ("撤销" if "撤销" in method else
                  ("设立" if "设立" in method else "其他"))
            methods[key] = methods.get(key, 0) + 1
    return dict(year=year, events=rows, distinct_approvals=len(dates), methods=methods)


# ============ A. 官方总数 ============
print("=== A. 官方县级总数（行政区划统计表）===")
official = []
for y in range(2000, 2026):
    r = extract_official_table(y)
    official.append(r)
    if r and r["county_total"]:
        print(f"  folder {y}年 统计表截至 {r['date']}: 县级合计 = {r['county_total']}")
    else:
        print(f"  folder {y}年: {r}")

# ============ B. 事件统计 ============
print("\n=== B. 每年更新文档事件统计 ===")
events = []
for y in range(2000, 2026):
    r = count_events_from_doc(y)
    events.append(r)
    if r:
        print(f"  {y}年: 事件 {r['events']} 条, 去重批复 {r['distinct_approvals']} 个, 方式 {r['methods']}")
tot_ev = sum(r["events"] for r in events if r)
tot_da = sum(r["distinct_approvals"] for r in events if r)
print(f"  总计: 事件 {tot_ev} 条, 去重批复(省+日期) {tot_da} 个")

# ============ C. 修复版唯一代码计数 vs 官方 ============
print("\n=== C. 修复版县级唯一 6 位代码计数 vs 官方 ===")
import shapefile
cmp_rows = []
for y in range(2000, 2027):
    shp = os.path.join(REPAIR, f"T{y}年初县级_4326.shp")
    try:
        sf = shapefile.Reader(shp, encoding="gbk")
    except Exception:
        sf = shapefile.Reader(shp)
    records = sf.records()
    fields = [f[0] for f in sf.fields[1:]]
    code_idx = None
    for cand in ("code", "区划码", "县级码"):
        if cand in fields:
            code_idx = fields.index(cand)
            break
    codes = set()
    for rec in records:
        c = str(rec[code_idx]).strip()
        if re.fullmatch(r"\d{6}", c):
            codes.add(c)
    sf.close()
    # 官方口径：CTAmap year-Y 层 = 截至 Y-1 年末 = 官方统计表 folder Y-1 年（若其表截至 Y-1-12-31）
    off = None
    for r in official:
        if r and r["date"] and r["county_total"] and r["date"].startswith(f"{y-1}-12-31"):
            off = r["county_total"]
    n_rec = len(records)
    cmp_rows.append(dict(year=y, features=n_rec, unique_codes=len(codes), official_end_prev_year=off))
    print(f"  CTAmap {y} 层: 要素 {n_rec}, 唯一代码 {len(codes)}, 官方(截至{y-1}年末) {off}")

# ============ D. CRS 实测比对 ============
print("\n=== D. CRS 实测：v2_online 县级 vs 修复版(_4326) 质心偏移 ===")
try:
    import geopandas as gpd
    for y in (2000, 2005, 2010, 2015, 2018):
        a = os.path.join(ONLINE, "shp", str(y), "county_level", "T2002_County_level.shp")
        b = os.path.join(REPAIR, f"T{y}年初县级_4326.shp")
        if not (os.path.exists(a) and os.path.exists(b)):
            print(f"  {y}: 跳过（文件缺）")
            continue
        ga = gpd.read_file(a)
        gb = gpd.read_file(b)
        # 统一用 code/区划码 匹配
        cola = "code" if "code" in ga.columns else "区划码"
        colb = "code" if "code" in gb.columns else "区划码"
        ga["_c"] = ga[cola].astype(str).str.strip()
        gb["_c"] = gb[colb].astype(str).str.strip()
        m = ga.set_index("_c").geometry.centroid.to_crs(4326).join(
            gb.set_index("_c").geometry.centroid.to_crs(4326), lsuffix="_a", rsuffix="_b", how="inner")
        d = m.geometry_a.distance(m.geometry_b)
        # 距离转米（近似：1度≈111km，取中纬度）
        d_km = d * 111
        print(f"  {y}: 匹配 {len(m)} 个单元; 质心偏移均值 {d_km.mean():.3f} km, 中位 {d_km.median():.3f} km, 最大 {d_km.max():.3f} km")
except Exception as e:
    print("  CRS 比对失败:", e)

# ============ E. 拓扑检查（样本年份） ============
print("\n=== E. 拓扑检查（修复版县级，样本年份）===")
try:
    import geopandas as gpd
    from shapely.validation import explain_validity
    for y in (2000, 2005, 2010, 2015, 2020, 2026):
        b = os.path.join(REPAIR, f"T{y}年初县级_4326.shp")
        gb = gpd.read_file(b)
        invalid = sum(1 for g in gb.geometry if not g.is_valid)
        # 自重叠：pairwise intersection 太重，用 invalid 数 + 快速 unary_union 面积对比
        total_area = gb.geometry.area.sum()
        try:
            union_area = gb.geometry.unary_union.area
            overlap_ratio = (total_area - union_area) / total_area if total_area else 0
        except Exception:
            overlap_ratio = None
        print(f"  {y}: 要素 {len(gb)}, 无效几何 {invalid}, 面积重叠比 {overlap_ratio if overlap_ratio is None else round(overlap_ratio*100, 4)}%")
except Exception as e:
    print("  拓扑检查失败:", e)

# 输出 CSV
with open(os.path.join(OUTDIR, "official_county_totals.csv"), "w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f)
    w.writerow(["folder_year", "table_asof_date", "county_total"])
    for r in official:
        if r:
            w.writerow([r["year"], r["date"], r["county_total"]])
with open(os.path.join(OUTDIR, "event_counts_per_year.csv"), "w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f)
    w.writerow(["year", "events", "distinct_approvals", "rename", "abolish", "establish", "other"])
    for r in events:
        if r:
            m = r["methods"]
            w.writerow([r["year"], r["events"], r["distinct_approvals"],
                        m.get("更名", 0), m.get("撤销", 0), m.get("设立", 0), m.get("其他", 0)])
with open(os.path.join(OUTDIR, "county_code_counts.csv"), "w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f)
    w.writerow(["ctamap_layer_year", "feature_count", "unique_6digit_codes", "official_count_end_of_prev_year"])
    for r in cmp_rows:
        w.writerow([r["year"], r["features"], r["unique_codes"], r["official_end_prev_year"]])
print("\n输出目录:", OUTDIR)
