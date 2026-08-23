# -*- coding: utf-8 -*-
"""
Prefecture-type counts per province
各省地级类型数量统计

Extracted from the production notes "CTAmap数据处理的代码.md".
Runs in ArcGIS Pro (arcpy). Paths, codes and names below are production examples; adjust before reuse.
"""

# -*- coding: utf-8 -*-
import arcpy
import collections

# 设置工作空间
workspace = r"F:\PAPER\SHENGSHIXIAN\shengshixian\shengshxiain.gdb"
arcpy.env.workspace = workspace

# 要素类名称
feature_class = "T2015年初地级"

# 创建一个嵌套的defaultdict来存储统计结果
stats = collections.defaultdict(lambda: collections.defaultdict(int))

# 使用SearchCursor来遍历要素类
with arcpy.da.SearchCursor(feature_class, ["省级", "地级类"]) as cursor:
    for row in cursor:
        province = row[0]
        city_type = row[1]
        stats[province][city_type] += 1

# 打印统计结果
print("各省级单位地级类统计结果：")
print("省级\t地级市\t地区\t自治州\t盟\t不统计\t总计")
for province, types in stats.items():
    total = sum(types.values())
    print(f"{province}\t{types['地级市']}\t{types['地区']}\t{types['自治州']}\t{types['盟']}\t{types['不统计']}\t{total}")

# 计算总计
total_stats = collections.defaultdict(int)
for types in stats.values():
    for city_type, count in types.items():
        total_stats[city_type] += count

total_sum = sum(total_stats.values())
print("\n总计：")
print(f"地级市: {total_stats['地级市']}")
print(f"地区: {total_stats['地区']}")
print(f"自治州: {total_stats['自治州']}")
print(f"盟: {total_stats['盟']}")
print(f"不统计: {total_stats['不统计']}")
print(f"总数: {total_sum}")
