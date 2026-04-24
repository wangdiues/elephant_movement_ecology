# ============================================================================
# Script: 04_workflows/04_movement_metrics.R
# Purpose: Compute step lengths, turning angles, net squared displacement,
#          displacement rates, time-lagged movement metrics using amt
# Inputs:  04_outputs/r/runs/<run_id>/01_ingest_standardize/clean_track.rds
#          00_governance/config.yml
# Outputs: 04_outputs/r/runs/<run_id>/04_movement_metrics/movement_metrics.csv (per fix)
#          04_outputs/r/runs/<run_id>/04_movement_metrics/movement_summary.csv (per elephant)
#          04_outputs/r/runs/<run_id>/04_movement_metrics/figures/metric_distributions.png
#          04_outputs/r/runs/<run_id>/04_movement_metrics/run_summary.json
# Dependencies: amt, sf, dplyr, ggplot2, tidyr, yaml, 00_governance/functions_io.R
# Key assumptions: Track is cleaned and projected; fixes are regular enough for step computation
# Notes: Replaces movement portion of 03_movement_analysis.py (the metrics part, not HMM).
#        Uses amt for step computation; outputs are package-agnostic CSV for downstream use.
# Status: CRITICAL — Phase 1
# ============================================================================

suppressPackageStartupMessages({
  library(sf)
  library(dplyr)
  library(ggplot2)
  library(tidyr)
  library(amt)
  library(yaml)
  library(jsonlite)
  library(patchwork)
})

source("00_governance/functions_io.R")

config <- load_config()
params <- config$analysis

args <- commandArgs(trailingOnly = TRUE)
run_dir <- if (length(args) >= 1 && nchar(args[1]) > 0) args[1] else NULL
log <- if (length(args) >= 2 && args[2] != "") {
  create_logger_simple(args[2])
} else {
  create_logger_simple("04_outputs/r/runs/temp/pipeline_log.jsonl")
}

if (!is.null(run_dir)) {
  step_dir <- file.path(run_dir, "04_movement_metrics")
  input_rds <- file.path(run_dir, "01_ingest_standardize", "clean_track.rds")
} else {
  run_id <- format(Sys.time(), "run_%Y%m%d_%H%M%S")
  step_dir <- file.path("04_outputs/r/runs", run_id, "04_movement_metrics")
  latest_run <- list.files("04_outputs/r/runs", pattern = "^run_", full.names = TRUE)
  if (length(latest_run) > 0) {
    latest_run <- latest_run[length(latest_run)]
    input_rds <- file.path(latest_run, "01_ingest_standardize", "clean_track.rds")
  } else {
    stop("No run directory found. Run step 01 first.")
  }
}

dir.create(step_dir, recursive = TRUE, showWarnings = FALSE)
dir.create(file.path(step_dir, "figures"), recursive = TRUE, showWarnings = FALSE)
step_start <- Sys.time()
log("04", "Starting: movement_metrics")

# ---- Load clean track ----
if (!file.exists(input_rds)) stop(sprintf("Clean track not found: %s", input_rds))
track_sf <- readRDS(input_rds)
target_crs <- config$crs$bhutan_national_grid
if (!identical(sf::st_crs(track_sf)$input, target_crs)) {
  track_sf <- sf::st_transform(track_sf, target_crs)
}
log("04", "Loaded clean track: %d fixes, %d elephants",
    nrow(track_sf), length(unique(track_sf$elephant_id)))

# ---- Convert to projected amt tracks and compute movement metrics ----
coords <- st_coordinates(track_sf)
track_df <- track_sf %>%
  st_drop_geometry() %>%
  mutate(
    x = coords[, 1],
    y = coords[, 2]
  ) %>%
  rename(t_ = timestamp) %>%
  arrange(elephant_id, t_) %>%
  select(elephant_id, t_, x, y, everything())

step_tables <- lapply(split(track_df, track_df$elephant_id), function(ele_df) {
  if (nrow(ele_df) < 2) {
    return(NULL)
  }

  amt_track <- make_track(
    ele_df,
    x, y,
    .t = t_,
    id = elephant_id,
    crs = target_crs
  )

  steps_df <- amt::add_nsd(amt::steps(amt_track)) %>%
    as.data.frame() %>%
    mutate(elephant_id = ele_df$elephant_id[[1]])

  steps_df
})

track_steps <- bind_rows(step_tables)
log("04", "Computed movement metrics: %d steps", nrow(track_steps))

# ---- Displacement rate ----
track_steps <- track_steps %>%
  mutate(
    step_length_ = sl_,
    turning_angle_ = ta_,
    time_step_ = as.numeric(dt_, units = "mins"),
    displacement_rate_m_min = ifelse(!is.na(step_length_) & !is.na(time_step_) & time_step_ > 0,
                                     step_length_ / time_step_,
                                     NA_real_),
    timestamp = t2_,
    x = x2_,
    y = y2_,
    x_start = x1_,
    y_start = y1_,
    hour_of_day = as.numeric(format(timestamp, "%H")) + as.numeric(format(timestamp, "%M")) / 60,
    day_of_year = as.numeric(format(timestamp, "%j"))
  )

