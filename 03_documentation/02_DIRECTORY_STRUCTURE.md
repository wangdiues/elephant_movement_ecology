# Directory Structure

```
elephant_movement_ecology/
│
├── run.bat                        # Windows launcher menu (pipeline / download / cleanup)
├── run_pipeline.py                # Python pipeline runner (CLI)
├── app.py                         # Streamlit dashboard
├── pyproject.toml                 # Package metadata and dependencies
├── requirements.txt               # Flat install list
├── README.md                      # Project overview
│
├── 01_concepts/                   # Background literature and project brief
│   ├── Idea Inception.docx
│   ├── Idea Inception-Current state-of-the-art in movement ecology research.md
│   └── FOR ADVANCED R SCRIPT GENERATION *.txt  (original project scope doc)
│
├── 02_data/
│   ├── raw_data/
│   │   ├── raw_movement_data/
│   │   │   ├── collaring_data/
│   │   │   │   └── Elephant_MEDATA/   # Primary GPS collar CSVs
│   │   │   │       ├── GMC_01.csv     # Elephant 1
│   │   │   │       ├── GMC_02.csv     # Elephant 2
│   │   │   │       ├── GMC_03.csv     # Elephant 3
│   │   │   │       └── GMC_04.csv     # Elephant 4
│   │   │   └── conflict/
│   │   │       └── conflict_incidents.csv
│   │   ├── environmental_data/        # Downloaded via Earth Engine
│   │   │   ├── elevation/
│   │   │   ├── lulc/
│   │   │   ├── vegetation/
│   │   │   ├── climate/rainfall/
│   │   │   ├── climate/temperature/
│   │   │   ├── hydrology/
│   │   │   ├── infrastructure/
│   │   │   └── anthropogenic/
│   │   └── study_area/
│   │       └── Area.kml
│   └── processed_data/             # Pipeline outputs (gitignored)
│       ├── clean_gps_data.parquet
│       ├── gps_with_environmental.parquet
│       ├── movement_metrics.parquet
│       └── ...
│
├── 03_documentation/              # Project documentation
│   ├── 01_DATA_REQUIREMENTS.md
│   ├── 02_DIRECTORY_STRUCTURE.md  (this file)
│   └── 03_QUICK_START.md
│
├── 04_outputs/
│   ├── figures/                   # PNG + PDF publication figures
│   ├── models/                    # Serialized model files (gitignored)
│   ├── reports/                   # JSON run summaries and QA reports
│   └── error_logs/                # Per-script error JSON (gitignored)
│
├── 06_analysis/                   # All Python analysis scripts
│   ├── config.py                  # Centralised paths and parameters
│   ├── utils.py                   # Shared utility functions
│   ├── plotting_utils.py          # Publication-quality figure helpers
│   ├── 01_clean_gps_data.py
│   ├── 02_extract_environmental_data.py
│   ├── 03_movement_analysis.py
│   ├── 04_home_range_analysis.py
│   ├── 05_habitat_selection.py
│   ├── 06_social_network_analysis.py
│   ├── 07_conflict_prediction.py
│   ├── 08_connectivity_analysis.py
│   ├── 09_visualization.py
│   ├── 10_advanced_habitat_selection.py
│   ├── 11_advanced_conflict_modeling.py
│   ├── 12_movement_synchrony.py
│   ├── 13_temporal_network_analysis.py
│   ├── 14_climate_adaptation.py
│   ├── 15_early_warning_system.py
│   ├── 16_first_passage_time.py
│   ├── 17_integrated_step_selection.py
│   ├── 18_phenology_analysis.py
│   ├── 19_anomaly_detection.py
│   ├── 20_landscape_change_analysis.py
│   ├── 21_conflict_hotspot_analysis.py
│   ├── 22_home_range_dynamics.py
│   ├── 23_comprehensive_summary.py
│   ├── scripts/                   # Supporting scripts
│   │   ├── create_synthetic_bhutan_gps_data.py
│   │   ├── download_all_environmental_data.py
│   │   ├── download_environmental_rasters.py
│   │   └── generate_manuscript.py
│   ├── tests/                     # Pytest test suite
│   └── README_PYTHON.md           # Detailed Python pipeline reference
│
├── 07_manuscripts/                # Manuscript drafts
│   └── MANUSCRIPT_GENERATION_GUIDE.md
│
├── docs/                          # GitHub Pages site
│   └── index.md
│
└── .github/workflows/ci.yml       # CI/CD pipeline
```

## File Naming Conventions

| Category | Convention | Example |
|----------|-----------|---------|
| Analysis scripts | `NN_description.py` | `03_movement_analysis.py` |
| Processed data | `{type}.parquet` | `clean_gps_data.parquet` |
| Figures | `fig{N}_{description}.png/.pdf` | `fig3_movement_metrics.png` |
| Run summaries | `{script_id}_run_summary.json` | `03_movement_analysis_run_summary.json` |
| Environmental rasters | `{variable}_{date}.tif` | `ndvi_2024-01.tif` |
