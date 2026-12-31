from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


@lru_cache
def criteria() -> dict:
    return yaml.safe_load((ROOT / "config" / "criteria.yaml").read_text())


def voltage_band(profile: str | None = None) -> tuple[float, float, str]:
    c = criteria()
    name = profile or c["default_profile"]
    if name not in c["profiles"]:
        raise ValueError(f"unknown criteria profile {name!r}; choose from {sorted(c['profiles'])}")
    p = c["profiles"][name]
    return p["v_min_pu"], p["v_max_pu"], name
