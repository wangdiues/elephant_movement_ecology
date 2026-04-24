# ============================================================================
# Script: 04_workflows/16_landscape_change.R
# Purpose: Mann-Kendall trend analysis on EVI time series to detect landscape change.
#          Identify areas of greening, browning, or stability over the study period.
# Inputs:  04_outputs/r/runs/<run_id>/02_spatial_prep/raster_stack.rds (multi-temporal EVI)
#          04_outputs/r/runs/<run_id>/08_home_range_ctmm/akde_95.gpkg
#          00_governance/config.yml
# Outputs: 04_outputs/r/runs/<run_id>/16_landscape_change/trend_surface.tif
#          04_outputs/r/runs/<run_id>/16_landscape_change/change_summary.csv
#          04_outputs/r/runs/<run_id>/16_landscape_change/change_figures.png
#          04_outputs/r/runs/<run_id>/16_landscape_change/run_summary.json
# Dependencies: terra, Kendall (or modifiedmk), sf, ggplot2, yaml, 00_governance/functions_io.R
# Key assumptions: Raster stack contains multi-temporal EVI (or NDVI) layers in chronological order.
#                  Mann-Kendall test is appropriate for detecting monotonic trends.
#                  Sen's slope provides magnitude of change per pixel.
# Notes: Uses Kendall package for MK test; Sen's slope for trend magnitude.
#        [PLACEHOLDER] For very large rasters, consider block processing or
#        subsampling. The modifiedmk package offers pre-whitening for autocorrelation.
#        Trend analysis is computed per pixel; output is a trend (tau) raster.
# Status: CRITICAL — Phase 3
# ============================================================================

suppressPackageStartupMessages({
  library(terra)
  library(sf)
  library(dplyr)
  library(ggplot2)
  library(yaml)
  library(jsonlite)
})

# Try to load Kendall; fall back to modifiedmk if available
kendall_available <- requireNamespace("Kendall", quietly = TRUE)
modifiedmk_available <- requireNamespace("modifiedmk", quietly = TRUE)

if (kendall_available) suppressPackageStartupMessages(library(Kendall))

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
  step_dir <- file.path(run_dir, "16_landscape_change")
  raster_rds <- file.path(run_dir, "02_spatial_prep", "raster_stack.rds")
  akde_gpkg <- file.path(run_dir, "08_home_range_ctmm", "akde_95.gpkg")
} else {
  run_id <- format(Sys.time(), "run_%Y%m%d_%H%M%S")
  step_dir <- file.path("04_outputs/r/runs", run_id, "16_landscape_change")
  latest_run <- list.files("04_outputs/r/runs", pattern = "^run_", full.names = TRUE)
  if (length(latest_run) > 0) {
    latest_run <- latest_run[length(latest_run)]
    raster_rds <- file.path(latest_run, "02_spatial_prep", "raster_stack.rds")
    akde_gpkg <- file.path(latest_run, "08_home_range_ctmm", "akde_95.gpkg")
  } else {
    stop("No run directory found. Run steps 02 and 08 first.")
  }
}

dir.create(step_dir, recursive = TRUE, showWarnings = FALSE)
dir.create(file.path(step_dir, "figures"), recursive = TRUE, showWarnings = FALSE)
step_start <- Sys.time()
log("16", "Starting: landscape_change")

