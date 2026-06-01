"""QGIS dialog for choosing inputs and map generation options."""

from pathlib import Path

from qgis.core import QgsProject, QgsVectorLayer, QgsWkbTypes
from qgis.PyQt.QtCore import QSettings
from qgis.PyQt.QtGui import QColor
from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from csv_choropleth_map.csv_tools import (
    FLAG_ALIASES,
    KEY_ALIASES,
    VALUE_ALIASES,
    find_column,
    list_csv_columns,
)
from csv_choropleth_map.map_builder import ChoroplethMapBuilder, MapBuildError
from csv_choropleth_map.options import (
    DEFAULT_BREAKS,
    DEFAULT_HIGH_COLOR,
    DEFAULT_LOW_COLOR,
    DEFAULT_MID_COLOR,
    RAMP_CUSTOM,
    RAMP_DEFAULT,
    SPLIT_CUSTOM,
    SPLIT_EQUAL_INTERVAL,
    SPLIT_FIXED,
    SPLIT_QUANTILE,
    MapBuildOptions,
)

SETTINGS_PREFIX = "csv_choropleth_map"
FLAG_AUTO = "__auto__"
FLAG_NONE = "__none__"
OUTLINE_AUTO = "__auto__"
OUTLINE_NONE = "__none__"
OUTLINE_CUSTOM = "__custom__"


