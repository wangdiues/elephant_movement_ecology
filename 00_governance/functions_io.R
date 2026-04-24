# =============================================================================
# Script:  00_governance/functions_io.R
# Purpose: Shared I/O utilities for the Bhutan Elephant Movement Ecology
#          R pipeline — logging, run manifests, session capture, config
#          loading, and file-existence checks.
# Outputs: (utility module — no direct file output; called by pipeline scripts)
#
# USAGE:
#   source("00_governance/functions_io.R")
#   config  <- load_config()
#   run_id  <- make_run_id()
#   run_dir <- make_run_dir(config$paths$r_runs_dir, run_id)
# =============================================================================

suppressPackageStartupMessages({
  library(jsonlite)
  library(yaml)
  library(digest)
})

# Null-coalescing operator: return lhs if non-NULL, else rhs
`%||%` <- function(lhs, rhs) if (!is.null(lhs)) lhs else rhs

# =============================================================================
# Logging
# =============================================================================

#' Write a timestamped JSON log entry to the console and optionally a .jsonl file.
#'
#' Each call emits one JSON object per line (JSONL format) with the following
#' fields: \code{timestamp} (ISO 8601), \code{level}, \code{script},
#' \code{message}, and \code{memory_mb} (current R session RSS, via gc()).
#'
#' @param msg       Character string — the log message.
#' @param level     Log level: one of "DEBUG", "INFO", "WARN", "ERROR".
#'   Defaults to "INFO".
#' @param script_name Optional character string identifying the calling script
#'   (e.g., "01_ingest_standardize").  Included in the \code{script} field.
#' @param log_file  Optional path to a .jsonl file.  If non-NULL, the entry is
#'   appended (not overwritten).  The directory is created if it does not
#'   exist.
#' @return Invisible NULL.
log_message <- function(msg,
                        level       = "INFO",
                        script_name = NULL,
                        log_file    = NULL) {
  ts  <- format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z")
  mem <- get_memory_mb()

  entry <- list(
    timestamp = ts,
    level     = level,
    script    = if (is.null(script_name)) "" else script_name,
    message   = as.character(msg),
    memory_mb = mem
  )

  # Console output
  cat(sprintf("[%s] %s%s\n",
              level,
              if (!is.null(script_name)) paste0(script_name, ": ") else "",
              msg))

  # JSONL file output (append)
  if (!is.null(log_file)) {
    tryCatch({
      dir.create(dirname(log_file), recursive = TRUE, showWarnings = FALSE)
      line <- jsonlite::toJSON(entry, auto_unbox = TRUE, na = "null")
      cat(line, file = log_file, append = TRUE, sep = "\n")
    }, error = function(e) {
      warning(sprintf("[functions_io.R] Failed to append to log file '%s': %s",
                      log_file, conditionMessage(e)))
    })
  }

  return(invisible(NULL))
}

# =============================================================================
# Run manifest
# =============================================================================

#' Initialise a run manifest data structure.
#'
#' Creates the list skeleton for a run manifest that is incrementally updated
#' during the pipeline run and finally serialised to \code{run_manifest.json}
#' by \code{save_manifest()}.
#'
#' @param run_id          Character string — run identifier, e.g.
#'   \code{"run_20260408_143022"}.
#' @param config          Loaded config list (from \code{load_config()}).
#'   Used to hash the config file and capture key settings.
#' @param steps_requested Character vector of step IDs requested by the caller
#'   (e.g., \code{c("01", "02", "03")}).
#' @return Named list representing the run manifest.
init_run_manifest <- function(run_id, config, steps_requested) {
  config_path <- attr(config, "config_path")
  if (is.null(config_path)) config_path <- "00_governance/config.yml"

  cfg_hash <- tryCatch(
    digest::digest(config_path, algo = "sha256", file = TRUE),
    error = function(e) NA_character_
  )

  # Capture installed versions for the key analysis packages
  key_pkgs <- c(
    "sf", "terra", "ctmm", "momentuHMM", "amt",
    "adehabitatHR", "move2", "ggplot2", "dplyr", "lubridate"
  )
  pkg_versions <- lapply(setNames(key_pkgs, key_pkgs), function(p) {
    tryCatch(as.character(utils::packageVersion(p)), error = function(e) NA_character_)
  })

  manifest <- list(
    run_id           = run_id,
    start_time       = format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z"),
    steps_requested  = steps_requested,
    steps_executed   = character(0),
    steps_skipped    = character(0),
    steps_failed     = character(0),
    config_hash      = cfg_hash,
    r_version        = R.version.string,
    package_versions = pkg_versions,
    outputs          = list(),
    status           = "running"
  )

  return(manifest)
}