# ---- Check inputs ----
if (!file.exists(raster_rds)) {
  log("16", "Raster stack not found: %s", raster_rds, level = "WARN")
  run_summary <- list(
    step = "16_landscape_change",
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
log("16", "Loaded raster cache: %d entries / %d layers — %s",
    length(raster_stack), count_raster_layers(raster_stack),
    paste(raster_cache_names(raster_stack), collapse = ", "))

# Load AKDE if available (for masking to elephant range)
akde_sf <- NULL
if (file.exists(akde_gpkg)) {
  akde_sf <- tryCatch(
    st_read(akde_gpkg, quiet = TRUE),
    error = function(e) NULL
  )
  if (!is.null(akde_sf)) {
    log("16", "Loaded AKDE 95%% polygons: %d features", nrow(akde_sf))
  }
}

# ---- Identify vegetation index layers ----
# When multiple rasters match (e.g. mean composite + temporal stack),
# select the one with the most temporal layers.
vi_keys <- grep("NDVI|ndvi|EVI|evi", names(raster_stack), value = TRUE, ignore.case = TRUE)

if (length(vi_keys) == 0) {
  log("16", "No vegetation index layers found in raster stack — skipping", level = "WARN")
  run_summary <- list(
    step = "16_landscape_change",
    status = "skipped",
    reason = "No VI layers found in raster stack",
    start_time = format(step_start, "%Y-%m-%dT%H:%M:%S%z"),
    end_time = format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z")
  )
  write_json(run_summary, file.path(step_dir, "run_summary.json"), auto_unbox = TRUE, pretty = TRUE)
  capture_session_info(step_dir)
  quit(save = "no", status = 0)
}

# Pick the raster with the most temporal layers
best_key <- vi_keys[which.max(sapply(vi_keys, function(k) terra::nlyr(raster_stack[[k]])))]
vi_stack <- raster_stack[[best_key]]
n_times  <- terra::nlyr(vi_stack)

log("16", "Selected raster: %s (%d temporal layers)", best_key, n_times)

# Apply MODIS scale factor if values are int16-scaled (max >> 1)
vi_sample <- terra::values(vi_stack[[1]], mat = FALSE)
vi_max    <- max(vi_sample, na.rm = TRUE)
if (is.finite(vi_max) && vi_max > 1) {
  log("16", "Applying MODIS scale factor (÷10000); raw max = %.0f", vi_max)
  vi_stack <- vi_stack / 10000
}

if (n_times < 3) {
  log("16", "Too few VI layers (%d) for trend analysis — need at least 3", n_times, level = "WARN")
  run_summary <- list(
    step = "16_landscape_change",
    status = "skipped",
    reason = sprintf("Too few VI layers (%d) for trend analysis", n_times),
    start_time = format(step_start, "%Y-%m-%dT%H:%M:%S%z"),
    end_time = format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z")
  )
  write_json(run_summary, file.path(step_dir, "run_summary.json"), auto_unbox = TRUE, pretty = TRUE)
  capture_session_info(step_dir)
  quit(save = "no", status = 0)
}

log("16", "Using %d %s layers for trend analysis",
    n_times, ifelse(grepl("EVI", best_key, ignore.case = TRUE) &
                    !grepl("NDVI", best_key, ignore.case = TRUE), "EVI", "NDVI"))

# ---- Extract time series per pixel ----
log("16", "Extracting pixel time series...")
vi_values <- terra::values(vi_stack)
vi_df <- as.data.frame(vi_values)
names(vi_df) <- paste0("t", seq_len(ncol(vi_df)))

# Mask to AKDE extent if available
if (!is.null(akde_sf)) {
  log("16", "Masking to AKDE 95% extent...")
  akde_extent <- ext(akde_sf)
  vi_masked <- crop(vi_stack, akde_extent)
  vi_values <- terra::values(vi_masked)
  vi_df <- as.data.frame(vi_values)
  names(vi_df) <- paste0("t", seq_len(ncol(vi_df)))
  log("16", "Masked to %d pixels", nrow(vi_df))
}

# [PLACEHOLDER] For very large rasters, subsample pixels
max_pixels <- 200000
if (nrow(vi_df) > max_pixels) {
  log("16", "Subsampling to %d pixels for MK analysis", max_pixels)
  set.seed(42)
  sample_idx <- sample(nrow(vi_df), max_pixels)
  vi_df <- vi_df[sample_idx, ]
}

# ---- Mann-Kendall trend test per pixel ----
log("16", "Running Mann-Kendall trend test on %d pixels...", nrow(vi_df))

# Time index
time_idx <- seq_len(n_times)

# Function to compute MK test and Sen's slope
compute_trend <- function(x) {
  x <- as.numeric(x)
  x <- x[!is.na(x)]

  if (length(x) < 3) return(c(tau = NA_real_, p_value = NA_real_, sen_slope = NA_real_))

  if (kendall_available) {
    mk_result <- tryCatch({
      Kendall::MannKendall(x)
    }, error = function(e) NULL)

    if (!is.null(mk_result)) {
      # Sen's slope
      sen_slope <- tryCatch({
        # Pairwise slopes
        n <- length(x)
        slopes <- outer(x, x, "-") / outer(time_idx[1:n], time_idx[1:n], "-")
        slopes <- slopes[upper.tri(slopes)]
        median(slopes, na.rm = TRUE)
      }, error = function(e) NA_real_)

      return(c(
        tau     = unname(mk_result$tau),
        p_value = unname(mk_result$sl),
        sen_slope = unname(sen_slope)
      ))
    }
  }

  # Fallback: simple linear regression slope as trend proxy
  fit <- tryCatch(lm(x ~ time_idx[seq_along(x)]), error = function(e) NULL)
  if (!is.null(fit)) {
    return(c(tau = NA_real_, p_value = NA_real_, sen_slope = unname(coef(fit)[2])))
  }

  return(c(tau = NA_real_, p_value = NA_real_, sen_slope = NA_real_))
}

# Apply to all pixels
trend_results <- t(apply(vi_df, 1, compute_trend))
trend_df <- as.data.frame(trend_results)
trend_df$pixel_id <- seq_len(nrow(trend_df))

# Classify trend
trend_df$trend_class <- ifelse(
  is.na(trend_df$p_value), "unknown",
  ifelse(trend_df$p_value < 0.05 & trend_df$tau > 0, "greening",
    ifelse(trend_df$p_value < 0.05 & trend_df$tau < 0, "browning", "stable"))
)

log("16", "Trend classification:")
table_result <- table(trend_df$trend_class, useNA = "ifany")
for (cls in names(table_result)) {
  log("16", "  %s: %d pixels (%.1f%%)",
      cls, table_result[cls], table_result[cls] / nrow(trend_df) * 100)
}

# ---- Create trend surface raster ----
log("16", "Creating trend surface raster...")

# Create output rasters for tau, p-value, and Sen's slope
tau_raster <- vi_stack[[1]]
values(tau_raster) <- NA
p_raster <- vi_stack[[1]]
values(p_raster) <- NA
slope_raster <- vi_stack[[1]]
values(slope_raster) <- NA

if (nrow(trend_df) == ncell(tau_raster)) {
  values(tau_raster) <- trend_df$tau
  values(p_raster) <- trend_df$p_value
  values(slope_raster) <- trend_df$sen_slope
} else {
  # [PLACEHOLDER] If subsampled, we cannot reconstruct the full raster.
  # Instead, create a simplified output with available pixels.
  log("16", "Subsampled analysis — trend surface contains sampled pixels only", level = "WARN")
  # Still write with available data
  values(tau_raster)[seq_len(nrow(trend_df))] <- trend_df$tau
  values(p_raster)[seq_len(nrow(trend_df))] <- trend_df$p_value
  values(slope_raster)[seq_len(nrow(trend_df))] <- trend_df$sen_slope
}

names(tau_raster) <- "kendall_tau"
names(p_raster) <- "p_value"
names(slope_raster) <- "sen_slope"

# Combine into multi-layer raster
trend_stack <- c(tau_raster, p_raster, slope_raster)
trend_path <- file.path(step_dir, "trend_surface.tif")
writeRaster(trend_stack, trend_path, overwrite = TRUE)
log("16", "Written: trend_surface.tif")

# ---- Write change summary ----
change_summary <- trend_df %>%
  group_by(trend_class) %>%
  summarise(
    n_pixels = n(),
    mean_tau = mean(tau, na.rm = TRUE),
    mean_slope = mean(sen_slope, na.rm = TRUE),
    .groups = "drop"
  ) %>%
  mutate(prop = n_pixels / sum(n_pixels))

write_csv_safe(change_summary, file.path(step_dir, "change_summary.csv"))

# ---- Visualization ----
log("16", "Creating change figures...")

# Figure 1: Trend classification bar
class_counts <- trend_df %>%
  group_by(trend_class) %>%
  summarise(n = n(), .groups = "drop") %>%
  mutate(prop = n / sum(n))

p_bar <- ggplot(class_counts, aes(x = trend_class, y = prop, fill = trend_class)) +
  geom_col() +
  geom_text(aes(label = sprintf("%.1f%%", prop * 100)), vjust = -0.5, size = 3) +
  scale_fill_manual(values = c("greening" = "#55A868", "browning" = "#C44E52",
                                "stable" = "#4C72B0", "unknown" = "grey70")) +
  labs(x = "Trend Class", y = "Proportion of Pixels", title = "Landscape Change Classification") +
  theme_minimal(base_size = 7) +
  theme(panel.grid = element_blank(), legend.position = "none")

# Figure 2: Distribution of tau values
p_tau <- ggplot(trend_df, aes(x = tau)) +
  geom_histogram(bins = 50, fill = "#4C72B0", color = "white") +
  geom_vline(xintercept = 0, color = "red", linetype = "dashed", linewidth = 0.8) +
  labs(x = "Kendall's Tau", y = "Count", title = "Distribution of Trend Strength") +
  theme_minimal(base_size = 7) +
  theme(panel.grid = element_blank())

# Figure 3: Sen's slope distribution
p_slope <- ggplot(trend_df, aes(x = sen_slope)) +
  geom_histogram(bins = 50, fill = "#DD8452", color = "white") +
  geom_vline(xintercept = 0, color = "red", linetype = "dashed", linewidth = 0.8) +
  labs(x = "Sen's Slope", y = "Count", title = "Distribution of Change Magnitude") +
  theme_minimal(base_size = 7) +
  theme(panel.grid = element_blank())

library(patchwork)
fig_combined <- p_bar / (p_tau | p_slope) + plot_layout(ncol = 1, heights = c(0.6, 1))
ggsave(file.path(step_dir, "figures", "change_figures.png"), fig_combined,
       width = 7, height = 8, dpi = config$output$figure_dpi, bg = "white")

# ---- Run summary ----
run_summary <- list(
  step = "16_landscape_change",
  start_time = format(step_start, "%Y-%m-%dT%H:%M:%S%z"),
  end_time = format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z"),
  n_temporal_layers = n_times,
  n_pixels_analyzed = nrow(trend_df),
  vegetation_index = ifelse(grepl("EVI", best_key, ignore.case = TRUE) &
                            !grepl("NDVI", best_key, ignore.case = TRUE), "EVI", "NDVI"),
  kendall_package_used = kendall_available,
  trend_classification = as.list(as.data.frame(table(trend_df$trend_class, useNA = "ifany"))),
  trend_summary = list(
    greening_pct = round(sum(trend_df$trend_class == "greening") / nrow(trend_df) * 100, 1),
    browning_pct = round(sum(trend_df$trend_class == "browning") / nrow(trend_df) * 100, 1),
    stable_pct = round(sum(trend_df$trend_class == "stable") / nrow(trend_df) * 100, 1)
  ),
  masked_to_akde = !is.null(akde_sf)
)
write_json(run_summary, file.path(step_dir, "run_summary.json"), auto_unbox = TRUE, pretty = TRUE)

capture_session_info(step_dir)

step_end <- Sys.time()
log("16", "Completed: landscape_change (%.1f sec)",
    as.numeric(difftime(step_end, step_start, units = "secs")))
