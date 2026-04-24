# Quick Start

## Prerequisites

- Python 3.10 or later
- Git (optional, for version control)
- A Google Earth Engine account (only needed for the environmental data download step)

---

## 1. Install dependencies

```bash
# From the project root
python -m venv venv
venv\Scripts\activate          # Windows
pip install -e ".[dev]"
```

Or just double-click `run.bat` — it handles venv creation and install automatically.

---

## 2. Generate synthetic GPS data (skip if you have real collar files)

Real collar CSVs (`GMC_01–04.csv`) must live in:
```
02_data/raw_data/raw_movement_data/collaring_data/Elephant_MEDATA/
```

If you want to run the pipeline without real data first:

```bash
python 06_analysis/scripts/create_synthetic_bhutan_gps_data.py
```

---

## 3. Download environmental rasters (optional but recommended)

```bash
# Interactive menu via run.bat  →  option 2
run.bat

# Or directly:
python 06_analysis/scripts/download_all_environmental_data.py --all \
    --start-date 2020-01-01 --end-date 2024-12-31 --resume
```

You can skip this step; the pipeline will still run using only GPS data.

---

## 4. Run the analysis pipeline

```bash
# Full pipeline
python run_pipeline.py

# From a specific step
python run_pipeline.py --from 05

# Specific steps only
python run_pipeline.py --steps 01 03 09

# Skip pre-flight check
python run_pipeline.py --skip-validation
```

Via the launcher: `run.bat` → option 1.

---

## 5. View outputs

| Output | Location |
|--------|----------|
| Processed GPS data | `02_data/processed_data/` |
| Publication figures (PNG + PDF) | `04_outputs/figures/` |
| Model files | `04_outputs/models/` |
| Run summaries (JSON) | `04_outputs/reports/` |
| Error logs | `04_outputs/error_logs/` |

---

## 6. Launch the interactive dashboard

```bash
streamlit run app.py
```

Then open `http://localhost:8501` in a browser.

---

## 7. Generate manuscript draft

```bash
python 06_analysis/scripts/generate_manuscript.py --format markdown
```

Or via `run.bat` → option 4.

---

## Pre-flight checklist

- [ ] Collar CSVs present in `Elephant_MEDATA/` (or synthetic data generated)
- [ ] Dependencies installed (`pip install -e ".[dev]"`)
- [ ] Earth Engine authenticated (`earthengine authenticate`) — only for download step
- [ ] At least 2 GB free disk space for figures and processed data

---

## Pipeline step reference

| Step | Script | Description |
|------|--------|-------------|
| 01 | `01_clean_gps_data.py` | Parse collar CSVs, validate coordinates and speed |
| 02 | `02_extract_environmental_data.py` | Extract raster values at GPS fixes |
| 03 | `03_movement_analysis.py` | Step lengths, turning angles, HMM states |
| 04 | `04_home_range_analysis.py` | MCP + KDE home ranges |
| 05 | `05_habitat_selection.py` | Resource selection functions |
| 06 | `06_social_network_analysis.py` | Association indices, network metrics |
| 07 | `07_conflict_prediction.py` | HEC risk model (Random Forest + XGBoost) |
| 08 | `08_connectivity_analysis.py` | Resistance surface, least-cost corridors |
| 09 | `09_visualization.py` | 10 publication-quality figures |
| 10–23 | Advanced analyses | Synchrony, phenology, anomaly detection, etc. |

See `06_analysis/README_PYTHON.md` for the full reference.

---

## Troubleshooting

| Symptom | Fix |
|---------|-----|
| `ModuleNotFoundError` | Run `pip install -e ".[dev]"` from project root |
| `[PREFLIGHT] No collar CSVs found` | Run the synthetic data generator (step 2 above) |
| Pipeline stops at step 02 | Environmental rasters missing — either download or skip step 02 |
| Figures not saved | Check write permissions on `04_outputs/figures/` |
| `earthengine` auth error | Run `earthengine authenticate` and follow browser prompt |
