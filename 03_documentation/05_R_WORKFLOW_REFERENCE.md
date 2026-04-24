# R Workflow Reference

## Overview

The R workflow system replaces the Python analytical core with a modular,
restartable, auditable pipeline built on modern movement ecology packages.

## Quick Start

```bash
# Run full R pipeline
Rscript --vanilla 04_workflows/99_run_pipeline.R

# Run specific steps
Rscript --vanilla 04_workflows/99_run_pipeline.R --steps 01 08 10

# Run from a specific step
Rscript --vanilla 04_workflows/99_run_pipeline.R --from 05

# Skip acceptance gates
Rscript --vanilla 04_workflows/99_run_pipeline.R --skip-gates

# Stop on first error
Rscript --vanilla 04_workflows/99_run_pipeline.R --stop-on-error
```

Or use the Windows batch menu:
```
run.bat
# Select option 2: R analysis pipeline
```

## Pipeline Steps

| Step | Script | Phase | Status | Description |
|------|--------|-------|--------|-------------|
| 01 | `01_ingest_standardize.R` | 1 | CRITICAL | Import collar CSVs, validate coords, standardize timestamps |
| 02 | `02_spatial_prep.R` | 1 | CRITICAL | Load environmental rasters/vectors, crop, reproject, cache |
| 03 | `03_qc_spatiotemporal.R` | 1 | CRITICAL | Detect temporal gaps, spatial outliers, duplicate timestamps |
| 04 | `04_movement_metrics.R` | 1 | CRITICAL | Compute step lengths, turning angles, NSD using amt |
| 05 | `05_behavioral_states_hmm.R` | 1 | CRITICAL | Fit 3-state HMM (momentuHMM): Resting/Foraging/Traveling |
| 06 | `06_environmental_extraction.R` | 1 | CRITICAL | Extract raster values + buffer stats at GPS fixes |
| 07 | `07_resource_selection.R` | 1 | CRITICAL | Global RSF via GLM (use-available design) |
| 08 | `08_home_range_ctmm.R` | 1 | CRITICAL | **FLAGSHIP** — ctmm AKDE home ranges |
| 09 | `09_home_range_legacy_compare.R` | 1 | CRITICAL | KDE + MCP for comparison with AKDE |
| 10 | `10_step_selection_amt.R` | 1 | CRITICAL | **FLAGSHIP** — amt iSSF with random steps |
| 11 | `11_connectivity_resistance.R` | 2 | OPTIONAL | Circuit theory corridors (gdistance) |
| 12 | `12_conflict_risk_modeling.R` | 2 | OPTIONAL | HEC risk via GLMM (glmmTMB) |
| 13 | `13_first_passage_time.R` | 2 | OPTIONAL | Area-restricted search (adehabitatLT) |
| 14 | `14_movement_synchrony.R` | 2 | OPTIONAL | DTW cross-correlation between elephants |
| 15 | `15_phenology_analysis.R` | 2 | OPTIONAL | NDVI/EVI seasonal patterns |
| 16 | `16_landscape_change.R` | 3 | DEFERRED | Mann-Kendall EVI trend |
| 17 | `17_conflict_hotspots.R` | 2 | OPTIONAL | KDE conflict hotspots (spatstat) |
| 18 | `18_home_range_dynamics.R` | 2 | OPTIONAL | Temporal HR overlap analysis |
| 19 | `19_figures_publication.R` | 1 | CRITICAL | Publication figures (300 DPI, Nature style) |
| 20 | `20_quarto_report.R` | 1 | CRITICAL | Render Quarto manuscript |
| 21 | `21_export_dashboard.R` | 1 | CRITICAL | Export parquet/CSV for Streamlit dashboard |

## Output Structure

Each run creates a timestamped directory:
```
04_outputs/R_runs/run_YYYYMMDD_HHMMSS/
├── 01_ingest_standardize/
│   ├── clean_track.rds
│   ├── clean_track.csv
│   ├── qc_removals.csv
│   ├── per_elephant_summary.csv
│   ├── run_summary.json
│   └── session_info.rds
├── 02_spatial_prep/
│   ├── raster_stack.rds
│   ├── vector_layers.rds
│   ├── conflict_sf.rds
│   └── run_summary.json
├── ...
├── 19_figures_publication/
│   └── figures/
│       ├── fig01_study_area_map.png
│       ├── fig02_movement_tracks_by_state.png
│       └── ...
├── run_manifest.json          ← Master manifest
└── pipeline_log.jsonl         ← Full execution log
```

## R Stack

| Package | Role |
|---------|------|
| `sf` | Vector spatial data |
| `terra` | Raster data |
| `dplyr`, `data.table` | Data manipulation |
| `lubridate` | Date/time handling |
| `move2` | Track construction |
| `amt` | Movement metrics + iSSF |
| `ctmm` | AKDE home ranges (FLAGSHIP) |
| `momentuHMM` | Behavioral state HMM |
| `adehabitatHR` | Legacy KDE/MCP |
| `adehabitatLT` | First passage time |
| `ggplot2`, `patchwork`, `cowplot` | Publication figures |
| `tmap` | GIS-quality maps |
| `glmmTMB` | Zero-inflated conflict models |
| `gdistance` | Circuit theory connectivity |
| `dtw` | Dynamic time warping |
| `gt` | Publication tables |
| `quarto` | Manuscript rendering |

## Migration from Python

Python scripts in `06_analysis/` are **retained but deprecated**. The R
workflow produces equivalent (or superior) outputs. During migration:

1. Run both pipelines on the same data
2. Compare outputs (home range areas, RSF coefficients, etc.)
3. Validate R outputs meet or exceed Python quality
4. Once validated, switch dashboard to read R outputs

See the R Conversion Blueprint at
`01_concepts/R Conversion Blueprint Elephant Movement Ecology Pipeline.md`
for the complete migration map.
