"""QGIS plugin entry module."""


def classFactory(iface):
    """Create the plugin instance for QGIS."""
    from csv_choropleth_map.plugin import CsvChoroplethMapPlugin

    return CsvChoroplethMapPlugin(iface)
