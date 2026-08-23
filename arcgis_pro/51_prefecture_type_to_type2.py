# -*- coding: utf-8 -*-
"""
Map Chinese prefecture types to the English TYPE_2 field
地级类对照到英文 TYPE_2 属性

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
feature_class = "T2014年县级"

# 定义地级类型对应关系字典
type_mapping = {
    "地级市": "Prefecture-level city",
    "地区": "Prefecture",
    "自治州": "Autonomous Prefecture",
    "盟": "League",
    "不统计": "NULL"
}

# 更新要素属性的函数
def update_type2(feature_class):
    count = 0
    with arcpy.da.UpdateCursor(feature_class, ["地级类", "TYPE_2"]) as cursor:
        for row in cursor:
            prefecture_type = row[0]  # 地级类
            if prefecture_type in type_mapping:
                row[1] = type_mapping[prefecture_type]  # 更新 TYPE_2
                cursor.updateRow(row)
                count += 1
    return count

# 执行更新并显示结果
try:
    updated_count = update_type2(feature_class)
    print(f"更新完成，共更新了 {updated_count} 条记录。")
except Exception as e:
    print(f"更新过程中出现错误: {str(e)}")