#' Update a run manifest after a step completes.
#'
#' Appends the step's outcome to the appropriate tracking vector
#' (\code{steps_executed} or \code{steps_failed}) and records an entry in
#' the manifest's \code{outputs} list.
#'
#' @param manifest Named list — the current run manifest.
#' @param step_id  Character string — step identifier (e.g., \code{"03"}).
#' @param status   One of \code{"success"}, \code{"skipped"}, or
#'   \code{"failed"}.
#' @param outputs  Optional named list of output paths produced by the step.
#' @param summary  Optional named list of step-specific summary statistics
#'   (e.g., n_rows, duration_sec).
#' @return Updated manifest list.
update_manifest <- function(manifest,
                            step_id,
                            status,
                            outputs = NULL,
                            summary = NULL) {
  step_entry <- list(
    step_id    = step_id,
    status     = status,
    updated_at = format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z"),
    outputs    = if (is.null(outputs)) list() else outputs,
    summary    = if (is.null(summary)) list() else summary
  )

  # Append to appropriate tracking vector
  if (status == "success") {
    manifest$steps_executed <- c(manifest$steps_executed, step_id)
  } else if (status == "skipped") {
    manifest$steps_skipped <- c(manifest$steps_skipped, step_id)
  } else {
    manifest$steps_failed <- c(manifest$steps_failed, step_id)
  }

  # Record in the outputs list
  manifest$outputs <- c(manifest$outputs, list(step_entry))

  return(manifest)
}

#' Serialise the run manifest to run_manifest.json.
#'
#' Marks the manifest as complete (or partial if any steps failed), sets
#' \code{end_time}, and writes to \code{<run_dir>/run_manifest.json} using
#' \code{jsonlite::write_json()}.
#'
#' @param manifest Named list — the run manifest (from \code{init_run_manifest()}).
#' @param run_dir  Character string — path to the run's root output directory.
#' @return Invisible path to the written JSON file.
save_manifest <- function(manifest, run_dir) {
  manifest$end_time <- format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z")
  manifest$status   <- if (length(manifest$steps_failed) == 0) "complete" else "partial"

  dir.create(run_dir, recursive = TRUE, showWarnings = FALSE)
  out_path <- file.path(run_dir, "run_manifest.json")

  jsonlite::write_json(manifest,
                       out_path,
                       auto_unbox   = TRUE,
                       pretty       = TRUE,
                       na           = "null",
                       digits       = 10)

  message(sprintf("[functions_io.R] Manifest written: %s", out_path))
  return(invisible(out_path))
}

# =============================================================================
# Step summary
# =============================================================================

#' Write a per-step run_summary.json to a step output directory.
#'
#' Serialises an arbitrary summary list alongside standard metadata
#' (script name, completion time).  Complements the top-level run manifest.
#'
#' @param summary_list Named list of step-level statistics and metadata to
#'   record (e.g., n_rows_in, n_rows_out, duration_sec).
#' @param step_dir     Character string — path to the step's output directory.
#'   Created if it does not exist.
#' @param script_name  Character string — name of the calling script (for
#'   provenance).
#' @return Invisible path to the written JSON file.
write_run_summary <- function(summary_list, step_dir, script_name) {
  dir.create(step_dir, recursive = TRUE, showWarnings = FALSE)

  summary_list[["script"]]       <- script_name
  summary_list[["completed_at"]] <- format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z")
  summary_list[["r_version"]]    <- R.version.string

  out_path <- file.path(step_dir, "run_summary.json")
  jsonlite::write_json(summary_list,
                       out_path,
                       auto_unbox = TRUE,
                       pretty     = TRUE,
                       na         = "null",
                       digits     = 10)

  message(sprintf("[functions_io.R] Step summary written: %s", out_path))
  return(invisible(out_path))
}

