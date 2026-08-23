# -*- coding: utf-8 -*-
"""Test v3 matching: province disambiguation fixes Gulou false positives while
keeping Qujiang/Yancheng historical links."""
import sys, os, csv
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from docref_match_v3 import candidates_v3, tokens_field

EVENTS = r"Z:\Mywork\论文\CTAmap\CTAmap\CTAmapV2.0_2026.05.16\修复输出_20260817_DOCREF\change_events_v2.csv"
v2 = list(csv.DictReader(open(EVENTS, encoding="utf-8-sig")))

tests = [
    # (code, name, former, remark, 省级, 地级, year, expected_ids, bad_ids)
    ("440205", "曲江区", "", "", "广东省", "韶关市", 2020, ["EVT-2004-004"], []),
    ("411103", "郾城区", "", "", "河南省", "漯河市", 2020, ["EVT-2004-005"], []),
    ("610304", "陈仓区", "", "2003年撤销宝鸡县，设立陈仓区", "陕西省", "宝鸡市", 2020, ["EVT-2003-006"], []),
    ("410108", "惠济区", "", "2003年邙山区更名为惠济区", "河南省", "郑州市", 2020, ["EVT-2003-012"], []),
    # Gulou: 南京鼓楼区 must NOT match Kaifeng (河南) or Xuzhou (江苏徐州) 2005 events
    ("320106", "鼓楼区", "", "2013年撤销南京市鼓楼区、下关区，设立新的南京市鼓楼区", "江苏省", "南京市", 2020,
     ["EVT-2013-014"], ["EVT-2005-007", "EVT-2005-010"]),
    # 2000 layer 南京鼓楼区: should only get historical NEW-unit matches in Jiangsu
    ("320106", "鼓楼区", "", "", "江苏省", "南京市", 2000,
     ["EVT-2013-014", "EVT-2013-015"], ["EVT-2005-007", "EVT-2005-010"]),
]
for code, name, former, remark, prov, pre, year, expected, bad in tests:
    d = {"区划码": code, "地名": name, "曾用名": former, "备注": remark,
         "省级": prov, "地级": pre}
    res = candidates_v3(d, year, v2)
    got = [(r[1]["event_id"], r[1].get("approval_no_norm", "")) for r in res]
    got_ids = [g[0] for g in got]
    ok_exp = all(ev in got_ids for ev in expected)
    ok_bad = not any(ev in got_ids for ev in bad)
    print(f"{'OK ' if ok_exp and ok_bad else 'FAIL'} {name:6s} year={year} -> {got}")
