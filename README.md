# This is fully AI-generated. I claim no credit or rights to it, as it was never mine to begin with.

# CSV Choropleth Map Builder

## What It Does

The plugin builds a choropleth map by joining a CSV table to polygon shapefiles.

The simple workflow needs only:

- a CSV file with a join column and a numeric value column
- a directory containing polygon shapefiles
- an optional PNG output path

By default the plugin auto-detects the CSV columns, chooses the polygon layer with the most features, uses other polygon shapefiles as outline layers, and applies the built-in red-yellow-green value palette.

Advanced options can override the CSV join column, map polygon layer, map join column, value column, highlight flag column, outline layers, class split method, class count, fixed/custom breaks, and colors.

## Layout

- `src/csv_choropleth_map/`: Python source only.
- `qgis/metadata.txt`: QGIS plugin manifest copied into the installed plugin folder.
- `qgis/icon.svg`: QGIS plugin icon copied into the installed plugin folder.
- `tests/`: pure Python tests.
- Local CSV files, map data directories, and generated map images are ignored by `.gitignore` and are not copied into the plugin package.

The installable QGIS plugin bundle should contain only:

- Python files from `src/csv_choropleth_map/`
- `metadata.txt` from `qgis/`
- `icon.svg` from `qgis/`

Copy the plugin source into (\*.py, metadata.txt, icon.svg):

`%APPDATA%\QGIS\QGIS4\profiles\default\python\plugins\csv_choropleth_map`

Restart QGIS and enable **CSV Choropleth Map Builder** in **Plugins > Manage and Install Plugins > Installed**.
