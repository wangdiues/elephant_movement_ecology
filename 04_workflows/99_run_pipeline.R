# ============================================================================
# Script: 04_workflows/99_run_pipeline.R
# Purpose: Master runner: execute workflows 01-21 in order, with pre/post acceptance gates.
#          Supports --steps, --from, --skip-gates flags. Writes master run manifest.
# Inputs:  00_governance/config.yml
#          Command-line arguments (--steps, --from, --skip-gates)
# Outputs: 04_outputs/r/runs/<run_id>/run_manifest.json (master manifest)
#          04_outputs/r/runs/<run_id>/pipeline_log.jsonl
#          Console output with progress bars
# Dependencies: All workflow scripts, 00_governance/acceptance_gates.R, functions_io.R
# Key assumptions: All dependencies installed; raw data exists; config valid
# Notes: Equivalent to run_pipeline.py but R-native. Can also be called FROM run_pipeline.py
#        for mixed Python/R orchestration.
# Status: CRITICAL — Phase 1
# ============================================================================

suppressPackageStartupMessages({
  library(yaml)
  library(jsonlite)
})

source("00_governance/functions_io.R")
source("00_governance/acceptance_gates.R")

# ============================================================================
# Parse arguments
# ============================================================================

args <- commandArgs(trailingOnly = TRUE)
parse_args <- function(args) {
  list(
    steps = "01:21",
    from = NULL,
    run_dir = NULL,   # --run-dir=<path>  resume into an existing run directory
    skip_gates = FALSE,
    stop_on_error = FALSE
  )
}

cli <- parse_args(args)

# Parse --from, --steps, --run-dir, --skip-gates, --stop-on-error
for (arg in args) {
  if (grepl("^--from=", arg)) {
    cli$from <- sub("^--from=", "", arg)
  } else if (grepl("^--steps=", arg)) {
    cli$steps <- sub("^--steps=", "", arg)
  } else if (grepl("^--run-dir=", arg)) {
    cli$run_dir <- sub("^--run-dir=", "", arg)
  } else if (arg == "--skip-gates") {
    cli$skip_gates <- TRUE
  } else if (arg == "--stop-on-error") {
    cli$stop_on_error <- TRUE
  }
}

# Determine step range
step_range <- cli$steps
if (grepl(":", step_range)) {
  parts <- strsplit(step_range, ":")[[1]]
  step_start_num <- as.integer(parts[1])
  step_end_num <- as.integer(parts[2])
} else {
  step_start_num <- as.integer(step_range)
  step_end_num <- as.integer(step_range)
}

if (!is.null(cli$from)) {
  step_start_num <- as.integer(cli$from)
}

# ============================================================================
# Define pipeline steps
# ============================================================================

all_steps <- list(
  list(id = "01", name = "ingest_standardize", script = "01_ingest_standardize.R", phase = 1),
  list(id = "02", name = "spatial_prep", script = "02_spatial_prep.R", phase = 1),
  list(id = "03", name = "qc_spatiotemporal", script = "03_qc_spatiotemporal.R", phase = 1),
  list(id = "04", name = "movement_metrics", script = "04_movement_metrics.R", phase = 1),
  list(id = "05", name = "behavioral_states_hmm", script = "05_behavioral_states_hmm.R", phase = 1),
  list(id = "06", name = "environmental_extraction", script = "06_environmental_extraction.R", phase = 1),
  list(id = "07", name = "resource_selection", script = "07_resource_selection.R", phase = 1),
  list(id = "08", name = "home_range_ctmm", script = "08_home_range_ctmm.R", phase = 1),
  list(id = "09", name = "home_range_legacy_compare", script = "09_home_range_legacy_compare.R", phase = 1),
  list(id = "10", name = "step_selection_amt", script = "10_step_selection_amt.R", phase = 1),
  list(id = "11", name = "connectivity_resistance", script = "11_connectivity_resistance.R", phase = 2),
  list(id = "12", name = "conflict_risk_modeling", script = "12_conflict_risk_modeling.R", phase = 2),
  list(id = "13", name = "first_passage_time", script = "13_first_passage_time.R", phase = 2),
  list(id = "14", name = "movement_synchrony", script = "14_movement_synchrony.R", phase = 2),
  list(id = "15", name = "phenology_analysis", script = "15_phenology_analysis.R", phase = 2),
  list(id = "16", name = "landscape_change", script = "16_landscape_change.R", phase = 3),
  list(id = "17", name = "conflict_hotspots", script = "17_conflict_hotspots.R", phase = 2),
  list(id = "18", name = "home_range_dynamics", script = "18_home_range_dynamics.R", phase = 2),
  list(id = "19", name = "figures_publication", script = "19_figures_publication.R", phase = 1),
  list(id = "20", name = "quarto_report", script = "20_quarto_report.R", phase = 1),
  list(id = "21", name = "export_dashboard", script = "21_export_dashboard.R", phase = 1)
)

# Filter to requested range
steps_to_run <- Filter(function(s) {
  snum <- as.integer(s$id)
  snum >= step_start_num && snum <= step_end_num
}, all_steps)

