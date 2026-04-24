# =============================================================================
# Script:  00_governance/acceptance_gates.R
# Purpose: Pre-flight and post-flight acceptance gate functions for the
#          Bhutan Elephant Movement Ecology R pipeline.  Every pipeline step
#          calls preflight_gate() before running and postflight_gate() after,
#          ensuring that data contracts are verified at each stage boundary.
# Outputs: (utility module — gate results are logged; no files written here)
#
# USAGE:
#   source("00_governance/acceptance_gates.R")
#   pre <- preflight_gate(config, required_inputs = c("path/to/input.csv"))
#   if (!pre$passed) stop("Pre-flight failed: ", paste(pre$failures, collapse = "; "))
# =============================================================================

suppressPackageStartupMessages({
  library(sf)
})

# =============================================================================
# preflight_gate
# =============================================================================

#' Run all pre-flight checks before a pipeline step executes.
#'
#' Checks performed:
#' \enumerate{
#'   \item Config is valid (non-NULL list with required top-level keys).
#'   \item All required R packages are loadable via \code{requireNamespace()}.
#'   \item All elements of \code{required_inputs} exist as non-empty files.
#'   \item Raw collar CSVs matching \code{GMC_*.csv} exist in
#'     \code{config$paths$collaring_data_dir}.
#' }
#'
#' @param config          Loaded config list (from
#'   \code{functions_io.R::load_config()}).
#' @param required_inputs Character vector of file paths that must exist and
#'   be non-empty before the step runs.  May be \code{NULL}.
#' @param logger          Optional logging function with signature
#'   \code{function(msg, level, script_name, log_file)}.  When \code{NULL},
#'   \code{message()} / \code{warning()} are used.
#' @return Named list:
#'   \describe{
#'     \item{passed}{Logical — \code{TRUE} if all checks pass.}
#'     \item{failures}{Character vector of failure descriptions (empty when
#'       \code{passed} is \code{TRUE}).}
#'   }
preflight_gate <- function(config,
                           required_inputs = NULL,
                           logger          = NULL) {
  .log <- function(msg, lvl = "INFO") {
    if (!is.null(logger)) {
      logger(msg, level = lvl, script_name = "acceptance_gates.R")
    } else if (lvl == "ERROR" || lvl == "WARN") {
      warning(sprintf("[acceptance_gates.R] %s", msg), call. = FALSE)
    } else {
      message(sprintf("[acceptance_gates.R] %s", msg))
    }
  }

  failures <- character(0)

  # ------------------------------------------------------------------
  # Check 1: config is a valid list with required top-level keys
  # ------------------------------------------------------------------
  required_keys <- c("project", "paths", "crs", "study_area",
                     "data", "analysis", "output", "packages")
  if (is.null(config) || !is.list(config)) {
    failures <- c(failures, "config is NULL or not a list")
  } else {
    missing_keys <- setdiff(required_keys, names(config))
    if (length(missing_keys) > 0) {
      failures <- c(failures, sprintf(
        "config missing required top-level key(s): %s",
        paste(missing_keys, collapse = ", ")
      ))
    }
  }

  # ------------------------------------------------------------------
  # Check 2: required R packages are loadable
  # ------------------------------------------------------------------
  core_packages <- c(
    "sf", "terra", "dplyr", "lubridate", "jsonlite",
    "yaml", "digest", "ggplot2", "readr", "stringr"
  )
  not_available <- core_packages[
    !vapply(core_packages, requireNamespace, logical(1L), quietly = TRUE)
  ]
  if (length(not_available) > 0) {
    failures <- c(failures, sprintf(
      "required package(s) not available: %s",
      paste(not_available, collapse = ", ")
    ))
  }

  # ------------------------------------------------------------------
  # Check 3: required_inputs files exist and are non-empty
  # ------------------------------------------------------------------
  if (!is.null(required_inputs) && length(required_inputs) > 0) {
    for (fp in required_inputs) {
      if (!file.exists(fp)) {
        failures <- c(failures, sprintf("required input not found: %s", fp))
      } else if (file.info(fp)$size == 0L) {
        failures <- c(failures, sprintf("required input is empty (0 bytes): %s", fp))
      }
    }
  }

  # ------------------------------------------------------------------
  # Check 4: raw collar CSVs exist in collaring_data_dir
  # ------------------------------------------------------------------
  if (!is.null(config) && is.list(config)) {
    collar_dir <- config$paths$collaring_data_dir
    if (!is.null(collar_dir) && nchar(collar_dir) > 0) {
      pattern    <- config$paths$collar_pattern
      if (is.null(pattern)) pattern <- "GMC_*.csv"
      collar_csvs <- Sys.glob(file.path(collar_dir, pattern))
      if (length(collar_csvs) == 0L) {
        failures <- c(failures, sprintf(
          "no collar CSVs matching '%s' found in: %s", pattern, collar_dir
        ))
      } else {
        .log(sprintf("Found %d collar CSV(s) in %s.", length(collar_csvs), collar_dir))
      }
    } else {
      failures <- c(failures, "config$paths$collaring_data_dir is not set")
    }
  }

  # ------------------------------------------------------------------
  # Report
  # ------------------------------------------------------------------
  passed <- length(failures) == 0L

  if (passed) {
    .log("preflight_gate: ALL checks passed.")
  } else {
    for (f in failures) {
      .log(sprintf("preflight_gate FAILURE: %s", f), "ERROR")
    }
  }

  return(list(passed = passed, failures = failures))
}

