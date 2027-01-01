# CTAmap 数据生产与验证脚本

[English](README.md) | **简体中文**

本仓库包含 **CTAmap**（中国 2000–2026 年连续行政区划矢量数据集）的属性修复、事件溯源与验证脚本。配套数据集发布在 Zenodo（见论文 Data Availability）。

[补充表 S6–S11 的验证脚本](validation/README.md) 提供历史检查点和跨年比较的复算方法。

## 背景

CTAmap 是逐年快照的省/地/县三级行政区划矢量数据集（27 年 × 3 级，SHP + GeoPackage），每年 Y 图层 = Y 年 1 月 1 日 00:00 状态（即 Y−1 年末状态）。本仓库脚本用于：

1. 属性修复与审计（双语属性、跨级一致性、官方代码表逐年核对）；
2. 时序对账（相邻年度层衔接）；
3. 事件表与文号索引构建（含官方 URL 网络核对）；
4. `DOC_REF` 字段写入（DBF 二进制追加，不破坏原属性与几何）；
5. 验证实验（几何精度、统计口径、稳健性、拓扑）。

## 目录结构

```
├── 00-05 系列         盘点/分析/属性审计（03_ctamap_analysis、05_attribute_audit 等）
├── 06_fix_attributes.py            主属性修复脚本（P1–P8、C1–C4）
├── 07_verify_official_codes.py     官方年度代码表逐年比对
├── 08_build_event_table.py         从逐年变更文档构建事件表 change_events.csv
├── 10_extra_audit.py               补充属性审计（code_3/NAME_3 等）
├── 11_temporal_reconcile.py        相邻层时序对账
├── 12_extract_document_index.py    从年度文档提取文号/公告依据
├── 13_verify_and_build_docrefs.py  网络核对文号 + 生成文号索引
├── 15_build_docref_binary.py       DOC_REF 字段二进制追加（核心，含匹配逻辑）
├── 16_enrich_official_urls.py      用事件单位名匹配官方年度变更页回填 URL
├── 20_wp5c_standard_map_validation.py   几何精度验证（官方标准地图 GS 2024-0650）
├── 21_wp5e_statistical_code_crosscheck.py  统计口径核对（NBS 12 位统计码）
├── 22_wp5d_tolerance_robustness.py       容差三档稳健性
├── 24_wp5d_building_block_substitution.py 建筑块替代稳健性
├── 26-29 系列          DOC_REF 匹配逻辑测试与干跑
├── 30_supplement_prefecture_events.py  补录 2000–2003 地级调整事件
├── docref_match_v3.py  DOC_REF 要素—事件匹配核心逻辑（可复用模块）
├── arcgis_pro/         ArcGIS Pro（ArcPy）脚本（50–59）：中英类型对照（TYPE_1/2/3）、
│                      逐事件属性与曾用名/备注回填、类型数量统计
└── requirements.txt    依赖清单
```

## 环境要求

- Python 3.8+
- 依赖：`pyshp`（shapefile）、`fiona`、`geopandas`、`shapely`、`python-docx`
- 可选：ArcGIS Pro / ArcPy（拓扑修复使用，见论文 Methods）

安装：

```bash
pip install pyshp fiona geopandas shapely python-docx
```

## 主要流程

### 1. 属性修复与审计

```bash
python 05_attribute_audit.py       # 属性审计
python 06_fix_attributes.py       # 主修复
python 07_verify_official_codes.py  # 官方代码表逐年核对
python 10_extra_audit.py          # 补充审计
python 11_temporal_reconcile.py   # 时序对账
```

### 2. 事件表与 DOC_REF

```bash
python 08_build_event_table.py          # 构建 change_events.csv
python 12_extract_document_index.py     # 提取文号/公告 → approval_document_index_extracted.csv
python 13_verify_and_build_docrefs.py   # 网络核对 → approval_document_index.csv
python 15_build_docref_binary.py        # 追加 DOC_REF 字段到 81 层 DBF
python 30_supplement_prefecture_events.py  # 补录地级事件（可选）
```

**DOC_REF 匹配逻辑**（`docref_match_v3.py`）：
- 双窗口：当年变更（REMARKS 年份或 {year−1, year}）+ 历史沿革（任意年份，名称命中事件新单位）；
- 省级/地级消歧：要素的"地级"必须在事件 region 中，避免同名误配（如鼓楼区）。

### 3. 验证实验

```bash
python 20_wp5c_standard_map_validation.py    # 官方标准地图几何对比（142 m 中位位移 / IoU 0.980）
python 21_wp5e_statistical_code_crosscheck.py # NBS 统计口径分省核对
python 22_wp5d_tolerance_robustness.py        # 容差三档（81 层 0 无效几何）
python 24_wp5d_building_block_substitution.py # 建筑块替代（31 m / IoU 0.994）
```

## 关键数据说明

- **事件表** `change_events_v2.csv`：448 个事件（408 县级 + 40 地级），含批复日期、生效日期、事件类型、前驱后继、来源引文、官方 URL 与核对状态。
- **文号索引** `approval_document_index.csv`：659 条文号/公告依据，含官方 URL。
- **DOC_REF**：81 层每要素的批文/公告依据，DBF 254 字节上限，超长进 `event_document_links.csv`。

## 许可

脚本以 MIT 许可发布。数据以 CC BY 4.0 发布。
