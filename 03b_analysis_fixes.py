# -*- coding: utf-8 -*-
"""
03b_analysis_fixes.py
=====================
修复与扩展 03 分析：
A. 官方县级总数：quopri 直接解码 + 全文本正则（县级合计 = 第一个 'N 数字 市辖区' 组合）
B. 事件统计：兼容 2013 年 '2013年1月18日' 格式 + 2020-2024 自由文本行计数
C. CRS 比对：pandas merge 修复
D. 代码差异归因：CTAmap 2026 唯一代码 vs 官方 2845，列出多余代码与名称
E. 每年更新概况首句摘录（供回复信引用）
"""
import os
import re
import csv
import quopri
import glob
import shapefile

BASE_DOCS = r"Z:\Mywork\论文\CTAmap\CTAmap\每年更新文档"
BASE_CODES = r"Z:\Mywork\论文\CTAmap\行政区划代码数据"
REPAIR = r"Z:\Mywork\论文\CTAmap\CTAmap\CTAmapV2.0_2026.05.16\每年县级修复"
ONLINE = r"Z:\Mywork\论文\CTAmap\CTAmap\CTAmap_v2_online"
OUTDIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "analysis_results")
os.makedirs(OUTDIR, exist_ok=True)


def decode_mhtml(path):
    raw = open(path, encoding="utf-8", errors="replace").read()
    try:
        return quopri.decodestring(raw).decode("gbk", errors="replace")
    except Exception:
        return raw


def extract_official_table(year):
    folder = os.path.join(BASE_CODES, f"{year}年")
    if not os.path.isdir(folder):
        return None
    cands = glob.glob(os.path.join(folder, "*统计表*.mhtml"))
    if not cands:
        return None
    d = decode_mhtml(cands[0])
    txt = re.sub(r"<[^>]+>", " ", d)
    txt = re.sub(r"\s+", " ", txt)
    m_date = re.search(r"截至(\d{4})年(\d{1,2})月(\d{1,2})日", txt) or \
             re.search(r"截至([〇零一二三四五六七八九十]{4})年([〇零一二三四五六七八九十]{1,2})月([〇零一二三四五六七八九十]{1,2})日", txt)
    date_s = "-".join(m_date.groups()) if m_date else ""
    # 县级合计 = 第一个 "NNNN MMM 市辖区" 组合中的 NNNN
    total = None
    m = re.search(r"(\d{3,4})\s+(\d{1,3})\s*市辖区", txt)
    if m:
        total = int(m.group(1))
    return dict(year=year, date=date_s, county_total=total)


def count_events(year):
    f = os.path.join(BASE_DOCS, f"{year}年初省市县行政区划数据.md")
    if not os.path.exists(f):
        return None
    text = open(f, encoding="utf-8", errors="replace").read()
    rows = 0
    dates = set()
    # 表格式事件行（2000-2019 及 2013 的 6 列带年份批复时间）
    for line in text.split("\n"):
        s = line.strip()
        if not s.startswith("|"):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if len(cells) < 5:
            continue
        if cells[0] in ("原行政单位",) or set(cells[0]) <= set("- :"):
            continue
        # 批复时间在第 3 列：'1月5日' 或 '2013年1月18日'
        if re.match(r"^(\d{4}年)?\d{1,2}月\d{1,2}日", cells[2]):
            rows += 1
            dates.add((cells[1], cells[2]))
    # 自由文本年（2020-2024 等）：每行以 撤销/设立/新设/更名 开头且含关键动词 = 1 事件
    ft = 0
    if rows == 0:
        for line in text.split("\n"):
            s = line.strip()
            if re.match(r"^(（\d+）)?\s*(撤销|设立|新设|更名|将)", s) and ("撤销" in s or "设立" in s or "更名" in s):
                ft += 1
    overview = ""
    m = re.search(r"## 更新概况\s*\n+(.+?)[。\n]", text)
    if m:
        overview = m.group(1).strip()
    return dict(year=year, table_events=rows, text_events=ft,
                events=rows + ft, overview=overview)


print("=== A. 官方县级总数 ===")
official = []
for y in range(2000, 2026):
    r = extract_official_table(y)
    official.append(r)
    if r and r["county_total"]:
        print(f"  folder {y}年 截至 {r['date']}: 县级合计 = {r['county_total']}")
    else:
        print(f"  folder {y}年: 无统计表或解析失败")

