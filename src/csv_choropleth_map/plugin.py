"""QGIS plugin registration and lifecycle hooks."""

from pathlib import Path

from qgis.PyQt.QtGui import QAction, QIcon

from csv_choropleth_map.dialog import CsvChoroplethMapDialog


class CsvChoroplethMapPlugin:
    """Register the CSV choropleth map action in the QGIS UI."""

    def __init__(self, iface):
        """Store the QGIS interface and plugin paths."""
        self.iface = iface
        self.plugin_dir = Path(__file__).resolve().parent
        self.action = None

    def initGui(self):
        """Add the plugin menu item and toolbar icon."""
        icon = QIcon(str(self.plugin_dir / "icon.svg"))
        self.action = QAction(icon, "CSV Choropleth Map Builder", self.iface.mainWindow())
        self.action.triggered.connect(self.run)
        self.iface.addPluginToMenu("CSV Choropleth Map Builder", self.action)
        self.iface.addToolBarIcon(self.action)

    def unload(self):
        """Remove plugin actions from the QGIS UI."""
        if self.action:
            self.iface.removePluginMenu("CSV Choropleth Map Builder", self.action)
            self.iface.removeToolBarIcon(self.action)
            self.action = None

    def run(self):
        """Open the map creation dialog."""
        dialog = CsvChoroplethMapDialog(self.iface)
        dialog.exec()
