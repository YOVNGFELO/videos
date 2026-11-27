"""Carga de configuración (config/factory.yaml + config/.env)."""
from __future__ import annotations

import copy
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

PROJECT_ROOT = Path(__file__).resolve().parent.parent

MEDIA_SUBDIRS = [
    "originals", "catalog", "references", "proxies", "work", "review",
    "finished", "rejected", "assets/fonts", "assets/music", "assets/sfx",
    "assets/graphics", "assets/thumbnails", "assets/licenses", "voice",
]


def _deep_merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


@dataclass
class Config:
    data: dict[str, Any]
    root: Path = PROJECT_ROOT
    profile: dict[str, Any] = field(default_factory=dict)

    # ---- acceso cómodo ----
    def get(self, dotted: str, default: Any = None) -> Any:
        cur: Any = self.data
        for part in dotted.split("."):
            if not isinstance(cur, dict) or part not in cur:
                return default
            cur = cur[part]
        return cur

    def path(self, dotted: str) -> Path:
        p = Path(os.path.expanduser(str(self.get(dotted))))
        return p if p.is_absolute() else (self.root / p)

    @property
    def media(self) -> Path:
        return self.path("paths.media_root")

    def media_dir(self, sub: str) -> Path:
        return self.media / sub

    @property
    def db_path(self) -> Path:
        return self.path("paths.db")

    @property
    def logs_dir(self) -> Path:
        return self.path("paths.logs")

    @property
    def daily_dir(self) -> Path:
        return self.path("paths.daily")

    @property
    def secrets_dir(self) -> Path:
        return self.path("paths.secrets")

    def ensure_dirs(self) -> None:
        for sub in MEDIA_SUBDIRS:
            self.media_dir(sub).mkdir(parents=True, exist_ok=True)
        for p in (self.db_path.parent, self.logs_dir, self.daily_dir, self.secrets_dir):
            p.mkdir(parents=True, exist_ok=True)


def load_config(config_file: Path | str | None = None, overrides: dict | None = None,
                root: Path | None = None) -> Config:
    root = Path(root) if root else PROJECT_ROOT
    cfg_path = Path(config_file) if config_file else root / "config" / "factory.yaml"
    data = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
    local = cfg_path.with_name("factory.local.yaml")
    if local.exists():
        data = _deep_merge(data, yaml.safe_load(local.read_text(encoding="utf-8")) or {})
    if overrides:
        data = _deep_merge(data, overrides)

    env_file = root / "config" / ".env"
    if env_file.exists():
        try:
            from dotenv import load_dotenv
            load_dotenv(env_file)
        except ImportError:  # pragma: no cover
            pass

    profile_path = root / "config" / "channel_profile.yaml"
    profile = {}
    if profile_path.exists():
        profile = yaml.safe_load(profile_path.read_text(encoding="utf-8")) or {}
    return Config(data=data, root=root, profile=profile)
