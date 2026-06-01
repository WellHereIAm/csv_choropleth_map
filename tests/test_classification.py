import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from csv_choropleth_map.classification import make_value_ranges, parse_custom_breaks
from csv_choropleth_map.options import (
    RAMP_CUSTOM,
    SPLIT_CUSTOM,
    SPLIT_EQUAL_INTERVAL,
    SPLIT_QUANTILE,
    MapBuildOptions,
)


class ClassificationTest(unittest.TestCase):
    def test_default_fixed_ranges(self):
        ranges = make_value_ranges([-0.5, 0.2], MapBuildOptions())

        self.assertEqual(len(ranges), 8)
        self.assertEqual(ranges[0].label, "-1 to -0.75")
        self.assertEqual(ranges[-1].label, "0.75 to 1")

    def test_equal_interval_ranges(self):
        options = MapBuildOptions(split_method=SPLIT_EQUAL_INTERVAL, class_count=2)

        ranges = make_value_ranges([10, 20, 30], options)

        self.assertEqual([item.lower for item in ranges], [10, 20])
        self.assertEqual([item.upper for item in ranges], [20, 30])

    def test_quantile_ranges(self):
        options = MapBuildOptions(split_method=SPLIT_QUANTILE, class_count=2)

        ranges = make_value_ranges([1, 2, 3, 4, 5], options)

        self.assertEqual(ranges[0].lower, 1)
        self.assertEqual(ranges[0].upper, 3)
        self.assertEqual(ranges[1].lower, 3)
        self.assertEqual(ranges[1].upper, 5)

    def test_custom_break_parsing(self):
        self.assertEqual(parse_custom_breaks("-1; -0.5; 0 0.5"), [-1, -0.5, 0, 0.5])

    def test_custom_gradient(self):
        options = MapBuildOptions(
            split_method=SPLIT_CUSTOM,
            custom_breaks="-1,0,1",
            ramp_mode=RAMP_CUSTOM,
            low_color="#000000",
            mid_color="#888888",
            high_color="#ffffff",
        )

        ranges = make_value_ranges([-1, 0], options)

        self.assertEqual([item.color for item in ranges], ["#000000", "#ffffff"])


if __name__ == "__main__":
    unittest.main()
