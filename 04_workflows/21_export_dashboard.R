# ============================================================================
# Script: 04_workflows/21_export_dashboard.R
# Purpose: Export analysis outputs in formats consumable by the Streamlit dashboard (app.py).
#          Writes parquet/CSV copies of key outputs to 02_data/processed_data/ and 04_outputs/.
# Inputs:  04_outputs/r/runs/<run_id>/01_ingest_standardize/clean_track.csv
#          04_outputs/r/runs/<run_id>/04_movement_metrics/movement_metrics.csv
#          04_outputs/r/runs/<run_id>/05_behavioral_states_hmm/state_assignments.csv
#          04_outputs/r/runs/<run_id>/06_environmental_extraction/gps_with_env.csv
#          04_outputs/r/runs/<run_id>/08_home_range_ctmm/akde_50.gpkg
#          04_outputs/r/runs/<run_id>/08_home_range_ctmm/akde_95.gpkg
#          04_outputs/r/runs/<run_id>/09_home_range_legacy_compare/home_range_comparison.csv
#          04_outputs/r/runs/<run_id>/07_resource_selection/rsf_coefficients.csv
#          04_outputs/r/runs/<run_id>/10_step_selection_amt/issf_coefficients.csv
#          00_governance/config.yml
# Outputs: 02_data/processed_data/clean_gps_data.parquet
#          02_data/processed_data/movement_metrics.parquet
#          02_data/processed_data/home_range_comparison.csv
#          02_data/processed_data/akde_50.gpkg
#          02_data/processed_data/akde_95.gpkg
#          02_data/processed_data/rsf_coefficients.csv
#          02_data/processed_data/issf_coefficients.csv
#          04_outputs/r/runs/<run_id>/21_export_dashboard/run_summary.json
# Dependencies: arrow (write_parquet), sf, dplyr, terra, yaml, 00_governance/functions_io.R
# Key assumptions: All upstream Phase 1 workflows have completed
# Notes: This is the BRIDGE between R analysis and Python Streamlit dashboard.
#        app.py reads from 02_data/processed_data/ — no changes needed to app.py.
# Status: CRITICAL — Phase 1
# ============================================================================

suppressPackageStartupMessages({
  library(sf)
  library(dplyr)
  library(arrow)
  library(yaml)
  library(jsonlite)
})

source("00_governance/functions_io.R")

config <- load_config()
processed_dir <- config$paths$processed_data
dir.create(processed_dir, recursive = TRUE, showWarnings = FALSE)

args <- commandArgs(trailingOnly = TRUE)
run_dir <- if (length(args) >= 1 && nchar(args[1]) > 0) args[1] else NULL
log <- if (length(args) >= 2 && args[2] != "") {
  create_logger_simple(args[2])
} else {
  create_logger_simple("04_outputs/r/runs/temp/pipeline_log.jsonl")
}

if (is.null(run_dir)) {
  latest_run <- list.files("04_outputs/r/runs", pattern = "^run_", full.names = TRUE)
  if (length(latest_run) > 0) {
    run_dir <- latest_run[length(latest_run)]
  } else {
    stop("No run directory found. Run the pipeline first.")
  }
}

step_dir <- file.path(run_dir, "21_export_dashboard")
dir.create(step_dir, recursive = TRUE, showWarnings = FALSE)
step_start <- Sys.time()
log("21", "Starting: export_dashboard")

# ---- Define exports: (source, destination, format) ----
exports <- list(
  list(
    src = file.path(run_dir, "01_ingest_standardize", "clean_track.csv"),
    dst = file.path(processed_dir, "clean_gps_data.parquet"),
    type = "parquet"
  ),
  list(
    src = file.path(run_dir, "04_movement_metrics", "movement_metrics.csv"),
    dst = file.path(processed_dir, "movement_metrics.parquet"),
    type = "parquet"
  ),
  list(
    src = file.path(run_dir, "09_home_range_legacy_compare", "home_range_comparison.csv"),
    dst = file.path(processed_dir, "home_range_comparison.csv"),
    type = "csv"
  ),
  list(
    src = file.path(run_dir, "08_home_range_ctmm", "akde_50.gpkg"),
    dst = file.path(processed_dir, "akde_50.gpkg"),
    type = "gpkg"
  ),
  list(
    src = file.path(run_dir, "08_home_range_ctmm", "akde_95.gpkg"),
    dst = file.path(processed_dir, "akde_95.gpkg"),
    type = "gpkg"
  ),
  list(
    src = file.path(run_dir, "07_resource_selection", "rsf_coefficients.csv"),
    dst = file.path(processed_dir, "rsf_coefficients.csv"),
    type = "csv"
  ),
  list(
    src = file.path(run_dir, "10_step_selection_amt", "issf_coefficients.csv"),
    dst = file.path(processed_dir, "issf_coefficients.csv"),
    type = "csv"
  ),
  list(
    src = file.path(run_dir, "05_behavioral_states_hmm", "state_assignments.csv"),
    dst = file.path(processed_dir, "behavioral_states.csv"),
    type = "csv"
  ),
  list(
    src = file.path(run_dir, "06_environmental_extraction", "gps_with_env.csv"),
    dst = file.path(processed_dir, "gps_with_env.parquet"),
    type = "parquet"
  )
)

n_exported <- 0
export_details <- list()

for (exp in exports) {
  if (!file.exists(exp$src)) {
    log("21", "  SKIP: %s (source not found)", basename(exp$dst))
    next
  }

  result <- tryCatch({
    if (exp$type == "parquet") {
      # Read CSV, write parquet
      df <- read.csv(exp$src, stringsAsFactors = FALSE)
      write_parquet(df, exp$dst)
      TRUE
    } else if (exp$type == "csv") {
      file.copy(exp$src, exp$dst, overwrite = TRUE)
    } else if (exp$type == "gpkg") {
      file.copy(exp$src, exp$dst, overwrite = TRUE)
    }
    TRUE
  }, error = function(e) {
    log("21", "  FAILED: %s — %s", basename(exp$dst), e$message, level = "WARN")
    FALSE
  })

  if (result) {
    n_exported <- n_exported + 1
    export_details[[basename(exp$dst)]] <- list(
      source = exp$src,
      destination = exp$dst,
      type = exp$type,
      size_bytes = ifelse(file.exists(exp$dst), file.info(exp$dst)$size, 0)
    )
    log("21", "  EXPORT: %s (%s)", basename(exp$dst), exp$type)
  }
}

log("21", "Exported %d/%d files to %s", n_exported, length(exports), processed_dir)

# ---- Run summary ----
run_summary <- list(
  step = "21_export_dashboard",
  start_time = format(step_start, "%Y-%m-%dT%H:%M:%S%z"),
  end_time = format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z"),
  n_files_exported = n_exported,
  n_files_attempted = length(exports),
  destination = processed_dir,
  exports = export_details,
  dashboard_path = file.path(config$project$root, "app.py")
)
write_json(run_summary, file.path(step_dir, "run_summary.json"), auto_unbox = TRUE, pretty = TRUE)

capture_session_info(step_dir)

step_end <- Sys.time()
log("21", "Completed: export_dashboard (%.1f sec)",
    as.numeric(difftime(step_end, step_start, units = "secs")))
