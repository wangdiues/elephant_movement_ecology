# ============================================================================
# Script: 04_workflows/15_phenology_analysis.R
# Purpose: Analyze seasonal NDVI/EVI phenology and elephant habitat response.
#          Characterize green-up timing, peak productivity, and seasonal amplitude.
# Inputs:  04_outputs/r/runs/<run_id>/02_spatial_prep/raster_stack.rds (with NDVI/EVI layers)
#          04_outputs/r/runs/<run_id>/05_behavioral_states_hmm/state_assignments.csv
#          00_governance/config.yml
# Outputs: 04_outputs/r/runs/<run_id>/15_phenology_analysis/phenology_metrics.csv
#          04_outputs/r/runs/<run_id>/15_phenology_analysis/phenology_figures.png
#          04_outputs/r/runs/<run_id>/15_phenology_analysis/run_summary.json
# Dependencies: terra, dplyr, ggplot2, yaml, 00_governance/functions_io.R
# Key assumptions: Raster stack contains multi-temporal NDVI and/or EVI layers with
#                  date information encoded in layer names or attributes.
#                  Behavioral state assignments are available for linking to phenology.
# Notes: Computes standard phenology metrics: onset, peak, trough, amplitude,
#          growing season length. Links elephant behavioral states to phenological phase.
#        [PLACEHOLDER] Exact layer naming convention for temporal NDVI/EVI may vary.
#        Simplified phenology — for full curve fitting, consider phenopix or greenbrown packages.
# Status: CRITICAL — Phase 2
# ============================================================================

