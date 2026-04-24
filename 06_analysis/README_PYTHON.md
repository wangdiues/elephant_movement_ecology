# Elephant Movement Ecology Analysis - Python Implementation

## Quick Start

From the repository root:

```bash
python -m venv venv
venv\Scripts\activate
python -m pip install --upgrade pip
python -m pip install -r 06_analysis/requirements.txt
python run_pipeline.py
```

On Windows you can also use:

```bat
00_run_analysis_pipeline_python.bat
```

## Download Real Environmental Data

The repository now includes a real downloader for the environmental layers that
were previously missing or represented only by test rasters.

Install the optional downloader dependencies:

```bash
python -m pip install -r 06_analysis/requirements-download.txt
```

Authenticate Earth Engine once:

```bash
earthengine authenticate
```

Download the study-period composites used by the pipeline:

```bash
python 06_analysis/scripts/download_missing_environmental_data.py
```

Also export monthly NDVI, rainfall, and temperature rasters:

```bash
python 06_analysis/scripts/download_missing_environmental_data.py --monthly
```

By default the script infers the date range from the collar data and clips each
download to the study area polygon in
`02_data/raw_data/environmental_data/study_area/study_area.shp`.
It writes:

- `02_data/raw_data/environmental_data/vegetation/ndvi_study_period_mean.tif`
- `02_data/raw_data/environmental_data/climate/rainfall/rainfall_study_period_mean.tif`
- `02_data/raw_data/environmental_data/climate/temperature/temperature_study_period_mean.tif`
- `02_data/raw_data/environmental_data/anthropogenic/human_footprint.tif`

## Repository Layout

```
E:\elephant_movement_ecology
├── 02_data
│   ├── raw_data
│   └── processed_data
├── 04_outputs
│   ├── figures
│   ├── models
│   └── reports
├── 06_analysis
│   ├── config.py
│   ├── utils.py
│   ├── requirements.txt
│   ├── 01_clean_gps_data.py
│   ├── 02_extract_environmental_data.py
│   ├── 03_movement_analysis.py
│   ├── 04_home_range_analysis.py
│   ├── 05_habitat_selection.py
│   ├── 06_social_network_analysis.py
│   ├── 07_conflict_prediction.py
│   ├── 08_connectivity_analysis.py
│   ├── 09_visualization.py
│   └── tests
└── run_pipeline.py
```

## Pipeline Steps

Run the full pipeline end-to-end with `python run_pipeline.py`.
Run a single step with `python 06_analysis/01_clean_gps_data.py`.

### Core pipeline (01–09)

| Step | Script | Main Output |
|------|--------|-------------|
| 01 | `01_clean_gps_data.py` | `02_data/processed_data/clean_gps_data.parquet` |
| 02 | `02_extract_environmental_data.py` | `02_data/processed_data/gps_with_environmental.parquet` |
| 03 | `03_movement_analysis.py` | `02_data/processed_data/movement_metrics.parquet` |
| 04 | `04_home_range_analysis.py` | `04_outputs/models/home_range_summary.pkl` |
| 05 | `05_habitat_selection.py` | `04_outputs/models/habitat_selection_rsf.pkl` |
| 06 | `06_social_network_analysis.py` | `04_outputs/models/social_network.pkl` |
| 07 | `07_conflict_prediction.py` | `04_outputs/models/conflict_prediction_ensemble.pkl` |
| 08 | `08_connectivity_analysis.py` | `04_outputs/models/wildlife_corridors.pkl` |
| 09 | `09_visualization.py` | `04_outputs/figures/09_*.png` |

### Advanced analyses (10–23)

| Step | Script | Purpose |
|------|--------|---------|
| 10 | `10_advanced_habitat_selection.py` | Bayesian hierarchical RSF, DLNM, functional response |
| 11 | `11_advanced_conflict_modeling.py` | Spatiotemporal HEC modeling, zero-inflated models |
| 12 | `12_movement_synchrony.py` | Cross-correlation and dynamic time warping |
| 13 | `13_temporal_network_analysis.py` | Time-aggregated association dynamics |
| 14 | `14_climate_adaptation.py` | Bioclimate niche modeling, future projections |
| 15 | `15_early_warning_system.py` | Real-time HEC alert triggers |
| 16 | `16_first_passage_time.py` | First-passage-time / area-restricted search |
| 17 | `17_integrated_step_selection.py` | iSSF with random steps and habitat covariates |
| 18 | `18_phenology_analysis.py` | Seasonal NDVI/EVI phenology and elephant response |
| 19 | `19_anomaly_detection.py` | Movement behavior outlier detection |
| 20 | `20_landscape_change_analysis.py` | Mann-Kendall EVI trend analysis |
| 21 | `21_conflict_hotspot_analysis.py` | Kernel density HEC hotspot mapping |
| 22 | `22_home_range_dynamics.py` | Temporal home range changes and overlap |
| 23 | `23_comprehensive_summary.py` | Integrated summary report |

## Notes

- Collar data is read from `02_data/raw_data/raw_movement_data/collaring_data/Elephant_MEDATA/`.
- Environmental extraction uses the sample rasters and vector layers present in `02_data/raw_data/environmental_data/`.
- Execution summaries are written to `04_outputs/reports/pipeline_execution_summary.json`.

## Troubleshooting

If the environment is missing tools used by the optional test and lint workflow:

```bash
python -m pip install -e .[dev]
```

If GDAL-linked packages fail on Windows, install them from wheels or a conda-forge environment before rerunning the requirements install.
