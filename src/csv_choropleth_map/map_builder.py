"""QGIS layer styling, joining, and PNG layout export."""

from dataclasses import dataclass
from pathlib import Path

from qgis.core import (
    QgsFeature,
    QgsField,
    QgsFillSymbol,
    QgsGraduatedSymbolRenderer,
    QgsLayoutExporter,
    QgsLayoutItemLabel,
    QgsLayoutItemMap,
    QgsLayoutItemPage,
    QgsLayoutItemScaleBar,
    QgsLayoutItemShape,
    QgsLayoutPoint,
    QgsLayoutSize,
    QgsPrintLayout,
    QgsProject,
    QgsRectangle,
    QgsRendererRange,
    QgsSingleSymbolRenderer,
    QgsUnitTypes,
    QgsVectorLayer,
    QgsWkbTypes,
)
from qgis.PyQt.QtCore import QVariant
from qgis.PyQt.QtGui import QFont

from csv_choropleth_map.classification import make_value_ranges
from csv_choropleth_map.csv_tools import KEY_ALIASES, CsvReadResult, normalize_key, read_value_csv
from csv_choropleth_map.options import MapBuildOptions, ValueRange

VALUE_FIELD = "CSV_VALUE"
FLAG_FIELD = "CSV_FLAG"


@dataclass(frozen=True)
class MapBuildResult:
    """Summary of one map build run."""

    csv_rows: int
    csv_records: int
    matched_features: int
    flagged_features: int
    missing_features: int
    unmatched_csv_records: int
    map_layer_name: str
    outline_layer_count: int
    output_path: Path | None


@dataclass(frozen=True)
class LayerCandidate:
    """A polygon shapefile that can be used by the map builder."""

    path: Path
    feature_count: int


class MapBuildError(RuntimeError):
    """Raised when QGIS map generation cannot continue."""

    pass