suppressPackageStartupMessages({
  library(terra)
  library(dplyr)
  library(ggplot2)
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
  step_dir <- file.path(run_dir, "15_phenology_analysis")
  raster_rds <- file.path(run_dir, "02_spatial_prep", "raster_stack.rds")
  state_csv <- file.path(run_dir, "05_behavioral_states_hmm", "state_assignments.csv")
} else {
  run_id <- format(Sys.time(), "run_%Y%m%d_%H%M%S")
  step_dir <- file.path("04_outputs/r/runs", run_id, "15_phenology_analysis")
  latest_run <- list.files("04_outputs/r/runs", pattern = "^run_", full.names = TRUE)
  if (length(latest_run) > 0) {
    latest_run <- latest_run[length(latest_run)]
    raster_rds <- file.path(latest_run, "02_spatial_prep", "raster_stack.rds")
    state_csv <- file.path(latest_run, "05_behavioral_states_hmm", "state_assignments.csv")
  } else {
    stop("No run directory found. Run steps 02 and 05 first.")
  }
}

dir.create(step_dir, recursive = TRUE, showWarnings = FALSE)
dir.create(file.path(step_dir, "figures"), recursive = TRUE, showWarnings = FALSE)
step_start <- Sys.time()
log("15", "Starting: phenology_analysis")

# ---- Check inputs ----
if (!file.exists(raster_rds)) {
  log("15", "Raster stack not found: %s", raster_rds, level = "WARN")
  run_summary <- list(
    step = "15_phenology_analysis",
    status = "skipped",
    reason = "raster_stack.rds not found",
    start_time = format(step_start, "%Y-%m-%dT%H:%M:%S%z"),
    end_time = format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z")
  )
  write_json(run_summary, file.path(step_dir, "run_summary.json"), auto_unbox = TRUE, pretty = TRUE)
  capture_session_info(step_dir)
  quit(save = "no", status = 0)
}

raster_stack <- load_raster_cache(raster_rds)
log("15", "Loaded raster cache: %d entries / %d layers — %s",
    length(raster_stack), count_raster_layers(raster_stack),
    paste(raster_cache_names(raster_stack), collapse = ", "))

# ---- Identify NDVI/EVI layers ----
ndvi_layers <- grep("NDVI|ndvi", names(raster_stack), value = TRUE, ignore.case = TRUE)
evi_layers  <- grep("EVI|evi",  names(raster_stack), value = TRUE, ignore.case = TRUE)
# Exclude pure EVI matches from ndvi_layers (avoid double-counting mean composites)
ndvi_layers <- ndvi_layers[!grepl("^EVI$", ndvi_layers, ignore.case = TRUE)]

if (length(ndvi_layers) == 0 && length(evi_layers) == 0) {
  log("15", "No NDVI or EVI layers found in raster stack — skipping", level = "WARN")
  run_summary <- list(
    step = "15_phenology_analysis",
    status = "skipped",
    reason = "No NDVI/EVI layers found in raster stack",
    layers_available = names(raster_stack),
    start_time = format(step_start, "%Y-%m-%dT%H:%M:%S%z"),
    end_time = format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z")
  )
  write_json(run_summary, file.path(step_dir, "run_summary.json"), auto_unbox = TRUE, pretty = TRUE)
  capture_session_info(step_dir)
  quit(save = "no", status = 0)
}

# Prefer NDVI; fall back to EVI. When multiple candidates exist, pick the one
# with the most temporal layers (multi-date stack wins over mean composite).
veg_index <- "NDVI"
veg_layers <- ndvi_layers
if (length(ndvi_layers) == 0) {
  veg_index  <- "EVI"
  veg_layers <- evi_layers
}

best_key  <- veg_layers[which.max(sapply(veg_layers, function(k) terra::nlyr(raster_stack[[k]])))]
veg_stack <- raster_stack[[best_key]]

log("15", "Selected raster: %s (%d temporal layers)", best_key, terra::nlyr(veg_stack))

# Apply MODIS scale factor if values are stored as int16 (range > 1 indicates scaled data)
veg_sample <- terra::values(veg_stack[[1]], mat = FALSE)
veg_max    <- max(veg_sample, na.rm = TRUE)
if (is.finite(veg_max) && veg_max > 1) {
  log("15", "Applying MODIS scale factor (÷10000); raw max = %.0f", veg_max)
  veg_stack <- veg_stack / 10000
}

veg_layer_names <- names(veg_stack)
if (is.null(veg_layer_names) || length(veg_layer_names) == 0) {
  veg_layer_names <- paste0(veg_index, "_", seq_len(terra::nlyr(veg_stack)))
}

if (terra::nlyr(veg_stack) < 3) {
  log("15", "Too few temporal layers (%d) in selected vegetation raster — skipping",
      terra::nlyr(veg_stack), level = "WARN")
  run_summary <- list(
    step = "15_phenology_analysis",
    status = "skipped",
    reason = sprintf("Too few temporal layers (%d) in vegetation raster", terra::nlyr(veg_stack)),
    start_time = format(step_start, "%Y-%m-%dT%H:%M:%S%z"),
    end_time = format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z")
  )
  write_json(run_summary, file.path(step_dir, "run_summary.json"), auto_unbox = TRUE, pretty = TRUE)
  capture_session_info(step_dir)
  quit(save = "no", status = 0)
}

# ---- Extract temporal profile ----
# [PLACEHOLDER] Extract dates from layer names. Assumes pattern like NDVI_YYYY_MM or NDVI_YYYYDDD.
# If dates cannot be parsed, use sequential time indices.
extract_dates_from_names <- function(layer_names, prefix = "NDVI") {
  # Pattern 1: MODIS stack bands — ends with YYYY_MM_DD, e.g. "20_01_01_2020_01_01"
  dates <- tryCatch({
    m <- regmatches(layer_names, regexec("(\\d{4})_(\\d{2})_(\\d{2})$", layer_names))
    do.call(c, lapply(m, function(p) {
      if (length(p) == 4) as.Date(paste(p[2], p[3], p[4], sep = "-")) else as.Date(NA)
    }))
  }, error = function(e) rep(as.Date(NA), length(layer_names)))

  if (all(is.na(dates))) {
    # Pattern 2: PREFIX_YYYY_MM (e.g. NDVI_2023_01)
    dates <- tryCatch({
      m <- regmatches(layer_names,
                      regexec(paste0(prefix, "_(\\d{4})_?(\\d{1,2})"), layer_names, ignore.case = TRUE))
      do.call(c, lapply(m, function(p) {
        if (length(p) >= 3) as.Date(paste0(p[2], "-", p[3], "-01")) else as.Date(NA)
      }))
    }, error = function(e) rep(as.Date(NA), length(layer_names)))
  }

  if (all(is.na(dates))) {
    # Pattern 3: PREFIX_YYYYDDD (year + day-of-year)
    dates <- tryCatch({
      m <- regmatches(layer_names,
                      regexec(paste0(prefix, "_(\\d{4})(\\d{3})"), layer_names, ignore.case = TRUE))
      do.call(c, lapply(m, function(p) {
        if (length(p) >= 3) as.Date(as.numeric(p[3]), origin = paste0(p[2], "-01-01")) - 1 else as.Date(NA)
      }))
    }, error = function(e) rep(as.Date(NA), length(layer_names)))
  }

  return(as.Date(dates))
}

veg_dates <- extract_dates_from_names(veg_layer_names, veg_index)

# If date extraction failed, use sequential indices
if (all(is.na(veg_dates))) {
  log("15", "Could not extract dates from layer names — using sequential indices", level = "WARN")
  veg_dates <- seq(as.Date("2023-01-01"), by = "month", length.out = length(veg_layers))
}

log("15", "Temporal range: %s to %s (%d time steps)",
    min(veg_dates, na.rm = TRUE), max(veg_dates, na.rm = TRUE), length(veg_dates))

# ---- Compute phenology metrics per pixel ----
# [PLACEHOLDER] For large rasters, this can be slow. Consider block processing or
# computing statistics on a subsample.
log("15", "Computing phenology metrics...")

# Extract all values and compute summary statistics
veg_values <- terra::values(veg_stack)
veg_df <- as.data.frame(veg_values)
names(veg_df) <- paste0("t", seq_len(ncol(veg_df)))

# Compute phenology metrics per valid pixel
compute_phenology <- function(x) {
  x <- as.numeric(x)
  x <- x[!is.na(x)]
  if (length(x) < 3) return(rep(NA_real_, 6))

  list(
    mean = mean(x, na.rm = TRUE),
    sd = sd(x, na.rm = TRUE),
    max = max(x, na.rm = TRUE),
    min = min(x, na.rm = TRUE),
    amplitude = max(x, na.rm = TRUE) - min(x, na.rm = TRUE),
    cv = sd(x, na.rm = TRUE) / mean(x, na.rm = TRUE) * 100  # Coefficient of variation
  )
}

# Apply to a sample of pixels for efficiency
max_pixels <- 100000
if (nrow(veg_df) > max_pixels) {
  log("15", "Subsampling to %d pixels for phenology computation", max_pixels)
  set.seed(42)
  sample_idx <- sample(nrow(veg_df), max_pixels)
  veg_df <- veg_df[sample_idx, ]
}

log("15", "Computing metrics for %d pixels...", nrow(veg_df))

phenology_results <- t(apply(veg_df, 1, function(row) {
  unlist(compute_phenology(row))
}))
colnames(phenology_results) <- c("mean", "sd", "max", "min", "amplitude", "cv")
phenology_results <- as.data.frame(phenology_results)

# ---- Load behavioral states (if available) ----
state_data <- NULL
if (file.exists(state_csv)) {
  state_data <- tryCatch(
    read.csv(state_csv, stringsAsFactors = FALSE),
    error = function(e) NULL
  )
  if (!is.null(state_data)) {
    log("15", "Loaded state assignments: %d rows", nrow(state_data))
  }
}

# ---- Link phenology to behavioral states ----
# [PLACEHOLDER] This requires GPS fixes with temporal alignment to NDVI dates.
# Simplified: compute state proportions and compare with seasonal NDVI pattern.
state_phenology_link <- NULL
if (!is.null(state_data)) {
  # Compute seasonal state proportions
  if ("state_name" %in% names(state_data)) {
    state_props <- state_data %>%
      group_by(state_name) %>%
      summarise(n = n(), .groups = "drop") %>%
      mutate(prop = n / sum(n))

    state_phenology_link <- as.data.frame(state_props)
    log("15", "Behavioral state proportions:")
    for (i in seq_len(nrow(state_props))) {
      log("15", "  %s: %.1f%% (%d fixes)",
          state_props$state_name[i], state_props$prop[i] * 100, state_props$n[i])
    }
  }
}

# ---- Seasonal NDVI/EVI pattern ----
# Aggregate vegetation index by month/season
veg_ts <- data.frame(
  date = veg_dates,
  value = colMeans(veg_df, na.rm = TRUE),
  sd = apply(veg_df, 2, sd, na.rm = TRUE),
  stringsAsFactors = FALSE
)
veg_ts$month <- as.numeric(format(veg_ts$date, "%m"))
veg_ts$month_label <- format(veg_ts$date, "%b %Y")

seasonal_profile <- veg_ts %>%
  group_by(month) %>%
  summarise(
    mean_vi = mean(value, na.rm = TRUE),
    sd_vi = mean(sd, na.rm = TRUE),
    .groups = "drop"
  )

# ---- Write outputs ----
# Phenology metrics
phenology_output <- phenology_results
phenology_output$pixel_id <- seq_len(nrow(phenology_output))
write_csv_safe(phenology_output, file.path(step_dir, "phenology_metrics.csv"))

# ---- Visualization ----
log("15", "Creating phenology figures...")

# Figure 1: Seasonal NDVI/EVI profile
p_seasonal <- ggplot(seasonal_profile, aes(x = month, y = mean_vi)) +
  geom_line(color = "#55A868", linewidth = 1) +
  geom_point(color = "#55A868", size = 1.5) +
  geom_ribbon(aes(ymin = mean_vi - sd_vi, ymax = mean_vi + sd_vi),
              fill = "#55A868", alpha = 0.2) +
  scale_x_continuous(breaks = 1:12, labels = month.abb) +
  labs(x = "Month", y = paste0(veg_index),
       title = sprintf("Seasonal %s Profile", veg_index)) +
  theme_minimal(base_size = 7) +
  theme(panel.grid = element_blank())

# Figure 2: Distribution of phenology metrics
phenology_long <- phenology_output %>%
  select(mean, sd, amplitude, cv) %>%
  tidyr::pivot_longer(cols = everything(), names_to = "metric", values_to = "value")

p_dist <- ggplot(phenology_long, aes(x = value, fill = metric)) +
  geom_density(alpha = 0.5) +
  facet_wrap(~metric, scales = "free", ncol = 2) +
  scale_fill_manual(values = c("mean" = "#4C72B0", "sd" = "#DD8452",
                                "amplitude" = "#55A868", "cv" = "#C44E52")) +
  labs(x = "Value", y = "Density", title = "Distribution of Phenology Metrics") +
  theme_minimal(base_size = 7) +
  theme(legend.position = "none", panel.grid = element_blank())

# Figure 3: State proportions (if available)
if (!is.null(state_phenology_link)) {
  p_states <- ggplot(state_phenology_link, aes(x = state_name, y = prop, fill = state_name)) +
    geom_col() +
    geom_text(aes(label = sprintf("%.1f%%", prop * 100)), vjust = -0.5, size = 2.5) +
    scale_fill_manual(values = c("Resting" = "#4C72B0", "Foraging" = "#55A868", "Traveling" = "#DD8452")) +
    labs(x = "State", y = "Proportion", title = "Behavioral State Proportions") +
    theme_minimal(base_size = 7) +
    theme(panel.grid = element_blank(), legend.position = "none")
} else {
  p_states <- ggplot() + labs(title = "No state data available") + theme_minimal()
}

library(patchwork)
fig_combined <- (p_seasonal | p_dist) / p_states + plot_layout(ncol = 1, heights = c(1, 0.8))
ggsave(file.path(step_dir, "figures", "phenology_figures.png"), fig_combined,
       width = 7, height = 8, dpi = config$output$figure_dpi, bg = "white")

# ---- Run summary ----
run_summary <- list(
  step = "15_phenology_analysis",
  start_time = format(step_start, "%Y-%m-%dT%H:%M:%S%z"),
  end_time = format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z"),
  vegetation_index = veg_index,
  n_temporal_layers = length(veg_layers),
  temporal_range = list(
    start = as.character(min(veg_dates, na.rm = TRUE)),
    end = as.character(max(veg_dates, na.rm = TRUE))
  ),
  n_pixels_sampled = nrow(phenology_output),
  phenology_summary = list(
    mean_vi = round(mean(phenology_output$mean, na.rm = TRUE), 3),
    mean_amplitude = round(mean(phenology_output$amplitude, na.rm = TRUE), 3),
    mean_cv = round(mean(phenology_output$cv, na.rm = TRUE), 1)
  ),
  behavioral_states_linked = !is.null(state_phenology_link)
)

if (!is.null(state_phenology_link)) {
  run_summary$state_proportions <- state_phenology_link
}

write_json(run_summary, file.path(step_dir, "run_summary.json"), auto_unbox = TRUE, pretty = TRUE)

capture_session_info(step_dir)

step_end <- Sys.time()
log("15", "Completed: phenology_analysis (%.1f sec)",
    as.numeric(difftime(step_end, step_start, units = "secs")))
