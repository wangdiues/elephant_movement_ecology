# Data Requirements

## Study Area

- **Species**: Asian elephant (*Elephas maximus*)
- **Country**: Bhutan (South-Central)
- **Bounding box**: 26.44–27.07°N, 89.75–91.15°E
- **Coordinate system**: WGS84 (EPSG:4326); analysis CRS: Bhutan National Grid (EPSG:5266)
- **Timezone**: Asia/Thimphu (UTC+6)

---

## 1. GPS Collar Data (Primary — already collected)

**Location**: `02_data/raw_data/raw_movement_data/collaring_data/Elephant_MEDATA/`

| File | Elephant ID | Notes |
|------|------------|-------|
| `GMC_01.csv` | GMC_01 | |
| `GMC_02.csv` | GMC_02 | |
| `GMC_03.csv` | GMC_03 | |
| `GMC_04.csv` | GMC_04 | |

**Column schema** (exact header from collar firmware):

```
TagId, Software Version, Timestamp, LogInterval, latitude, longitude,
altitude, speed, battery, temperature, lightIntensity, movement,
accelerometer, rssi, coverage, retries, deviceType, alarm
```

**Timestamp format**: `"2026/04/01 13:42:37 UTC"` — the pipeline strips the ` UTC`
suffix before parsing.

**Fix rate**: 10-minute intervals (configurable in `06_analysis/config.py` as `GPS_INTERVAL_MINUTES`).

---

## 2. Human-Elephant Conflict Data (included — synthetic)

**Location**: `02_data/raw_data/raw_movement_data/conflict/conflict_incidents.csv`

**Required columns**: `date, latitude, longitude, conflict_type, severity, district,
village, crop_damage_acres, injuries, fatalities, elephant_id_suspected, notes`

Replace with real Department of Forests and Park Services (DoFPS) data when available.

---

## 3. Environmental Covariates (download via Earth Engine)

Run option **2** in `run.bat` to download. All rasters are saved under
`02_data/raw_data/environmental_data/`.

| Layer | Source | Product | Resolution | Directory |
|-------|--------|---------|-----------|-----------|
| Elevation (DEM) | USGS / GEE | SRTM 30m | 30 m | `elevation/` |
| Slope | Derived | From SRTM | 30 m | auto-generated |
| Aspect | Derived | From SRTM | 30 m | auto-generated |
| Land cover | ESA / GEE | WorldCover 10m | 10 m | `lulc/` |
| NDVI / EVI | NASA / GEE | MODIS MOD13Q1 | 250 m, 16-day | `vegetation/` |
| Rainfall | UCSB / GEE | CHIRPS Daily | 0.05° | `climate/rainfall/` |
| Temperature | ECMWF / GEE | ERA5 Daily | 0.25° | `climate/temperature/` |
| Surface water | GEE | JRC GSW 1.4 | 30 m | `hydrology/` |
| Roads | OSM | OSM roads | vector | `infrastructure/` |
| Settlements | OSM / GHSL | OSM / GHSL | vector | `infrastructure/` |
| Human footprint | SEDAC | HFP v4 | ~1 km | `anthropogenic/` |

---

## 4. Study Area Boundary (optional, enhances maps)

**Location**: `02_data/raw_data/study_area/Area.kml`

If this file is present, the pipeline will use it for clipping rasters and
producing map backgrounds.

---

## Download Priority

| Priority | Layer | Required for |
|----------|-------|-------------|
| High | DEM (elevation) | Movement analysis, RSF |
| High | Land cover | RSF, connectivity |
| High | Roads / settlements | Conflict prediction, RSF |
| Medium | NDVI | Habitat selection, phenology |
| Medium | Rainfall | Seasonal analysis, climate adaptation |
| Medium | Temperature | Climate adaptation |
| Medium | Surface water | RSF, corridor analysis |
| Low | Human footprint | HEC risk surface |
| Low | Protected area boundaries | Connectivity analysis |

---

## System Requirements

| Resource | Minimum | Recommended |
|---------|---------|-------------|
| RAM | 8 GB | 16 GB |
| Disk | 10 GB free | 50 GB free |
| Python | 3.10+ | 3.11 |
| Google Earth Engine account | Required for download step | |

---

## Synthetic Data (for testing without real collars)

Generate test CSVs matching the exact `Elephant_MEDATA` schema:

```bash
python 06_analysis/scripts/create_synthetic_bhutan_gps_data.py
```

This creates 4 CSVs (GMC_01–04) with 500 correlated-random-walk fixes each,
saved into `02_data/raw_data/raw_movement_data/collaring_data/Elephant_MEDATA/`.
