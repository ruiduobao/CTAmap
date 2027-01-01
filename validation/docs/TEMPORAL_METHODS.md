# CTAmap cross-year validation (Supplementary Tables S8–S11)

This package contains the read-only code used for the cross-year comparison in
Supplementary Tables S8–S11. It compares consecutive
CTAmap annual snapshots at county, prefecture and province level and writes the
tables on which the reported counts rest.

Nothing here modifies the published dataset, the website, or any source data.
All outputs are written under the directory given to `--out-dir` (or
`CTAMAP_TEMPORAL_OUT`).

## Environment

Certified run environment (recorded in the original `software_versions.json`):

- Python 3.9.21
- numpy 1.26.4, pandas 2.3.1, shapely 2.0.7, pyproj 3.6.1, scipy 1.13.1
- geopandas 1.0.1, pyogrio 0.10.0 (for the historical scripts; the temporal
  audit reads GeoPackage blobs with sqlite3 and uses shapely/pyproj/pandas/numpy)
- pytest is needed only to run the tests.

The package was also smoke-tested on Python 3.12.10 with newer library
versions; `requirements.txt` lists the lower bounds used in that check. Exact
reproduction of the published counts is expected with the certified
environment above.

## Inputs

| input | how to obtain |
|---|---|
| 81 CTAmap annual GeoPackage layers | [Published CTAmap GeoPackages](https://doi.org/10.5281/zenodo.22179207), arranged as `{root}/{year}/{level}/T{year}_{level}.gpkg` |
| Event table | `tables/change_events_v2.csv` from the published `tables.zip` |
| Optional sensitivity inputs | Not needed for S8–S11 |

The config template expects:

```
<ctamap_root>/<year>/county/T<year>_county.gpkg
<ctamap_root>/<year>/prefecture/T<year>_prefecture.gpkg
<ctamap_root>/<year>/province/T<year>_province.gpkg
```

No restricted reference data are included in this archive.

## Quick start

From the package root, copy `config/temporal_config.example.json` to `config/temporal_config.json` and edit `snapshots.root` and `events.path`:

```bash
python -I -X utf8 temporal/run_temporal_audit.py --config config/temporal_config.json --out-dir output
python -I -X utf8 temporal/aggregate.py --out-dir output
python -I -X utf8 temporal/aggregate_partitions.py --out-dir output
python -I -X utf8 temporal/no_adjustment_denominator.py --config config/temporal_config.json --out-dir output
python -I -X utf8 temporal/county_qualification.py --out-dir output
```

`aggregate.py`, `aggregate_partitions.py`, `no_adjustment_denominator.py` and
`county_qualification.py` accept `--out-dir`; if omitted they use
`CTAMAP_TEMPORAL_OUT` or `./output`.

`run_temporal_audit.py` accepts `--pairs` (for example `--pairs 2000-2001`) and
`--levels county` for a smaller smoke run.

## Definitions

### Matching

- Matching is strictly one-to-one. The primary key is the statutory code of the
  same level (`code_3` county, `code_2` prefecture, `省级码` province).
- Placeholder codes (`0`, `000000`, `不统计`, ...) are matched on a composite
  key (province, prefecture, county name, type), then by minimum-total-distance
  assignment inside an ambiguous group. No Cartesian products are produced.
- A same-code pair with a changed Chinese name is retained as a matched pair
  and flagged `name_changed`.
- Same province and same name with a different code is reported separately as
  `crosscode_renumber` and is excluded from the unchanged denominator.
- A code present on one side only is reported as `only_old` / `only_new`.

### Geometry tiers

| tier | test | implication |
|---|---|---|
| `strict_wkb` | stored GeoPackage WKB payload byte-identical | exact |
| `normalize` | ring-canonical structural identity | exact point set |
| `topological` | `shapely.equals()` on raw geometries | exact point set |
| `vertex_jitter` | same ring/vertex structure, corresponding vertices within `1e-7°` | within tolerance |
| `overlay` | equal-area (EPSG:6933) symmetric difference, IoU, Hausdorff | changed |

`1e-7°` is a test threshold (about 1.1 cm at the equator), not a property of the
data. It can be changed in `tvlib/metrics.py`.

Validity is evaluated on the raw input geometry. Invalid inputs are reported
with `change_label=invalid_input`; they are never buffered or `make_valid`-ed,
and overlay metrics are left empty.

### Events

- Events for transition `y → y+1` are selected by `year == y`; the stored
  `snapshot_year` is cross-checked and mismatches are logged, never dropped.
- `rename_only` requires a covering event, no territorial vocabulary, same code
  and a name change. A `rename_only` row whose geometry also changed is counted
  in `n_rename_label_but_geom_changed` and is not excused.
- A changed unit with no covering event is an anomaly
  (`no_recorded_adjustment`), not "no adjustment occurred".
- An unnamed changed unit adjacent (within `1e-6°`, same province) to a unit
  named by an event of the same transition gets `neighbour_explained=True` with
  the explaining unit recorded.

## Outputs and table mapping

| output | Supplementary table / use |
|---|---|
| `overall_summary.csv` | S8 (exclusive tiers), S9 (cumulative counts) |
| `partition_membership_audit.csv` | S11 (event-named / adjacent-only / neither) |
| `no_adjustment_denominator_pooled.csv` | S10 (conditional denominator) |
| `no_adjustment_denominator_full.csv` | per-transition version of S10 |
| `above_tolerance_anomalies.csv` | residual above-tolerance pairs without an event link |
| `all_exceptions.csv` | every changed / unmatched / invalid pair |
| `county_qualification.csv`, `allfeature_vs_qualified.csv` | not-counted mask and both denominators |
| `input_sha256.csv`, `software_versions.json`, `run_log.txt`, `run_summary.json` | run provenance |

Counts are feature pairs unless explicitly described as a masked subset. The
conditional denominator is county-layer feature pairs because the not-counted
mask is not applied to it.

## What this does not establish

- It does not verify absolute positional accuracy against a reference map.
- It does not prove the event table is complete. A residual unit is "no
  recorded adjustment", not "no adjustment occurred".
- Byte identity can change on a future re-export without any boundary moving;
  the canonical and topological tiers are provided so that conclusion does not
  depend only on serialization.
- The 1e-7° vertex tier is a test parameter, not a claim about the production
  chain.

## Tests

The synthetic test suite builds tiny geometries and event frames, and does not
need CTAmap data:

```bash
python -I -X utf8 -m pytest tests temporal/tests -q
```

`tests/test_smoke.py` builds a two-year, three-level synthetic GeoPackage tree
and runs the cross-year pipeline end to end through the aggregate and
qualification scripts.
