# ============================================================================
# Script: 04_workflows/06_environmental_extraction.R
# Purpose: Extract environmental covariates at each GPS fix location with multi-scale buffers.
#          Link clean track + behavioral states to raster values + vector distances.
# Inputs:  04_outputs/r/runs/<run_id>/01_ingest_standardize/clean_track.rds
#          04_outputs/r/runs/<run_id>/05_behavioral_states_hmm/state_assignments.csv
#          04_outputs/r/runs/<run_id>/02_spatial_prep/raster_stack.rds
#          04_outputs/r/runs/<run_id>/02_spatial_prep/vector_layers.rds
#          00_governance/config.yml
# Outputs: 04_outputs/r/runs/<run_id>/06_environmental_extraction/gps_with_env.csv
#          04_outputs/r/runs/<run_id>/06_environmental_extraction/extraction_summary.json
#          04_outputs/r/runs/<run_id>/06_environmental_extraction/run_summary.json
# Dependencies: terra, sf, dplyr, yaml, 00_governance/functions_io.R, functions_spatial.R
# Key assumptions: Rasters are aligned to common CRS; GPS fixes are projected to match raster CRS
# Notes: Replaces 02_extract_environmental_data.py. Uses terra::extract() with point + buffer mode.
# Status: CRITICAL — Phase 1
# ============================================================================

suppressPackageStartupMessages({
  library(sf)
  library(terra)
  library(dplyr)
  library(yaml)
  library(jsonlite)
})

source("00_governance/functions_io.R")
source("00_governance/functions_spatial.R")

config <- load_config()
params <- config$analysis
buffer_radii <- config$analysis$buffer_radii_m
target_crs <- config$crs$bhutan_national_grid

args <- commandArgs(trailingOnly = TRUE)
run_dir <- if (length(args) >= 1 && nchar(args[1]) > 0) args[1] else NULL
log <- if (length(args) >= 2 && args[2] != "") {
  create_logger_simple(args[2])
} else {
  create_logger_simple("04_outputs/r/runs/temp/pipeline_log.jsonl")
}

if (!is.null(run_dir)) {
  step_dir <- file.path(run_dir, "06_environmental_extraction")
  track_rds <- file.path(run_dir, "01_ingest_standardize", "clean_track.rds")
  state_csv <- file.path(run_dir, "05_behavioral_states_hmm", "state_assignments.csv")
  raster_rds <- file.path(run_dir, "02_spatial_prep", "raster_stack.rds")
  vector_rds <- file.path(run_dir, "02_spatial_prep", "vector_layers.rds")
} else {
  run_id <- format(Sys.time(), "run_%Y%m%d_%H%M%S")
  step_dir <- file.path("04_outputs/r/runs", run_id, "06_environmental_extraction")
  latest_run <- list.files("04_outputs/r/runs", pattern = "^run_", full.names = TRUE)
  if (length(latest_run) > 0) {
    latest_run <- latest_run[length(latest_run)]
    track_rds <- file.path(latest_run, "01_ingest_standardize", "clean_track.rds")
    state_csv <- file.path(latest_run, "05_behavioral_states_hmm", "state_assignments.csv")
    raster_rds <- file.path(latest_run, "02_spatial_prep", "raster_stack.rds")
    vector_rds <- file.path(latest_run, "02_spatial_prep", "vector_layers.rds")
  } else {
    stop("No run directory found. Run steps 01, 02, 05 first.")
  }
}

dir.create(step_dir, recursive = TRUE, showWarnings = FALSE)
step_start <- Sys.time()
log("06", "Starting: environmental_extraction")

# ---- Load inputs ----
if (!file.exists(track_rds)) stop(sprintf("Track not found: %s", track_rds))
track_sf <- readRDS(track_rds)

if (!file.exists(raster_rds)) stop(sprintf("Raster stack not found: %s", raster_rds))
raster_stack <- load_raster_cache(raster_rds)
log("06", "Loaded raster cache: %d entries / %d layers",
    length(raster_stack), count_raster_layers(raster_stack))

if (!file.exists(vector_rds)) stop(sprintf("Vector layers not found: %s", vector_rds))
vector_layers <- readRDS(vector_rds)

# Load behavioral states if available
state_data <- NULL
if (file.exists(state_csv)) {
  state_data <- read.csv(state_csv, stringsAsFactors = FALSE)
  log("06", "Loaded state assignments: %d rows", nrow(state_data))
}

n_fixes <- nrow(track_sf)
log("06", "Loaded track: %d fixes, projecting to %s", n_fixes, target_crs)

# ---- Project track to raster CRS ----
track_proj <- project_to_bhutan_grid(track_sf)

# ---- 1. Point-based raster extraction (no buffer) ----
log("06", "Extracting raster values at fix locations...")
extraction_results <- list()

for (raster_name in names(raster_stack)) {
  rast <- raster_stack[[raster_name]]

  # Skip if raster has invalid external pointer (common with large rasters saved to RDS)
  rast_valid <- tryCatch({
    terra::ext(rast)
    TRUE
  }, error = function(e) FALSE)

  if (!rast_valid) {
    log("06", "  Skipping %s: invalid raster (external pointer)", raster_name, level = "WARN")
    next
  }

  # Extract at point locations
  pt_values <- tryCatch(
    terra::extract(rast, vect(track_proj), ID = TRUE),
    error = function(e) {
      log("06", "  Extraction failed for %s: %s", raster_name, e$message, level = "WARN")
      NULL
    }
  )

  if (is.null(pt_values)) next

  # Rename columns to avoid conflicts
  col_names <- names(pt_values)
  if (length(col_names) > 1) {
    new_names <- c("ID", paste0(raster_name, "_", col_names[2:ncol(pt_values)]))
    names(pt_values) <- new_names
  }

  extraction_results[[raster_name]] <- pt_values
  log("06", "  Extracted %s: %d layers, %d fixes matched",
      raster_name, ncol(pt_values) - 1, nrow(pt_values))
}

