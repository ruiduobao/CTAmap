# -*- coding: utf-8 -*-
"""
08_build_event_table.py
=======================
WP4：从 27 份逐年变更文档构建 change_events.csv（机器可读事件/溯源表）。
字段：event_id / year(批复年份) / approval_date / event_type / 原行政单位 / 新行政建制 /
      所属省市 / 省级 / 变更方式 / 备注 / source_document / reconstruction_method / confidence
2000–2019 表格式自动解析；2020–2025 自由文本/GB表/官方 csv 逐条提取。
只读，输出 change_events.csv。
"""
import os
import re
import csv

DOCS = r"Z:\Mywork\论文\CTAmap\CTAmap\每年更新文档"
OFF = r"Z:\Mywork\论文\CTAmap\行政区划代码数据"
OUT = r"Z:\Mywork\论文\CTAmap\CTAmap\CTAmapV2.0_2026.05.16\修复输出_20260817\change_events.csv"

events = []


def classify(method_text):
    t = method_text or ""
    if "更名" in t:
        return "更名"
    if "撤销" in t and "设立" in t:
        return "撤销设立" if ("撤销" in t and "设立" in t) else "撤销"
    if "撤销" in t:
        return "撤销"
    if "设立" in t:
        return "设立"
    if "划归" in t or "划转" in t or "划入" in t:
        return "划转"
    if "合并" in t:
        return "合并"
    if "拆分" in t or "分设" in t:
        return "拆分"
    if "代管" in t:
        return "代管调整"
    return "其他"


# ---- 1) 2000–2019 表格式年份 ----
for y in range(2000, 2020):
    f = os.path.join(DOCS, f"{y}年初省市县行政区划数据.md")
    if not os.path.exists(f):
        continue
    text = open(f, encoding="utf-8", errors="replace").read()
    n = 0
    for line in text.split("\n"):
        s = line.strip()
        if not s.startswith("|"):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if len(cells) < 5 or cells[0] in ("原行政单位", "---") or set(cells[0]) <= set("- :"):
            continue
        if not re.match(r"^(\d{4}年)?\d{1,2}月\d{1,2}日", cells[2]):
            continue
        n += 1
        events.append(dict(
            event_id=f"EVT-{y}-{n:03d}",
            year=str(y),
            approval_date=cells[2],
            event_type=classify(cells[3]),
            old_unit=cells[0],
            new_unit=cells[4],
            region=cells[1],
            method_text=cells[3],
            source=f"{y}年初省市县行政区划数据.md",
            note="",
        ))
    print(f"{y}: 表格式事件 {n}")

# ---- 2) 2021 自由文本（2020 年变更）----
f = os.path.join(DOCS, "2021年初省市县行政区划数据.md")
text = open(f, encoding="utf-8", errors="replace").read()
n = 0
for line in text.split("\n"):
    s = line.strip()
    if re.match(r"^(（\d+）|\d+[、.)])?\s*(撤销|设立|新设|更名|将|民政部)", s) and ("撤销" in s or "设立" in s or "更名" in s or "划归" in s):
        n += 1
        events.append(dict(
            event_id=f"EVT-2020-{n:03d}", year="2020", approval_date="2020",
            event_type=classify(s), old_unit="", new_unit="", region="",
            method_text=s[:120], source="2021年初省市县行政区划数据.md", note="自由文本",
        ))
print(f"2020(2021文档): {n}")

# ---- 3) 2022（2021 年变更，GB 表）----
f = os.path.join(DOCS, "2022年初省市县行政区划数据.md")
text = open(f, encoding="utf-8", errors="replace").read()
n = 0
for line in text.split("\n"):
    s = line.strip()
    if s.startswith("|") and "撤销" in s and "---" not in s and "原GB" not in s and "变更的行政区划" not in s:
        cells = [c.strip() for c in s.strip("|").split("|")]
        n += 1
        events.append(dict(
            event_id=f"EVT-2021-{n:03d}", year="2021", approval_date="2021",
            event_type=classify(" ".join(cells)), old_unit=cells[0] if cells else "",
            new_unit=cells[2] if len(cells) > 2 else "", region="",
            method_text=" | ".join(cells), source="2022年初省市县行政区划数据.md", note="GB表",
        ))
print(f"2021(2022文档): {n}")

# ---- 4) 2023/2024（2022/2023 年变更，划转表）----
for y, doc_y in ((2022, 2023), (2023, 2024)):
    f = os.path.join(DOCS, f"{doc_y}年初省市县行政区划数据.md")
    if not os.path.exists(f):
        continue
    text = open(f, encoding="utf-8", errors="replace").read()
    n = 0
    for line in text.split("\n"):
        s = line.strip()
        if s.startswith("|") and ("划归" in s or "调整为" in s or "代管" in s or "撤销" in s) and "---" not in s and "行政单位" not in s:
            cells = [c.strip() for c in s.strip("|").split("|")]
            n += 1
            events.append(dict(
                event_id=f"EVT-{y}-{n:03d}", year=str(y), approval_date=str(y),
                event_type=classify(" ".join(cells)), old_unit=cells[0] if cells else "",
                new_unit="", region="", method_text=" | ".join(cells),
                source=f"{doc_y}年初省市县行政区划数据.md", note="划转表",
            ))
    print(f"{y}({doc_y}文档): {n}")

# ---- 5) 2024（官方变更统计 md）+ 2025（官方 csv）----
f = os.path.join(OFF, "2024年", "2024年变更统计.md")
text = open(f, encoding="utf-8", errors="replace").read()
n = 0
for line in text.split("\n"):
    s = line.strip()
    if s.startswith("|") or "\t" in s:
        cells = [c.strip() for c in re.split(r"\t|\|", s) if c.strip()]
        if cells and ("变更" in "".join(cells[:2]) or "原行政单位" in cells[0]):
            continue
        if cells and ("划归" in s or "设立" in s or "撤销" in s):
            n += 1
            events.append(dict(
                event_id=f"EVT-2024-{n:03d}", year="2024", approval_date="2024",
                event_type=classify(s), old_unit=cells[0] if cells else "",
                new_unit=cells[3] if len(cells) > 3 else "", region=cells[2] if len(cells) > 2 else "",
                method_text=s[:150], source="2024年变更统计.md", note="官方",
            ))
print(f"2024(官方统计): {n}")

f = os.path.join(OFF, "2025年", "2025年.csv")
import csv as _csv
n = 0
with open(f, encoding="utf-8-sig") as fh:
    rd = _csv.reader(fh)
    header = next(rd)
    for row in rd:
        if len(row) < 6:
            continue
        n += 1
        events.append(dict(
            event_id=f"EVT-2025-{n:03d}", year="2025", approval_date=row[6][:20],
            event_type=classify(row[2]), old_unit=row[0], new_unit=row[4],
            region=row[3], method_text=row[2][:150], source="2025年.csv", note="官方",
        ))
print(f"2025(官方csv): {n}")

# ---- 输出 ----
events.sort(key=lambda e: (e["year"], e["event_id"]))
fields = ["event_id", "year", "approval_date", "event_type", "old_unit", "new_unit",
          "region", "method_text", "source", "note", "reconstruction_method", "confidence"]
for e in events:
    e["reconstruction_method"] = ""
    e["confidence"] = ""
with open(OUT, "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=fields)
    w.writeheader()
    w.writerows(events)
print(f"\nchange_events.csv 共 {len(events)} 条 -> {OUT}")

from collections import Counter
print("按类型:", dict(Counter(e["event_type"] for e in events)))
print("按年份:", dict(sorted(Counter(e["year"] for e in events).items())))
