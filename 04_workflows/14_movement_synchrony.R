# ============================================================================
# Script: 04_workflows/14_movement_synchrony.R
# Purpose: Cross-correlation and dynamic time warping between elephant movement
#          trajectories to quantify inter-individual movement synchrony.
# Inputs:  04_outputs/r/runs/<run_id>/04_movement_metrics/movement_metrics.csv
#          00_governance/config.yml
# Outputs: 04_outputs/r/runs/<run_id>/14_movement_synchrony/synchrony_matrix.csv
#          04_outputs/r/runs/<run_id>/14_movement_synchrony/dtw_distances.csv
#          04_outputs/r/runs/<run_id>/14_movement_synchrony/synchrony_figures.png
#          04_outputs/r/runs/<run_id>/14_movement_synchrony/run_summary.json
# Dependencies: dtw, dplyr, ggplot2, tidyr, yaml, 00_governance/functions_io.R
# Key assumptions: Movement metrics have been computed at consistent fix intervals.
#                  Time series are aligned or can be resampled to a common temporal grid.
#                  DTW distance captures shape similarity between movement trajectories.
# Notes: Uses dtw package for dynamic time warping between step-length time series.
#        Cross-correlation identifies lagged synchrony between pairs.
#        [PLACEHOLDER] Temporal aggregation level (hourly, daily) may need adjustment
#        based on fix interval and research question.
# Status: CRITICAL — Phase 2
# ============================================================================

