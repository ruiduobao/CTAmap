# CTAmap historical-checkpoint validation (Supplementary Tables S6 and S7)

This code reproduces the aligned-date historical comparisons reported for R4
(the 2000 census geography, the 2010 census-linked county map and the 2014 ABMC
county layer). It reads only published CTAmap files and reference layers the
user must obtain separately; no reference polygons are redistributed here.

## Scope and checkpoints

| reference | primary CTAmap snapshot | paired sensitivity | dating note |
|---|---|---|---|
| IPUMS International 2000 census geography | T2001 (1 Jan 2001) | T2000 | 1 Nov 2000 census; T2001 is the nearest snapshot; reference geometry is year-dated |
| Harvard Dataverse census-linked county map (`doi:10.7910/DVN/VKGEBX`) | T2011 (1 Jan 2011) | T2010 | 1 Nov 2010 census; the reference boundaries are from different dates |
| ABMC 2014 county layer | T2015 (1 Jan 2015) | T2014 | 2014 edition; T2015 is the nominal year-end comparator |

The earlier T2010/T2014 results are retained as paired sensitivities; the
primary aligned results are T2001/T2011/T2015.

## Environment

Certified run environment (from the original R4 historical run):

- Python 3.12.10
- geopandas 1.1.1, shapely 2.1.1, pyproj 3.7.1
- numpy 2.5.1, pandas 2.3.1, scipy 1.17.1
- pyogrio 0.11.0 is present through geopandas.

The Round-3 historical engine was originally run on Python 3.9.21 with
geopandas 1.0.1, shapely 2.0.7, pyproj 3.6.1, pandas 2.3.1, numpy 1.26.4. The
aligned runner uses the same protocol constants and should behave similarly;
use the versions above for exact reproduction of the R4 numbers.

## Inputs

### CTAmap layers

A directory containing the published GeoPackage layers:

```
<ctamap_root>/<year>/county/T<year>_county.gpkg
```