# =============================================================================
# postflight_gate
# =============================================================================

#' Run all post-flight checks after a pipeline step completes.
#'
#' Checks performed for each path in \code{expected_outputs}:
#' \enumerate{
#'   \item File exists in \code{step_dir}.
#'   \item File size is > 0 bytes.
#'   \item If the file is a CSV (.csv): it can be read and has > 0 rows.
#'   \item If the file is an RDS (.rds): it is loadable and the returned
#'     object is non-NULL.
#' }
#'
#' @param step_id          Character — step identifier (e.g., \code{"03"}).
#'   Used only for logging.
#' @param step_dir         Character — path to the step's output directory.
#' @param expected_outputs Character vector of file names (not full paths) or
#'   full paths expected to exist inside \code{step_dir}.  When \code{NULL}
#'   the function only checks that \code{step_dir} exists.
#' @param logger           Optional logging function.
#' @return Named list:
#'   \describe{
#'     \item{passed}{Logical.}
#'     \item{failures}{Character vector of failure descriptions.}
#'   }
postflight_gate <- function(step_id          = "XX",
                            step_dir,
                            expected_outputs = NULL,
                            logger           = NULL) {
  .log <- function(msg, lvl = "INFO") {
    if (!is.null(logger)) {
      logger(msg, level = lvl, script_name = "acceptance_gates.R")
    } else if (lvl == "ERROR" || lvl == "WARN") {
      warning(sprintf("[acceptance_gates.R] %s", msg), call. = FALSE)
    } else {
      message(sprintf("[acceptance_gates.R] %s", msg))
    }
  }

  failures <- character(0)

  # ------------------------------------------------------------------
  # Check 0: step_dir itself exists
  # ------------------------------------------------------------------
  if (!dir.exists(step_dir)) {
    failures <- c(failures, sprintf("step_dir does not exist: %s", step_dir))
    return(list(passed = FALSE, failures = failures))
  }

  # ------------------------------------------------------------------
  # Check outputs
  # ------------------------------------------------------------------
  if (!is.null(expected_outputs) && length(expected_outputs) > 0) {
    for (out in expected_outputs) {
      # Accept both bare filenames and full paths
      fp <- if (file.exists(out)) out else file.path(step_dir, out)

      # Existence
      if (!file.exists(fp)) {
        failures <- c(failures, sprintf("[step %s] output not found: %s", step_id, fp))
        next
      }

      # Size
      if (file.info(fp)$size == 0L) {
        failures <- c(failures, sprintf("[step %s] output is empty (0 bytes): %s", step_id, fp))
        next
      }

      ext <- tolower(tools::file_ext(fp))

      # CSV row check
      if (ext == "csv") {
        n_rows <- tryCatch({
          tmp <- utils::read.csv(fp, nrows = 2L)
          nrow(tmp)
        }, error = function(e) {
          failures <<- c(failures, sprintf(
            "[step %s] CSV not readable: %s — %s", step_id, fp, conditionMessage(e)
          ))
          NA_integer_
        })
        if (!is.na(n_rows) && n_rows == 0L) {
          failures <- c(failures, sprintf("[step %s] CSV has 0 rows: %s", step_id, fp))
        }
      }

      # RDS loadability check
      if (ext == "rds") {
        obj <- tryCatch(
          readRDS(fp),
          error = function(e) {
            failures <<- c(failures, sprintf(
              "[step %s] RDS not loadable: %s — %s", step_id, fp, conditionMessage(e)
            ))
            NULL
          }
        )
        if (is.null(obj)) {
          failures <- c(failures, sprintf("[step %s] RDS loaded as NULL: %s", step_id, fp))
        }
      }
    }
  }

  passed <- length(failures) == 0L

  if (passed) {
    .log(sprintf("postflight_gate [step %s]: ALL checks passed.", step_id))
  } else {
    for (f in failures) {
      .log(sprintf("postflight_gate FAILURE: %s", f), "ERROR")
    }
  }

  return(list(passed = passed, failures = failures))
}

