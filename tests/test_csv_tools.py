import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from csv_choropleth_map.csv_tools import normalize_key, parse_flag, read_value_csv


class CsvToolsTest(unittest.TestCase):
    def test_reads_generic_csv_shape(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "input.csv"
            path.write_text(
                "code;value;flag\n500011;-0.175031498;0\n554782;0,25;1\n",
                encoding="utf-8",
            )

            result = read_value_csv(path)

        self.assertEqual(result.key_column, "code")
        self.assertEqual(result.value_column, "value")
        self.assertEqual(result.flag_column, "flag")
        self.assertEqual(result.records["500011"].value, -0.175031498)
        self.assertEqual(result.records["554782"].value, 0.25)
        self.assertEqual(result.records["554782"].flag, 1)

    def test_accepts_known_alias_headers(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "input.csv"
            path.write_text("feature id;metric;highlight\n500011;-0.1;1\n", encoding="utf-8")

            result = read_value_csv(path)

        self.assertEqual(result.key_column, "feature id")
        self.assertEqual(result.value_column, "metric")
        self.assertEqual(result.flag_column, "highlight")
        self.assertEqual(result.records["500011"].flag, 1)

    def test_accepts_custom_columns_and_disabled_flag(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "input.csv"
            path.write_text("identifier;score;selected\n500011;-0.1;1\n", encoding="utf-8")

            result = read_value_csv(path, key_column="identifier", value_column="score", flag_column="")

        self.assertEqual(result.key_column, "identifier")
        self.assertEqual(result.value_column, "score")
        self.assertIsNone(result.flag_column)
        self.assertEqual(result.records["500011"].flag, 0)

    def test_normalizers(self):
        self.assertEqual(normalize_key("500011.0"), "500011")
        self.assertEqual(parse_flag("ano"), 1)
        self.assertEqual(parse_flag("0"), 0)


if __name__ == "__main__":
    unittest.main()
