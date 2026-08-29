# -*- coding: utf-8 -*-
"""WP5e (v2): per-province cross-validation of CTAmap county codes against the
NBS statistical division codes aggregated from the national village-boundary
collection (~2021).

Because some province GDBs in the village collection are incomplete (GX45, HI46,
QH63, NX64 have visibly fewer county codes), we:
  1. aggregate NBS county codes per province;
  2. compare per province against CTAmap 2021/2022 county codes;
  3. report, for each province, whether the village collection covers the
     statutory county set (i.e. contains all MCA county codes) and only then
     treat CTAmap-only/NBS-only codes as real differences.
"""
import glob, os, csv, re, fiona, shapefile
from collections import Counter, defaultdict

VILLAGE_ROOT = r"Z:\Mywork\论文\CTAmap\对比数据\参考数据\2021年全国村界数据"
CT_ROOT = r"Z:\Mywork\论文\CTAmap\CTAmap\CTAmapV2.0_2026.05.16\修复输出_20260817_DOCREF"
OUT = os.path.join(CT_ROOT, "wp5e_statistical_code_crosscheck.csv")

MCA_CODES = r"Z:\Mywork\论文\CTAmap\行政区划代码数据"
SPECIAL = {"441900", "442000", "460200", "460400", "620200", "632800",
           "659001", "659004", "710000", "810000", "820000"}
PROV_NAMES = {
    "11": "北京", "12": "天津", "13": "河北", "14": "山西", "15": "内蒙古",
    "21": "辽宁", "22": "吉林", "23": "黑龙江", "31": "上海", "32": "江苏",
    "33": "浙江", "34": "安徽", "35": "福建", "36": "江西", "37": "山东",
    "41": "河南", "42": "湖北", "43": "湖南", "44": "广东", "45": "广西",
    "46": "海南", "50": "重庆", "51": "四川", "52": "贵州", "53": "云南",
    "54": "西藏", "61": "陕西", "62": "甘肃", "63": "青海", "64": "宁夏",
    "65": "新疆",
}


def load_nbs_per_province():
    prov = defaultdict(set)
    for g in glob.glob(os.path.join(VILLAGE_ROOT, "**", "*.gdb"), recursive=True):
        pfx = os.path.basename(g)[:2]
        try:
            with fiona.open(g) as src:
                for f in src:
                    ad = str(f["properties"].get("adcode") or "")
                    if len(ad) >= 6:
                        prov[pfx].add(ad[:6])
        except Exception:
            continue
    return prov


def parse_mca(year):
    """MCA official code table -> {code: name} (county level only)."""
    files = glob.glob(os.path.join(MCA_CODES, f"{year}年", "*代码*.mhtml"))
    if not files:
        return {}
    import quopri
    raw = open(files[0], "rb").read()
    d = quopri.decodestring(raw).decode("utf-8", errors="replace")
    txt = re.sub(r"<[^>]+>", " ", d)
    txt = re.sub(r"&nbsp;?", " ", txt)
    txt = re.sub(r"\s+", " ", txt)
    pairs = re.findall(r"(\d{6})\s+([^\d\s][\u4e00-\u9fff]{1,20}?)(?=\s+\d{6}|\s*$)", txt)
    codes = {}
    for c, n in pairs:
        if not c.endswith("00"):
            codes[c] = n.strip()
    return codes


def load_ct(year):
    shp = [p for p in glob.glob(os.path.join(CT_ROOT, str(year), "县级", "*.shp"))
           if not p.endswith("_4326.shp")][0]
    out = {}
    sf = shapefile.Reader(shp, encoding="utf-8")
    fields = [x[0] for x in sf.fields[1:]]
    ci = fields.index("code_3")
    ni = fields.index("NAME_3")
    for i in range(len(sf)):
        r = sf.record(i)
        out[str(r[ci])] = r[ni]
    return out


def main():
    nbs = load_nbs_per_province()
    # statutory county set per province (MCA code table 2020 -> CT 2021; 2021 -> CT 2022)
    mca20 = parse_mca(2020)
    mca21 = parse_mca(2021)
    print("MCA county codes 2020:", len(mca20), " 2021:", len(mca21))

    rows = []
    ct21 = load_ct(2021)
    ct22 = load_ct(2022)
    for pfx in sorted(PROV_NAMES):
        nbs_set = nbs.get(pfx, set())
        # statutory counties of the province (exclude cross-province specials)
        stat = {c for c in mca21 if c.startswith(pfx)}
        # compare CTAmap vs NBS for province
        ct_set = {c for c in ct21 if c.startswith(pfx)}
        nbs_only = nbs_set - ct_set
        ct_only = ct_set - nbs_set
        stat_only = stat - nbs_set  # statutory counties missing from village data
        rows.append({
            "province": pfx, "province_name": PROV_NAMES[pfx],
            "ct_counties": len(ct_set), "nbs_counties": len(nbs_set),
            "statutory_counties": len(stat),
            "nbs_only_in_ct": len(nbs_only),
            "ct_only_in_nbs": len(ct_only),
            "village_missing_statutory": len(stat_only),
            "nbs_only_codes": ";".join(sorted(nbs_only)),
            "ct_only_codes": ";".join(sorted(ct_only)),
        })

    with open(OUT, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    # summary
    print("\n=== per-province summary ===")
    print(f"{'prov':4s} {'ct':>4s} {'nbs':>4s} {'stat':>4s} {'nbs_only':>8s} {'ct_only':>8s} {'miss_stat':>9s}")
    for r in rows:
        print(f"{r['province']:4s} {r['ct_counties']:4d} {r['nbs_counties']:4d} "
              f"{r['statutory_counties']:4d} {r['nbs_only_in_ct']:8d} "
              f"{r['ct_only_in_nbs']:8d} {r['village_missing_statutory']:9d}")
    print("\nsaved", OUT)


if __name__ == "__main__":
    main()