# =============================================================================
# Run ID and run directory
# =============================================================================

#' Generate a run identifier string from the current system time.
#'
#' Produces a string in the format \code{"run_YYYYMMDD_HHMMSS"}, e.g.
#' \code{"run_20260408_143022"}.  Suitable for use as a directory name.
#'
#' @return Character string.
make_run_id <- function() {
  format(Sys.time(), "run_%Y%m%d_%H%M%S")
}

#' Create the full directory tree for a pipeline run.
#'
#' Builds \code{<r_runs_dir>/<run_id>/} and one sub-directory per pipeline
#' step, following the canonical blueprint (steps 01–21).  All directories
#' are created with \code{dir.create(..., recursive = TRUE)}.
#'
#' @param r_runs_dir Character string — path to the R_runs parent directory
#'   (e.g., \code{"04_outputs/r/runs"}).
#' @param run_id Character string — the run identifier from
#'   \code{make_run_id()}.
#' @return Invisible character string — absolute path to the run directory.
make_run_dir <- function(r_runs_dir, run_id) {
  run_dir <- file.path(r_runs_dir, run_id)

  step_subdirs <- c(
    "01_ingest_standardize",
    "02_qc_clean",
    "03_movement_metrics",
    "04_hmm_states",
    "05_home_ranges",
    "06_environmental_extraction",
    "07_rsf",
    "08_issf",
    "09_connectivity",
    "10_social_network",
    "11_conflict_risk",
    "12_seasonal_analysis",
    "13_phenology",
    "14_first_passage_time",
    "15_dbbmm",
    "16_distance_roads_rivers",
    "17_population_density",
    "18_friction_corridors",
    "19_figures",
    "20_tables",
    "21_export_dashboard"
  )

  for (sub in step_subdirs) {
    dir.create(file.path(run_dir, sub), recursive = TRUE, showWarnings = FALSE)
  }

  message(sprintf("[functions_io.R] Run directory created: %s", run_dir))
  return(invisible(normalizePath(run_dir, mustWork = FALSE)))
}

# =============================================================================
# Config loading
# =============================================================================

#' Load and resolve the central YAML configuration file.
#'
#' Reads \code{config.yml} with \code{yaml::read_yaml()}, resolves all
#' relative paths under \code{paths:} to absolute paths using the project
#' root (inferred from the location of \code{config_path}), and attaches the
#' resolved config path as an attribute for downstream hashing.
#'
#' @param config_path Character string — path to \code{config.yml}.
#'   Defaults to \code{"00_governance/config.yml"}.
#' @return Named list representing the full configuration.  All path strings
#'   under \code{config$paths} are absolute.
#' @seealso \code{resolve_paths()}
load_config <- function(config_path = "00_governance/config.yml") {
  if (!file.exists(config_path)) {
    stop(sprintf("[functions_io.R] Config file not found: %s", config_path))
  }

  config <- tryCatch(
    yaml::read_yaml(config_path),
    error = function(e) stop(sprintf(
      "[functions_io.R] Failed to parse config.yml: %s", conditionMessage(e)
    ))
  )

  # Detect project root from config file location
  cfg_dir      <- normalizePath(dirname(config_path), mustWork = TRUE)
  project_root <- normalizePath(dirname(cfg_dir), mustWork = FALSE)

  # Populate config$paths from config$project (path-related keys live there in YAML)
  if (is.null(config$paths)) config$paths <- list()
  config$paths$project_root <- project_root

  non_path_keys <- c("name", "description", "run_id", "seed")
  for (k in names(config$project)) {
    if (k %in% non_path_keys) next
    config$paths[[k]] <- config$project[[k]]
  }

  config <- resolve_paths(config)

  # Attach provenance attribute used by init_run_manifest()
  attr(config, "config_path") <- normalizePath(config_path, mustWork = FALSE)

  return(config)
}

