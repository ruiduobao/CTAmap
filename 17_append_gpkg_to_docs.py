# -*- coding: utf-8 -*-
"""Append GPKG files to checksums.txt and file_inventory.csv of the DOC_REF edition."""
import os, hashlib, csv

ROOT = r"Z:\Mywork\论文\CTAmap\CTAmap\CTAmapV2.0_2026.05.16\修复输出_20260817_DOCREF"
os.chdir(ROOT)

# --- checksums.txt ---
with open("checksums.txt", "r", encoding="utf-8") as f:
    existing = [l for l in f.read().splitlines() if l and not l.startswith("#")]
have = set()
for l in existing:
    if "  " in l:
        have.add(l.split("  ", 1)[1].replace("\\", "/"))
lines = ["# SHA-256 checksums of CTAmap v2.1 DOC_REF edition (2026-08-19)"]
gpkg_count = 0
for dp, dn, fn in os.walk("GPKG"):
    for fn_ in sorted(fn):
        p = os.path.join(dp, fn_)
        rel = os.path.normpath(p).replace("\\", "/")
        if rel in have:
            continue
        h = hashlib.sha256()
        with open(p, "rb") as fh:
            for b in iter(lambda: fh.read(1024 * 1024), b""):
                h.update(b)
        lines.append("{}  {}".format(h.hexdigest(), rel))
        gpkg_count += 1
for l in existing:
    lines.append(l)
with open("checksums.txt", "w", newline="", encoding="utf-8") as f:
    f.write("\n".join(lines) + "\n")
print("gpkg checksums appended:", gpkg_count, "total lines:", len(lines))

# --- file_inventory.csv ---
with open("file_inventory.csv", newline="", encoding="utf-8-sig") as f:
    rows = list(csv.DictReader(f))
for y in range(2000, 2027):
    for lv in ("省级", "地级", "县级"):
        d = os.path.join("GPKG", str(y), lv)
        for fn_ in sorted(os.listdir(d)):
            p = os.path.join(d, fn_)
            if os.path.isfile(p):
                rows.append({"year": y, "level": lv, "file": "GPKG/" + fn_, "size": os.path.getsize(p)})
with open("file_inventory.csv", "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=["year", "level", "file", "size"])
    w.writeheader()
    w.writerows(rows)
print("inventory rows now:", len(rows))