class CsvChoroplethMapDialog(QDialog):
    """Collect user inputs and launch the map builder."""

    def __init__(self, iface, parent=None):
        """Create the dialog and load saved settings."""
        super().__init__(parent or iface.mainWindow())
        self.iface = iface
        self.settings = QSettings()
        self.setWindowTitle("CSV Choropleth Map Builder")
        self.resize(820, 500)

        self.csv_edit = QLineEdit()
        self.map_data_edit = QLineEdit()
        self.output_edit = QLineEdit()
        self.add_layers_check = QCheckBox("Add layers to the current QGIS project")
        self.add_layers_check.setChecked(True)
        self._auto_output_value = ""

        self.csv_join_combo = QComboBox()
        self.map_layer_combo = QComboBox()
        self.map_join_combo = QComboBox()
        self.value_combo = QComboBox()
        self.flag_combo = QComboBox()
        self.outline_mode_combo = QComboBox()
        self.outline_layers_edit = QLineEdit()
        self.outline_browse_button = QPushButton("Browse...")
        self.split_method_combo = QComboBox()
        self.class_count_spin = QSpinBox()
        self.minimum_spin = QDoubleSpinBox()
        self.maximum_spin = QDoubleSpinBox()
        self.custom_breaks_edit = QLineEdit()
        self.ramp_mode_combo = QComboBox()
        self.low_color_edit = QLineEdit()
        self.mid_color_edit = QLineEdit()
        self.high_color_edit = QLineEdit()
        self.reverse_colors_check = QCheckBox("Reverse color order")
        self.color_buttons = []
        self.advanced_group = None
        self.advanced_container = None

        self._configure_advanced_widgets()
        self._set_defaults()
        self._auto_output_value = self.output_edit.text().strip()
        self._load_advanced_settings()
        self._build_ui()
        self._set_tooltips()
        self._populate_csv_columns()
        self._populate_map_layers()
        self._populate_map_columns()
        self._connect_signals()
        self._update_option_states()

    def _configure_advanced_widgets(self) -> None:
        """Set default ranges, colors, and split modes."""
        self.split_method_combo.addItem("Fixed range", SPLIT_FIXED)
        self.split_method_combo.addItem("Equal interval from data", SPLIT_EQUAL_INTERVAL)
        self.split_method_combo.addItem("Quantiles from data", SPLIT_QUANTILE)
        self.split_method_combo.addItem("Custom breaks", SPLIT_CUSTOM)

        self.class_count_spin.setRange(1, 16)
        self.class_count_spin.setValue(8)

        for spin, value in ((self.minimum_spin, -1.0), (self.maximum_spin, 1.0)):
            spin.setDecimals(6)
            spin.setRange(-1000000000.0, 1000000000.0)
            spin.setSingleStep(0.25)
            spin.setValue(value)

        self.custom_breaks_edit.setText(
            ",".join(str(value).rstrip("0").rstrip(".") for value in DEFAULT_BREAKS)
        )

        self.ramp_mode_combo.addItem("Default red-yellow-green palette", RAMP_DEFAULT)
        self.ramp_mode_combo.addItem("Custom three-color gradient", RAMP_CUSTOM)
        self.low_color_edit.setText(DEFAULT_LOW_COLOR)
        self.mid_color_edit.setText(DEFAULT_MID_COLOR)
        self.high_color_edit.setText(DEFAULT_HIGH_COLOR)

        self.outline_mode_combo.addItem("Auto", OUTLINE_AUTO)
        self.outline_mode_combo.addItem("None", OUTLINE_NONE)
        self.outline_mode_combo.addItem("Custom", OUTLINE_CUSTOM)

        self.csv_edit.setPlaceholderText("Select a CSV file")
        self.map_data_edit.setPlaceholderText("Select a directory containing polygon shapefiles")
        self.output_edit.setPlaceholderText("Optional PNG output path")
        self.outline_layers_edit.setPlaceholderText("Leave empty for auto, or choose custom shapefiles")

    def _load_advanced_settings(self) -> None:
        """Restore saved advanced option values."""
        self._set_combo_by_data(
            self.split_method_combo,
            self.settings.value(f"{SETTINGS_PREFIX}/split_method", SPLIT_FIXED, type=str),
        )
        self.class_count_spin.setValue(
            int(self.settings.value(f"{SETTINGS_PREFIX}/class_count", 8, type=int))
        )
        self.minimum_spin.setValue(float(self.settings.value(f"{SETTINGS_PREFIX}/minimum", -1.0, type=float)))
        self.maximum_spin.setValue(float(self.settings.value(f"{SETTINGS_PREFIX}/maximum", 1.0, type=float)))
        self.custom_breaks_edit.setText(
            self.settings.value(
                f"{SETTINGS_PREFIX}/custom_breaks",
                self.custom_breaks_edit.text(),
                type=str,
            )
        )
        self._set_combo_by_data(
            self.ramp_mode_combo,
            self.settings.value(f"{SETTINGS_PREFIX}/ramp_mode", RAMP_DEFAULT, type=str),
        )
        self.low_color_edit.setText(
            self.settings.value(f"{SETTINGS_PREFIX}/low_color", DEFAULT_LOW_COLOR, type=str)
        )
        self.mid_color_edit.setText(
            self.settings.value(f"{SETTINGS_PREFIX}/mid_color", DEFAULT_MID_COLOR, type=str)
        )
        self.high_color_edit.setText(
            self.settings.value(f"{SETTINGS_PREFIX}/high_color", DEFAULT_HIGH_COLOR, type=str)
        )
        self.reverse_colors_check.setChecked(
            self.settings.value(f"{SETTINGS_PREFIX}/reverse_colors", False, type=bool)
        )
        self._set_combo_by_data(
            self.outline_mode_combo,
            self.settings.value(f"{SETTINGS_PREFIX}/outline_mode", OUTLINE_AUTO, type=str),
        )
        self.outline_layers_edit.setText(
            self.settings.value(f"{SETTINGS_PREFIX}/outline_layers", "", type=str)
        )

    def _build_ui(self) -> None:
        """Construct the dialog controls."""
        layout = QVBoxLayout(self)

        input_group = QGroupBox("Inputs")
        input_form = QFormLayout(input_group)
        input_form.addRow("CSV file", self._path_row(self.csv_edit, self._browse_csv))
        input_form.addRow("Map data directory", self._path_row(self.map_data_edit, self._browse_map_data))
        input_form.addRow("PNG output", self._path_row(self.output_edit, self._browse_output))
        input_form.addRow("", self.add_layers_check)
        layout.addWidget(input_group)

        layout.addWidget(self._advanced_options())

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        run_button = QPushButton("Create map")
        cancel_button = QPushButton("Cancel")
        run_button.setDefault(True)
        run_button.clicked.connect(self.accept)
        cancel_button.clicked.connect(self.reject)
        buttons.addWidget(run_button)
        buttons.addWidget(cancel_button)
        layout.addLayout(buttons)

    def _advanced_options(self) -> QGroupBox:
        """Create the collapsible advanced options group."""
        group = QGroupBox("Advanced options")
        group.setCheckable(True)
        group.setChecked(False)

        container = QWidget()
        form = QFormLayout(container)
        form.addRow("CSV join column", self.csv_join_combo)
        form.addRow("Polygon layer", self.map_layer_combo)
        form.addRow("Map join column", self.map_join_combo)
        form.addRow("Value column", self.value_combo)
        form.addRow("Highlight column", self.flag_combo)
        form.addRow("Outline layers", self._outline_row())
        form.addRow("Value split", self.split_method_combo)
        form.addRow("Number of classes", self.class_count_spin)
        form.addRow("Fixed minimum", self.minimum_spin)
        form.addRow("Fixed maximum", self.maximum_spin)
        form.addRow("Custom breaks", self.custom_breaks_edit)
        form.addRow("Colors", self.ramp_mode_combo)
        form.addRow("Low color", self._color_row(self.low_color_edit))
        form.addRow("Middle color", self._color_row(self.mid_color_edit))
        form.addRow("High color", self._color_row(self.high_color_edit))
        form.addRow("", self.reverse_colors_check)

        group_layout = QVBoxLayout(group)
        group_layout.addWidget(container)
        container.setVisible(False)
        group.toggled.connect(container.setVisible)

        self.advanced_group = group
        self.advanced_container = container
        return group

    def _outline_row(self) -> QHBoxLayout:
        """Create outline-layer mode controls."""
        row = QHBoxLayout()
        row.addWidget(self.outline_mode_combo)
        row.addWidget(self.outline_layers_edit, 1)
        self.outline_browse_button.clicked.connect(self._browse_outlines)
        row.addWidget(self.outline_browse_button)
        return row

    def _color_row(self, edit: QLineEdit) -> QHBoxLayout:
        """Create a hex input with a color swatch button."""
        row = QHBoxLayout()
        row.addWidget(edit, 1)

        button = QPushButton()
        self.color_buttons.append(button)

        def update_button() -> None:
            color = QColor(edit.text())
            if not color.isValid():
                button.setText(edit.text() or "Invalid color")
                button.setStyleSheet("")
                return

            red, green, blue = color.red(), color.green(), color.blue()
            luminance = (red * 299 + green * 587 + blue * 114) / 1000
            text_color = "#000000" if luminance > 150 else "#ffffff"
            button.setText(color.name())
            button.setStyleSheet(
                "QPushButton {"
                f"background-color: {color.name()};"
                f"color: {text_color};"
                "border: 1px solid #666666;"
                "min-width: 84px;"
                "padding: 3px 8px;"
                "}"
            )

        update_button()
        edit.textChanged.connect(lambda _text: update_button())
        button.clicked.connect(lambda: self._browse_color(edit))
        row.addWidget(button)
        return row

    def _path_row(self, edit: QLineEdit, slot) -> QHBoxLayout:
        """Create a file path input with a browse button."""
        row = QHBoxLayout()
        row.addWidget(edit, 1)
        button = QPushButton("Browse...")
        button.clicked.connect(slot)
        row.addWidget(button)
        return row

    def _set_tooltips(self) -> None:
        """Attach short explanations to less obvious controls."""
        self.csv_edit.setToolTip("CSV table containing one row per map feature.")
        self.map_data_edit.setToolTip("Directory searched recursively for polygon shapefiles.")
        self.output_edit.setToolTip("Optional PNG path. Leave empty to add layers without exporting an image.")
        self.add_layers_check.setToolTip("Adds the generated value, highlight, and outline layers to the current project.")
        self.advanced_group.setToolTip("Open to override automatic column, layer, class, and color choices.")
        self.csv_join_combo.setToolTip("CSV column used to match rows to polygons.")
        self.map_layer_combo.setToolTip("Polygon shapefile to color. Auto chooses the polygon layer with most features.")
        self.map_join_combo.setToolTip("Map layer column matched against the CSV join column.")
        self.value_combo.setToolTip("Numeric CSV column used for the choropleth colors.")
        self.flag_combo.setToolTip("Optional CSV column whose nonzero or yes-like values get a blue outline.")
        self.outline_mode_combo.setToolTip("Auto draws outlines from other polygon shapefiles in the map data directory.")
        self.outline_layers_edit.setToolTip("Custom outline shapefiles separated by semicolons.")
        self.split_method_combo.setToolTip("How numeric values are divided into color classes.")
        self.class_count_spin.setToolTip("Number of color classes for fixed, equal interval, or quantile splits.")
        self.minimum_spin.setToolTip("Lower bound for the fixed range split.")
        self.maximum_spin.setToolTip("Upper bound for the fixed range split.")
        self.custom_breaks_edit.setToolTip("Class boundaries separated by commas, semicolons, or spaces.")
        self.ramp_mode_combo.setToolTip("Use the built-in palette or interpolate a custom three-color gradient.")
        self.low_color_edit.setToolTip("Color for the lowest values when using a custom gradient.")
        self.mid_color_edit.setToolTip("Color for the middle values when using a custom gradient.")
        self.high_color_edit.setToolTip("Color for the highest values when using a custom gradient.")
        self.reverse_colors_check.setToolTip("Invert the final color order.")

    def _connect_signals(self) -> None:
        """Connect widget changes after initial population."""
        self.csv_edit.textChanged.connect(self._update_output_default)
        self.csv_edit.textChanged.connect(self._populate_csv_columns)
        self.map_data_edit.textChanged.connect(self._populate_map_layers)
        self.map_data_edit.textChanged.connect(self._populate_map_columns)
        self.map_layer_combo.currentIndexChanged.connect(self._populate_map_columns)
        self.outline_mode_combo.currentIndexChanged.connect(self._update_option_states)
        self.split_method_combo.currentIndexChanged.connect(self._update_option_states)
        self.ramp_mode_combo.currentIndexChanged.connect(self._update_option_states)

    def _set_defaults(self) -> None:
        """Pick useful default paths from settings and project context."""
        roots = [Path(__file__).resolve().parents[1]]
        project_home = QgsProject.instance().homePath()
        if project_home:
            roots.append(Path(project_home))
        roots.append(Path.cwd())

        csv_default = self.settings.value(f"{SETTINGS_PREFIX}/csv", "", type=str)
        map_data_default = self.settings.value(f"{SETTINGS_PREFIX}/map_data", "", type=str)
        output_default = self.settings.value(f"{SETTINGS_PREFIX}/output", "", type=str)

        if not csv_default:
            csv_default = self._find_recent_csv(roots)
        if not map_data_default:
            map_data_default = self._find_map_data_dir(roots)
        if not output_default and csv_default:
            output_default = str(Path(csv_default).with_name(f"Mapa_{Path(csv_default).stem}.png"))

        self.csv_edit.setText(csv_default)
        self.map_data_edit.setText(map_data_default)
        self.output_edit.setText(output_default)

    def _find_recent_csv(self, roots: list[Path]) -> str:
        """Find the newest CSV in likely project locations."""
        candidates = []
        for root in roots:
            if root.exists():
                candidates.extend(root.glob("*.csv"))
        candidates = sorted(candidates, key=lambda path: path.stat().st_mtime, reverse=True)
        return str(candidates[0]) if candidates else ""

    def _find_map_data_dir(self, roots: list[Path]) -> str:
        """Find the first nearby directory containing shapefiles."""
        for root in roots:
            if not root.exists():
                continue
            if self._has_shapefile(root):
                return str(root)
            for child in sorted((path for path in root.iterdir() if path.is_dir()), key=lambda path: path.name.lower()):
                if self._has_shapefile(child):
                    return str(child)
        return ""

    def _has_shapefile(self, path: Path) -> bool:
        """Return whether a directory contains any shapefile below it."""
        return any(path.rglob("*.shp"))

    def _browse_csv(self) -> None:
        """Prompt for a CSV input file."""
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Select CSV input",
            str(Path(self.csv_edit.text()).parent) if self.csv_edit.text() else "",
            "CSV files (*.csv);;All files (*.*)",
        )
        if path:
            self.csv_edit.setText(path)

    def _browse_map_data(self) -> None:
        """Prompt for the map data directory."""
        path = QFileDialog.getExistingDirectory(
            self,
            "Select map data directory",
            self.map_data_edit.text(),
        )
        if path:
            self.map_data_edit.setText(path)

    def _browse_output(self) -> None:
        """Prompt for the PNG output path."""
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Save PNG map",
            self.output_edit.text(),
            "PNG image (*.png)",
        )
        if path:
            self.output_edit.setText(path)
            self._auto_output_value = ""

    def _browse_outlines(self) -> None:
        """Prompt for custom outline shapefiles."""
        map_data_dir = Path(self.map_data_edit.text().strip())
        start = str(map_data_dir) if map_data_dir.exists() else ""
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "Select outline layers",
            start,
            "Shapefiles (*.shp);;All files (*.*)",
        )
        if paths:
            self._set_combo_by_data(self.outline_mode_combo, OUTLINE_CUSTOM)
            self.outline_layers_edit.setText(self._format_layer_paths(paths))

    def _browse_color(self, edit: QLineEdit) -> None:
        """Prompt for a color and write it as hex."""
        color = QColorDialog.getColor(QColor(edit.text()), self, "Select gradient color")
        if color.isValid():
            edit.setText(color.name())

    def _populate_csv_columns(self) -> None:
        """Load CSV headers into column selectors."""
        csv_path = self.csv_edit.text().strip()
        try:
            columns = list_csv_columns(csv_path) if csv_path and Path(csv_path).exists() else []
        except (OSError, UnicodeDecodeError):
            columns = []

        saved_join = self.settings.value(f"{SETTINGS_PREFIX}/csv_join_column", "", type=str)
        saved_value = self.settings.value(f"{SETTINGS_PREFIX}/value_column", "", type=str)
        saved_flag = self.settings.value(f"{SETTINGS_PREFIX}/flag_column", FLAG_AUTO, type=str)

        self._populate_required_column_combo(self.csv_join_combo, columns, saved_join, KEY_ALIASES)
        self._populate_required_column_combo(self.value_combo, columns, saved_value, VALUE_ALIASES)
        self._populate_flag_combo(columns, saved_flag)

    def _populate_map_layers(self) -> None:
        """Load polygon shapefiles into the map-layer selector."""
        current = self.map_layer_combo.currentData()
        saved_layer = self.settings.value(f"{SETTINGS_PREFIX}/map_layer", "", type=str)
        wanted = current or saved_layer or ""
        layers = self._list_polygon_layers()

        self.map_layer_combo.blockSignals(True)
        self.map_layer_combo.clear()
        self.map_layer_combo.addItem("Auto-pick polygon layer", "")
        for layer_path in layers:
            self.map_layer_combo.addItem(layer_path, layer_path)
        self._set_combo_by_data(self.map_layer_combo, wanted)
        self.map_layer_combo.blockSignals(False)

    def _populate_map_columns(self) -> None:
        """Load selected map fields into the map join selector."""
        saved_map_join = self.settings.value(f"{SETTINGS_PREFIX}/map_join_column", "", type=str)
        columns = []
        path = self._selected_map_layer_path()
        if path and path.exists():
            layer = QgsVectorLayer(str(path), path.stem, "ogr")
            if layer.isValid():
                columns = [field.name() for field in layer.fields()]

        self._populate_required_column_combo(
            self.map_join_combo,
            columns,
            saved_map_join,
            KEY_ALIASES,
        )

    def _populate_required_column_combo(
        self,
        combo: QComboBox,
        columns: list[str],
        preferred: str,
        aliases: tuple[str, ...],
    ) -> None:
        """Populate a required column selector."""
        current = combo.currentText()
        wanted = preferred or current
        combo.blockSignals(True)
        combo.clear()
        for column in columns:
            combo.addItem(column)
        selected = self._choose_column(columns, wanted, aliases)
        if selected:
            combo.setCurrentText(selected)
        combo.blockSignals(False)

    def _populate_flag_combo(self, columns: list[str], preferred: str) -> None:
        """Populate the optional highlight column selector."""
        combo = self.flag_combo
        current_data = combo.currentData()
        wanted = preferred or current_data or FLAG_AUTO
        combo.blockSignals(True)
        combo.clear()
        combo.addItem("Auto-detect flag column", FLAG_AUTO)
        combo.addItem("No highlight outlines", FLAG_NONE)
        for column in columns:
            combo.addItem(column, column)

        selected_data = wanted
        if selected_data not in {FLAG_AUTO, FLAG_NONE}:
            selected_data = self._choose_column(columns, str(selected_data), FLAG_ALIASES) or FLAG_AUTO
        self._set_combo_by_data(combo, selected_data)
        combo.blockSignals(False)

    def _choose_column(self, columns: list[str], preferred: str, aliases: tuple[str, ...]) -> str:
        """Choose a preferred, aliased, or first available column."""
        if preferred in columns:
            return preferred
        try:
            return find_column(columns, aliases, "column")
        except ValueError:
            return columns[0] if columns else ""

    def _list_polygon_layers(self) -> list[str]:
        """List polygon shapefiles relative to the selected map data directory."""
        map_data_dir = Path(self.map_data_edit.text().strip())
        if not map_data_dir.exists():
            return []

        layers = []
        for path in sorted(map_data_dir.rglob("*.shp")):
            layer = QgsVectorLayer(str(path), path.stem, "ogr")
            if not layer.isValid():
                continue
            if QgsWkbTypes.geometryType(layer.wkbType()) != QgsWkbTypes.PolygonGeometry:
                continue
            layers.append(self._format_layer_path(path))
        return layers

    def _selected_map_layer_path(self) -> Path | None:
        """Return the selected or auto-detected map polygon layer path."""
        map_data_dir = Path(self.map_data_edit.text().strip())
        if not map_data_dir.exists():
            return None

        selected = self.map_layer_combo.currentData()
        if selected:
            return self._resolve_layer_path(str(selected))

        candidates = []
        for layer_path in self._list_polygon_layers():
            path = self._resolve_layer_path(layer_path)
            layer = QgsVectorLayer(str(path), path.stem, "ogr")
            if layer.isValid():
                candidates.append((layer.featureCount(), path))
        if not candidates:
            return None
        return max(candidates, key=lambda item: item[0])[1]

    def _resolve_layer_path(self, value: str) -> Path:
        """Resolve an absolute or map-data-relative layer path."""
        path = Path(value)
        if path.is_absolute():
            return path
        return Path(self.map_data_edit.text().strip()) / path

    def _format_layer_path(self, path: Path) -> str:
        """Format a path relative to the map data directory when possible."""
        map_data_dir = Path(self.map_data_edit.text().strip())
        try:
            return str(path.relative_to(map_data_dir))
        except ValueError:
            return str(path)

    def _format_layer_paths(self, paths: list[str]) -> str:
        """Format multiple layer paths for the custom outline field."""
        return "; ".join(self._format_layer_path(Path(path)) for path in paths)

    def _set_combo_by_data(self, combo: QComboBox, data: str) -> None:
        """Select a combo item by its stored data value."""
        for index in range(combo.count()):
            if combo.itemData(index) == data:
                combo.setCurrentIndex(index)
                return

    def _update_output_default(self) -> None:
        """Update the output path while it still follows the default."""
        output = self.output_edit.text().strip()
        csv_path = self.csv_edit.text().strip()
        if not csv_path:
            return
        if output and output != self._auto_output_value:
            return
        default_output = str(Path(csv_path).with_name(f"Mapa_{Path(csv_path).stem}.png"))
        self._auto_output_value = default_output
        self.output_edit.setText(default_output)

    def _update_option_states(self) -> None:
        """Enable only controls relevant to the selected advanced modes."""
        outline_mode = self.outline_mode_combo.currentData()
        custom_outlines = outline_mode == OUTLINE_CUSTOM
        self.outline_layers_edit.setEnabled(custom_outlines)
        self.outline_browse_button.setEnabled(custom_outlines)

        split_method = self.split_method_combo.currentData()
        self.class_count_spin.setEnabled(split_method != SPLIT_CUSTOM)
        self.minimum_spin.setEnabled(split_method == SPLIT_FIXED)
        self.maximum_spin.setEnabled(split_method == SPLIT_FIXED)
        self.custom_breaks_edit.setEnabled(split_method == SPLIT_CUSTOM)

        custom_colors = self.ramp_mode_combo.currentData() == RAMP_CUSTOM
        for widget in (self.low_color_edit, self.mid_color_edit, self.high_color_edit, *self.color_buttons):
            widget.setEnabled(custom_colors)

    def accept(self) -> None:
        """Validate inputs, run the builder, and show the result."""
        csv_path = self.csv_edit.text().strip()
        map_data_dir = self.map_data_edit.text().strip()
        output_path = self.output_edit.text().strip()

        if not csv_path or not map_data_dir:
            QMessageBox.warning(self, "Missing input", "Select both the CSV file and map data directory.")
            return

        self.settings.setValue(f"{SETTINGS_PREFIX}/csv", csv_path)
        self.settings.setValue(f"{SETTINGS_PREFIX}/map_data", map_data_dir)
        self.settings.setValue(f"{SETTINGS_PREFIX}/output", output_path)
        self._save_advanced_settings()

        try:
            result = ChoroplethMapBuilder(self.iface).build(
                csv_path=csv_path,
                map_data_dir=map_data_dir,
                output_path=output_path or None,
                add_to_project=self.add_layers_check.isChecked(),
                options=self._build_options(),
            )
        except (OSError, ValueError, MapBuildError) as exc:
            QMessageBox.critical(self, "Map creation failed", str(exc))
            return

        message = f"Matched {result.matched_features} map features from {result.csv_records} CSV records."
        message += f"\nMap layer: {result.map_layer_name}."
        message += f"\nHighlight outlines: {result.flagged_features}."
        if result.outline_layer_count:
            message += f"\nOutline layers: {result.outline_layer_count}."
        if result.unmatched_csv_records:
            message += f"\nUnmatched CSV records: {result.unmatched_csv_records}."
        if result.missing_features:
            message += f"\nMap features without CSV value: {result.missing_features}."
        if result.output_path:
            message += f"\nExported PNG: {result.output_path}"

        QMessageBox.information(self, "Map created", message)
        super().accept()

    def _build_options(self) -> MapBuildOptions:
        """Convert dialog values to builder options."""
        flag_data = self.flag_combo.currentData()
        if flag_data == FLAG_AUTO:
            flag_column = None
        elif flag_data == FLAG_NONE:
            flag_column = ""
        else:
            flag_column = self.flag_combo.currentText()

        return MapBuildOptions(
            csv_join_column=self.csv_join_combo.currentText() or None,
            map_layer_path=self.map_layer_combo.currentData() or None,
            map_join_column=self.map_join_combo.currentText() or None,
            value_column=self.value_combo.currentText() or None,
            flag_column=flag_column,
            outline_layer_paths=self._selected_outline_paths(),
            split_method=self.split_method_combo.currentData() or SPLIT_FIXED,
            class_count=self.class_count_spin.value(),
            minimum=self.minimum_spin.value(),
            maximum=self.maximum_spin.value(),
            custom_breaks=self.custom_breaks_edit.text().strip(),
            ramp_mode=self.ramp_mode_combo.currentData() or RAMP_DEFAULT,
            low_color=self.low_color_edit.text().strip(),
            mid_color=self.mid_color_edit.text().strip(),
            high_color=self.high_color_edit.text().strip(),
            reverse_colors=self.reverse_colors_check.isChecked(),
        )

    def _selected_outline_paths(self) -> tuple[str, ...] | None:
        """Return outline-layer choices for the builder."""
        mode = self.outline_mode_combo.currentData()
        if mode == OUTLINE_AUTO:
            return None
        if mode == OUTLINE_NONE:
            return ()
        return tuple(part.strip() for part in self.outline_layers_edit.text().split(";") if part.strip())

    def _save_advanced_settings(self) -> None:
        """Persist advanced option values for the next run."""
        self.settings.setValue(f"{SETTINGS_PREFIX}/csv_join_column", self.csv_join_combo.currentText())
        self.settings.setValue(f"{SETTINGS_PREFIX}/map_layer", self.map_layer_combo.currentData() or "")
        self.settings.setValue(f"{SETTINGS_PREFIX}/map_join_column", self.map_join_combo.currentText())
        self.settings.setValue(f"{SETTINGS_PREFIX}/value_column", self.value_combo.currentText())
        self.settings.setValue(f"{SETTINGS_PREFIX}/flag_column", self.flag_combo.currentData())
        self.settings.setValue(f"{SETTINGS_PREFIX}/outline_mode", self.outline_mode_combo.currentData())
        self.settings.setValue(f"{SETTINGS_PREFIX}/outline_layers", self.outline_layers_edit.text())
        self.settings.setValue(f"{SETTINGS_PREFIX}/split_method", self.split_method_combo.currentData())
        self.settings.setValue(f"{SETTINGS_PREFIX}/class_count", self.class_count_spin.value())
        self.settings.setValue(f"{SETTINGS_PREFIX}/minimum", self.minimum_spin.value())
        self.settings.setValue(f"{SETTINGS_PREFIX}/maximum", self.maximum_spin.value())
        self.settings.setValue(f"{SETTINGS_PREFIX}/custom_breaks", self.custom_breaks_edit.text())
        self.settings.setValue(f"{SETTINGS_PREFIX}/ramp_mode", self.ramp_mode_combo.currentData())
        self.settings.setValue(f"{SETTINGS_PREFIX}/low_color", self.low_color_edit.text())
        self.settings.setValue(f"{SETTINGS_PREFIX}/mid_color", self.mid_color_edit.text())
        self.settings.setValue(f"{SETTINGS_PREFIX}/high_color", self.high_color_edit.text())
        self.settings.setValue(f"{SETTINGS_PREFIX}/reverse_colors", self.reverse_colors_check.isChecked())
