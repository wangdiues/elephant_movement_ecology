# Earth Engine Data Download Guide

This guide explains how to download all required environmental datasets using Google Earth Engine API.

## Prerequisites

### 1. Google Earth Engine Account

Earth Engine is **free for research and non-commercial use**.

1. Sign up at: https://earthengine.google.com/signup/
2. Wait for approval (usually 1-3 business days)
3. You'll receive an email confirming access

### 2. Install Dependencies

```bash
# From the project root — installs all dependencies including earthengine-api and geemap
pip install -e ".[dev]"
```

### 3. Authenticate Earth Engine (One-Time Setup)

```bash
# Run authentication command
earthengine authenticate
```

This will:
- Open a browser window
- Ask you to sign in with your Google account
- Provide an authorization code
- Copy the code back to the terminal

**For Python notebooks:**
```python
import ee
ee.Authenticate()
ee.Initialize()
```

## Available Datasets

| Dataset | Source | Resolution | Temporal | Description |
|---------|--------|------------|----------|-------------|
| **NDVI/EVI** | MODIS MOD13Q1 | 250m | 16-day | Vegetation greenness indices |
| **Elevation** | SRTM GL1 | 30m | Static | Digital elevation model |
| **Rainfall** | CHIRPS Daily | 5.5km | Daily | Precipitation estimates |
| **Temperature** | ERA5-Land | 11km | Daily | 2m air temperature |
| **Land Cover** | ESA WorldCover 2021 | 10m | Annual | 11-class land use/land cover |
| **Surface Water** | JRC GSW v1.4 | 30m | Long-term | Water occurrence & seasonality |
| **Human Modification** | CSP gHM | 1km | Static | Human footprint index |

## Usage Examples

### Download All Datasets

```bash
python 06_analysis\scripts\download_all_environmental_data.py --all
```

### Download Specific Datasets

```bash
# Only vegetation and elevation
python 06_analysis\scripts\download_all_environmental_data.py --datasets ndvi elevation

# Climate variables only
python 06_analysis\scripts\download_all_environmental_data.py --datasets rainfall temperature
```

### Custom Date Range

```bash
# Match your GPS collar data period
python 06_analysis\scripts\download_all_environmental_data.py --all --start-date 2020-01-01 --end-date 2024-12-31
```

### Export Monthly Time-Series

For temporal analysis (NDVI lags, seasonal rainfall, etc.):

```bash
python 06_analysis\scripts\download_all_environmental_data.py --all --monthly
```

This creates files like:
- `ndvi_evi_2020-01.tif`, `ndvi_evi_2020-02.tif`, etc.
- `rainfall_2020-01.tif`, `rainfall_2020-02.tif`, etc.
- `temperature_2020-01.tif`, `temperature_2020-02.tif`, etc.

### Overwrite Existing Files

```bash
python 06_analysis\scripts\download_all_environmental_data.py --all --overwrite
```

## Output Structure

```
02_data/raw_data/environmental_data/
├── vegetation/
│   ├── ndvi_evi_study_period.tif      # Study-period composite
│   ├── ndvi_evi_2020-01.tif           # Monthly (if --monthly)
│   └── ...
├── elevation/
│   └── srtm_dem_30m.tif               # Digital elevation model
├── climate/
│   ├── rainfall/
│   │   ├── rainfall_mean.tif          # Mean rainfall
│   │   ├── rainfall_total.tif         # Total rainfall
│   │   └── rainfall_2020-01.tif       # Monthly (if --monthly)
│   └── temperature/
│       ├── temperature_mean.tif       # Mean temperature
│       ├── temperature_min.tif        # Min temperature
│       ├── temperature_max.tif        # Max temperature
│       └── temperature_2020-01.tif    # Monthly (if --monthly)
├── lulc/
│   └── esa_worldcover_2021.tif        # Land use/land cover
├── hydrology/
│   ├── water_occurrence.tif           # Water presence %
│   └── water_seasonality.tif          # Seasonal variation
└── anthropogenic/
    └── human_modification.tif         # Human footprint index
```

## Common Issues

### Issue: "Earth Engine is not initialized"

**Solution:** Run authentication
```bash
earthengine authenticate
```

### Issue: "No imagery found for date range"

**Solutions:**
- Check your date range matches the dataset availability
- MODIS MOD13Q1: Available from 2000-02-18 to present
- CHIRPS: Available from 1981-01-01 to present
- ERA5-Land: Available from 1950-01-01 to present
- ESA WorldCover: Only 2020 and 2021 versions available

### Issue: Export timeout or slow downloads

**Solutions:**
- Reduce spatial resolution (increase scale parameter)
- Split into smaller date ranges
- Export to Google Drive instead (requires modifying the script)

### Issue: "Quota exceeded" or "Too many requests"

**Solutions:**
- Earth Engine has daily quotas (typically 10,000 pixels for exports)
- Wait and retry the next day
- Reduce export resolution or area

## Advanced: Export to Google Drive

For large datasets, export to Drive instead of direct download:

```python
# Modify the export_raster method to use batch task
task = ee.batch.Export.image.toDrive(
    image=image,
    description=description,
    folder='elephant_data',
    fileName=output_path.stem,
    scale=scale,
    region=self.region.getInfo()['coordinates'],
    fileFormat='GeoTIFF',
)
task.start()
```

Then monitor tasks:
```python
import ee
print(ee.batch.Task.list())
```

## Integration with Analysis Pipeline

After downloading, the rasters are picked up automatically by the pipeline:

```bash
# Run the full pipeline (step 02 extracts raster values at GPS fixes)
python run_pipeline.py

# Or run the extraction step directly
python run_pipeline.py --from 02
```

## Dataset Documentation

### MODIS NDVI/EVI (MOD13Q1)
- **Product**: https://lpdaac.usgs.gov/products/mod13q1v061/
- **Scale factor**: 0.0001 (multiply digital numbers to get actual values)
- **Quality**: Use `SummaryQA` band to filter poor-quality pixels

### CHIRPS Rainfall
- **Documentation**: http://chg.geog.ucsb.edu/data/chirps/
- **Units**: mm/day
- **Accuracy**: Better in tropics, validated against rain gauges

### ERA5-Land Temperature
- **Documentation**: https://confluence.ecmwf.int/display/CKB/ERA5-Land
- **Units**: Kelvin (script converts to Celsius)
- **Note**: Reanalysis product, not direct observations

### ESA WorldCover
- **Documentation**: https://esa-worldcover.org/
- **Classes**: 11 land cover types (Tree cover, Grassland, Cropland, Urban, etc.)
- **Accuracy**: ~75% global accuracy

### JRC Global Surface Water
- **Documentation**: https://global-surface-water.appspot.com/
- **Occurrence**: % of time water detected (1984-2021)
- **Threshold**: >20% = permanent water, <20% = seasonal

### Global Human Modification
- **Documentation**: https://nhnl.rcn.montana.edu/global-human-modification
- **Range**: 0-100 (0 = no modification, 100 = maximum)
- **Components**: Population, land use, transportation, etc.

## Support

- **Earth Engine Forum**: https://groups.google.com/g/google-earthengine-developers
- **Documentation**: https://developers.google.com/earth-engine
- **Python API**: https://developers.google.com/earth-engine/guides/python_install

## Citation

If using these datasets in publications:

```bibtex
@article{gorlicki2023gee,
  title={Google Earth Engine for environmental research},
  author={Gorelick, N. et al.},
  journal={Remote Sensing of Environment},
  year={2017}
}

# Plus individual dataset citations (see documentation links above)
```
