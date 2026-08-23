# -*- coding: utf-8 -*-
"""
List the districts/counties of a given province
列出某省的市辖区/县

Extracted from the production notes "CTAmap数据处理的代码.md".
Runs in ArcGIS Pro (arcpy). Paths, codes and names below are production examples; adjust before reuse.
"""

# -*- coding: utf-8 -*-
import arcpy

# 设置工作空间
workspace = r"F:\PAPER\SHENGSHIXIAN\shengshixian\shengshxiain.gdb"
arcpy.env.workspace = workspace

# 要素类名称
feature_class = "T2009年县级"

# 使用SearchCursor来查询浙江省的市辖区
print("浙江省的市辖区列表：")
with arcpy.da.SearchCursor(feature_class, ["地名", "县级类"], 
                         "省级 = '浙江省' AND 县级类 = '市辖区'") as cursor:
    for row in cursor:
        print(row[0])  # 打印地名
