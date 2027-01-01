"""Build aligned S6/S7 display CSVs and manuscript/response numbers from results."""
from __future__ import annotations
import argparse
import json, os, sys
from pathlib import Path
import pandas as pd

HERE = Path(__file__).resolve().parent
RES = HERE / "results"
OUT = HERE / "tables"

def med(df, col):
    return float(df[col].median())

def load(name):
    return pd.read_csv(RES / name, encoding="utf-8-sig", dtype={"code": str})

def main(argv=None):
    global RES, OUT
    ap = argparse.ArgumentParser()
    ap.add_argument("--results-dir", default=str(HERE / "results"))
    ap.add_argument("--out-dir", default=str(HERE / "tables"))
    args = ap.parse_args(argv)
    RES = Path(args.results_dir).resolve()
    OUT = Path(args.out_dir).resolve()
    OUT.mkdir(parents=True, exist_ok=True)
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    summary = json.loads((RES / "aligned_all_summaries.json").read_text(encoding="utf-8"))

    # ---------------- S6 (3 rows, aligned primary snapshots) ----------------
    ip = load("aligned_matches_ipums2000_T2001.csv")
    h11 = load("aligned_matches_harvard2010_T2011.csv")
    a15 = load("aligned_matches_abmc2014_T2015.csv")
    h10 = load("paired_matches_harvard2010_T2010.csv")
    a14 = load("paired_matches_abmc2014_T2014.csv")
    ip00 = load("paired_matches_ipums2000_T2000.csv")

    s6 = []
    for checkpoint, label, df, anchor in (
        ('ipums2000', 'IPUMS International (2000 census)', ip,
         '1 Nov 2000 census; nearest CTAmap snapshot is T2001 (1 Jan 2001)'),
        ('harvard2010', 'Harvard Dataverse (2010 census-linked map)', h11,
         '1 Nov 2010 census; nearest CTAmap snapshot is T2011; reference mixes vintages'),
        ('abmc2014', 'ABMC 2014 county layer', a15,
         'ABMC 2014 edition; T2015 is the nominal year-end 2014 comparator'),
    ):
        result = summary['checkpoints'][checkpoint]
        year = str(result['primary_year'])
        eligible = result['years'][year]['ctamap']['county_level_rows']
        s6.append({
            'reference_map': label,
            'ctamap_layer': f'T{year}',
            'matched': len(df),
            'county_level_units': eligible,
            'matched_display': f'{len(df):,} / {eligible:,}',
            'median_iou': f"{med(df, 'iou'):.3f}",
            'median_distance_m': f"{med(df, 'dist_median_m'):.0f}",
            'median_abs_rel_area_error': f"{med(df, 'abs_rel_area_error'):.4f}",
            'anchor_date': anchor,
        })
    pd.DataFrame(s6).to_csv(OUT / "S6_aligned_display.csv", index=False, encoding="utf-8-sig")

    # ---------------- S7 (10 rows, no header) ----------------
    order = [
        ("T2011", "Stable code history, no linked event", "G1_intact_no_event", h11),
        ("T2015", "Stable code history, no linked event", "G1_intact_no_event", a15),
        ("T2011", "Detected change or code entry, linked event", "G2_reconstructed_event_linked", h11),
        ("T2015", "Detected change or code entry, linked event", "G2_reconstructed_event_linked", a15),
        ("T2011", "Linked partial territorial transfer", "G3_partial_transfer", h11),
        ("T2015", "Linked partial territorial transfer", "G3_partial_transfer", a15),
        ("T2011", "Linked event, no detected change or entry", "G4_event_linked_no_detected_change", h11),
        ("T2015", "Linked event, no detected change or entry", "G4_event_linked_no_detected_change", a15),
        ("T2011", "Change, entry or gap, no linked event", "G5_changed_no_event_link", h11),
        ("T2015", "Change, entry or gap, no linked event", "G5_changed_no_event_link", a15),
    ]
    rows = []
    for tag, label, key, df in order:
        s = df[df["group5"] == key]
        rows.append([tag, label, len(s), f"{med(s,'iou'):.3f}", f"{med(s,'dist_median_m'):.0f}"])
    # no header, no index; tab-separated is easiest to paste into Word table
    with open(OUT / "S7_aligned_display_noheader.tsv", "w", encoding="utf-8-sig", newline="") as fh:
        for r in rows:
            fh.write("\t".join(str(x) for x in r) + "\n")
    pd.DataFrame(rows, columns=["checkpoint", "group", "counties", "median_iou", "median_distance_m"]).to_csv(
        OUT / "S7_aligned_display_withheader.csv", index=False, encoding="utf-8-sig")

    # ---------------- full precision group table ----------------
    fp = []
    for tag, df in (("T2011_Harvard", h11), ("T2015_ABMC", a15),
                    ("T2010_Harvard_legacy", h10), ("T2014_ABMC_legacy", a14)):
        for key, s in df.groupby("group5"):
            fp.append({"checkpoint": tag, "group5": key, "n": len(s),
                       "iou_median": med(s, "iou"), "dist_median_m": med(s, "dist_median_m"),
                       "abs_rel_area_error_median": med(s, "abs_rel_area_error")})
    pd.DataFrame(fp).to_csv(OUT / "S7_aligned_full_precision.csv", index=False, encoding="utf-8-sig")

    # ---------------- paired / sensitivity comparison ----------------
    sens = []
    for tag, primary_df, other_df, ptag, otag in (
        ("IPUMS", ip, ip00, "T2001", "T2000"),
        ("Harvard", h11, h10, "T2011", "T2010"),
        ("ABMC", a15, a14, "T2015", "T2014"),
    ):
        common = sorted(set(primary_df.code) & set(other_df.code))
        a = primary_df.set_index("code").loc[common]
        b = other_df.set_index("code").loc[common]
        for label, df in (("primary_all", primary_df), (f"primary_{ptag}_common", a),
                          ("paired_all", other_df), (f"paired_{otag}_common", b)):
            sens.append({"reference": tag, "cohort": label, "n": len(df),
                         "iou_median": med(df, "iou"), "dist_median_m": med(df, "dist_median_m"),
                         "abs_rel_area_error_median": med(df, "abs_rel_area_error")})
        sens.append({"reference": tag, "cohort": f"common_delta_iou_{otag}_minus_{ptag}",
                     "n": len(common),
                     "iou_median": float((b["iou"] - a["iou"]).median()),
                     "dist_median_m": float((b["dist_median_m"] - a["dist_median_m"]).median()),
                     "abs_rel_area_error_median": float((b["abs_rel_area_error"] - a["abs_rel_area_error"]).median())})
    pd.DataFrame(sens).to_csv(OUT / "paired_sensitivity_summary.csv", index=False, encoding="utf-8-sig")
    print("wrote", OUT / "S6_aligned_display.csv")
    print("wrote", OUT / "S7_aligned_display_noheader.tsv")
    print("wrote", OUT / "S7_aligned_display_withheader.csv")
    print("wrote", OUT / "S7_aligned_full_precision.csv")
    print("wrote", OUT / "paired_sensitivity_summary.csv")

if __name__ == "__main__":
    main()
