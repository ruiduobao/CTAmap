# -*- coding: utf-8 -*-
"""
Attribute update for an adjustment year, without English names
调整年属性更新（不含英文名字段）

Extracted from the production notes "CTAmap数据处理的代码.md".
Runs in ArcGIS Pro (arcpy). Paths, codes and names below are production examples; adjust before reuse.
"""

# -*- coding: utf-8 -*-

import arcpy

# 需要寻找的2013年行政区划代码
find_code = "230833"
# 地名
name = "抚远市"
# 新的区划码
code = "230883"
# 县级类 县 县级市 市辖区 旗 自治旗
xianji_lei = "县级市"
# TYPE_3  County District County City
TYPE_3 = "County City"

# 定义工作空间
workspace = r"F:\PAPER\SHENGSHIXIAN\shengshixian\shengshxiain.gdb"
arcpy.env.workspace = workspace

# 要素类名称
feature_class = "T2024年初县级"

# 更新要素属性的函数
def update_attributes(feature_class):
    modified = False
    with arcpy.da.UpdateCursor(feature_class, ["区划码", "地名", "县级", "县级码", "县级类", "code", "code_3", "TYPE_3", "区划码"]) as cursor:
        for row in cursor:
            if row[0] == find_code:
                row[cursor.fields.index("地名")] = name  # 地名
                row[cursor.fields.index("县级")] = name  # 县级名称
                row[cursor.fields.index("县级码")] = code  # 县级码
                row[cursor.fields.index("县级类")] = xianji_lei  # 县级类
                row[cursor.fields.index("code")] = code
                row[cursor.fields.index("code_3")] = code
                row[cursor.fields.index("TYPE_3")] = TYPE_3
                row[cursor.fields.index("区划码")] = code
          
                cursor.updateRow(row)
                modified = True
    return modified

# 更新要素类并记录修改信息
if update_attributes(feature_class):
    print(f"{feature_class} 信息已修改。")

print("更新完成。")