cat(sprintf("\n=== Elephant Movement Ecology R Pipeline ===\n"))
cat(sprintf("Steps: %d to %d (%d steps total)\n", step_start_num, step_end_num, length(steps_to_run)))
cat(sprintf("Skip gates: %s\n", cli$skip_gates))
cat(sprintf("Stop on error: %s\n", cli$stop_on_error))
cat(sprintf("===========================================\n\n"))

# ============================================================================
# Initialize run
# ============================================================================

config <- load_config()

# If --run-dir supplied, resume into that directory; otherwise create a fresh one.
if (!is.null(cli$run_dir)) {
  run_dir <- normalizePath(cli$run_dir, mustWork = FALSE)
  run_id  <- basename(run_dir)
  cat(sprintf("[RESUME] Reusing existing run directory: %s\n", run_dir))
} else {
  run_id  <- make_run_id()
  run_dir <- normalizePath(file.path("04_outputs/r/runs", run_id), mustWork = FALSE)
}

steps_requested <- sapply(steps_to_run, function(s) s$id)
manifest <- init_run_manifest(run_id, config, steps_requested)

dir.create(run_dir, recursive = TRUE, showWarnings = FALSE)

# Create logger (appends if file already exists)
log_path <- file.path(run_dir, "pipeline_log.jsonl")
log <- create_logger_simple(log_path)

log("00", "Pipeline started: %s", run_id)
log("00", "Steps: %s to %s", step_start_num, step_end_num)

# ============================================================================
# Execute steps
# ============================================================================

for (step in steps_to_run) {
  cat(sprintf("\n[%s] Starting: %s\n", step$id, step$name))

  # Pre-flight gates
  if (!cli$skip_gates) {
    script_path <- file.path("04_workflows", step$script)
    preflight_ok <- run_preflight_gates(
      config = config,
      input_files = NULL,
      packages = NULL,
      strict = cli$stop_on_error,
      log = log,
      step_id = step$id
    )
    if (!preflight_ok) {
      cat(sprintf("[%s] Pre-flight gates failed — skipping\n", step$id))
      manifest <- record_step(manifest, step$id, step$name,
                              Sys.time(), Sys.time(), status = "skipped")
      if (cli$stop_on_error) {
        log("00", "[%s] Stopping pipeline after pre-flight failure", step$id, level = "ERROR")
        break
      }
      next
    }
  }

  # Run the step via Rscript
  step_result <- tryCatch({
    step_start_time <- Sys.time()

    # Build command
    cmd <- sprintf('Rscript --vanilla "04_workflows/%s" "%s" "%s"',
                   step$script, run_dir, log_path)

    cat(sprintf("[%s] Running: %s\n", step$id, step$script))

    exit_code <- system(cmd, ignore.stdout = FALSE, ignore.stderr = FALSE)

    step_end_time <- Sys.time()

    if (exit_code == 0) {
      log("00", "[%s] %s completed successfully", step$id, step$name)
      list(status = "success", start = step_start_time, end = step_end_time)
    } else {
      log("00", "[%s] %s failed with exit code %d", step$id, step$name, exit_code, level = "ERROR")
      if (cli$stop_on_error) {
        stop(sprintf("Step %s failed", step$id))
      }
      list(status = "failed", start = step_start_time, end = step_end_time,
           error = sprintf("Exit code: %d", exit_code))
    }
  }, error = function(e) {
    log("00", "[%s] %s error: %s", step$id, step$name, e$message, level = "ERROR")
    list(status = "failed", start = Sys.time(), end = Sys.time(), error = e$message)
  })

  # Record in manifest
  if (step_result$status == "success") {
    step_dir_path <- file.path(run_dir, sprintf("%s_%s", step$id, tolower(gsub(" ", "_", step$name))))
    output_files <- scan_output_files(step_dir_path)
    manifest <- record_step(manifest, step$id, step$name,
                            step_result$start, step_result$end,
                            status = "success",
                            output_files = output_files)
  } else {
    manifest <- record_step(manifest, step$id, step$name,
                            step_result$start, step_result$end,
                            status = step_result$status,
                            error = step_result$error)
    if (cli$stop_on_error) {
      log("00", "[%s] Stopping pipeline after step failure", step$id, level = "ERROR")
      break
    }
  }
}

# ============================================================================
# Finalize
# ============================================================================

write_run_manifest(manifest, run_dir)

cat(sprintf("\n=== Pipeline Complete ===\n"))
cat(sprintf("Run ID: %s\n", run_id))
cat(sprintf("Run dir: %s\n", run_dir))
cat(sprintf("Steps executed: %d\n", length(manifest$steps_executed)))
cat(sprintf("Steps failed: %d\n", length(manifest$steps_failed)))
cat(sprintf("Steps skipped: %d\n", length(manifest$steps_skipped)))
cat(sprintf("Manifest: %s\n", file.path(run_dir, "run_manifest.json")))
cat(sprintf("========================\n"))