suppressPackageStartupMessages({
  library(dtw)
  library(dplyr)
  library(ggplot2)
  library(tidyr)
  library(yaml)
  library(jsonlite)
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
  step_dir <- file.path(run_dir, "14_movement_synchrony")
  metrics_csv <- file.path(run_dir, "04_movement_metrics", "movement_metrics.csv")
} else {
  run_id <- format(Sys.time(), "run_%Y%m%d_%H%M%S")
  step_dir <- file.path("04_outputs/r/runs", run_id, "14_movement_synchrony")
  latest_run <- list.files("04_outputs/r/runs", pattern = "^run_", full.names = TRUE)
  if (length(latest_run) > 0) {
    latest_run <- latest_run[length(latest_run)]
    metrics_csv <- file.path(latest_run, "04_movement_metrics", "movement_metrics.csv")
  } else {
    stop("No run directory found. Run step 04 first.")
  }
}

dir.create(step_dir, recursive = TRUE, showWarnings = FALSE)
dir.create(file.path(step_dir, "figures"), recursive = TRUE, showWarnings = FALSE)
step_start <- Sys.time()
log("14", "Starting: movement_synchrony")

# ---- Check inputs ----
if (!file.exists(metrics_csv)) {
  log("14", "Movement metrics not found: %s", metrics_csv, level = "WARN")
  run_summary <- list(
    step = "14_movement_synchrony",
    status = "skipped",
    reason = "movement_metrics.csv not found",
    start_time = format(step_start, "%Y-%m-%dT%H:%M:%S%z"),
    end_time = format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z")
  )
  write_json(run_summary, file.path(step_dir, "run_summary.json"), auto_unbox = TRUE, pretty = TRUE)
  capture_session_info(step_dir)
  quit(save = "no", status = 0)
}

metrics <- read.csv(metrics_csv, stringsAsFactors = FALSE)
elephant_ids <- unique(metrics$elephant_id)
n_elephants <- length(elephant_ids)

log("14", "Loaded movement metrics: %d steps, %d elephants", nrow(metrics), n_elephants)

if (n_elephants < 2) {
  log("14", "Need at least 2 elephants for synchrony analysis — skipping", level = "WARN")
  run_summary <- list(
    step = "14_movement_synchrony",
    status = "skipped",
    reason = "Fewer than 2 elephants for pairwise analysis",
    start_time = format(step_start, "%Y-%m-%dT%H:%M:%S%z"),
    end_time = format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z")
  )
  write_json(run_summary, file.path(step_dir, "run_summary.json"), auto_unbox = TRUE, pretty = TRUE)
  capture_session_info(step_dir)
  quit(save = "no", status = 0)
}

# ---- Temporal aggregation ----
# [PLACEHOLDER] Adjust aggregation period based on fix interval.
# Options: "hour", "6 hours", "day"
agg_period <- params$synchrony_agg_period %||% "day"

log("14", "Aggregating movement to %s intervals...", agg_period)

# Ensure timestamp column exists
time_col <- if ("timestamp" %in% names(metrics)) "timestamp" else
  if ("datetime" %in% names(metrics)) "datetime" else NULL

if (is.null(time_col)) {
  log("14", "No timestamp column found — cannot aggregate, skipping", level = "WARN")
  run_summary <- list(
    step = "14_movement_synchrony",
    status = "skipped",
    reason = "No timestamp column in movement metrics",
    start_time = format(step_start, "%Y-%m-%dT%H:%M:%S%z"),
    end_time = format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z")
  )
  write_json(run_summary, file.path(step_dir, "run_summary.json"), auto_unbox = TRUE, pretty = TRUE)
  capture_session_info(step_dir)
  quit(save = "no", status = 0)
}

# Parse timestamps
metrics$timestamp <- as.POSIXct(metrics[[time_col]], tz = config$timezone)
metrics <- metrics %>% filter(!is.na(timestamp))

# Aggregate to chosen period
metrics$agg_time <- cut(metrics$timestamp, breaks = agg_period)

agg_metrics <- metrics %>%
  group_by(elephant_id, agg_time) %>%
  summarise(
    mean_step = mean(step_length_, na.rm = TRUE),
    mean_turn = mean(turning_angle_, na.rm = TRUE),
    n_fixes = n(),
    .groups = "drop"
  ) %>%
  filter(n_fixes >= 2)  # Require minimum observations per bin

log("14", "Aggregated to %d time bins across %d elephants",
    length(unique(agg_metrics$agg_time)), length(unique(agg_metrics$elephant_id)))

# ---- Build time series per elephant ----
# Create a common time grid
all_times <- sort(unique(agg_metrics$agg_time))

time_series_list <- list()
for (eid in elephant_ids) {
  eid_data <- agg_metrics[agg_metrics$elephant_id == eid, ]

  # Align to common time grid (fill gaps with NA)
  ts_data <- data.frame(agg_time = all_times, stringsAsFactors = FALSE)
  ts_data <- left_join(ts_data, eid_data, by = c("agg_time" = "agg_time"))
  ts_data$elephant_id <- eid

  time_series_list[[eid]] <- ts_data
}

# ---- Dynamic Time Warping ----
log("14", "Computing DTW distances between elephant pairs...")

dtw_distances <- matrix(NA, nrow = n_elephants, ncol = n_elephants,
                         dimnames = list(elephant_ids, elephant_ids))
dtw_details <- list()

for (i in seq_len(n_elephants - 1)) {
  for (j in (i + 1):n_elephants) {
    eid_i <- elephant_ids[i]
    eid_j <- elephant_ids[j]

    ts_i <- time_series_list[[eid_i]]$mean_step
    ts_j <- time_series_list[[eid_j]]$mean_step

    # Remove pairs where both are NA
    valid <- !is.na(ts_i) & !is.na(ts_j)
    if (sum(valid) < 5) {
      log("14", "  %s vs %s: too few overlapping time points — skipping",
          eid_i, eid_j, level = "WARN")
      next
    }

    dtw_result <- tryCatch({
      dtw::dtw(
        ts_i[valid],
        ts_j[valid],
        keep.internals = TRUE,
        step.pattern = symmetric2  # [PLACEHOLDER] Try other patterns if needed
      )
    }, error = function(e) {
      log("14", "  %s vs %s: DTW failed: %s", eid_i, eid_j, e$message, level = "WARN")
      NULL
    })

    if (!is.null(dtw_result)) {
      dtw_distances[eid_i, eid_j] <- dtw_result$distance
      dtw_distances[eid_j, eid_i] <- dtw_result$distance
      dtw_details[[paste0(eid_i, "_", eid_j)]] <- list(
        from = eid_i,
        to = eid_j,
        distance = round(dtw_result$distance, 2),
        n_overlap = sum(valid),
        normalized_distance = round(dtw_result$normalizedDistance, 4)
      )
      log("14", "  %s vs %s: DTW distance = %.2f (overlap = %d)",
          eid_i, eid_j, dtw_result$distance, sum(valid))
    }
  }
}

# ---- Cross-correlation ----
log("14", "Computing cross-correlation between elephant pairs...")

synchrony_matrix <- matrix(NA, nrow = n_elephants, ncol = n_elephants,
                             dimnames = list(elephant_ids, elephant_ids))
ccf_details <- list()

for (i in seq_len(n_elephants - 1)) {
  for (j in (i + 1):n_elephants) {
    eid_i <- elephant_ids[i]
    eid_j <- elephant_ids[j]

    ts_i <- time_series_list[[eid_i]]$mean_step
    ts_j <- time_series_list[[eid_j]]$mean_step

    valid <- !is.na(ts_i) & !is.na(ts_j)
    if (sum(valid) < 10) {
      next
    }

    ccf_result <- tryCatch({
      ccf(ts_i[valid], ts_j[valid], plot = FALSE, lag.max = 10)
    }, error = function(e) NULL)

    if (!is.null(ccf_result)) {
      max_ccf <- max(abs(ccf_result$acf), na.rm = TRUE)
      lag_at_max <- ccf_result$lag[which.max(abs(ccf_result$acf))]
      synchrony_matrix[eid_i, eid_j] <- max_ccf
      synchrony_matrix[eid_j, eid_i] <- max_ccf
      ccf_details[[paste0(eid_i, "_", eid_j)]] <- list(
        from = eid_i,
        to = eid_j,
        max_cross_correlation = round(max_ccf, 3),
        lag_at_max = as.numeric(lag_at_max)
      )
    }
  }
}

# ---- Write outputs ----
synchrony_df <- as.data.frame(synchrony_matrix)
synchrony_df$elephant_id <- rownames(synchrony_df)
synchrony_long <- synchrony_df %>%
  pivot_longer(cols = -elephant_id, names_to = "pair_elephant", values_to = "cross_correlation")
write_csv_safe(synchrony_long, file.path(step_dir, "synchrony_matrix.csv"))

dtw_df <- as.data.frame(dtw_distances)
dtw_df$elephant_id <- rownames(dtw_df)
dtw_long <- dtw_df %>%
  pivot_longer(cols = -elephant_id, names_to = "pair_elephant", values_to = "dtw_distance")
write_csv_safe(dtw_long, file.path(step_dir, "dtw_distances.csv"))

# ---- Visualization ----
log("14", "Creating synchrony figures...")

# Figure 1: DTW distance heatmap
if (length(dtw_details) > 0) {
  dtw_plot <- dtw_long %>% filter(elephant_id != pair_elephant)
  p_dtw <- ggplot(dtw_plot, aes(x = pair_elephant, y = elephant_id, fill = dtw_distance)) +
    geom_tile() +
    geom_text(aes(label = round(dtw_distance, 1)), size = 2.5) +
    scale_fill_viridis_c(option = "D", name = "DTW Distance") +
    labs(x = "", y = "", title = "DTW Distances Between Elephants") +
    theme_minimal(base_size = 7) +
    theme(panel.grid = element_blank(), axis.text.x = element_text(angle = 45, hjust = 1))
} else {
  p_dtw <- ggplot() + labs(title = "No DTW distances computed") + theme_minimal()
}

# Figure 2: Cross-correlation heatmap
if (length(ccf_details) > 0) {
  cc_plot <- synchrony_long %>% filter(elephant_id != pair_elephant)
  p_cc <- ggplot(cc_plot, aes(x = pair_elephant, y = elephant_id, fill = cross_correlation)) +
    geom_tile() +
    geom_text(aes(label = round(cross_correlation, 2)), size = 2.5) +
    scale_fill_viridis_c(option = "C", name = "Max |CCF|") +
    labs(x = "", y = "", title = "Cross-Correlation Between Movement") +
    theme_minimal(base_size = 7) +
    theme(panel.grid = element_blank(), axis.text.x = element_text(angle = 45, hjust = 1))
} else {
  p_cc <- ggplot() + labs(title = "No cross-correlations computed") + theme_minimal()
}

# Figure 3: Time series overlay for a sample pair
if (length(time_series_list) >= 2 && length(dtw_details) > 0) {
  sample_pair <- dtw_details[[1]]
  eid_sample1 <- sample_pair$from
  eid_sample2 <- sample_pair$to

  ts_overlay <- bind_rows(
    time_series_list[[eid_sample1]] %>%
      mutate(elephant_id = eid_sample1, series = "mean_step"),
    time_series_list[[eid_sample2]] %>%
      mutate(elephant_id = eid_sample2, series = "mean_step")
  )

  p_ts <- ggplot(ts_overlay, aes(x = agg_time, y = mean_step, color = elephant_id)) +
    geom_line(linewidth = 0.6) +
    geom_point(size = 0.8) +
    labs(x = "Time", y = "Mean Step Length (m)",
         title = sprintf("Movement Time Series: %s vs %s", eid_sample1, eid_sample2)) +
    theme_minimal(base_size = 7) +
    theme(panel.grid = element_blank(), axis.text.x = element_text(angle = 45, hjust = 1))
} else {
  p_ts <- ggplot() + labs(title = "Insufficient data for time series overlay") + theme_minimal()
}

library(patchwork)
fig_combined <- (p_dtw | p_cc) / p_ts + plot_layout(ncol = 1, heights = c(1, 1))
ggsave(file.path(step_dir, "figures", "synchrony_figures.png"), fig_combined,
       width = 7, height = 8, dpi = config$output$figure_dpi, bg = "white")

# ---- Run summary ----
run_summary <- list(
  step = "14_movement_synchrony",
  start_time = format(step_start, "%Y-%m-%dT%H:%M:%S%z"),
  end_time = format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z"),
  aggregation_period = agg_period,
  n_elephants = n_elephants,
  n_time_bins = length(all_times),
  n_dtw_pairs = length(dtw_details),
  n_ccf_pairs = length(ccf_details),
  dtw_pairs = dtw_details,
  ccf_pairs = ccf_details
)
write_json(run_summary, file.path(step_dir, "run_summary.json"), auto_unbox = TRUE, pretty = TRUE)

capture_session_info(step_dir)

step_end <- Sys.time()
log("14", "Completed: movement_synchrony (%.1f sec)",
    as.numeric(difftime(step_end, step_start, units = "secs")))
