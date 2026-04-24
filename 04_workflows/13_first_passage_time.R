# ============================================================================
# Script: 04_workflows/13_first_passage_time.R
# Purpose: Compute first passage time (FPT) to identify area-restricted search behavior.
#          Optimize search radius per elephant to find characteristic scale of movement.
# Inputs:  04_outputs/r/runs/<run_id>/01_ingest_standardize/clean_track.rds
#          00_governance/config.yml
# Outputs: 04_outputs/r/runs/<run_id>/13_first_passage_time/fpt_trajectories.csv
#          04_outputs/r/runs/<run_id>/13_first_passage_time/optimal_radius.csv
#          04_outputs/r/runs/<run_id>/13_first_passage_time/fpt_figures.png
#          04_outputs/r/runs/<run_id>/13_first_passage_time/run_summary.json
# Dependencies: adehabitatLT, dplyr, ggplot2, yaml, 00_governance/functions_io.R
# Key assumptions: FPT is computed on projected coordinates (meters) for meaningful radius values.
#                  Area-restricted search behavior manifests as peaks in the FPT-radius relationship.
#                  Each elephant may have a different characteristic spatial scale.
# Notes: adehabitatLT provides ltraj class and FPT computation.
#        FPT analysis helps identify the spatial scale at which elephants exhibit
#        intensive foraging / searching behavior.
#        [PLACEHOLDER] Radius range for optimization may need adjustment based on
#        GPS fix interval and movement scale of the study animals.
# Status: CRITICAL — Phase 2
# ============================================================================

suppressPackageStartupMessages({
  library(adehabitatLT)
  library(dplyr)
  library(tidyr)
  library(ggplot2)
  library(yaml)
  library(jsonlite)
})

source("00_governance/functions_io.R")
source("00_governance/functions_spatial.R")

config <- load_config()
params <- config$analysis
target_crs <- config$crs$bhutan_national_grid

args <- commandArgs(trailingOnly = TRUE)
run_dir <- if (length(args) >= 1 && nchar(args[1]) > 0) args[1] else NULL
log <- if (length(args) >= 2 && args[2] != "") {
  create_logger_simple(args[2])
} else {
  create_logger_simple("04_outputs/r/runs/temp/pipeline_log.jsonl")
}

if (!is.null(run_dir)) {
  step_dir <- file.path(run_dir, "13_first_passage_time")
  track_rds <- file.path(run_dir, "01_ingest_standardize", "clean_track.rds")
} else {
  run_id <- format(Sys.time(), "run_%Y%m%d_%H%M%S")
  step_dir <- file.path("04_outputs/r/runs", run_id, "13_first_passage_time")
  latest_run <- list.files("04_outputs/r/runs", pattern = "^run_", full.names = TRUE)
  if (length(latest_run) > 0) {
    latest_run <- latest_run[length(latest_run)]
    track_rds <- file.path(latest_run, "01_ingest_standardize", "clean_track.rds")
  } else {
    stop("No run directory found. Run step 01 first.")
  }
}

dir.create(step_dir, recursive = TRUE, showWarnings = FALSE)
dir.create(file.path(step_dir, "figures"), recursive = TRUE, showWarnings = FALSE)
step_start <- Sys.time()
log("13", "Starting: first_passage_time")

# ---- Check inputs ----
if (!file.exists(track_rds)) {
  log("13", "Track not found: %s", track_rds, level = "WARN")
  run_summary <- list(
    step = "13_first_passage_time",
    status = "skipped",
    reason = "clean_track.rds not found",
    start_time = format(step_start, "%Y-%m-%dT%H:%M:%S%z"),
    end_time = format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z")
  )
  write_json(run_summary, file.path(step_dir, "run_summary.json"), auto_unbox = TRUE, pretty = TRUE)
  capture_session_info(step_dir)
  quit(save = "no", status = 0)
}

track_sf <- readRDS(track_rds)
elephant_ids <- unique(track_sf$elephant_id)
log("13", "Loaded track: %d fixes, %d elephants", nrow(track_sf), length(elephant_ids))