#' Resolve all relative path strings in config$paths to absolute paths.
#'
#' Uses \code{config$paths$project_root} as the anchor.  Relative path
#' strings are joined with the project root via \code{file.path()} and
#' normalised.  Nested sub-lists (e.g., \code{environmental_files}) are
#' left as-is and resolved in the scripts that consume them.
#'
#' @param config Named list — the loaded config (from \code{load_config()}).
#' @return config with all scalar string values in \code{config$paths}
#'   converted to absolute paths (except \code{collar_pattern},
#'   \code{environmental_files}, and \code{vector_files} which are file
#'   names / globs, not directory paths).
resolve_paths <- function(config) {
  root <- config$paths$project_root
  skip_keys <- c("project_root", "collar_pattern",
                 "environmental_files", "vector_files")

  for (key in names(config$paths)) {
    if (key %in% skip_keys) next
    val <- config$paths[[key]]
    if (is.character(val) && length(val) == 1L) {
      config$paths[[key]] <- normalizePath(file.path(root, val), mustWork = FALSE)
    }
  }

  return(config)
}

# =============================================================================
# Session info
# =============================================================================

#' Save sessionInfo() as an RDS to a step output directory.
#'
#' Useful for reproducibility: every step can record its exact R session state.
#'
#' @param step_dir Character string — path to the step's output directory.
#'   Created if it does not exist.
#' @return Invisible path to the written RDS file.
save_step_session <- function(step_dir) {
  dir.create(step_dir, recursive = TRUE, showWarnings = FALSE)
  out_path <- file.path(step_dir, "session_info.rds")
  saveRDS(utils::sessionInfo(), out_path)
  return(invisible(out_path))
}

# =============================================================================
# File checks
# =============================================================================

#' Check that a required input file exists and is non-empty.
#'
#' Logs an ERROR-level message via \code{log_message()} if the file is
#' missing and optionally stops execution.
#'
#' @param path          Character string — absolute or relative file path.
#' @param script_name   Character string — name of the calling script
#'   (used in the log entry).
#' @param stop_on_missing Logical.  If \code{TRUE} (default), calls
#'   \code{stop()} when the file is absent.  If \code{FALSE}, returns
#'   \code{FALSE} silently (the caller must handle the failure).
#' @return Logical — \code{TRUE} if the file exists and has size > 0,
#'   \code{FALSE} otherwise.
check_input_file <- function(path, script_name, stop_on_missing = TRUE) {
  exists_ok <- file.exists(path)
  size_ok   <- exists_ok && (file.info(path)$size > 0L)

  if (!exists_ok) {
    msg <- sprintf("Required input file not found: %s", path)
    log_message(msg, level = "ERROR", script_name = script_name)
    if (stop_on_missing) stop(msg)
    return(FALSE)
  }

  if (!size_ok) {
    msg <- sprintf("Required input file is empty (0 bytes): %s", path)
    log_message(msg, level = "ERROR", script_name = script_name)
    if (stop_on_missing) stop(msg)
    return(FALSE)
  }

  return(TRUE)
}

# =============================================================================
# Memory helper
# =============================================================================

#' Return the current R session's memory usage in megabytes.
#'
#' Calls \code{gc()} to obtain the "used" Vcells figure and converts to MB.
#' This is a conservative lower bound (does not include all OS-allocated
#' memory), but is portable and does not require external packages.
#'
#' @return Numeric scalar — memory used in MB, rounded to one decimal place.
get_memory_mb <- function() {
  gc_info <- gc(verbose = FALSE)
  # gc() returns a matrix; row "Vcells" col "used" is in cells of 8 bytes
  mem_bytes <- gc_info["Vcells", "used"] * 8
  round(mem_bytes / 1024^2, 1)
}