# ---- 2. Multi-scale buffer extraction ----
log("06", "Computing buffer-based statistics (radii: %s m)...", paste(buffer_radii, collapse = ", "))
buffer_results <- list()

if (nrow(track_proj) > 10000) {
  log("06", "Skipping raster buffer statistics for large track (%d fixes); point covariates and vector distances retained",
      nrow(track_proj), level = "WARN")
} else {
  for (raster_name in names(raster_stack)) {
    rast <- raster_stack[[raster_name]]

    # Skip invalid rasters
    rast_valid <- tryCatch({ terra::ext(rast); TRUE }, error = function(e) FALSE)
    if (!rast_valid) next

    n_lyr <- tryCatch(nlyr(rast), error = function(e) 0)
    if (n_lyr == 0) next

    # Only compute buffers for single-layer rasters (skip multi-band)
    if (n_lyr > 1) {
      log("06", "  Skipping %s (multi-layer) for buffer extraction", raster_name)
      next
    }

    for (r in buffer_radii) {
      buf_stats <- extract_buffer_stats(rast, track_proj, radius_m = r)

      if (ncol(buf_stats) > 1) {
        names(buf_stats) <- c("ID", paste0(raster_name, "_buf", r))
        buffer_results[[paste0(raster_name, "_buf", r)]] <- buf_stats
      }
    }
  }
}

# ---- 3. Distance to vector features ----
log("06", "Computing distances to vector features...")
distance_results <- list()

for (vec_name in names(vector_layers)) {
  vec <- vector_layers[[vec_name]]

  if (nrow(vec) == 0) {
    log("06", "  Skipping %s (empty)", vec_name)
    next
  }

  if (nrow(track_proj) > 10000 && (grepl("^OpenBuildings", vec_name) || nrow(vec) > 5000)) {
    log("06", "  Skipping %s for large-track distance computation (%d features)",
        vec_name, nrow(vec), level = "WARN")
    next
  }

  dists <- distance_to_features(track_proj, vec)
  distance_results[[vec_name]] <- data.frame(
    ID = seq_len(nrow(track_proj)),
    dist_to = dists
  )
  log("06", "  Distance to %s: min=%.0f m, median=%.0f m",
      vec_name, min(dists, na.rm = TRUE), median(dists, na.rm = TRUE))
}

# ---- Combine all extractions ----
log("06", "Combining %d extraction results...",
    length(extraction_results) + length(buffer_results) + length(distance_results))

# Start with track data
combined <- track_sf %>%
  st_drop_geometry() %>%
  mutate(ID = row_number())

# Merge point extractions
for (name in names(extraction_results)) {
  combined <- left_join(combined, extraction_results[[name]], by = "ID")
}

# Merge buffer extractions
for (name in names(buffer_results)) {
  combined <- left_join(combined, buffer_results[[name]], by = "ID")
}

# Merge distance extractions
for (name in names(distance_results)) {
  combined <- left_join(combined, distance_results[[name]], by = "ID")
}

# Merge behavioral states
if (!is.null(state_data)) {
  if (all(c("elephant_id", "timestamp", "state_name", "state") %in% names(state_data))) {
    state_data$timestamp <- as.character(state_data$timestamp)
    combined$timestamp <- as.character(combined$timestamp)
    combined <- left_join(
      combined,
      state_data %>%
        transmute(
          elephant_id,
          timestamp,
          behavioral_state = state_name,
          hmm_state = state
        ),
      by = c("elephant_id", "timestamp")
    )
  }
}

# Remove ID column
combined <- combined %>% select(-ID)

log("06", "Final dataset: %d rows, %d columns", nrow(combined), ncol(combined))

# ---- Write outputs ----
write_csv_safe(combined, file.path(step_dir, "gps_with_env.csv"))

# Extraction summary
extraction_summary <- list(
  n_fixes = nrow(combined),
  n_columns = ncol(combined),
  n_rasters_extracted = length(extraction_results),
  raster_names = names(extraction_results),
  n_buffer_extractions = length(buffer_results),
  buffer_radii = buffer_radii,
  n_distances_computed = length(distance_results),
  distance_features = names(distance_results),
  behavioral_states_included = "behavioral_state" %in% names(combined) &&
    any(!is.na(combined$behavioral_state))
)

write_json(extraction_summary, file.path(step_dir, "extraction_summary.json"),
           auto_unbox = TRUE, pretty = TRUE, digits.NA = "lossless")

# Run summary
run_summary <- list(
  step = "06_environmental_extraction",
  start_time = format(step_start, "%Y-%m-%dT%H:%M:%S%z"),
  end_time = format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z"),
  n_fixes_matched = nrow(combined),
  n_raster_layers_extracted = length(extraction_results),
  n_buffer_radii = length(buffer_results),
  extraction_success_rate = round(nrow(combined) / n_fixes * 100, 1),
  total_columns = ncol(combined)
)
write_json(run_summary, file.path(step_dir, "run_summary.json"), auto_unbox = TRUE, pretty = TRUE)

capture_session_info(step_dir)

step_end <- Sys.time()
log("06", "Completed: environmental_extraction (%.1f sec)",
    as.numeric(difftime(step_end, step_start, units = "secs")))