print("\n=== B. 事件统计（表格式+自由文本）===")
events = []
for y in range(2000, 2026):
    r = count_events(y)
    events.append(r)
    print(f"  {y}年: 表 {r['table_events']} + 文本 {r['text_events']} = {r['events']} | 概况: {r['overview'][:60]}")
tot = sum(r["events"] for r in events)
print(f"  总计事件: {tot}")

print("\n=== C. CRS 比对（pandas merge）===")
try:
    import geopandas as gpd
    for y in (2000, 2005, 2010, 2015, 2018):
        a = os.path.join(ONLINE, "shp", str(y), "county_level", "T2002_County_level.shp")
        b = os.path.join(REPAIR, f"T{y}年初县级_4326.shp")
        if not (os.path.exists(a) and os.path.exists(b)):
            print(f"  {y}: 跳过")
            continue
        ga = gpd.read_file(a)
        gb = gpd.read_file(b)
        cola = "code" if "code" in ga.columns else "区划码"
        colb = "code" if "code" in gb.columns else "区划码"
        ca = ga[[cola, "geometry"]].copy()
        cb = gb[[colb, "geometry"]].copy()
        ca["code"] = ca[cola].astype(str).str.strip()
        cb["code"] = cb[colb].astype(str).str.strip()
        ca["centroid"] = ca.geometry.centroid
        cb["centroid"] = cb.geometry.centroid
        m = ca[["code", "centroid"]].merge(cb[["code", "centroid"]], on="code", suffixes=("_a", "_b"))
        dist = m.centroid_a.distance(m.centroid_b) * 111  # 近似 km
        print(f"  {y}: 匹配 {len(m)} 单元; 质心偏移均值 {dist.mean():.4f} km, 中位 {dist.median():.4f}, 最大 {dist.max():.4f}")
except Exception as e:
    print("  CRS 比对失败:", type(e).__name__, e)

print("\n=== D. 2026 层代码差异归因 ===")
try:
    sf = shapefile.Reader(os.path.join(REPAIR, "T2026年初县级_4326.shp"))
    fields = [f[0] for f in sf.fields[1:]]
    code_i = fields.index("code") if "code" in fields else fields.index("区划码")
    name_i = fields.index("地名")
    type_i = fields.index("县级类")
    allcodes = []
    for rec in sf.records():
        c = str(rec[code_i]).strip()
        if re.fullmatch(r"\d{6}", c):
            allcodes.append((c, rec[name_i], rec[type_i]))
    sf.close()
    from collections import Counter
    cnt = Counter(c for c, _, _ in allcodes)
    dups = {c: n for c, n in cnt.items() if n > 1}
    print(f"  总要素 {len(allcodes)}, 唯一代码 {len(cnt)}, 重复代码 {dups}")
    # 港澳台与特殊前缀
    special = [x for x in allcodes if x[0].startswith(("71", "81", "82"))]
    print(f"  港澳台(71/81/82)条目: {len(special)}")
    for c, n, t in sorted(set(special)):
        print(f"    {c} {n} ({t})")
    xinjiang = [x for x in allcodes if x[0].startswith("65")]
    print(f"  新疆(65)条目数: {len(xinjiang)}")
    # 与官方 2845 的差值来源：列出唯一代码并查看
    print(f"  官方口径(end-2025) = 2845, 数据唯一代码 = {len(cnt)}, 差 = {len(cnt)-2845}")
except Exception as e:
    print("  D 失败:", type(e).__name__, e)

# 输出
with open(os.path.join(OUTDIR, "official_county_totals_v2.csv"), "w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f)
    w.writerow(["folder_year", "table_asof_date", "county_total"])
    for r in official:
        if r:
            w.writerow([r["year"], r["date"], r["county_total"]])
with open(os.path.join(OUTDIR, "event_counts_v2.csv"), "w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f)
    w.writerow(["year", "table_events", "text_events", "events", "overview"])
    for r in events:
        w.writerow([r["year"], r["table_events"], r["text_events"], r["events"], r["overview"]])
print("\ndone.")