# =============================================================================
# Logger factory
# =============================================================================

#' Create a simple logger closure bound to a log file.
#'
#' Returns a function \code{log(script_id, fmt, ..., level="INFO")} that
#' formats a message with \code{sprintf(fmt, ...)} and calls
#' \code{log_message()}.  This is the standard pattern used by all
#' 04_workflows/ scripts.
#'
#' @param log_file Path to the .jsonl log file (created/appended by each call).
#' @return A function with signature \code{(script_id, fmt, ..., level="INFO")}.
create_logger_simple <- function(log_file) {
  dir.create(dirname(log_file), recursive = TRUE, showWarnings = FALSE)
  function(script_id, fmt, ..., level = "INFO") {
    msg <- if (...length() > 0) sprintf(fmt, ...) else as.character(fmt)
    log_message(msg, level = level, script_name = script_id, log_file = log_file)
  }
}

# =============================================================================
# Manifest step recording
# =============================================================================

#' Record a completed pipeline step into the run manifest.
#'
#' @param manifest    Named list — the run manifest.
#' @param step_id     Character step ID, e.g. "01".
#' @param step_name   Human-readable step name.
#' @param start_time  POSIXct start time.
#' @param end_time    POSIXct end time.
#' @param status      One of "success", "failed", "skipped".
#' @param output_files Optional list of output file records.
#' @param error       Optional error message string.
#' @return Updated manifest list.
record_step <- function(manifest, step_id, step_name,
                        start_time, end_time,
                        status = "success",
                        output_files = NULL,
                        error = NULL) {
  record <- list(
    step_id      = step_id,
    step_name    = step_name,
    start_time   = format(start_time, "%Y-%m-%dT%H:%M:%S"),
    end_time     = format(end_time,   "%Y-%m-%dT%H:%M:%S"),
    duration_sec = round(as.numeric(difftime(end_time, start_time, units = "secs")), 1),
    status       = status,
    output_files = if (!is.null(output_files)) output_files else list(),
    error        = if (!is.null(error)) error else NULL
  )

  if (status == "success") {
    manifest$steps_executed <- c(manifest$steps_executed, step_id)
  } else if (status == "skipped") {
    manifest$steps_skipped <- c(manifest$steps_skipped, step_id)
  } else {
    manifest$steps_failed <- c(manifest$steps_failed, step_id)
  }

  if (is.null(manifest$steps)) manifest$steps <- list()
  manifest$steps[[step_id]] <- record
  manifest
}

# =============================================================================
# Output file scanner
# =============================================================================

#' Scan a step output directory and return a list of file records.
#'
#' @param step_dir Path to the step output directory.
#' @return List of lists, each with path, size_bytes, modified.
scan_output_files <- function(step_dir) {
  if (!dir.exists(step_dir)) return(list())
  files <- list.files(step_dir, recursive = TRUE, full.names = TRUE)
  lapply(files, function(f) {
    info <- file.info(f)
    list(
      path       = f,
      size_bytes = as.integer(info$size),
      modified   = format(info$mtime, "%Y-%m-%dT%H:%M:%S")
    )
  })
}

# =============================================================================
# Safe file writers
# =============================================================================

#' Save an R object as RDS, creating parent directories as needed.
#'
#' @param obj     Any R object.
#' @param path    Destination file path (.rds).
#' @return Invisible path written.
write_rds_safe <- function(obj, path) {
  dir.create(dirname(path), recursive = TRUE, showWarnings = FALSE)
  saveRDS(obj, path)
  message(sprintf("[functions_io.R] Written: %s", path))
  invisible(path)
}

