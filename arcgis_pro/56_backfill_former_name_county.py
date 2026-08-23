# -*- coding: utf-8 -*-
"""
Backfill FORMER_NM and REMARKS for a county-to-district conversion across 2014-2023
县级撤县设区：回填曾用名与备注（2014-2023 年图层）

Extracted from the production notes "CTAmap数据处理的代码.md".
Runs in ArcGIS Pro (arcpy). Paths, codes and names below are production examples; adjust before reuse.
"""

# -*- coding: utf-8 -*-

import arcpy

#需要寻找的行政区划代码
find_code="370812"
#曾用名
old_name="兖州市"
#备注
note="2013年撤销兖州市，设立兖州区"


# 定义工作空间
workspace = r"F:\Baidusyndisk\论文\CT\amap\工程文件\2013年前行政区划数据\2013年前行政区划数据.gdb"
arcpy.env.workspace = workspace

# 要素类名称
feature_classes = [f"T{year}年县级" for year in range(2014, 2024)]

def update_attributes(feature_class):
    modified = False
    with arcpy.da.UpdateCursor(feature_class, ["区划码", "曾用名", "备注"]) as cursor:
        for row in cursor:
            if row[0] == find_code:
                if not row[1].strip() and not row[2].strip():  # 检查 "曾用名" 和 "备注" 是否为空或仅包含空格
                    row[cursor.fields.index("曾用名")] =  old_name # 更新曾用名
                    row[cursor.fields.index("备注")] =  note # 更新备注信息
                
                    cursor.updateRow(row)
                    modified = True
                else:
                    print(f"{feature_class} 已存在信息 - 曾用名: {row[1]}, 备注: {row[2]}")
    return modified


# 对每个要素类进行更新并记录修改信息
for fc in feature_classes:
    if update_attributes(fc):
        print(f"{fc} 信息已修改。")
    else:
        print(f"{fc} 信息未修改。")

print("更新完成。")
