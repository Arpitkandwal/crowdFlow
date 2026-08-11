"""Central configuration.

Two sources, kept deliberately separate:

- Environment variables (via pydantic-settings): deployment/runtime concerns
  — model provider selection, device, tokens, thresholds that are secrets or
  change per-deployment.
- configs/thresholds.yaml: venue-safety-relevant risk thresholds. These are
  NOT hard-coded because the brief requires every safety threshold to be
  configurable per venue and reviewed by a qualified venue-safety
  professional — they are loaded from YAML so a non-engineer can review and
  change them without touching code.
"""

from __future__ import annotations

import functools
import json
from pathlib import Path
from typing import Literal

import yaml
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]
CONFIGS_DIR = REPO_ROOT / "configs"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # --- Model / perception ---
    model_provider: Literal["ultralytics", "mock", "synthetic"] = Field(default="synthetic")
    model_name: str = Field(default="yolov8n")
    model_revision: str = Field(default="main")
    hf_token: str | None = Field(default=None, repr=False)  # never logged/printed
    device: Literal["auto", "cpu", "cuda"] = Field(default="auto")
    confidence_threshold: float = Field(default=0.4, ge=0.0, le=1.0)
    image_size: int = Field(default=640, gt=0)

    # --- Data freshness ---
    stale_data_seconds: float = Field(
        default=15.0,
        gt=0,
        description="A zone state older than this is marked data_quality=stale.",
    )

    # --- Recommendation confidence gate ---
    min_confidence_for_action: float = Field(
        default=0.55,
        ge=0.0,
        le=1.0,
        description=(
            "Below this confidence, the recommendation engine downgrades to "
            "request_manual_verification instead of a directive action."
        ),
    )

    # --- Venue config paths ---
    venue_config_path: Path = Field(default=CONFIGS_DIR / "example_venue.json")
    thresholds_config_path: Path = Field(default=CONFIGS_DIR / "thresholds.yaml")
    camera_zone_map_path: Path = Field(default=CONFIGS_DIR / "camera_zone_map.json")

    # --- Logging ---
    log_level: str = Field(default="INFO")
    log_frames_enabled: bool = Field(
        default=False,
        description="If False (default), raw video frames are never logged/persisted.",
    )

    def masked_hf_token(self) -> str | None:
        if not self.hf_token:
            return None
        return f"***{self.hf_token[-4:]}" if len(self.hf_token) > 4 else "***"


@functools.lru_cache
def get_settings() -> Settings:
    return Settings()


@functools.lru_cache
def get_thresholds() -> dict:
    """Load venue-safety thresholds from YAML. Cached; call
    get_thresholds.cache_clear() in tests that need to reload."""
    settings = get_settings()
    with open(settings.thresholds_config_path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    if not isinstance(data, dict):
        raise ValueError(
            f"thresholds config at {settings.thresholds_config_path} must be a YAML mapping"
        )
    return data


@functools.lru_cache
def get_camera_zone_map() -> dict[str, str]:
    """camera_id -> zone_id (venue node id). Missing file => empty map,
    meaning callers must supply zone_id explicitly per the brief's allowance
    that a camera-to-venue mapping is configuration, not a hard requirement
    for every deployment shape."""
    settings = get_settings()
    if not settings.camera_zone_map_path.exists():
        return {}
    with open(settings.camera_zone_map_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict):
        raise ValueError(f"camera zone map at {settings.camera_zone_map_path} must be a JSON object")
    return data