#' Load a raster cache saved by 02_spatial_prep.
#'
#' Supports either a legacy list of SpatRaster objects or the newer
#' file-backed cache format (named character vector / list of file paths).
#'
#' @param path Path to raster_stack.rds.
#' @return A named list of terra::SpatRaster objects.
load_raster_cache <- function(path) {
  if (!file.exists(path)) {
    stop(sprintf("[functions_io.R] Raster cache not found: %s", path))
  }

  cache <- readRDS(path)

  if (inherits(cache, "SpatRaster")) {
    nm <- names(cache)
    out <- lapply(seq_len(terra::nlyr(cache)), function(i) cache[[i]])
    names(out) <- if (!is.null(nm) && length(nm) == length(out)) nm else paste0("layer_", seq_along(out))
    return(out)
  }

  if (is.list(cache) && length(cache) > 0 && all(vapply(cache, inherits, logical(1), "SpatRaster"))) {
    return(cache)
  }

  if (is.character(cache) || (is.list(cache) && all(vapply(cache, is.character, logical(1))))) {
    cache_paths <- unlist(cache, use.names = TRUE)
    out <- lapply(cache_paths, terra::rast)
    names(out) <- names(cache_paths)
    return(out)
  }

  stop(sprintf("[functions_io.R] Unsupported raster cache format in %s", path))
}

#' Count raster layers across a raster cache.
#'
#' @param raster_cache Named list of SpatRaster objects.
#' @return Integer count of layers.
count_raster_layers <- function(raster_cache) {
  sum(vapply(raster_cache, function(x) as.integer(terra::nlyr(x)), integer(1)))
}

#' Return raster cache names.
#'
#' @param raster_cache Named list of SpatRaster objects.
#' @return Character vector.
raster_cache_names <- function(raster_cache) {
  names(raster_cache) %||% character(0)
}

#' Save an sf object to GeoPackage or shapefile, creating parent directories.
#'
#' @param sf_obj  sf object to write.
#' @param path    Destination file path (.gpkg, .shp, etc.).
#' @param layer   Layer name for GeoPackage (default: "data").
#' @return Invisible path written.
write_sf_safe <- function(sf_obj, path, layer = "data") {
  dir.create(dirname(path), recursive = TRUE, showWarnings = FALSE)
  sf::st_write(sf_obj, path, layer = layer, delete_layer = TRUE, quiet = TRUE)
  message(sprintf("[functions_io.R] Written: %s", path))
  invisible(path)
}

#' Write a data frame to CSV, creating parent directories as needed.
#'
#' @param df   Data frame to write.
#' @param path Destination file path (.csv).
#' @return Invisible path written.
write_csv_safe <- function(df, path) {
  dir.create(dirname(path), recursive = TRUE, showWarnings = FALSE)
  utils::write.csv(df, path, row.names = FALSE)
  message(sprintf("[functions_io.R] Written: %s", path))
  invisible(path)
}

#' Save sessionInfo() RDS to step output directory.
#'
#' @param step_dir Directory to write session_info.rds into.
#' @return Invisible path written.
capture_session_info <- function(step_dir) {
  dir.create(step_dir, recursive = TRUE, showWarnings = FALSE)
  out_path <- file.path(step_dir, "session_info.rds")
  saveRDS(utils::sessionInfo(), out_path)
  invisible(out_path)
}

# =============================================================================
# Write run manifest (finalising wrapper around save_manifest)
# =============================================================================

#' Finalise and write the run manifest JSON to run_dir/run_manifest.json.
#'
#' Sets manifest$status and manifest$end_time before calling save_manifest().
#'
#' @param manifest Named list — the run manifest.
#' @param run_dir  Path to the run directory.
write_run_manifest <- function(manifest, run_dir) {
  manifest$status   <- if (length(manifest$steps_failed) == 0) "complete" else "failed"
  manifest$end_time <- format(Sys.time(), "%Y-%m-%dT%H:%M:%S")
  save_manifest(manifest, run_dir)
}
