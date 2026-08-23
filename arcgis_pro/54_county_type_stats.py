# -*- coding: utf-8 -*-
"""
County-type counts per province
各省县级类型数量统计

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
feature_class = "T2024年初县级"

# 定义县级类类型列表
county_types = ['市辖区', '县级市', '县', '自治县', '旗', '自治旗', '林区', '特区','不统计']

# 创建一个嵌套的defaultdict来存储统计结果
stats = collections.defaultdict(lambda: collections.defaultdict(int))

# 使用SearchCursor来遍历要素类
with arcpy.da.SearchCursor(feature_class, ["省级", "县级类"]) as cursor:
    for row in cursor:
        province = row[0]
        county_type = row[1]
        stats[province][county_type] += 1

# 打印统计结果
print("各省级单位县级类统计结果：")
# 打印表头
header = "省级"
for type_name in county_types:
    header += f"\t{type_name}"
header += "\t总计"
print(header)

# 打印各省数据
for province, types in stats.items():
    # 计算总计时排除"不统计"项
    total = sum(count for type_name, count in types.items() if type_name != '不统计')
    line = province
    for type_name in county_types:
        line += f"\t{types[type_name]}"
    line += f"\t{total}"
    print(line)

# 计算总计
total_stats = collections.defaultdict(int)
for types in stats.values():
    for county_type, count in types.items():
        total_stats[county_type] += count

# 计算总数时排除"不统计"项
total_sum = sum(count for type_name, count in total_stats.items() if type_name != '不统计')

print("\n总计：")
for type_name in county_types:
    print(f"{type_name}: {total_stats[type_name]}")
print(f"总数: {total_sum}")
