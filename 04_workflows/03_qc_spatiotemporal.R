# ============================================================================
# Script: 04_workflows/03_qc_spatiotemporal.R
# Purpose: Post-ingest quality control diagnostics: temporal gaps,
#          spatial outliers, fix-rate irregularities, duplicate timestamps
# Inputs:  04_outputs/r/runs/<run_id>/01_ingest_standardize/clean_track.rds
#          00_governance/config.yml
# Outputs: 04_outputs/r/runs/<run_id>/03_qc_spatiotemporal/qc_report.csv
#          04_outputs/r/runs/<run_id>/03_qc_spatiotemporal/flagged_fixes.csv
#          04_outputs/r/runs/<run_id>/03_qc_spatiotemporal/qc_diagnostics.png
#          04_outputs/r/runs/<run_id>/03_qc_spatiotemporal/run_summary.json
# Status: CRITICAL — Phase 1
# ============================================================================

suppressPackageStartupMessages({
  library(sf)
  library(dplyr)
  library(ggplot2)
  library(lubridate)
  library(yaml)
  library(jsonlite)
  library(patchwork)
})

source("00_governance/functions_io.R")
source("00_governance/functions_qc.R")

config <- load_config()
params <- config$analysis

args    <- commandArgs(trailingOnly = TRUE)
run_dir <- if (length(args) >= 1 && nchar(args[1]) > 0) args[1] else NULL
log     <- if (length(args) >= 2 && nchar(args[2]) > 0) {
  create_logger_simple(args[2])
} else {
  create_logger_simple("04_outputs/r/runs/temp/pipeline_log.jsonl")
}

if (!is.null(run_dir)) {
  step_dir  <- file.path(run_dir, "03_qc_spatiotemporal")
  input_rds <- file.path(run_dir, "01_ingest_standardize", "clean_track.rds")
} else {
  latest_runs <- sort(list.files("04_outputs/r/runs", pattern = "^run_", full.names = TRUE))
  if (length(latest_runs) == 0L) stop("No run directory found. Run step 01 first.")
  run_dir   <- latest_runs[length(latest_runs)]
  step_dir  <- file.path(run_dir, "03_qc_spatiotemporal")
  input_rds <- file.path(run_dir, "01_ingest_standardize", "clean_track.rds")
}

dir.create(file.path(step_dir, "figures"), recursive = TRUE, showWarnings = FALSE)
step_start <- Sys.time()
log("03", "Starting: qc_spatiotemporal")

# ---- Load clean track ----
if (!file.exists(input_rds)) stop(sprintf("Clean track not found: %s", input_rds))
track <- readRDS(input_rds)
log("03", "Loaded clean track: %d fixes, %d elephants",
    nrow(track), length(unique(track$elephant_id)))

# Drop geometry for tabular operations
track_df <- sf::st_drop_geometry(track)

# ---- 1. Temporal gaps ----
gaps <- check_temporal_gaps(
  track_df,
  datetime_col          = "datetime_utc",
  id_col                = "elephant_id",
  expected_interval_min = 10,
  max_gap_hours         = params$max_gap_hours
)
log("03", "Temporal gaps detected: %d (>%.0f h)", nrow(gaps), params$max_gap_hours)

# ---- 2. Duplicate timestamps ----
dup_result <- check_duplicate_timestamps(
  track_df,
  datetime_col = "datetime_utc",
  id_col       = "elephant_id"
)
log("03", "Duplicate timestamps: %d", dup_result$n_removed)

# ---- 3. Step metrics per fix ----
track_metrics <- track_df %>%
  dplyr::arrange(elephant_id, datetime_utc) %>%
  dplyr::group_by(elephant_id) %>%
  dplyr::mutate(
    step_length_km = c(NA_real_,
      haversine_dist(
        dplyr::lag(latitude),  dplyr::lag(longitude),
        latitude,              longitude
      )[-1]
    ),
    time_diff_min = as.numeric(difftime(datetime_utc, dplyr::lag(datetime_utc),
                                         units = "mins")),
    speed_kmh = dplyr::if_else(
      !is.na(step_length_km) & !is.na(time_diff_min) & time_diff_min > 0,
      step_length_km / (time_diff_min / 60),
      NA_real_
    )
  ) %>%
  dplyr::ungroup()

# ---- 4. Spatial outliers (Mahalanobis on coordinates) ----
outlier_result <- detect_spatial_outliers(
  track_df,
  lat_col = "latitude",
  lon_col = "longitude"
)
n_spatial_outliers <- outlier_result$n_removed
log("03", "Spatial outliers (Mahalanobis): %d", n_spatial_outliers)

# ---- 5. Fix-rate summary ----
fix_rate <- track_metrics %>%
  dplyr::group_by(elephant_id) %>%
  dplyr::summarise(
    n_fixes             = dplyr::n(),
    median_interval_min = median(time_diff_min, na.rm = TRUE),
    mad_interval_min    = mad(time_diff_min,    na.rm = TRUE),
    min_interval_min    = min(time_diff_min,    na.rm = TRUE),
    max_interval_min    = max(time_diff_min,    na.rm = TRUE),
    .groups             = "drop"
  )