# ---- Project to metric CRS ----
track_proj <- project_to_bhutan_grid(track_sf)
coords <- st_coordinates(track_proj)

# ---- FPT analysis per elephant ----
fpt_results <- list()
optimal_radii <- list()
fpt_plots <- list()

# [PLACEHOLDER] Radius range should be adjusted based on fix interval and movement scale.
# Default: 100m to 5000m in 25 steps. For elephants with large home ranges,
# consider extending to 10,000m or more.
radius_min <- params$fpt_radius_min %||% 100
radius_max <- params$fpt_radius_max %||% 5000
n_radii <- params$fpt_n_radii %||% 25
radii <- seq(radius_min, radius_max, length.out = n_radii)

log("13", "FPT radius range: %d to %d m (%d steps)", radius_min, radius_max, n_radii)

for (eid in elephant_ids) {
  log("13", "Processing %s...", eid)

  eid_data <- track_proj[track_proj$elephant_id == eid, ]
  n_fixes <- nrow(eid_data)

  if (n_fixes < 30) {
    log("13", "  %s: too few fixes (%d) for FPT — skipping", eid, n_fixes, level = "WARN")
    next
  }

  eid_coords <- st_coordinates(eid_data)

  # Create ltraj object
  # as.ltraj() requires POSIXct dates; strip timestamp from infolocs to
  # avoid column-name conflicts with ltraj internals.
  ts_posix <- tryCatch(
    as.POSIXct(eid_data$timestamp, tz = "UTC"),
    error = function(e) NULL
  )
  if (is.null(ts_posix) || all(is.na(ts_posix))) {
    log("13", "  %s: Cannot parse timestamps as POSIXct — skipping", eid, level = "WARN")
    next
  }
  infolocs_df <- sf::st_drop_geometry(eid_data)
  infolocs_df <- infolocs_df[, !names(infolocs_df) %in%
      c("timestamp", "datetime_utc", "x", "y", "date"), drop = FALSE]

  ltraj_obj <- tryCatch({
    adehabitatLT::as.ltraj(
      xy = eid_coords[, 1:2, drop = FALSE],
      date = ts_posix,
      id = eid,
      typeII = TRUE,  # Irregular time steps
      infolocs = infolocs_df
    )
  }, error = function(e) {
    log("13", "  %s: Failed to create ltraj: %s", eid, e$message, level = "WARN")
    NULL
  })

  if (is.null(ltraj_obj)) {
    log("13", "  %s: Skipping — could not create ltraj", eid, level = "WARN")
    next
  }

  # ---- Compute FPT across radius range ----
  # adehabitatLT::fpt() returns a list (one element per burst).
  # Each element is a data frame: rows = locations, columns = one per radius.
  fpt_result <- tryCatch({
    adehabitatLT::fpt(ltraj_obj, radii = radii, units = "hours")
  }, error = function(e) {
    log("13", "  %s: FPT computation failed: %s", eid, e$message, level = "WARN")
    NULL
  })

  if (is.null(fpt_result)) {
    log("13", "  %s: Skipping — FPT computation failed", eid, level = "WARN")
    next
  }

  # Combine bursts; columns are radius values
  fpt_mat <- do.call(rbind, fpt_result)
  fpt_mat <- as.data.frame(fpt_mat)
  colnames(fpt_mat) <- round(radii, 1)

  # Long format for saving: fix_index, radius, fpt, elephant_id
  fpt_long <- tidyr::pivot_longer(
    cbind(fpt_mat, fix_index = seq_len(nrow(fpt_mat))),
    cols = -fix_index,
    names_to = "radius_m",
    values_to = "fpt_hours"
  )
  fpt_long$radius_m <- as.numeric(fpt_long$radius_m)
  fpt_long$elephant_id <- eid

  fpt_results[[eid]] <- fpt_long

  # ---- Find optimal radius (maximum variance of FPT across locations) ----
  # The radius with maximum FPT variance indicates the characteristic scale
  # of area-restricted search / intensive foraging behaviour.
  fpt_vars <- sapply(seq_along(radii), function(i) {
    var(fpt_mat[[i]], na.rm = TRUE)
  })
  opt_idx <- which.max(fpt_vars)
  opt_r   <- radii[opt_idx]
  opt_var <- fpt_vars[opt_idx]

  optimal_radii[[eid]] <- data.frame(
    elephant_id      = eid,
    optimal_radius_m = round(opt_r, 1),
    max_fpt_variance = round(opt_var, 4),
    n_fixes          = n_fixes,
    stringsAsFactors = FALSE
  )
  log("13", "  %s: Optimal radius = %.1f m (FPT variance = %.4f)", eid, opt_r, opt_var)

  # ---- FPT variance vs radius plot ----
  var_df <- data.frame(radius_m = radii, fpt_variance = fpt_vars)
  p_fpt <- ggplot(var_df, aes(x = radius_m, y = fpt_variance)) +
    geom_line(color = "#4C72B0", linewidth = 0.8) +
    geom_point(color = "#4C72B0", size = 1.5) +
    geom_vline(xintercept = opt_r, color = "red", linetype = "dashed", linewidth = 0.8) +
    labs(
      x     = "Radius (m)",
      y     = "FPT Variance (hours²)",
      title = sprintf("FPT Variance vs Radius — %s", eid)
    ) +
    theme_minimal(base_size = 7) +
    theme(panel.grid = element_blank())

  fpt_plots[[eid]] <- p_fpt
  log("13", "  %s: FPT analysis complete", eid)
}

