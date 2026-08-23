# -*- coding: utf-8 -*-
"""
Map Chinese county types to the English TYPE_3 field
县级类对照到英文 TYPE_3 属性

Extracted from the production notes "CTAmap数据处理的代码.md".
Runs in ArcGIS Pro (arcpy). Paths, codes and names below are production examples; adjust before reuse.
# Terminology updated to match the revised manuscript: Special Administrative Region,
# Prefecture-level city, County-level city (formerly Special District / Prefecture City / County City).
"""

import arcpy

# 定义工作空间
workspace = r"F:\PAPER\SHENGSHIXIAN\shengshixian\shengshxiain.gdb"
arcpy.env.workspace = workspace

# 要素类名称
feature_class = "T2009年县级"

# 定义县级类型对应关系字典
type_mapping = {
    "市辖区": "District",
    "旗": "Banner",
    "县": "County",
    "自治旗": "Autonomous Banner",
    "县级市": "County-level city",
    "林区": "Forestry Area",
    "自治县": "Autonomous County",
    "特区": "Special District",
    "不统计": "NULL"
}

# 更新要素属性的函数
def update_type3(feature_class):
    count = 0
    with arcpy.da.UpdateCursor(feature_class, ["县级类", "TYPE_3"]) as cursor:
        for row in cursor:
            county_type = row[0]  # 县级类
            if county_type in type_mapping:
                row[1] = type_mapping[county_type]  # 更新 TYPE_3
                cursor.updateRow(row)
                count += 1
    return count

# 执行更新并显示结果
try:
    updated_count = update_type3(feature_class)
    print(f"更新完成，共更新了 {updated_count} 条记录。")
except Exception as e:
    print(f"更新过程中出现错误: {str(e)}")
