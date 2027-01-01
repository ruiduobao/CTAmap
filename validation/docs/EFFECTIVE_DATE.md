# Event years and snapshot dates

Each CTAmap layer labelled `TY` represents the administrative state on 1 January of year Y, corresponding to the end of year Y−1.

In the [published CTAmap data](https://doi.org/10.5281/zenodo.22179207), `tables/change_events_v2.csv` records the documented year of each adjustment in `year` and the annual layer in `snapshot_year`. The `effective_date` field equals `snapshot_year` for all 450 events in this version. The free-text `approval_date` field preserves available date information from the source logs. These records give the event or snapshot year. Exact legal effective dates are available only where supported by the original records.

The cross-year audit selects events for the transition from Y to Y+1 using `year == Y` and logs inconsistencies with `snapshot_year`. The historical-checkpoint analysis includes event links up to the selected checkpoint using the event table's `snapshot_year`. See the [cross-year methods](TEMPORAL_METHODS.md) and [historical methods](HISTORICAL.md) for the two workflows.