class ChoroplethMapBuilder:
    """Create styled QGIS layers and export the final map."""

    def __init__(self, iface=None, project: QgsProject | None = None):
        """Use the active QGIS project unless one is supplied."""
        self.iface = iface
        self.project = project or QgsProject.instance()

    def build(
        self,
        csv_path: str | Path,
        map_data_dir: str | Path,
        output_path: str | Path | None = None,
        add_to_project: bool = True,
        options: MapBuildOptions | None = None,
    ) -> MapBuildResult:
        """Build layers from CSV and polygon map data, optionally exporting PNG."""
        options = options or MapBuildOptions()
        csv_path = Path(csv_path)
        map_data_dir = Path(map_data_dir)
        output = Path(output_path) if output_path else None
        if output and output.suffix.lower() != ".png":
            output = output.with_suffix(".png")

        csv_result = read_value_csv(
            csv_path,
            key_column=options.csv_join_column,
            value_column=options.value_column,
            flag_column=options.flag_column,
        )
        value_ranges = make_value_ranges((record.value for record in csv_result.records.values()), options)
        map_source, map_path = self._load_map_layer(map_data_dir, options.map_layer_path)
        outline_layers = self._load_outline_layers(map_data_dir, map_path, options.outline_layer_paths)
        map_join_column = self._resolve_map_join_column(
            map_source,
            options.map_join_column,
            csv_result.key_column,
        )

        value_layer, matched, missing, unmatched = self._make_value_layer(
            map_source,
            csv_result,
            f"CSV values - {csv_path.stem}",
            map_join_column,
        )
        flag_layer = self._make_flag_layer(value_layer, f"Highlighted features - {csv_path.stem}")
        flagged_features = flag_layer.featureCount()

        self._style_value_layer(value_layer, value_ranges)
        self._style_flag_layer(flag_layer)
        for index, outline_layer in enumerate(outline_layers):
            self._style_outline_layer(outline_layer, self._outline_width(index, len(outline_layers)))

        if add_to_project:
            self._add_layers_to_project(
                csv_path.stem,
                value_layer,
                flag_layer,
                outline_layers,
            )
            if self.iface:
                self.iface.mapCanvas().setExtent(value_layer.extent())
                self.iface.mapCanvas().refresh()

        if output:
            output.parent.mkdir(parents=True, exist_ok=True)
            self._export_layout(
                output,
                csv_path.stem,
                value_layer.extent(),
                [*reversed(outline_layers), flag_layer, value_layer],
                value_ranges,
            )

        return MapBuildResult(
            csv_rows=csv_result.row_count,
            csv_records=len(csv_result.records),
            matched_features=matched,
            flagged_features=flagged_features,
            missing_features=missing,
            unmatched_csv_records=unmatched,
            map_layer_name=map_path.name,
            outline_layer_count=len(outline_layers),
            output_path=output,
        )

    def _load_map_layer(
        self,
        map_data_dir: Path,
        requested_path: str | None,
    ) -> tuple[QgsVectorLayer, Path]:
        """Load the requested polygon layer or auto-pick the largest one."""
        if requested_path:
            path = self._resolve_data_path(map_data_dir, requested_path)
            return self._load_vector(path, path.stem), path

        candidates = self._polygon_candidates(map_data_dir)
        if not candidates:
            raise MapBuildError(f"No polygon shapefiles were found in {map_data_dir}.")

        candidate = max(candidates, key=lambda item: item.feature_count)
        return self._load_vector(candidate.path, candidate.path.stem), candidate.path

    def _load_outline_layers(
        self,
        map_data_dir: Path,
        map_layer_path: Path,
        requested_paths: tuple[str, ...] | None,
    ) -> list[QgsVectorLayer]:
        """Load optional outline layers."""
        if requested_paths == ():
            return []

        if requested_paths is not None:
            paths = [self._resolve_data_path(map_data_dir, path) for path in requested_paths]
        else:
            map_path = self._normalized_path(map_layer_path)
            paths = [
                candidate.path
                for candidate in sorted(
                    self._polygon_candidates(map_data_dir),
                    key=lambda item: item.feature_count,
                    reverse=True,
                )
                if self._normalized_path(candidate.path) != map_path
            ]

        layers = []
        seen_paths = set()
        for path in paths:
            normalized_path = self._normalized_path(path)
            if normalized_path == self._normalized_path(map_layer_path) or normalized_path in seen_paths:
                continue
            seen_paths.add(normalized_path)
            layers.append(self._load_vector(path, f"Outline - {path.stem}"))
        return layers

    def _load_vector(self, path: Path, name: str) -> QgsVectorLayer:
        """Load a required vector layer with a fallback CRS."""
        if not path.exists():
            raise MapBuildError(f"Required map layer is missing: {path}")
        layer = QgsVectorLayer(str(path), name, "ogr")
        if not layer.isValid():
            raise MapBuildError(f"QGIS could not load map layer: {path}")
        if QgsWkbTypes.geometryType(layer.wkbType()) != QgsWkbTypes.PolygonGeometry:
            raise MapBuildError(f"Map layer must contain polygon geometry: {path}")
        return layer

    def _polygon_candidates(self, map_data_dir: Path) -> list[LayerCandidate]:
        """Find polygon shapefiles under a map data directory."""
        if not map_data_dir.exists():
            raise MapBuildError(f"Map data directory does not exist: {map_data_dir}")

        candidates = []
        for path in sorted(map_data_dir.rglob("*.shp")):
            layer = QgsVectorLayer(str(path), path.stem, "ogr")
            if not layer.isValid():
                continue
            if QgsWkbTypes.geometryType(layer.wkbType()) != QgsWkbTypes.PolygonGeometry:
                continue
            candidates.append(LayerCandidate(path=path, feature_count=max(layer.featureCount(), 0)))
        return candidates

    def _make_value_layer(
        self,
        source: QgsVectorLayer,
        csv_result: CsvReadResult,
        name: str,
        map_join_column: str,
    ) -> tuple[QgsVectorLayer, int, int, int]:
        """Copy map polygons into memory and attach CSV fields."""
        key_field = self._find_layer_field(source, map_join_column)
        geometry_name = self._memory_geometry_name(source)
        layer = QgsVectorLayer(self._memory_layer_uri(geometry_name, source), name, "memory")
        provider = layer.dataProvider()

        fields = [field for field in source.fields()]
        fields.append(QgsField(VALUE_FIELD, QVariant.Double, "double", 12, 6))
        fields.append(QgsField(FLAG_FIELD, QVariant.Int))
        provider.addAttributes(fields)
        layer.updateFields()

        matched = 0
        missing = 0
        seen_keys = set()
        new_features = []

        for source_feature in source.getFeatures():
            key = normalize_key(source_feature[key_field])
            seen_keys.add(key)
            record = csv_result.records.get(key)
            if record:
                matched += 1
                value = record.value
                flag = record.flag
            else:
                missing += 1
                value = None
                flag = 0

            feature = QgsFeature(layer.fields())
            feature.setGeometry(source_feature.geometry())
            feature.setAttributes(source_feature.attributes() + [value, flag])
            new_features.append(feature)

        provider.addFeatures(new_features)
        layer.updateExtents()
        unmatched = len(set(csv_result.records) - seen_keys)
        return layer, matched, missing, unmatched

    def _make_flag_layer(self, source: QgsVectorLayer, name: str) -> QgsVectorLayer:
        """Create a memory layer containing only flagged polygons."""
        geometry_name = self._memory_geometry_name(source)
        layer = QgsVectorLayer(self._memory_layer_uri(geometry_name, source), name, "memory")
        provider = layer.dataProvider()
        provider.addAttributes([field for field in source.fields()])
        layer.updateFields()

        features = []
        for source_feature in source.getFeatures():
            if int(source_feature[FLAG_FIELD] or 0) != 1:
                continue
            feature = QgsFeature(layer.fields())
            feature.setGeometry(source_feature.geometry())
            feature.setAttributes(source_feature.attributes())
            features.append(feature)

        provider.addFeatures(features)
        layer.updateExtents()
        return layer

    def _style_value_layer(self, layer: QgsVectorLayer, value_ranges: list[ValueRange]) -> None:
        """Apply graduated fill colors."""
        ranges = []
        for value_range in value_ranges:
            symbol = QgsFillSymbol.createSimple(
                {
                    "color": value_range.color,
                    "outline_color": "#6f806f",
                    "outline_width": "0.08",
                }
            )
            ranges.append(QgsRendererRange(value_range.lower, value_range.upper, symbol, value_range.label))

        renderer = QgsGraduatedSymbolRenderer(VALUE_FIELD, ranges)
        renderer.setMode(QgsGraduatedSymbolRenderer.Custom)
        layer.setRenderer(renderer)
        layer.triggerRepaint()

    def _style_flag_layer(self, layer: QgsVectorLayer) -> None:
        """Apply blue outline styling for flagged polygons."""
        symbol = QgsFillSymbol.createSimple(
            {
                "color": "0,0,0,0",
                "style": "solid",
                "outline_color": "#1d3bff",
                "outline_width": "0.55",
            }
        )
        layer.setRenderer(QgsSingleSymbolRenderer(symbol))
        layer.triggerRepaint()

    def _style_outline_layer(self, layer: QgsVectorLayer, width: float) -> None:
        """Apply transparent fill and black outline styling."""
        symbol = QgsFillSymbol.createSimple(
            {
                "color": "0,0,0,0",
                "style": "solid",
                "outline_color": "#000000",
                "outline_width": str(width),
            }
        )
        layer.setRenderer(QgsSingleSymbolRenderer(symbol))
        layer.triggerRepaint()

    def _add_layers_to_project(
        self,
        stem: str,
        value_layer: QgsVectorLayer,
        flag_layer: QgsVectorLayer,
        outline_layers: list[QgsVectorLayer],
    ) -> None:
        """Add generated layers as a grouped set in QGIS."""
        root = self.project.layerTreeRoot()
        group = root.insertGroup(0, f"CSV map - {stem}")

        self.project.addMapLayer(value_layer, False)
        group.addLayer(value_layer)
        for layer in (flag_layer, *outline_layers):
            self.project.addMapLayer(layer, False)
            group.insertLayer(0, layer)

    def _export_layout(
        self,
        output_path: Path,
        stem: str,
        map_extent: QgsRectangle,
        layers_top_to_bottom: list[QgsVectorLayer],
        value_ranges: list[ValueRange],
    ) -> None:
        """Create an A4 landscape layout and export it as PNG."""
        layout_name = f"CSV map - {stem}"
        manager = self.project.layoutManager()
        old_layout = manager.layoutByName(layout_name)
        if old_layout:
            manager.removeLayout(old_layout)

        layout = QgsPrintLayout(self.project)
        layout.initializeDefaults()
        layout.setName(layout_name)
        manager.addLayout(layout)

        page = layout.pageCollection().pages()[0]
        page.setPageSize("A4", QgsLayoutItemPage.Orientation.Landscape)

        map_item = QgsLayoutItemMap(layout)
        map_item.attemptMove(QgsLayoutPoint(4, 35, QgsUnitTypes.LayoutMillimeters))
        map_item.attemptResize(QgsLayoutSize(289, 170, QgsUnitTypes.LayoutMillimeters))
        map_item.setExtent(self._fit_extent(map_extent, 289 / 170, 1.08))
        map_item.setLayers(layers_top_to_bottom)
        if hasattr(map_item, "setKeepLayerSet"):
            map_item.setKeepLayerSet(True)
        map_item.setFrameEnabled(False)
        layout.addLayoutItem(map_item)

        self._add_scale_bar(layout, map_item)
        self._add_manual_legends(layout, value_ranges)

        settings = QgsLayoutExporter.ImageExportSettings()
        settings.dpi = 300
        result = QgsLayoutExporter(layout).exportToImage(str(output_path), settings)
        if result != QgsLayoutExporter.Success:
            raise MapBuildError(f"QGIS failed to export the map to {output_path}")

    def _add_scale_bar(self, layout: QgsPrintLayout, map_item: QgsLayoutItemMap) -> None:
        """Add a kilometer scale bar to the layout."""
        scale_bar = QgsLayoutItemScaleBar(layout)
        scale_bar.setStyle("Single Box")
        scale_bar.setLinkedMap(map_item)
        scale_bar.setUnits(QgsUnitTypes.DistanceKilometers)
        scale_bar.setNumberOfSegments(5)
        scale_bar.setNumberOfSegmentsLeft(0)
        scale_bar.setUnitsPerSegment(20)
        scale_bar.setUnitLabel("km")
        scale_bar.setHeight(3)
        if hasattr(scale_bar, "setFont"):
            scale_bar.setFont(QFont("Arial", 11))
        layout.addLayoutItem(scale_bar)
        scale_bar.attemptMove(QgsLayoutPoint(17, 13, QgsUnitTypes.LayoutMillimeters))

    def _add_manual_legends(self, layout: QgsPrintLayout, value_ranges: list[ValueRange]) -> None:
        """Draw simple highlight and value legends."""
        self._add_label(layout, "Highlighted", 172, 12, 12, bold=True)
        self._add_rect(layout, 172, 22, 7, 5, "0,0,0,0", "#1d3bff", 0.55)
        self._add_label(layout, "Flagged features", 182, 21, 11)

        self._add_label(layout, "Value", 242, 12, 12, bold=True)
        y = 22
        step = 7.4 if len(value_ranges) <= 16 else 5.0
        rect_height = 5 if len(value_ranges) <= 16 else 3.6
        label_size = 10.5 if len(value_ranges) <= 16 else 8
        for value_range in value_ranges:
            self._add_rect(layout, 242, y, 7, rect_height, value_range.color, "#999999", 0.1)
            self._add_label(layout, value_range.label, 252, y - 1, label_size)
            y += step

    def _add_label(
        self,
        layout: QgsPrintLayout,
        text: str,
        x: float,
        y: float,
        size: float,
        bold: bool = False,
    ) -> QgsLayoutItemLabel:
        """Add a text label to the layout."""
        label = QgsLayoutItemLabel(layout)
        label.setText(text)
        font = QFont("Arial")
        font.setPointSizeF(float(size))
        font.setBold(bold)
        label.setFont(font)
        label.adjustSizeToText()
        layout.addLayoutItem(label)
        label.attemptMove(QgsLayoutPoint(x, y, QgsUnitTypes.LayoutMillimeters))
        return label

    def _add_rect(
        self,
        layout: QgsPrintLayout,
        x: float,
        y: float,
        width: float,
        height: float,
        fill: str,
        outline: str,
        outline_width: float,
    ) -> QgsLayoutItemShape:
        """Add a rectangle swatch to the layout."""
        shape = QgsLayoutItemShape(layout)
        shape.setShapeType(QgsLayoutItemShape.Shape.Rectangle)
        shape.setSymbol(
            QgsFillSymbol.createSimple(
                {
                    "color": fill,
                    "outline_color": outline,
                    "outline_width": str(outline_width),
                }
            )
        )
        layout.addLayoutItem(shape)
        shape.attemptMove(QgsLayoutPoint(x, y, QgsUnitTypes.LayoutMillimeters))
        shape.attemptResize(QgsLayoutSize(width, height, QgsUnitTypes.LayoutMillimeters))
        return shape

    def _resolve_map_join_column(
        self,
        layer: QgsVectorLayer,
        requested: str | None,
        csv_join_column: str,
    ) -> str:
        """Resolve the map-side join column."""
        if requested:
            return self._find_layer_field(layer, requested)

        csv_join_normalized = self._normalize_header(csv_join_column)
        for field in layer.fields():
            if self._normalize_header(field.name()) == csv_join_normalized:
                return field.name()

        aliases = {self._normalize_header(alias) for alias in KEY_ALIASES}
        for field in layer.fields():
            if self._normalize_header(field.name()) in aliases:
                return field.name()

        available = ", ".join(field.name() for field in layer.fields())
        raise MapBuildError(f"Map join column was not found. Available columns: {available}")

    def _resolve_data_path(self, map_data_dir: Path, value: str) -> Path:
        """Resolve an absolute or map-data-relative layer path."""
        path = Path(value)
        if path.is_absolute():
            return path
        return map_data_dir / path

    def _outline_width(self, index: int, count: int) -> float:
        """Use thicker outlines for upper outline layers."""
        if count <= 1:
            return 1.0
        return 0.65 + (0.45 * index / (count - 1))

    def _fit_extent(self, extent: QgsRectangle, target_aspect: float, padding: float) -> QgsRectangle:
        """Pad an extent to fit the map frame aspect ratio."""
        fitted = QgsRectangle(extent)
        current_aspect = fitted.width() / fitted.height()
        if current_aspect > target_aspect:
            new_height = fitted.width() / target_aspect
            delta = (new_height - fitted.height()) / 2
            fitted.setYMinimum(fitted.yMinimum() - delta)
            fitted.setYMaximum(fitted.yMaximum() + delta)
        else:
            new_width = fitted.height() * target_aspect
            delta = (new_width - fitted.width()) / 2
            fitted.setXMinimum(fitted.xMinimum() - delta)
            fitted.setXMaximum(fitted.xMaximum() + delta)
        fitted.scale(padding)
        return fitted

    def _memory_geometry_name(self, layer: QgsVectorLayer) -> str:
        """Return the memory-layer geometry name for a polygon layer."""
        wkb_type = layer.wkbType()
        if QgsWkbTypes.geometryType(wkb_type) != QgsWkbTypes.PolygonGeometry:
            raise MapBuildError("Only polygon map layers are supported.")
        return "MultiPolygon" if QgsWkbTypes.isMultiType(wkb_type) else "Polygon"

    def _memory_layer_uri(self, geometry_name: str, source: QgsVectorLayer) -> str:
        """Create a memory-layer URI that preserves source CRS when present."""
        if source.crs().isValid() and source.crs().authid():
            return f"{geometry_name}?crs={source.crs().authid()}"
        return geometry_name

    def _find_layer_field(self, layer: QgsVectorLayer, wanted: str) -> str:
        """Find a layer field by case-insensitive name."""
        wanted_lower = wanted.lower()
        for field in layer.fields():
            if field.name().lower() == wanted_lower:
                return field.name()
        raise MapBuildError(f"Layer {layer.name()} does not contain required field {wanted}.")

    def _normalized_path(self, path: Path) -> str:
        """Return a normalized path string for comparisons."""
        return str(path.resolve()).lower()

    def _normalize_header(self, value: object) -> str:
        """Normalize a column name for loose matching."""
        return " ".join(str(value).strip().lower().replace("_", " ").split())