from the [CTAmap data release](https://doi.org/10.5281/zenodo.22179207). The runner opens T2000, T2001, T2010, T2011, T2014 and T2015.

### Event tables

From the published `tables.zip` (or the extracted `tables/` folder):

- `change_events_v2.csv` (450 events)
- `event_document_links.csv` (4,275 links)

These are public, CC BY 4.0 deposit tables and may be passed directly with
`--events` and `--links`. They are not duplicated in this archive.

### Derived geometry-change index

`--change-index` requires `geom_change_index_iou.csv`. Regenerate it from the
published CTAmap layers. Run the following commands from the `validation`
folder, substituting the quoted paths with your local paths.

```bash
python -I -X utf8 historical/tools/hv_build_change_index_iou.py \
  --ctamap-root "path/to/ctamap_gpkg_root" \
  --out-dir "output/change_index"
```

This writes:

- `output/change_index/results/geom_change_index_iou.csv`
- `output/change_index/results/geom_change_by_year.csv`
- `output/change_index/results/geom_change_summary_iou.json`

The change index is derived only from published layers: for each consecutive
year pair it computes area IoU of the same six-digit county code in an
equal-area projection and records a change when IoU < 0.9999. It is the
mandatory derived input consumed by the historical runner. It is not included
in this archive because it is generated from the deposit.

Pass `--out-dir` as a writable location. The tool writes under
`output/change_index/results`.

### Reference layers (not redistributed)

| flag | expected file | source / note |
|---|---|---|
| `--ipums` | `geo3_cn2000.shp` | [IPUMS International China 2000 GIS file](https://international.ipums.org/international/resources/gis/geo3_cn2000.zip), subject to the provider’s terms. |
| `--harvard` | `County0010.shp` | [Harvard Dataverse census-linked county map](https://doi.org/10.7910/DVN/VKGEBX). |
| `--abmc` | `2014 county layer.shp` | [County Boundaries, China, 2014](https://geodata.lib.berkeley.edu/catalog/berkeley-s7dt3k). The catalogue is public and the files require authorised access through the provider. The comparison used a WGS 84 copy with `CODE2014` and `COUNTY_EN` fields. |

The references are external products; agreement with them is not an absolute
positional-accuracy measure, and independence is partial because all describe
the same statutory units.

## Running the aligned checkpoints

```bash
python -I -X utf8 historical/run_aligned_historical.py \
  --ctamap-root "path/to/ctamap_gpkg_root" \
  --harvard "path/to/County0010.shp" \
  --abmc "path/to/ABMC_2014_county_WGS84.shp" \
  --ipums "path/to/geo3_cn2000.shp" \
  --change-index "output/change_index/results/geom_change_index_iou.csv" \
  --events "path/to/tables/change_events_v2.csv" \
  --links "path/to/tables/event_document_links.csv" \
  --out-dir "output/historical_results" --workers 8
```

`--prior-matches-dir` is optional and retained for diagnostic compatibility
with earlier invocations; the current runner does not require it.

`--only ipums2000` (or `harvard2010`, `abmc2014`) restricts the run to one
reference. `--workers 1` avoids multiprocessing.

## Outputs and S6/S7 generation

The runner writes into `<results_dir>`:

| file | contents |
|---|---|
| `aligned_all_summaries.json` | environment, protocol constants, denominators, per-year summaries, paired sensitivities, input hashes |
| `aligned_matches_<ref>_T<year>.csv` | primary aligned match table (per matched county metrics and group) |
| `paired_matches_<ref>_T<year>.csv` | paired earlier-snapshot sensitivity |
| `aligned_excluded_<ref>_T<year>.csv`, `paired_excluded_...` | unmatched units with reasons |
| `paired_common_<ref>_T<primary>_vs_T<paired>.csv` | common-code comparison for Harvard and ABMC; the IPUMS comparison is summarised in `aligned_all_summaries.json` |

To generate the S6/S7 display tables, place the results in the layout expected
by `make_round4_tables.py` (a `results/` directory beside the script, or pass
locations):

```bash
python -I -X utf8 historical/make_round4_tables.py \
  --results-dir "output/historical_results" --out-dir "output/historical_tables"
```

Outputs under `<tables_dir>`:

| file | use |
|---|---|
| `S6_aligned_display.csv` | S6: three reference rows at primary aligned snapshots, with matched counts, median IoU, median distance and median absolute relative area error |
| `S7_aligned_display_withheader.csv` | S7: ten rows (two checkpoints × five event/geometry groups) |
| `S7_aligned_display_noheader.tsv` | same S7 rows, tab-separated |
| `S7_aligned_full_precision.csv` | group medians before display rounding, including paired legacy checkpoints |
| `paired_sensitivity_summary.csv` | primary vs paired common-code sensitivity |

## Group definitions used in S7

S7 uses five operational labels from the delivered geometry and the event-link
table; coverage of the link table is partial.

| label | operational definition |
|---|---|
| `G1_intact_no_event` | continuous code history since T2000, with no detected geometry change or linked event through the checkpoint |
| `G2_reconstructed_event_linked` | detected geometry change or code entry through the checkpoint and a linked event, after separating the partial-transfer group |
| `G3_partial_transfer` | a linked event has partial-transfer / custody vocabulary (`划转`, `代管`, `移交`, `托管`) |
| `G4_event_linked_no_detected_change` | linked event with no detected geometry change or code entry, after separating the partial-transfer group |
| `G5_changed_no_event_link` | detected geometry change, code entry or gap in the code history, with no linked event through the checkpoint |

"Detected change" means consecutive-year area IoU < 0.9999 in the equal-area
projection. Code entry and gaps describe coverage in the annual series.
The IoU and distances shown in S7 compare CTAmap with the external reference map.

## Protocol summary

- Matching is exact six-digit county code; unmatched units are then matched
  1:1 by province + normalised name; everything else is reported unmatched.
- Area metrics are computed in an equal-area projection (`lat_ts=30`,
  central meridian 105 E). Boundary distances are computed in a local AEQD
  centred on each CTAmap county representative point, with both boundaries
  densified at 100 m; the per-county distance is the median of pooled
  two-direction distances.
- A similarity fit (translation, rotation, uniform scale) is reported as
  `similarity_fit_rmse_m`; it is not a georeferencing RMSE.
- Invalid reference geometries are repaired with `buffer(0)` before measurement
  and the repair is quantified in the summary.
- No reference polygons or restricted raw data are included in this archive.
