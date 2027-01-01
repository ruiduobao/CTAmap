# CTAmap Data Production and Validation Scripts

**English** | [简体中文](README_zh.md)

This repository contains the attribute-repair, event-provenance and validation scripts for **CTAmap**, a continuous annual vector dataset of Chinese administrative divisions (2000–2026). The accompanying dataset is deposited on Zenodo (see *Data Availability* of the paper).

[Validation scripts for Tables S6–S11](validation/README.md) reproduce the historical checkpoints and cross-year comparisons.

## Background

CTAmap provides yearly snapshots of provincial, prefectural and county-level divisions (27 years × 3 levels, Shapefile + GeoPackage). Each year-Y layer is the state at 00:00 on 1 January of year Y, i.e. the end of year Y−1. The scripts in this repository are used for:

1. Attribute repair and auditing (bilingual attributes, cross-level consistency, yearly checks against official code lists);
2. Temporal reconciliation (agreement between adjacent annual layers);
3. Building the change-event table and the approval-document index (with online verification of official URLs);
4. Writing the `DOC_REF` field (binary append to DBF, original attributes and geometry untouched);
5. Validation experiments (geometric accuracy, statistical codes, robustness, topology).

## Repository structure

```
├── 00-05 series         inventory / analysis / attribute audit (03_ctamap_analysis, 05_attribute_audit, etc.)
├── 06_fix_attributes.py            main attribute-repair script (P1–P8, C1–C4)
├── 07_verify_official_codes.py     yearly comparison with official division-code lists
├── 08_build_event_table.py         build change_events.csv from the annual change logs
├── 10_extra_audit.py               supplementary attribute audit (code_3/NAME_3, etc.)
├── 11_temporal_reconcile.py        temporal reconciliation between adjacent layers
├── 12_extract_document_index.py    extract approval numbers / announcement references from annual logs
├── 13_verify_and_build_docrefs.py  verify approval numbers online + build the document index
├── 15_build_docref_binary.py       binary append of the DOC_REF field (core, incl. matching logic)
├── 16_enrich_official_urls.py      backfill official URLs by matching event unit names to annual change pages
├── 20_wp5c_standard_map_validation.py    geometric accuracy vs the official standard map (GS 2024-0650)
├── 21_wp5e_statistical_code_crosscheck.py  statistical-code cross-check (NBS 12-digit codes)
├── 22_wp5d_tolerance_robustness.py        tolerance robustness (three tolerance levels)
├── 24_wp5d_building_block_substitution.py building-block substitution robustness
├── 26-29 series          DOC_REF matching tests and dry runs
├── 30_supplement_prefecture_events.py  supplement prefecture-level events for 2000–2003
├── docref_match_v3.py    core feature–event matching logic (reusable module)
├── arcgis_pro/           ArcGIS Pro (ArcPy) scripts (50–59): bilingual TYPE_1/2/3 mapping,
│                         per-event attribute and FORMER_NM/REMARKS backfill, type statistics
└── requirements.txt      dependencies
```

## Requirements

- Python 3.8+
- Dependencies: `pyshp`, `fiona`, `geopandas`, `shapely`, `python-docx`
- Optional: ArcGIS Pro / ArcPy (used for topological repair, see *Methods* of the paper)

Install:

```bash
pip install pyshp fiona geopandas shapely python-docx
```

## Main workflow

### 1. Attribute repair and audit

```bash
python 05_attribute_audit.py        # attribute audit
python 06_fix_attributes.py        # main repair
python 07_verify_official_codes.py # yearly check against official code lists
python 10_extra_audit.py           # supplementary audit
python 11_temporal_reconcile.py    # temporal reconciliation
```

### 2. Event table and DOC_REF

```bash
python 08_build_event_table.py          # build change_events.csv
python 12_extract_document_index.py     # extract approval numbers -> approval_document_index_extracted.csv
python 13_verify_and_build_docrefs.py   # online verification -> approval_document_index.csv
python 15_build_docref_binary.py        # append the DOC_REF field to the 81 layer DBFs
python 30_supplement_prefecture_events.py  # supplement prefecture-level events (optional)
```

**DOC_REF matching logic** (`docref_match_v3.py`):
- Dual window: current-year changes (REMARKS year or {year−1, year}) + full history (any year, feature name matches an event's new unit);
- Province/prefecture disambiguation: the feature's prefecture name must appear in the event region, preventing false matches for duplicated names (e.g. Gulou District).

### 3. Validation experiments

```bash
python 20_wp5c_standard_map_validation.py     # standard-map comparison (median displacement 142 m / IoU 0.980)
python 21_wp5e_statistical_code_crosscheck.py # per-province NBS statistical-code cross-check
python 22_wp5d_tolerance_robustness.py        # three tolerances (81 layers, zero invalid geometries)
python 24_wp5d_building_block_substitution.py # building-block substitution (31 m / IoU 0.994)
```

## Key outputs

- **Change-event table** `change_events_v2.csv`: 448 events (408 county-level + 40 prefecture-level), with approval and effective dates, event type, predecessor/successor units, source quotations, official URLs and verification status.
- **Document index** `approval_document_index.csv`: 659 approval numbers / announcement references with official URLs.
- **DOC_REF**: per-feature approval reference in all 81 layers (DBF 254-byte limit; overflow is kept in `event_document_links.csv`).

## Licence

Scripts are released under the MIT licence. The dataset is released under CC BY 4.0.
