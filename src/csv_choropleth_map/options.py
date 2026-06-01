"""Shared option values for map generation."""

from dataclasses import dataclass

DEFAULT_BREAKS = (-1.0, -0.75, -0.5, -0.25, 0.0, 0.25, 0.5, 0.75, 1.0)
DEFAULT_PALETTE = (
    "#e31a1c",
    "#f46d43",
    "#fdae61",
    "#fee08b",
    "#d9ef8b",
    "#a6d96a",
    "#66bd63",
    "#1a9850",
)
DEFAULT_LOW_COLOR = "#e31a1c"
DEFAULT_MID_COLOR = "#fee08b"
DEFAULT_HIGH_COLOR = "#1a9850"

SPLIT_FIXED = "fixed"
SPLIT_EQUAL_INTERVAL = "equal_interval"
SPLIT_QUANTILE = "quantile"
SPLIT_CUSTOM = "custom"

RAMP_DEFAULT = "default"
RAMP_CUSTOM = "custom"


@dataclass(frozen=True)
class MapBuildOptions:
    """User-configurable map generation options."""

    csv_join_column: str | None = None
    map_layer_path: str | None = None
    map_join_column: str | None = None
    value_column: str | None = None
    flag_column: str | None = None
    outline_layer_paths: tuple[str, ...] | None = None
    split_method: str = SPLIT_FIXED
    class_count: int = 8
    minimum: float = -1.0
    maximum: float = 1.0
    custom_breaks: str = ",".join(str(value).rstrip("0").rstrip(".") for value in DEFAULT_BREAKS)
    ramp_mode: str = RAMP_DEFAULT
    low_color: str = DEFAULT_LOW_COLOR
    mid_color: str = DEFAULT_MID_COLOR
    high_color: str = DEFAULT_HIGH_COLOR
    reverse_colors: bool = False


@dataclass(frozen=True)
class ValueRange:
    """One classified numeric interval and its display color."""

    lower: float
    upper: float
    label: str
    color: str
