# CTAmap validation scripts

These scripts reproduce the historical-checkpoint comparisons (Supplementary Tables S6 and S7) and the cross-year comparisons (Supplementary Tables S8–S11) for CTAmap. They also generate the follow-up annotations for the [396 cross-year feature pairs](./CTAmap_cross_year_pairs.csv).

The [CTAmap data release](https://doi.org/10.5281/zenodo.22179207) supplies the annual GeoPackage layers and event tables. Obtain the three historical reference layers separately from their providers. The code is released under the MIT licence. The production scripts are available at the [v2.0 tag](https://github.com/ruiduobao/CTAmap/tree/v2.0).

## Setup

Run the commands from this `validation` directory using Python 3.12, preferably in a virtual environment.

```bash
python -m pip install -r requirements.txt
```

The scripts read the inputs and write to the selected output directories. `-X utf8` also enables UTF-8 console output for paths or logs containing Chinese text on Windows.

## Historical checkpoints (Tables S6 and S7)

See [Historical checkpoint methods](docs/HISTORICAL.md) and [input paths](config/historical_inputs.example.md). The comparisons use T2001 for IPUMS 2000, T2011 for the Harvard Dataverse census-linked county map, and T2015 as the nominal year-end comparator for the ABMC 2014 edition. The historical comparison is followed by a table-generation step. The required event files are `change_events_v2.csv` and `event_document_links.csv` from `tables.zip` in the CTAmap release.

## Cross-year comparisons (Tables S8–S11)

Download the 81 annual GeoPackage layers and `tables.zip` from the CTAmap release. Arrange the GeoPackages as `<root>/<year>/<level>/T<year>_<level>.gpkg`.

Copy `config/temporal_config.example.json` to `config/temporal_config.json`. Set `snapshots.root` to the GeoPackage root and `events.path` to the extracted `tables/change_events_v2.csv`. Paths can be absolute or relative to the configuration file.

```bash
python -I -X utf8 temporal/run_temporal_audit.py --config config/temporal_config.json --out-dir output
python -I -X utf8 temporal/aggregate.py --out-dir output
python -I -X utf8 temporal/aggregate_partitions.py --out-dir output
python -I -X utf8 temporal/no_adjustment_denominator.py --config config/temporal_config.json --out-dir output
python -I -X utf8 temporal/county_qualification.py --out-dir output
```

See [Cross-year validation methods](docs/TEMPORAL_METHODS.md) for the table-to-output mapping and the original analysis environment. The S11 counts come from the initial event-linkage screen. Its follow-up annotations and [field definitions](./CTAmap_cross_year_pairs_README.md) are available alongside the code. To regenerate the annotated file, replace the quoted event-table path below with the path used in your configuration.

```bash
python -I -X utf8 temporal/build_residual_pairs.py --anomalies output/above_tolerance_anomalies.csv --all-exceptions output/all_exceptions.csv --events "path/to/change_events_v2.csv" --out output/CTAmap_cross_year_pairs.csv
```

## Tests

```bash
python -I -X utf8 -m pytest tests temporal/tests -q
```

The tests use synthetic geometries and event records. They do not require CTAmap or the historical reference layers.