# ---- Combine results ----
if (length(fpt_results) == 0) {
  log("13", "No FPT results — writing empty summary", level = "WARN")
  run_summary <- list(
    step = "13_first_passage_time",
    status = "skipped",
    reason = "No elephants produced valid FPT results",
    start_time = format(step_start, "%Y-%m-%dT%H:%M:%S%z"),
    end_time = format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z")
  )
  write_json(run_summary, file.path(step_dir, "run_summary.json"), auto_unbox = TRUE, pretty = TRUE)
  capture_session_info(step_dir)
  quit(save = "no", status = 0)
}

fpt_combined <- bind_rows(fpt_results)
write_csv_safe(fpt_combined, file.path(step_dir, "fpt_trajectories.csv"))

optimal_df <- bind_rows(optimal_radii)
write_csv_safe(optimal_df, file.path(step_dir, "optimal_radius.csv"))

# ---- Combined figure ----
if (length(fpt_plots) > 0) {
  library(patchwork)
  n_plots <- length(fpt_plots)
  n_cols <- min(2, n_plots)
  n_rows <- ceiling(n_plots / n_cols)

  fig_combined <- wrap_plots(fpt_plots, ncol = n_cols) +
    plot_annotation(title = "First Passage Time Analysis", theme = theme(plot.title = element_text(size = 10)))

  ggsave(file.path(step_dir, "figures", "fpt_figures.png"), fig_combined,
         width = n_cols * 4, height = n_rows * 3, dpi = config$output$figure_dpi, bg = "white")
}

# ---- Run summary ----
run_summary <- list(
  step = "13_first_passage_time",
  start_time = format(step_start, "%Y-%m-%dT%H:%M:%S%z"),
  end_time = format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z"),
  radius_range = list(min = radius_min, max = radius_max, n_steps = n_radii),
  n_elephants_analyzed = length(fpt_results),
  elephants = lapply(optimal_radii, function(r) list(
    optimal_radius_m  = r$optimal_radius_m,
    max_fpt_variance  = r$max_fpt_variance,
    n_fixes           = r$n_fixes
  )),
  n_fpt_records = nrow(fpt_combined)
)
write_json(run_summary, file.path(step_dir, "run_summary.json"), auto_unbox = TRUE, pretty = TRUE)

capture_session_info(step_dir)

step_end <- Sys.time()
log("13", "Completed: first_passage_time (%.1f sec)",
    as.numeric(difftime(step_end, step_start, units = "secs")))
