"""Build class breaks and color ranges for numeric values."""

import re
from collections.abc import Iterable

from csv_choropleth_map.options import (
    DEFAULT_BREAKS,
    DEFAULT_PALETTE,
    RAMP_DEFAULT,
    SPLIT_CUSTOM,
    SPLIT_EQUAL_INTERVAL,
    SPLIT_FIXED,
    SPLIT_QUANTILE,
    MapBuildOptions,
    ValueRange,
)


def make_value_ranges(values: Iterable[float | None], options: MapBuildOptions) -> list[ValueRange]:
    """Create labeled ranges from the selected split method."""
    method = options.split_method
    if method == SPLIT_FIXED:
        breaks = _equal_breaks(options.minimum, options.maximum, options.class_count)
    elif method == SPLIT_EQUAL_INTERVAL:
        breaks = _data_equal_breaks(values, options.class_count)
    elif method == SPLIT_QUANTILE:
        breaks = _quantile_breaks(values, options.class_count)
    elif method == SPLIT_CUSTOM:
        breaks = parse_custom_breaks(options.custom_breaks)
    else:
        raise ValueError(f"Unknown value split method: {method}")

    colors = make_colors(len(breaks) - 1, options, breaks)
    return [
        ValueRange(
            lower=breaks[index],
            upper=breaks[index + 1],
            label=f"{format_number(breaks[index])} to {format_number(breaks[index + 1])}",
            color=colors[index],
        )
        for index in range(len(breaks) - 1)
    ]


def parse_custom_breaks(text: str) -> list[float]:
    """Parse comma, semicolon, or whitespace separated class breaks."""
    parts = [part for part in re.split(r"[,;\s]+", text.strip()) if part]
    if len(parts) < 2:
        raise ValueError("Custom breaks must contain at least two numbers.")
    breaks = [float(part.replace(",", ".")) for part in parts]
    for previous, current in zip(breaks, breaks[1:], strict=False):
        if current <= previous:
            raise ValueError("Custom breaks must be strictly increasing.")
    return breaks


def make_colors(count: int, options: MapBuildOptions, breaks: list[float]) -> list[str]:
    """Create class colors from the default palette or custom gradient."""
    if count <= 0:
        raise ValueError("Value split must produce at least one class.")
    if options.ramp_mode == RAMP_DEFAULT and count == len(DEFAULT_PALETTE) and _same_breaks(
        breaks,
        list(DEFAULT_BREAKS),
    ):
        colors = list(DEFAULT_PALETTE)
        if options.reverse_colors:
            colors.reverse()
        return colors

    colors = _three_color_gradient(
        count,
        options.low_color,
        options.mid_color,
        options.high_color,
    )
    if options.reverse_colors:
        colors.reverse()
    return colors


def format_number(value: float) -> str:
    """Format class boundary values for legend labels."""
    text = f"{value:.6g}"
    return "0" if text == "-0" else text


def _equal_breaks(minimum: float, maximum: float, class_count: int) -> list[float]:
    """Create evenly spaced breaks between fixed bounds."""
    if class_count < 1:
        raise ValueError("Class count must be at least 1.")
    if maximum <= minimum:
        raise ValueError("Maximum value must be greater than minimum value.")
    step = (maximum - minimum) / class_count
    return [minimum + step * index for index in range(class_count)] + [maximum]


def _data_equal_breaks(values: Iterable[float | None], class_count: int) -> list[float]:
    """Create equal interval breaks from data min and max."""
    clean_values = _clean_values(values)
    return _equal_breaks(min(clean_values), max(clean_values), class_count)


def _quantile_breaks(values: Iterable[float | None], class_count: int) -> list[float]:
    """Create data quantile breaks."""
    clean_values = sorted(_clean_values(values))
    if class_count < 1:
        raise ValueError("Class count must be at least 1.")

    breaks = [_percentile(clean_values, index / class_count) for index in range(class_count + 1)]
    unique_breaks = [breaks[0]]
    for value in breaks[1:]:
        if value > unique_breaks[-1]:
            unique_breaks.append(value)
    if len(unique_breaks) < 2:
        raise ValueError("Values do not contain enough variation for quantile classes.")
    return unique_breaks


def _clean_values(values: Iterable[float | None]) -> list[float]:
    """Drop missing values and validate variation."""
    clean_values = [value for value in values if value is not None]
    if not clean_values:
        raise ValueError("No numeric values are available for data-driven classes.")
    if min(clean_values) == max(clean_values):
        raise ValueError("Values must vary to create data-driven classes.")
    return clean_values


def _percentile(values: list[float], fraction: float) -> float:
    """Interpolate one percentile from sorted values."""
    if len(values) == 1:
        return values[0]
    position = (len(values) - 1) * fraction
    lower = int(position)
    upper = min(lower + 1, len(values) - 1)
    weight = position - lower
    return values[lower] * (1 - weight) + values[upper] * weight


def _three_color_gradient(count: int, low: str, mid: str, high: str) -> list[str]:
    """Interpolate colors through low, middle, and high anchors."""
    low_rgb = _hex_to_rgb(low)
    mid_rgb = _hex_to_rgb(mid)
    high_rgb = _hex_to_rgb(high)
    if count == 1:
        return [_rgb_to_hex(mid_rgb)]

    colors = []
    for index in range(count):
        position = index / (count - 1)
        if position <= 0.5:
            color = _interpolate(low_rgb, mid_rgb, position / 0.5)
        else:
            color = _interpolate(mid_rgb, high_rgb, (position - 0.5) / 0.5)
        colors.append(_rgb_to_hex(color))
    return colors


def _hex_to_rgb(value: str) -> tuple[int, int, int]:
    """Convert a hex color string to RGB."""
    text = value.strip()
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", text):
        raise ValueError(f"Color must be a hex value like #e31a1c: {value}")
    return int(text[1:3], 16), int(text[3:5], 16), int(text[5:7], 16)


def _rgb_to_hex(value: tuple[int, int, int]) -> str:
    """Convert an RGB tuple to a hex color string."""
    return "#{:02x}{:02x}{:02x}".format(*value)


def _interpolate(
    start: tuple[int, int, int],
    end: tuple[int, int, int],
    fraction: float,
) -> tuple[int, int, int]:
    """Interpolate between two RGB colors."""
    return tuple(round(start[index] * (1 - fraction) + end[index] * fraction) for index in range(3))


def _same_breaks(left: list[float], right: list[float]) -> bool:
    """Compare break values with float tolerance."""
    if len(left) != len(right):
        return False
    return all(abs(a - b) < 0.0000001 for a, b in zip(left, right, strict=False))
