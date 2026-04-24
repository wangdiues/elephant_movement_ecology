# Elephant Movement Ecology — Documentation

Welcome to the documentation for the Bhutan Asian Elephant Movement Ecology
analysis pipeline.

## Contents

- [Quick Start](../README.md#quick-start)
- [Repository Layout](../README.md#repository-layout)
- [Analysis Pipeline](../README.md#analysis-pipeline)
- [Python Analysis Reference](../06_analysis/README_PYTHON.md)
- [Data Requirements](../03_documentation/01_DATA_REQUIREMENTS.md)
- [Directory Structure](../03_documentation/02_DIRECTORY_STRUCTURE.md)
- [Scripts Reference](../03_documentation/06_SCRIPTS_REFERENCE.md)

## Study Overview

This project analyzes GPS-collar telemetry data from four Asian elephants
(*Elephas maximus*) in the Gelephu–Sarpang corridor of south-central Bhutan to:

1. Quantify individual and population-level movement patterns
2. Identify critical habitat and landscape corridors
3. Predict and mitigate human-elephant conflict (HEC) risk
4. Provide actionable conservation recommendations to the Department of Forests
   and Park Services (DoFPS), Royal Government of Bhutan

## Pipeline Architecture

```
GPS Collar Data (Elephant_MEDATA/)
         │
         ▼
01_clean_gps_data.py        ← coordinate QA, speed filter, format standardization
         │
         ▼
02_extract_environmental_data.py  ← raster & vector covariate extraction
         │
         ▼
03_movement_analysis.py     ← step lengths, turning angles, HMM states
04_home_range_analysis.py   ← MCP / KDE utilization distributions
05_habitat_selection.py     ← Resource Selection Function (RSF)
06_social_network_analysis.py  ← co-occurrence association networks
07_conflict_prediction.py   ← ensemble ML (RF + GBM + XGBoost) HEC model
08_connectivity_analysis.py ← circuit-theory landscape corridors
09_visualization.py         ← publication-quality figures
         │
         ▼
Advanced analyses (10–23)
         │
         ▼
Streamlit dashboard (app.py)
```

## Key Thresholds (config.py)

| Parameter | Value | Justification |
|-----------|-------|---------------|
| Speed threshold | 15 km/h | Maximum sustained elephant speed |
| HDOP threshold | 5.0 | GPS accuracy filter |
| Min satellites | 4 | GPS fix quality |
| Behavioral states | 3 | Resting / Foraging / Traveling |
| Bootstrap iterations | 1,000 | Confidence interval estimation |
| Random seed | 42 | Full reproducibility |

## Outputs

All outputs are written under `04_outputs/`:

| Sub-directory | Contents |
|---------------|---------|
| `figures/` | PNG (300 DPI) and PDF publication figures |
| `models/` | Pickled model objects (RSF, HMM, ensemble, corridors) |
| `reports/` | JSON run summaries and QA reports |
| `error_logs/` | Per-script error logs when a step fails |
| `memory/` | Pipeline checkpoints and state manifests |
