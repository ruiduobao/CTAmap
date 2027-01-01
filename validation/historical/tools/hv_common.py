"""Shared helpers for the CTAmap historical-boundary validation.

All scripts in this folder are read-only with respect to inputs and write only
under OUT/06_historical_validation.  Every run records SHA-256 of every input
actually opened, the script version and the exact parameters used.
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import sys
from datetime import datetime, timezone

SCRIPT_VERSION = "hv-1.0.0"

# ---------------------------------------------------------------------------
# Paths.  Overridable through the environment so the pipeline is portable.
# ---------------------------------------------------------------------------
OUT = os.environ.get(
    "HV_OUT",
    os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "output"),
)
CODE_DIR = os.path.dirname(os.path.abspath(__file__))


def out_path(*parts: str) -> str:
    p = os.path.join(OUT, *parts)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    return p


def ensure_dir(*parts: str) -> str:
    p = os.path.join(OUT, *parts)
    os.makedirs(p, exist_ok=True)
    return p


# ---------------------------------------------------------------------------
# Provenance
# ---------------------------------------------------------------------------
def sha256_file(path: str, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            b = fh.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def file_record(path: str, role: str = "", note: str = "") -> dict:
    st = os.stat(path)
    return {
        "path": os.path.abspath(path),
        "role": role,
        "size_bytes": st.st_size,
        "mtime_utc": datetime.fromtimestamp(st.st_mtime, timezone.utc).isoformat(),
        "sha256": sha256_file(path),
        "note": note,
    }


def write_json(obj, path: str) -> str:
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=2, default=str)
    return path


def write_text(text: str, path: str) -> str:
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    return path


def read_json(path: str):
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def environment_record() -> dict:
    rec = {
        "script_version": SCRIPT_VERSION,
        "python": sys.version,
        "platform": platform.platform(),
        "executable": sys.executable,
        "cwd": os.getcwd(),
        "started_utc": datetime.now(timezone.utc).isoformat(),
    }
    try:
        import geopandas, shapely, pyproj, numpy, pandas  # noqa: F401

        rec["geopandas"] = geopandas.__version__
        rec["shapely"] = shapely.__version__
        rec["pyproj"] = pyproj.__version__
        rec["numpy"] = numpy.__version__
        rec["pandas"] = pandas.__version__
    except Exception as exc:  # pragma: no cover
        rec["import_error"] = repr(exc)
    return rec


# ---------------------------------------------------------------------------
# Administrative-code helpers
# ---------------------------------------------------------------------------
def norm_code(value) -> str | None:
    """Return a zero-padded 6-digit county code, or None.

    Accepts ints, floats ('110101.0') and strings.  Codes that are not a
    plausible six-digit GB/T 2260 county code are rejected rather than coerced,
    so that a malformed attribute can never silently join to the reference.
    """
    if value is None:
        return None
    if isinstance(value, float):
        if value != value:  # NaN
            return None
        value = int(value)
    s = str(value).strip()
    if s.endswith(".0"):
        s = s[:-2]
    s = re.sub(r"\s+", "", s)
    if not s.isdigit():
        return None
    if len(s) > 6:
        return None
    s = s.zfill(6)
    if s[:2] == "00":
        return None
    return s


def province_of(code: str | None) -> str | None:
    return code[:2] if code else None


def prefecture_of(code: str | None) -> str | None:
    if not code:
        return None
    return code[:4] if code[4:] != "00" else code[:2] + "00"


def is_county_level(code: str | None) -> bool:
    """True when the code addresses a county-level unit (not province/prefecture)."""
    if not code or len(code) != 6:
        return False
    return code[2:4] != "00" and code[4:] != "00"


def sanitize_name(name) -> str:
    if name is None:
        return ""
    s = str(name).strip()
    s = re.sub(r"[\s\u3000]+", "", s)
    return s
