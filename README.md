# Asian Elephant Movement Ecology — Bhutan

A fully reproducible **Python + R** pipeline for analyzing GPS-collar telemetry data from
Asian elephants (*Elephas maximus*) in south-central Bhutan, with integrated
human-elephant conflict (HEC) risk modeling and landscape connectivity analysis.

The R workflow uses the modern movement ecology stack: **ctmm** (AKDE home ranges),
**amt** (iSSF step selection), **momentuHMM** (behavioral states), **sf + terra**
(spatial backbone), and **ggplot2** (publication figures).

## Quick Start

### Python Pipeline
```bash
python -m venv venv && source venv/bin/activate
pip install -e ".[dev]"
python run_pipeline.py
```

### R Pipeline (Recommended — reviewer-proof methods)
```r
# Install R packages (first time only)
Rscript 00_governance/packages.R

# Run full pipeline
Rscript --vanilla 04_workflows/99_run_pipeline.R

# Or run specific steps
Rscript --vanilla 04_workflows/99_run_pipeline.R --steps 01 08 10
```

### Windows Batch Menu
```
run.bat
# Option 1: Python pipeline
# Option 2: R pipeline
# Option 3: GEE download
# Option 6: Quarto report
```

## Study Area

| Parameter | Value |
|-----------|-------|
| Region | South-Central Bhutan (Gelephu–Sarpang corridor) |
| Bounding box | 26.44–27.07 °N, 89.75–91.15 °E |
| Elephants tracked | 4 (GMC_01 – GMC_04) |
| Fix interval | 10 minutes |
| Timezone | Asia/Thimphu (UTC+6) |

## Repository Layout

```
elephant_movement_ecology/
├── 00_governance/               # R workflow governance
│   ├── config.yml               # Centralized configuration (YAML)
│   ├── packages.R               # Package installation + version capture
│   ├── functions_io.R           # Logging, manifests, session info
│   ├── functions_spatial.R      # CRS transforms, buffer helpers
│   ├── functions_qc.R           # Coordinate validation, speed checks
│   └── acceptance_gates.R       # Pre/post-flight validation
├── 02_data/
│   ├── raw_data/                # IMMUTABLE — GPS CSVs, environmental rasters
│   ├── intermediate_data/       # Derived layers
│   └── processed_data/          # Analysis-ready outputs (dashboard reads here)
├── 04_outputs/
│   ├── R_runs/                  # R run-scoped outputs (timestamped)
│   ├── figures/                 # Publication figures (PNG + PDF)
│   ├── models/                  # Saved model objects
│   └── reports/                 # QA & run summaries
├── 04_workflows/                # R analysis scripts (01-21 + 99 runner)
├── 05_reports_quarto/           # Quarto manuscript templates
├── 06_analysis/                 # Python scripts (retained, deprecated)
├── 07_manuscripts/              # Draft papers & reports
├── app.py                       # Streamlit dashboard (reads R outputs)
├── run_pipeline.py              # Unified runner (Python + R)
├── run.bat                      # Windows batch menu (8 options)
├── pyproject.toml               # Python dependencies & tooling config
├── requirements.txt             # Flat install list for CI
└── Dockerfile                   # Container build
```

## Analysis Pipeline

### R Workflow (Recommended)

| Step | Script | Phase | Description |
|------|--------|-------|-------------|
| 01 | `01_ingest_standardize.R` | 1 | Import collar CSVs, validate coords, standardize |
| 02 | `02_spatial_prep.R` | 1 | Load environmental rasters/vectors, crop, cache |
| 03 | `03_qc_spatiotemporal.R` | 1 | Temporal gaps, spatial outliers, duplicates |
| 04 | `04_movement_metrics.R` | 1 | Step lengths, turning angles, NSD (amt) |
| 05 | `05_behavioral_states_hmm.R` | 1 | 3-state HMM: Resting/Foraging/Traveling |
| 06 | `06_environmental_extraction.R` | 1 | Raster + buffer extraction at GPS fixes |
| 07 | `07_resource_selection.R` | 1 | Global RSF via GLM |
| 08 | `08_home_range_ctmm.R` | 1 | **FLAGSHIP** — ctmm AKDE home ranges |
| 09 | `09_home_range_legacy_compare.R` | 1 | KDE + MCP comparison |
| 10 | `10_step_selection_amt.R` | 1 | **FLAGSHIP** — amt iSSF |
| 11–18 | Phase 2/3 workflows | 2–3 | Connectivity, conflict, FPT, synchrony, … |
| 19 | `19_figures_publication.R` | 1 | Publication figures (300 DPI) |
| 20 | `20_quarto_report.R` | 1 | Render Quarto manuscript |
| 21 | `21_export_dashboard.R` | 1 | Export to Streamlit dashboard |

Run individual step: `Rscript --vanilla 04_workflows/08_home_range_ctmm.R`
Run full pipeline: `Rscript --vanilla 04_workflows/99_run_pipeline.R`

### Python Workflow (Legacy)

| Step | Script | Output |
|------|--------|--------|
| 01 | `01_clean_gps_data.py` | `clean_gps_data.parquet`, `.gpkg` |
| 02 | `02_extract_environmental_data.py` | `gps_with_env.parquet` |
| 03 | `03_movement_analysis.py` | `movement_metrics.parquet`, HMM states |
| 04 | `04_home_range_analysis.py` | MCP/KDE polygons |
| 05 | `05_habitat_selection.py` | RSF coefficients |
| 06–09 | Core analyses | Network, conflict, connectivity, figures |
| 10–23 | Advanced analyses | Bayesian models, DLNM, phenology, … |

Run individual step: `python 06_analysis/01_clean_gps_data.py`
Run full pipeline: `python run_pipeline.py`

## Interactive Dashboard

```bash
streamlit run app.py
```

Opens at `http://localhost:8501` with movement tracks, home ranges, conflict risk
maps, and auto-generated QA reports.

## Development

```bash
# Run tests
pytest 06_analysis/tests/ -v

# Format
black 06_analysis/ app.py run_pipeline.py

# Lint
ruff check 06_analysis/ app.py run_pipeline.py

# Type-check
mypy 06_analysis/ --ignore-missing-imports
```

## Data Sources

| Layer | Source |
|-------|--------|
| GPS telemetry | Department of Forests and Park Services, Bhutan |
| DEM (12.5 m) | ALOS PALSAR / JAXA |
| NDVI / EVI (250 m) | MODIS MOD13Q1 |
| Bioclimate variables | CHELSA Historical 1986–2015 |
| Land use / land cover | DoFPS Bhutan 2020 |
| Road network | DoFPS Bhutan |
| Human Influence Index | NASA SEDAC |
| Hydrology | DoFPS Bhutan |

## Citation

If you use this pipeline, please cite:

> Elephant Conservation Team (2026). *Asian Elephant Movement Ecology and
> Human-Wildlife Conflict Analysis in South-Central Bhutan*.
> Department of Forests and Park Services, Royal Government of Bhutan.

## License

MIT — see [LICENSE](LICENSE) for details.

## Contact

conservation@bhutan.gov.bt
Department of Forests and Park Services, Royal Government of Bhutan
