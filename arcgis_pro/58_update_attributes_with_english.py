# -*- coding: utf-8 -*-
"""
Full attribute update for an adjustment year, including English names
调整年属性整体更新（含英文名字段）

Extracted from the production notes "CTAmap数据处理的代码.md".
Runs in ArcGIS Pro (arcpy). Paths, codes and names below are production examples; adjust before reuse.
"""

# -*- coding: utf-8 -*-

import arcpy

# 需要寻找的2013年行政区划代码
find_code = "320107"
# 地名
name = "下关区"
# 新的区划码
code = "320107"
# 县级类 县 县级市 市辖区 旗 自治旗
xianji_lei = "市辖区"
# ENG_NAME
ENG_NAME = "Xiaguan"
# VAR_NAME
VAR_NAME = "Xià Guān"
# TYPE_3  County District County City
TYPE_3 = "District"

# 定义工作空间
workspace = r"F:\Baidusyndisk\论文\CT\amap\工程文件\2013年前行政区划数据\2013年前行政区划数据.gdb"
arcpy.env.workspace = workspace

# 要素类名称
feature_class = "T2013年初县级"

# 更新要素属性的函数
def update_attributes(feature_class):
    modified = False
    with arcpy.da.UpdateCursor(feature_class, ["地名", "区划码", "县级", "县级码", "县级类", "ENG_NAME", "VAR_NAME", "code", "NAME_3", "VAR_NAME3", "code_3", "TYPE_3"]) as cursor:
        for row in cursor:
            if row[cursor.fields.index("区划码")] == find_code:
                row[cursor.fields.index("地名")] = name    # 地名
                row[cursor.fields.index("县级")] = name    # 县级名称
                row[cursor.fields.index("县级码")] = code    # 县级码
                row[cursor.fields.index("县级类")] = xianji_lei  # 县级类
                row[cursor.fields.index("ENG_NAME")] = ENG_NAME  # 英文名
                row[cursor.fields.index("VAR_NAME")] = VAR_NAME  # VAR_NAME
                row[cursor.fields.index("code")] = code
                row[cursor.fields.index("NAME_3")] = ENG_NAME
                row[cursor.fields.index("VAR_NAME3")] = VAR_NAME
                row[cursor.fields.index("code_3")] = code
                row[cursor.fields.index("TYPE_3")] = TYPE_3
            
                cursor.updateRow(row)
                modified = True
    return modified

# 更新要素类并记录修改信息
if update_attributes(feature_class):
    print(f"{feature_class} 信息已修改。")

print("更新完成。")
