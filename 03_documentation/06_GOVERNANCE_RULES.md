# Governance Rules — R Workflow

## Centralized Configuration

- **File:** `00_governance/config.yml`
- **Format:** YAML — single source of truth for all parameters
- **Sections:** `project`, `crs`, `data`, `environmental_files`, `analysis`, `output`, `packages`, `pipeline`
- **Loading:** Every workflow calls `load_config()` from `functions_io.R`
- **Hashing:** SHA-256 of `config.yml` is recorded in every `run_manifest.json`

## Logging

- **Mechanism:** JSONL log written to `04_outputs/R_runs/<run_id>/pipeline_log.jsonl`
- **Each entry:** `{timestamp, step, level, message, memory_mb}`
- **Levels:** `DEBUG`, `INFO`, `WARN`, `ERROR`
- **Console output:** `[LEVEL] step_id: message` format with progress
- **Error logs:** Written to `04_outputs/error_logs/<step_id>_<step_name>_error.json`

## Run Manifests

- **Structure:** `04_outputs/R_runs/run_YYYYMMDD_HHMMSS/`
- **Master file:** `run_manifest.json` at the run directory root
- **Schema:**
  ```json
  {
    "run_id": "run_20250408_143022",
    "start_time": "ISO-8601",
    "end_time": "ISO-8601",
    "config_hash": "sha256:...",
    "r_version": "R 4.3.x",
    "package_versions": {"ctmm": "1.2.0", ...},
    "steps_executed": ["01", "02", ...],
    "steps_skipped": [],
    "steps_failed": [],
    "steps": {"01": {"step_id": "01", "step_name": "...", "status": "success", ...}},
    "outputs": [{"step": "01", "file": "clean_track.rds", "size_bytes": 12345}],
    "status": "complete"
  }
  ```
- **Per-step:** `run_summary.json` in each step directory

## Session Capture

- After each workflow: `sessionInfo()` saved as `session_info.rds` in the step directory
- Master session (all installed packages) in `run_manifest.json$package_versions`

## Package Version Capture

- `00_governance/packages.R` writes `04_outputs/reports/r_package_versions.csv`
- Columns: `package, installed_version, required_version, source, status`
- Fails if any required package cannot be installed

## Deterministic Execution

- `set.seed(42)` called at start of every workflow (value from `config.yml$analysis$seed`)
- Documented in each script header
- Applies to: HMM fitting, random point generation, random steps (iSSF), bootstrapping

## File Naming

| Artifact | Convention | Example |
|----------|-----------|---------|
| Workflow scripts | `NN_descriptive_name.R` | `08_home_range_ctmm.R` |
| Clean data | `clean_track.rds` + `clean_track.csv` | — |
| Projected vectors | `*.gpkg` (CRS: EPSG:5266) | `akde_95.gpkg` |
| QC tables | `qc_report.csv`, `flagged_fixes.csv` | — |
| Model objects | `{type}_model.rds` | `hmm_model.rds` |
| Coefficients | `{type}_coefficients.csv` | `rsf_coefficients.csv` |
| Summaries | `{metric}_summary.csv` | `movement_summary.csv` |
| Figures | `figNN_short_description.png` | `fig03_home_range_comparison.png` |
| Run folders | `run_YYYYMMDD_HHMMSS` | `run_20250408_143022` |
| Run summary | `run_summary.json` | — |

## Output Contracts

Every workflow **must** produce:
1. **Primary data output** (`.rds`, `.csv`, `.gpkg`, or `.tif`)
2. **Run summary** (`run_summary.json`) with timing, row counts, key statistics
3. **Log entry** in `pipeline_log.jsonl`

Detailed per-step output contracts are in the R Conversion Blueprint.

## Acceptance Gates

### Pre-flight (before each step)
- Config is valid (required sections present)
- Required packages are loaded
- Input files exist
- Input data has rows (row count > 0)

### Post-flight (after each step)
- Output files exist
- Output data has rows (row count >= 1)
- No NA in critical columns
- CRS is correct (for `.gpkg` outputs: EPSG:5266)
- Home range areas biologically plausible (10–5000 km²)

### Gate behavior
- **Default:** Gate failure logged as `WARN`, pipeline continues
- **`--strict-gates`:** Gate failure stops the pipeline
- All gate results recorded in `run_manifest.json`

## Error Handling

- Every workflow wrapped in `tryCatch()` by `99_run_pipeline.R`
- On failure: error message + traceback → `04_outputs/error_logs/`
- Pipeline continues to next step unless `--stop-on-error`
- Failed step flagged in manifest under `steps_failed`

## .gitignore Rules (R artifacts)

```
*.Rds, *.Rdata          # R serialized objects
.Rhistory               # Console history (may contain secrets)
.Rprofile               # Startup file (may contain secrets)
renv/                   # Package library (large)
04_outputs/R_runs/      # Run outputs (large, regeneratable)
05_reports_quarto/_output/  # Rendered reports (regeneratable)
```