# ---- Per-elephant summary ----
movement_summary <- track_steps %>%
  group_by(elephant_id) %>%
  summarise(
    n_steps = n(),
    mean_step_length_m = mean(step_length_, na.rm = TRUE),
    sd_step_length_m = sd(step_length_, na.rm = TRUE),
    median_step_length_m = median(step_length_, na.rm = TRUE),
    max_step_length_m = max(step_length_, na.rm = TRUE),
    mean_turning_angle_rad = mean(turning_angle_, na.rm = TRUE),
    sd_turning_angle_rad = sd(turning_angle_, na.rm = TRUE),
    mean_displacement_rate_m_min = mean(displacement_rate_m_min, na.rm = TRUE),
    total_distance_m = sum(step_length_, na.rm = TRUE),
    total_distance_km = total_distance_m / 1000,
    tracking_duration_days = as.numeric(difftime(max(timestamp), min(timestamp), units = "days")),
    .groups = "drop"
  )

log("04", "Per-elephant summary:")
for (i in seq_len(nrow(movement_summary))) {
  log("04", "  %s: %d steps, mean_step=%.0f m, total_dist=%.1f km",
      movement_summary$elephant_id[i],
      movement_summary$n_steps[i],
      movement_summary$mean_step_length_m[i],
      movement_summary$total_distance_km[i])
}

# ---- Write outputs ----
track_out <- track_steps %>%
  transmute(
    elephant_id,
    timestamp,
    x,
    y,
    x_start,
    y_start,
    step_length_,
    turning_angle_,
    time_step_,
    nsd_ = nsd_,
    displacement_rate_m_min,
    hour_of_day,
    day_of_year
  )

write_csv_safe(track_out, file.path(step_dir, "movement_metrics.csv"))
write_csv_safe(movement_summary, file.path(step_dir, "movement_summary.csv"))

# ---- Figures ----
# Figure 1: Step length distribution
p1 <- ggplot(track_out, aes(x = step_length_)) +
  geom_histogram(bins = 50, fill = "#4C72B0", color = "white", na.rm = TRUE) +
  facet_wrap(~elephant_id, scales = "free_y") +
  labs(x = "Step length (m)", y = "Count",
       title = "Step Length Distribution") +
  theme_minimal(base_size = 7) +
  theme(panel.grid.minor = element_blank(), strip.background = element_rect(fill = "grey90"))

# Figure 2: Turning angle distribution
p2 <- ggplot(track_out, aes(x = turning_angle_)) +
  geom_histogram(bins = 50, fill = "#DD8452", color = "white", na.rm = TRUE) +
  facet_wrap(~elephant_id, scales = "free_y") +
  labs(x = "Turning angle (rad)", y = "Count",
       title = "Turning Angle Distribution") +
  theme_minimal(base_size = 7) +
  theme(panel.grid.minor = element_blank(), strip.background = element_rect(fill = "grey90"))

# Figure 3: Diurnal activity pattern
p3 <- ggplot(track_out, aes(x = hour_of_day, y = step_length_)) +
  geom_boxplot(aes(group = cut_width(hour_of_day, 1)), fill = "#55A868", na.rm = TRUE) +
  facet_wrap(~elephant_id) +
  labs(x = "Hour of day", y = "Step length (m)",
       title = "Diurnal Movement Pattern") +
  theme_minimal(base_size = 7) +
  theme(panel.grid.minor = element_blank(), strip.background = element_rect(fill = "grey90"))

fig_combined <- (p1 / p2 / p3) + plot_layout(ncol = 1)
ggsave(file.path(step_dir, "figures", "metric_distributions.png"), fig_combined,
       width = 7, height = 10, dpi = config$output$figure_dpi)

# ---- Run summary ----
run_summary <- list(
  step = "04_movement_metrics",
  start_time = format(step_start, "%Y-%m-%dT%H:%M:%S%z"),
  end_time = format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z"),
  n_steps = nrow(track_out),
  mean_step_length = mean(track_out$step_length_, na.rm = TRUE),
  sd_step_length = sd(track_out$step_length_, na.rm = TRUE),
  mean_turning_angle = mean(track_out$turning_angle_, na.rm = TRUE),
  per_elephant = movement_summary
)
write_json(run_summary, file.path(step_dir, "run_summary.json"), auto_unbox = TRUE, pretty = TRUE)

capture_session_info(step_dir)

step_end <- Sys.time()
log("04", "Completed: movement_metrics (%.1f sec)",
    as.numeric(difftime(step_end, step_start, units = "secs")))
