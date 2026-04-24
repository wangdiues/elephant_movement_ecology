# Project Review — Elephant Movement Ecology (Bhutan)

Date: 2026-04-16  
Repository: `E:\elephant_movement_ecology`

## Executive summary

This repository is a well-scaffolded, **reproducibility-forward** movement ecology pipeline with a clear **R-first “reviewer-proof” workflow** (ctmm AKDE home ranges, amt iSSF, momentuHMM states) plus a legacy Python pipeline and a Streamlit dashboard. The strongest pieces are the **central YAML configuration**, the **stepwise workflow organization**, and the **publication QA tooling** around figure standards.

The main risks are (1) **divergence between the R pipeline (recommended) vs the Python + dashboard assumptions**, (2) **path/output convention mismatches** that can break the dashboard or confuse users, and (3) **operational reproducibility** gaps common to mixed-language projects (environment capture, CI, and “single source of truth” for outputs).

## What the project is (and what it isn’t)

- **Primary deliverable**: a deterministic, stepwise analysis pipeline producing cleaned telemetry products, model artifacts, QA reports, publication-ready figures, and manuscript outputs.
- **Primary execution path**: the **R workflow** under `04_workflows/` orchestrated by `04_workflows/99_run_pipeline.R` (and optionally delegated to by `run_pipeline.py --r`).
- **Secondary execution path**: the **legacy Python workflow** under `06_analysis/` executed by `run_pipeline.py` (Python mode).
- **Presentation layer**: `app.py` (Streamlit dashboard), intended to read pipeline outputs and provide maps/summary views.

## Strengths

- **Clear README and repo layout**
  - The README communicates scope, study area, steps, and how to run both R and Python pipelines.
  - Directory structure strongly suggests good scientific hygiene: raw/intermediate/processed, run-scoped outputs, figures, models, reports.

- **Centralized configuration + reproducibility defaults (R workflow)**
  - `00_governance/config.yml` centralizes paths, CRS, timezone, QC thresholds, analysis knobs, and figure formatting.
  - Figure formatting includes journal-style widths and DPI targets, plus a colorblind-safe palette (Okabe-Ito).

- **Pipeline orchestration and run manifests**
  - `04_workflows/99_run_pipeline.R` creates a run directory and writes a JSON manifest and a JSONL log.
  - `run_pipeline.py` provides a unified CLI, does pre-flight checks, and persists execution summaries to `04_outputs/reports/`.

- **Publication/figure QA is already first-class**
  - `ENHANCEMENT_RECOMMENDATIONS.md` and the figure check scripts indicate active attention to submission quality (DPI, aspect ratios, exclusions).

## Key risks / gaps (high signal)

### 1) Output path conventions differ across components

- The R workflow is designed around:
  - processed data: `02_data/processed_data`
  - outputs: `04_outputs/...` (including run-scoped `04_outputs/R_runs/<run_id>/...`)
- The Streamlit dashboard currently looks for:
  - `processed_data/clean_gps_data.parquet` and `processed_data/movement_metrics.parquet` (relative folder `processed_data`, not `02_data/processed_data`)
  - `outputs/reports` and `outputs/figures` (relative folder `outputs`, not `04_outputs`)

**Impact**: users can run the pipeline successfully and still see “data not available” in the dashboard because it’s reading different directories than the pipeline writes.

### 2) “R is recommended” but the Python layer still feels like a first-class surface

The README (correctly) frames Python as legacy, but `app.py` appears oriented to Python-produced artifacts (e.g., `movement_metrics.parquet`) and uses example/placeholder content when missing. This is fine for demos, but it blurs whether the dashboard is a scientific product (must be faithful) or a communication tool (can be illustrative).

### 3) Environment reproducibility across Python + R

You have good building blocks:
- Python: `pyproject.toml` + `requirements.txt` + formatting/lint tooling
- R: `renv.lock` and explicit package versions in `00_governance/config.yml`

But mixed-language workflows often fail in practice unless there is a **single “golden path”** for environment bootstrap and a minimal smoke test that runs in CI (even on synthetic data).

### 4) Dashboard imports/path manipulation is brittle

`app.py` prepends `Path(__file__).parent / 'python'` to `sys.path`. In this repository layout, that directory is not obviously present (the Python code lives under `06_analysis/`), so this line risks being a stale artifact from an earlier structure.

## Recommendations (prioritized)

### P0 (most urgent): make outputs a single source of truth

- Align the dashboard to read from **the same directories** the pipelines produce:
  - Prefer `02_data/processed_data` and `04_outputs/` (or read them from the central config).
- If you keep dual pipelines, choose one canonical output schema and have the other pipeline **write into it**.

### P1: clarify the supported “happy path” for users

- In README, explicitly label:
  - **Supported**: R pipeline → Quarto → figures → dashboard export step
  - **Legacy**: Python pipeline (kept for provenance/backup)
- Consider adding a short “If you only run one thing, run this” section (you’re already close).

### P1: add a minimal smoke test (synthetic data)

- You already reference synthetic GPS generation in `run_pipeline.py` preflight guidance.
- Add a single command that:
  - generates synthetic data (if absent)
  - runs a small subset (e.g., R steps 01–04 or equivalent)
  - verifies existence of a small set of outputs (one cleaned dataset, one QA report)

### P2: publication readiness workflow consolidation

- You already have actionable figure QA recommendations.
- Consolidate figure checks into one “publication gate” step that produces:
  - a table of figure sizes / effective DPI
  - a short list of failing assets
  - a recommended regeneration command / step list

### P2: project hygiene

- Since the repository currently has “No commits yet”, establish:
  - an initial commit that captures the baseline structure
  - a lightweight `.gitignore` for large raw rasters and run outputs (if not already present)
  - a `CONTRIBUTING.md` describing how to add a new workflow step and expected outputs

## Reproducibility checklist (as observed)

- **Configuration**: ✅ central YAML with paths/parameters
- **Run-scoped outputs**: ✅ R runner creates run directory + manifest + JSONL log
- **Pre-flight validation**: ✅ both R and Python runners have preflight checks (R gates + Python package/data checks)
- **Figure standards**: ✅ explicit DPI/size standards + QA scripts/recommendations
- **Cross-language lockfiles**: ✅ `renv.lock` and Python dependency declaration present
- **Weak points**:
  - ⚠️ output directory mismatch between pipelines and dashboard
  - ⚠️ unclear whether dashboard is intended to consume R outputs natively

## Suggested “review-ready” narrative (for a manuscript methods section)

- **Data ingestion + QC**: standardized timestamp parsing, coordinate validation, HDOP filtering, study-area bounding box filtering, and biological speed thresholds.
- **Movement metrics**: step lengths, turning angles, NSD; explicit handling of gaps and fix intervals.
- **Behavioral states**: 3-state HMM with reproducible settings and minimum-fix thresholds.
- **Home range**: ctmm AKDE with reported 50/95% isopleths; comparison against legacy KDE/MCP for interpretability.
- **Habitat selection**: RSF + iSSF with defined available/used sampling ratios and strata.
- **Connectivity + conflict**: resistance/current density outputs plus conflict risk modeling with explicit spatial/temporal matching windows.

## Quick wins you can implement without changing science

- Point `app.py` at `02_data/processed_data` and `04_outputs/` (or load paths from `00_governance/config.yml`).
- Ensure the dashboard can display outputs from **R step 21** (“export dashboard”) without requiring the Python pipeline.
- Add a one-command smoke test using synthetic data.

