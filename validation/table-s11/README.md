# CTAmap cross-year feature pairs from Table S11

[Download or view the 396 pairs](./cross_year_pairs.csv) · [CTAmap data on Zenodo](https://doi.org/10.5281/zenodo.22179207)

`cross_year_pairs.csv` contains all 355 county-level and 41 prefecture-level pairs in the **Neither** column of Supplementary Table S11. Each row compares one feature across two consecutive 1 January snapshots. A feature can occur in several transitions. Read `code` and `new_code` as text. The file uses UTF-8 with a byte order mark.

The comparison covers the 26 transitions from 2000 to 2026. The initial screen tested matched geometries for equality and for corresponding vertex offsets within 10⁻⁷ degrees. Pairs outside these categories entered the event-linkage screen. The **Neither** group consists of pairs for which this screen found neither a direct event match nor proximity within 10⁻⁶ degrees to an event-named unit in the same province and transition. These thresholds are comparison settings. They do not measure positional accuracy.

The source files are the annual GeoPackage layers and `tables/change_events_v2.csv` in `tables.zip` in the linked CTAmap record. For a transition from year Y to Y+1, the follow-up check uses events recorded for year Y. The original matcher could concatenate the same unit name twice. Checking names separately against the event table identified 14 additional pairs with same-province unit-name matches, seven at each level. A name match alone cannot establish the cause of a geometric difference. The initial counts are retained so that readers can trace each row to Table S11.

## Reading the follow-up results

The last column gives one diagnostic category per row. The individual `check_` flags can overlap. Rows without sufficient evidence retain a description of the observed difference. The underlying cause remains uncertain in those cases.

| `diagnostic_category` | County | Prefecture | Interpretation |
|---|---:|---:|---|
| `event_named_same_province` | 7 | 7 | An event in the same province and transition names the unit in `old_unit` or `new_unit`. |
| `event_method_or_region_lead` | 18 | 6 | A mention in an event description or region warrants further checking. |
| `event_name_other_province_lead` | 1 | 0 | The name occurs in another province. |
| `documented_missing_event` | 1 | 0 | The 2011 reconstruction log documents the Wansheng–Qijiang reorganisation, which lacks a separate entry in the event table. |
| `reciprocal_swap` | 4 | 0 | The two codes exchange their associated names and geometries across a transition. This pattern alone does not establish a territorial transfer. |
| `placeholder_record` | 4 | 0 | A county-layer record excluded from statutory county counts. |
| `name_change_no_event` | 3 | 0 | Names differ across the two snapshots, with no match from the preceding checks. |
| `same_structure_vertex_offset` | 65 | 0 | The vertex comparison fell outside the tolerance despite equal ring and vertex counts. Ring starting points can affect vertex correspondence. |
| `structure_changed_no_event` | 252 | 28 | The geometry structure differs and the checks did not establish an event link. |
| **Total** | **355** | **41** | |

## Fields

| Fields | Definition |
|---|---|
| `level`, `transition` | Administrative level and consecutive snapshot years. |
| `code`, `new_code` | Earlier and later codes. The two records with the placeholder value `0` retain that value. |
| `name`, `new_name`, `province`, `prefecture` | Names in the two snapshots and the earlier parent labels. |
| `sym_diff_area_m2`, `iou`, `rel_area_change` | Symmetric difference in m², intersection area divided by union area, and area change divided by earlier area, calculated in EPSG:6933. |
| `hausdorff_m` | Hausdorff distance in projected metres in EPSG:6933. Projection scale varies with latitude. |
| `n_vertices_old`, `n_vertices_new` | Earlier and later vertex counts including ring closure. |
| `max_vertex_delta_deg`, `max_vertex_delta_m` | Maximum corresponding vertex offset in degrees and metres where vertex correspondence was available. Blank values indicate that this comparison was unavailable. |
| `geometry_structure`, `match_mode`, `name_changed` | Ring and vertex correspondence, code or composite matching key, and whether the name changed. |
| `frozen_partition_membership`, `frozen_event_named`, `frozen_adjacent_only` | Original Table S11 classification and initial matching flags. |
| `check_event_named_same_province`, `check_event_ids_unit_named` | Same-province unit-name match flag and event IDs. |
| `check_event_named_method_or_region_only`, `check_event_ids_lead_only` | Description or region mention flag and event IDs. |
| `check_event_named_other_province`, `check_event_ids_other_province` | Other-province name match flag and event IDs. |
| `diagnostic_category` | Follow-up category defined above. |

Flags use `Y` and `N`. Multiple event identifiers in one field are separated by semicolons.