# ---- QC Report ----
qc_report <- data.frame(
  metric = c("total_fixes", "temporal_gaps", "duplicate_timestamps",
             "spatial_outliers"),
  value  = c(nrow(track_df), nrow(gaps), dup_result$n_removed, n_spatial_outliers),
  detail = c("", sprintf(">%.0f h gap", params$max_gap_hours), "", "Mahalanobis"),
  stringsAsFactors = FALSE
)

# ---- Flagged fixes ----
flagged_parts <- list()
if (nrow(gaps) > 0) {
  flagged_parts[["gaps"]] <- data.frame(
    elephant_id  = gaps$elephant_id,
    datetime_utc = as.character(gaps$datetime_end),
    flag_type    = "temporal_gap",
    detail       = sprintf("%.1f h gap", gaps$gap_hours),
    stringsAsFactors = FALSE
  )
}
if (dup_result$n_removed > 0) {
  flagged_parts[["dups"]] <- data.frame(
    elephant_id  = character(0),
    datetime_utc = character(0),
    flag_type    = character(0),
    detail       = character(0),
    stringsAsFactors = FALSE
  )
}
flagged <- do.call(rbind, flagged_parts)
if (is.null(flagged)) {
  flagged <- data.frame(elephant_id = character(), datetime_utc = character(),
                        flag_type = character(), detail = character(),
                        stringsAsFactors = FALSE)
}

# ---- Figures ----
fig_dir <- file.path(step_dir, "figures")

# Gap histogram (only if any gaps)
if (nrow(gaps) > 0) {
  p1 <- ggplot(gaps, aes(x = gap_hours)) +
    geom_histogram(bins = 20, fill = "#56B4E9", colour = "white") +
    labs(x = "Gap duration (hours)", y = "Count", title = "Temporal Gaps") +
    theme_minimal(base_size = 7)
} else {
  p1 <- ggplot() +
    annotate("text", x = 0.5, y = 0.5, label = "No gaps detected") +
    theme_void() + labs(title = "Temporal Gaps")
}

# Speed distribution
p2 <- ggplot(track_metrics %>% dplyr::filter(!is.na(speed_kmh)),
             aes(x = speed_kmh)) +
  geom_histogram(bins = 40, fill = "#E69F00", colour = "white") +
  facet_wrap(~elephant_id, scales = "free_y") +
  geom_vline(xintercept = params$speed_threshold_kmh, linetype = "dashed",
             colour = "red", linewidth = 0.4) +
  labs(x = "Speed (km/h)", y = "Count", title = "Speed Distribution") +
  theme_minimal(base_size = 7) +
  theme(panel.grid.minor = element_blank(),
        strip.background = element_rect(fill = "grey90"))

# Step length distribution
p3 <- ggplot(track_metrics %>% dplyr::filter(!is.na(step_length_km)),
             aes(x = step_length_km * 1000)) +
  geom_histogram(bins = 40, fill = "#009E73", colour = "white") +
  facet_wrap(~elephant_id, scales = "free_y") +
  labs(x = "Step length (m)", y = "Count", title = "Step Length Distribution") +
  theme_minimal(base_size = 7) +
  theme(panel.grid.minor = element_blank(),
        strip.background = element_rect(fill = "grey90"))

qc_fig <- (p1 / p2 / p3) + patchwork::plot_layout(ncol = 1)
tryCatch(
  ggplot2::ggsave(file.path(fig_dir, "qc_diagnostics.png"), qc_fig,
                  width = 7, height = 9, dpi = config$output$figure_dpi),
  error = function(e) log("03", "Figure save failed: %s", e$message, level = "WARN")
)

# ---- Write outputs ----
write_csv_safe(qc_report, file.path(step_dir, "qc_report.csv"))
write_csv_safe(flagged,   file.path(step_dir, "flagged_fixes.csv"))
write_csv_safe(fix_rate,  file.path(step_dir, "fix_rate_summary.csv"))

run_summary <- list(
  step                   = "03_qc_spatiotemporal",
  start_time             = format(step_start, "%Y-%m-%dT%H:%M:%S"),
  end_time               = format(Sys.time(), "%Y-%m-%dT%H:%M:%S"),
  n_fixes_input          = nrow(track_df),
  n_temporal_gaps        = nrow(gaps),
  n_duplicate_timestamps = dup_result$n_removed,
  n_spatial_outliers     = n_spatial_outliers,
  per_elephant_fix_rate  = as.list(fix_rate)
)
jsonlite::write_json(run_summary, file.path(step_dir, "run_summary.json"),
                     auto_unbox = TRUE, pretty = TRUE)

capture_session_info(step_dir)
step_end <- Sys.time()
log("03", "Completed: qc_spatiotemporal (%.1f sec)",
    as.numeric(difftime(step_end, step_start, units = "secs")))
