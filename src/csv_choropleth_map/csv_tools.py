"""CSV reading and column normalization helpers."""

import csv
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

KEY_ALIASES = (
    "id",
    "code",
    "join id",
    "join_id",
    "feature id",
    "feature_id",
    "zuj",
    "kod_lau2",
    "lau2",
    "kod obce",
    "kod_obce",
)
VALUE_ALIASES = (
    "value",
    "score",
    "rate",
    "ratio",
    "index",
    "metric",
    "npi",
    "kpi",
    "kpi value",
    "kpi_value",
    "hodnota",
)
FLAG_ALIASES = (
    "flag",
    "highlight",
    "highlight flag",
    "highlight_flag",
    "outline",
    "data audit",
    "data_audit",
    "audit",
    "inconsistent data",
    "nekonzistentni data",
)
DELIMITERS = (";", ",", "\t")
ENCODINGS = ("utf-8-sig", "utf-8", "cp1250", "windows-1250")


@dataclass(frozen=True)
class CsvRecord:
    """One normalized CSV row keyed by a map feature code."""

    key: str
    value: float | None
    flag: int


@dataclass(frozen=True)
class CsvReadResult:
    """Parsed CSV data and the columns used to read it."""

    records: dict[str, CsvRecord]
    delimiter: str
    encoding: str
    key_column: str
    value_column: str
    flag_column: str | None
    row_count: int


def read_value_csv(
    path: str | Path,
    key_column: str | None = None,
    value_column: str | None = None,
    flag_column: str | None = None,
) -> CsvReadResult:
    """Read numeric CSV data using detected or requested columns."""
    csv_path = Path(path)
    text, encoding = _read_text(csv_path)
    delimiter = detect_delimiter_from_text(text)
    reader = csv.DictReader(text.splitlines(), delimiter=delimiter)

    if not reader.fieldnames:
        raise ValueError(f"{csv_path} has no header row.")

    resolved_key_column = resolve_column(
        reader.fieldnames,
        requested=key_column,
        aliases=KEY_ALIASES,
        label="CSV join column",
    )
    resolved_value_column = resolve_column(
        reader.fieldnames,
        requested=value_column,
        aliases=VALUE_ALIASES,
        label="Value column",
    )
    resolved_flag_column = resolve_column(
        reader.fieldnames,
        requested=flag_column,
        aliases=FLAG_ALIASES,
        label="Highlight column",
        required=False,
    )

    records: dict[str, CsvRecord] = {}
    row_count = 0
    for row in reader:
        row_count += 1
        key = normalize_key(row.get(resolved_key_column))
        if not key:
            continue
        records[key] = CsvRecord(
            key=key,
            value=parse_float(row.get(resolved_value_column)),
            flag=parse_flag(row.get(resolved_flag_column)) if resolved_flag_column else 0,
        )

    return CsvReadResult(
        records=records,
        delimiter=delimiter,
        encoding=encoding,
        key_column=resolved_key_column,
        value_column=resolved_value_column,
        flag_column=resolved_flag_column,
        row_count=row_count,
    )


def list_csv_columns(path: str | Path) -> list[str]:
    """Return header columns from a CSV file."""
    text, _ = _read_text(Path(path))
    delimiter = detect_delimiter_from_text(text)
    reader = csv.DictReader(text.splitlines(), delimiter=delimiter)
    return list(reader.fieldnames or [])


def detect_delimiter_from_text(text: str) -> str:
    """Pick the most likely delimiter from the header row."""
    first_line = text.splitlines()[0] if text.splitlines() else ""
    if not first_line:
        return ";"
    return max(DELIMITERS, key=first_line.count)


def find_column(
    fieldnames: Iterable[str],
    aliases: Iterable[str],
    label: str,
    required: bool = True,
) -> str | None:
    """Find a column by normalized aliases."""
    normalized_aliases = {_normalize_header(alias) for alias in aliases}
    for field in fieldnames:
        if _normalize_header(field) in normalized_aliases:
            return field
    if required:
        available = ", ".join(fieldnames)
        raise ValueError(f"Required column {label} was not found. Available columns: {available}")
    return None


def resolve_column(
    fieldnames: Iterable[str],
    requested: str | None,
    aliases: Iterable[str],
    label: str,
    required: bool = True,
) -> str | None:
    """Resolve a requested column or fall back to alias detection."""
    fieldnames = list(fieldnames)
    if requested == "":
        if required:
            raise ValueError(f"{label} cannot be disabled.")
        return None

    if requested:
        for field in fieldnames:
            if field == requested:
                return field
        requested_normalized = _normalize_header(requested)
        for field in fieldnames:
            if _normalize_header(field) == requested_normalized:
                return field
        available = ", ".join(fieldnames)
        raise ValueError(f"Column {requested} was not found for {label}. Available columns: {available}")

    return find_column(fieldnames, aliases, label, required=required)


def normalize_key(value: object) -> str:
    """Normalize join keys, including numeric-looking feature codes."""
    if value is None:
        return ""
    text = str(value).strip()
    if not text:
        return ""
    numeric_text = text.replace(",", ".")
    try:
        number = float(numeric_text)
    except ValueError:
        return text
    if number.is_integer():
        return str(int(number))
    return text


def parse_float(value: object) -> float | None:
    """Parse optional decimal values with Czech or English separators."""
    if value is None:
        return None
    text = str(value).strip().replace(",", ".")
    if not text:
        return None
    return float(text)


def parse_flag(value: object) -> int:
    """Parse a highlight flag into 0 or 1."""
    if value is None:
        return 0
    text = str(value).strip()
    if not text:
        return 0
    numeric_text = text.replace(",", ".")
    try:
        return 1 if float(numeric_text) != 0 else 0
    except ValueError:
        pass
    return 1 if _normalize_header(text) in {"true", "yes", "ano", "y", "a"} else 0


def _read_text(path: Path) -> tuple[str, str]:
    """Read text using supported Czech-friendly encodings."""
    for encoding in ENCODINGS:
        try:
            return path.read_text(encoding=encoding), encoding
        except UnicodeDecodeError:
            continue
    return path.read_text(encoding=ENCODINGS[-1], errors="replace"), ENCODINGS[-1]


def _normalize_header(value: object) -> str:
    """Normalize a column name for loose matching."""
    text = str(value).strip().lower().replace("\ufeff", "")
    return " ".join(text.replace("_", " ").split())
