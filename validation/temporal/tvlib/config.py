"""Configuration loading and validation for the CTAmap temporal-invariance audit.

All paths are resolved relative to the repository OUT directory unless absolute.
The config is intentionally explicit: no implicit filesystem scanning is done by
this package.  A missing input is a hard error and must be reported as NOT_RUN.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


DEFAULT_LEVELS = ("county", "prefecture", "province")

DEFAULT_PLACEHOLDER_CODES = [
    "", "0", "00", "000", "0000", "00000", "000000",
    "nan", "none", "null", "na", "n/a", "-", "-1",
    "999", "9999", "99999", "999999",
]


class ConfigError(RuntimeError):
    """Raised when the experiment configuration is incomplete or inconsistent."""


@dataclass
class LevelConfig:
    name: str
    path_template: str
    code_field: str
    name_field: str
    province_field: Optional[str] = None
    prefecture_field: Optional[str] = None
    code3_field: Optional[str] = None
    encoding: str = "utf-8"
    id_field: Optional[str] = None
    extra_fields: List[str] = field(default_factory=list)


@dataclass
class EventsConfig:
    path: str
    year_field: Optional[str] = None
    effective_year_field: Optional[str] = None
    effective_date_field: Optional[str] = None
    unique_id_field: Optional[str] = None
    level_field: Optional[str] = None
    old_code_field: Optional[str] = None
    new_code_field: Optional[str] = None
    old_name_field: Optional[str] = None
    new_name_field: Optional[str] = None
    affected_codes_field: Optional[str] = None
    event_type_field: Optional[str] = None
    source_field: Optional[str] = None
    link_field: Optional[str] = None
    note_field: Optional[str] = None
    encoding: str = "utf-8"
    level_value_map: Dict[str, str] = field(default_factory=dict)
    delimiter: str = ";,、，|"


@dataclass
class Config:
    out_dir: str
    snapshot_root: str
    years: List[int]
    levels: Dict[str, LevelConfig]
    events: Optional[EventsConfig]
    equal_area_crs: str = "EPSG:6933"
    source_crs: Optional[str] = None
    placeholder_codes: List[str] = field(default_factory=lambda: list(DEFAULT_PLACEHOLDER_CODES))
    raw: Dict[str, Any] = field(default_factory=dict)

    @property
    def pairs(self) -> List[tuple]:
        return [(self.years[i], self.years[i + 1]) for i in range(len(self.years) - 1)]


def _require(cfg: Dict[str, Any], key: str, where: str) -> Any:
    if key not in cfg or cfg[key] in (None, ""):
        raise ConfigError(f"missing required key '{key}' in {where}")
    return cfg[key]


def _resolve_path(path: str, base: str) -> str:
    if not path:
        return path
    if os.path.isabs(path):
        return path
    return os.path.normpath(os.path.join(base, path))


def load_config(path: str, base_dir: Optional[str] = None) -> Config:
    if not os.path.isfile(path):
        raise ConfigError(f"config file not found: {path}")
    with open(path, "r", encoding="utf-8-sig") as fh:
        raw = json.load(fh)

    base = base_dir or os.path.dirname(os.path.abspath(path))
    out_dir = _resolve_path(_require(raw, "out_dir", "config"), base)
    snap = _require(raw, "snapshots", "config")
    snapshot_root = _resolve_path(_require(snap, "root", "snapshots"), base)
    years = [int(y) for y in _require(snap, "years", "snapshots")]
    if len(years) < 2:
        raise ConfigError("snapshots.years must contain at least two years")
    if years != sorted(years):
        raise ConfigError("snapshots.years must be strictly increasing")
    if len(set(years)) != len(years):
        raise ConfigError("snapshots.years contains duplicates")

    levels_raw = _require(snap, "levels", "snapshots")
    levels: Dict[str, LevelConfig] = {}
    default_template = str(snap.get("path_template", "{root}/{level}/CTAmap_{level}_{year}.shp"))
    for lname, lcfg in levels_raw.items():
        template = str(lcfg.get("path_template", default_template))
        levels[lname] = LevelConfig(
            name=lname,
            path_template=template,
            code_field=str(_require(lcfg, "code_field", f"snapshots.levels.{lname}")),
            name_field=str(_require(lcfg, "name_field", f"snapshots.levels.{lname}")),
            province_field=lcfg.get("province_field"),
            prefecture_field=lcfg.get("prefecture_field"),
            code3_field=lcfg.get("code3_field"),
            encoding=str(lcfg.get("encoding", "utf-8")),
            id_field=lcfg.get("id_field"),
            extra_fields=list(lcfg.get("extra_fields", [])),
        )
    expected = raw.get("levels_expected", list(DEFAULT_LEVELS))
    missing = [lv for lv in expected if lv not in levels]
    if missing:
        raise ConfigError(f"level configs missing for: {missing}")

    events = None
    ev_raw = raw.get("events")
    if ev_raw:
        events = EventsConfig(
            path=_resolve_path(_require(ev_raw, "path", "events"), base),
            year_field=ev_raw.get("year_field"),
            effective_year_field=ev_raw.get("effective_year_field"),
            effective_date_field=ev_raw.get("effective_date_field"),
            unique_id_field=ev_raw.get("unique_id_field"),
            level_field=ev_raw.get("level_field"),
            old_code_field=ev_raw.get("old_code_field"),
            new_code_field=ev_raw.get("new_code_field"),
            old_name_field=ev_raw.get("old_name_field"),
            new_name_field=ev_raw.get("new_name_field"),
            affected_codes_field=ev_raw.get("affected_codes_field"),
            event_type_field=ev_raw.get("event_type_field"),
            source_field=ev_raw.get("source_field"),
            link_field=ev_raw.get("link_field"),
            note_field=ev_raw.get("note_field"),
            encoding=str(ev_raw.get("encoding", "utf-8")),
            level_value_map={str(k): str(v) for k, v in ev_raw.get("level_value_map", {}).items()},
            delimiter=str(ev_raw.get("delimiter", ";,、，|")),
        )

    crs = raw.get("crs", {})
    cfg = Config(
        out_dir=out_dir,
        snapshot_root=snapshot_root,
        years=years,
        levels=levels,
        events=events,
        equal_area_crs=str(crs.get("equal_area", "EPSG:6933")),
        source_crs=crs.get("source"),
        placeholder_codes=[str(x) for x in raw.get("placeholder_codes", DEFAULT_PLACEHOLDER_CODES)],
        raw=raw,
    )
    validate_config(cfg)
    return cfg


def snapshot_path(cfg: Config, level: str, year: int) -> str:
    lc = cfg.levels[level]
    path = lc.path_template.format(root=cfg.snapshot_root, level=level, year=year)
    return os.path.normpath(path)


def validate_config(cfg: Config) -> None:
    problems: List[str] = []
    for level in cfg.levels:
        for year in cfg.years:
            p = snapshot_path(cfg, level, year)
            if not os.path.isfile(p):
                problems.append(f"snapshot missing: level={level} year={year} path={p}")
    if cfg.events is None:
        problems.append("events config missing (event mapping cannot be performed)")
    elif not os.path.isfile(cfg.events.path):
        problems.append(f"events table missing: {cfg.events.path}")
    if problems:
        raise ConfigError("input validation failed:\n  - " + "\n  - ".join(problems))