# =============================================================================
# validate_home_range_areas
# =============================================================================

#' Check that home-range area estimates are biologically plausible for elephants.
#'
#' Asian elephant home ranges vary widely (roughly 10–4000 km²) depending on
#' landscape and season.  Values outside \code{[min_km2, max_km2]} are
#' biologically suspect and likely indicate model fitting errors.
#'
#' @param areas_km2 Numeric vector of home-range area estimates in km².
#' @param min_km2   Numeric — lower plausibility threshold (default 10 km²).
#' @param max_km2   Numeric — upper plausibility threshold (default 5000 km²).
#' @return Invisible logical vector — \code{TRUE} for each element within
#'   \code{[min_km2, max_km2]}, \code{FALSE} otherwise.  A \code{warning()}
#'   is emitted for each out-of-range value.
validate_home_range_areas <- function(areas_km2, min_km2 = 10, max_km2 = 5000) {
  if (!is.numeric(areas_km2) || length(areas_km2) == 0L) {
    warning("[acceptance_gates.R] validate_home_range_areas: areas_km2 is empty or non-numeric.")
    return(invisible(logical(0)))
  }

  in_range <- areas_km2 >= min_km2 & areas_km2 <= max_km2

  idx_low  <- which(areas_km2 < min_km2)
  idx_high <- which(areas_km2 > max_km2)

  if (length(idx_low) > 0) {
    warning(sprintf(
      "[acceptance_gates.R] %d home-range area(s) below minimum (%.0f km²): values = %s",
      length(idx_low), min_km2,
      paste(round(areas_km2[idx_low], 2), collapse = ", ")
    ))
  }
  if (length(idx_high) > 0) {
    warning(sprintf(
      "[acceptance_gates.R] %d home-range area(s) above maximum (%.0f km²): values = %s",
      length(idx_high), max_km2,
      paste(round(areas_km2[idx_high], 2), collapse = ", ")
    ))
  }
  if (all(in_range)) {
    message(sprintf(
      "[acceptance_gates.R] validate_home_range_areas: all %d area(s) within [%.0f, %.0f] km².",
      length(areas_km2), min_km2, max_km2
    ))
  }

  return(invisible(in_range))
}

# =============================================================================
# validate_clean_track
# =============================================================================

#' Validate a cleaned GPS track RDS file for structural requirements.
#'
#' Loads the RDS, confirms it is an \code{sf} object, checks for mandatory
#' columns, and verifies that the number of rows meets the minimum threshold.
#'
#' @param clean_track_rds Character — path to the RDS file containing the
#'   cleaned GPS track (expected to be an \code{sf} POINT object).
#' @param min_rows        Integer — minimum acceptable number of rows / fixes.
#'   Defaults to 100.
#' @return Named list:
#'   \describe{
#'     \item{passed}{Logical.}
#'     \item{failures}{Character vector of failure descriptions.}
#'   }
validate_clean_track <- function(clean_track_rds, min_rows = 100L) {
  failures <- character(0)

  # ------------------------------------------------------------------
  # File existence
  # ------------------------------------------------------------------
  if (!file.exists(clean_track_rds)) {
    return(list(
      passed   = FALSE,
      failures = sprintf("clean track RDS not found: %s", clean_track_rds)
    ))
  }

  # ------------------------------------------------------------------
  # Loadability
  # ------------------------------------------------------------------
  obj <- tryCatch(
    readRDS(clean_track_rds),
    error = function(e) {
      failures <<- c(failures, sprintf(
        "clean track RDS not loadable: %s", conditionMessage(e)
      ))
      NULL
    }
  )
  if (is.null(obj)) {
    return(list(passed = FALSE, failures = failures))
  }

  # ------------------------------------------------------------------
  # Must be an sf object
  # ------------------------------------------------------------------
  if (!inherits(obj, "sf")) {
    failures <- c(failures, sprintf(
      "clean track RDS is not an sf object (class: %s)", paste(class(obj), collapse = ", ")
    ))
    return(list(passed = FALSE, failures = failures))
  }

  # ------------------------------------------------------------------
  # Required columns
  # ------------------------------------------------------------------
  required_cols <- c("id", "datetime_utc", "latitude", "longitude", "geometry")
  missing_cols  <- setdiff(required_cols, names(obj))
  if (length(missing_cols) > 0) {
    failures <- c(failures, sprintf(
      "clean track missing required column(s): %s",
      paste(missing_cols, collapse = ", ")
    ))
  }

  # ------------------------------------------------------------------
  # Minimum row count
  # ------------------------------------------------------------------
  if (nrow(obj) < min_rows) {
    failures <- c(failures, sprintf(
      "clean track has only %d rows (minimum required: %d)", nrow(obj), min_rows
    ))
  }

  passed <- length(failures) == 0L

  if (passed) {
    message(sprintf(
      "[acceptance_gates.R] validate_clean_track: passed (%d rows, %d columns).",
      nrow(obj), ncol(obj)
    ))
  } else {
    for (f in failures) {
      warning(sprintf("[acceptance_gates.R] validate_clean_track FAILURE: %s", f),
              call. = FALSE)
    }
  }

  return(list(passed = passed, failures = failures))
}

