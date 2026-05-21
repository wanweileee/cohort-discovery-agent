"""Single source of truth for config.yaml.

Loaded once per process and cached. All modules go through `load_config()`
instead of re-reading the file, so config changes during a run are not
silently picked up mid-cycle.
"""
from functools import lru_cache
from pathlib import Path
import yaml

_CONFIG_PATH = Path(__file__).resolve().parents[2] / "config.yaml"


@lru_cache(maxsize=1)
def load_config() -> dict:
    with open(_CONFIG_PATH, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)