# =============================================================================
# run_gate
# =============================================================================

#' Execute a gate function and log its result.
#'
#' A thin wrapper that calls an acceptance gate function (\code{gate_fn}),
#' logs whether it passed or failed, and optionally stops execution on
#' failure.  Designed to be the single call-site for all gate invocations in
#' pipeline scripts, keeping error handling consistent.
#'
#' @param gate_fn         A function that returns a named list with at least
#'   \code{$passed} (logical) and \code{$failures} (character vector).
#'   Typically \code{preflight_gate} or \code{postflight_gate}.
#' @param ...             Additional arguments forwarded to \code{gate_fn()}.
#' @param stop_on_failure Logical — if \code{TRUE}, calls \code{stop()} when
#'   \code{gate_fn} returns \code{passed = FALSE}.  Defaults to
#'   \code{FALSE}.
#' @param logger          Optional logging function.
#' @return The list returned by \code{gate_fn(...)}, invisibly.
run_gate <- function(gate_fn, ..., stop_on_failure = FALSE, logger = NULL) {
  .log <- function(msg, lvl = "INFO") {
    if (!is.null(logger)) {
      logger(msg, level = lvl, script_name = "acceptance_gates.R")
    } else if (lvl %in% c("ERROR", "WARN")) {
      warning(sprintf("[acceptance_gates.R] %s", msg), call. = FALSE)
    } else {
      message(sprintf("[acceptance_gates.R] %s", msg))
    }
  }

  result <- tryCatch(
    gate_fn(...),
    error = function(e) {
      list(
        passed   = FALSE,
        failures = sprintf("gate_fn threw an error: %s", conditionMessage(e))
      )
    }
  )

  if (isTRUE(result$passed)) {
    .log("run_gate: gate PASSED.", "INFO")
  } else {
    fail_str <- paste(result$failures, collapse = "; ")
    .log(sprintf("run_gate: gate FAILED — %s", fail_str), "ERROR")
    if (stop_on_failure) {
      stop(sprintf("[acceptance_gates.R] Gate failure: %s", fail_str))
    }
  }

  return(invisible(result))
}

# =============================================================================
# Pipeline-level preflight wrapper
# =============================================================================

#' Run pre-flight checks for a pipeline step and return a single logical.
#'
#' This is the function called by 99_run_pipeline.R before each step.
#' It delegates to preflight_gate() and returns TRUE/FALSE so the pipeline
#' can decide whether to skip the step.
#'
#' @param config       Config list from load_config().
#' @param input_files  Character vector of required input file paths, or NULL.
#' @param packages     Character vector of required package names, or NULL.
#' @param strict       Logical — if TRUE, treat gate failure as fatal.
#' @param log          Logger function from create_logger_simple(), or NULL.
#' @param step_id      Character step ID used in log messages.
#' @return Logical — TRUE if all checks passed, FALSE otherwise.
run_preflight_gates <- function(config,
                                input_files = NULL,
                                packages    = NULL,
                                strict      = FALSE,
                                log         = NULL,
                                step_id     = "XX") {
  result <- tryCatch(
    preflight_gate(config, required_inputs = input_files, logger = NULL),
    error = function(e) list(passed = FALSE, failures = e$message)
  )

  if (!is.null(log)) {
    if (isTRUE(result$passed)) {
      log(step_id, "Pre-flight OK")
    } else {
      log(step_id,
          "Pre-flight FAILED: %s",
          paste(result$failures, collapse = "; "),
          level = "WARN")
    }
  }

  if (strict && !isTRUE(result$passed)) {
    stop(sprintf("[Step %s] Pre-flight gate failure: %s",
                 step_id, paste(result$failures, collapse = "; ")))
  }

  isTRUE(result$passed)
}
