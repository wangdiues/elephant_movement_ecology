# ============================================================================
# Script: 04_workflows/02_spatial_prep.R
# Purpose: Load all environmental rasters and vectors, validate CRS alignment,
#          crop to study area buffer, cache as SpatRaster/SpatVector stack
# Inputs:  02_data/raw_data/environmental_data/*.tif, *.shp, *.geojson
#          02_data/raw_data/raw_movement_data/conflict/conflict_incidents.csv
#          00_governance/config.yml
# Outputs: 04_outputs/r/runs/<run_id>/02_spatial_prep/raster_stack.rds (terra SpatRaster list)
#          04_outputs/r/runs/<run_id>/02_spatial_prep/vector_layers.rds (sf objects list)
#          04_outputs/r/runs/<run_id>/02_spatial_prep/conflict_sf.rds
#          04_outputs/r/runs/<run_id>/02_spatial_prep/run_summary.json
# Dependencies: terra, sf, dplyr, yaml, 00_governance/functions_io.R, functions_spatial.R
# Key assumptions: All rasters cover study area bbox; rasters may have different CRS/resolution
# Notes: Does NOT extract values at GPS points yet — that is step 06.
#        This step validates, crops, reprojects, and caches the environmental backbone.
# Status: CRITICAL — Phase 1
# ============================================================================

suppressPackageStartupMessages({
  library(sf)
  library(terra)
  library(dplyr)
  library(yaml)
  library(jsonlite)
  library(glue)
})

source("00_governance/functions_io.R")
source("00_governance/functions_spatial.R")

config <- load_config()
params <- config$analysis
env_dir    <- config$paths$environmental_data_dir
target_crs <- config$crs$bhutan_national_grid

# ---- Arguments ----
args <- commandArgs(trailingOnly = TRUE)
run_dir <- if (length(args) >= 1 && nchar(args[1]) > 0) args[1] else NULL
log <- if (length(args) >= 2 && args[2] != "") {
  create_logger_simple(args[2])
} else {
  create_logger_simple("04_outputs/r/runs/temp/pipeline_log.jsonl")
}

if (!is.null(run_dir)) {
  step_dir <- file.path(run_dir, "02_spatial_prep")
} else {
  run_id <- format(Sys.time(), "run_%Y%m%d_%H%M%S")
  step_dir <- file.path("04_outputs/r/runs", run_id, "02_spatial_prep")
}

dir.create(step_dir, recursive = TRUE, showWarnings = FALSE)
step_start <- Sys.time()
log("02", "Starting: spatial_prep")

# ---- Create study area bbox polygon ----
bbox     <- config$study_area
buffer_m <- if (!is.null(bbox$buffer_m)) bbox$buffer_m else 5000L
bbox_sf  <- bbox_to_sf(bbox$xmin, bbox$ymin, bbox$xmax, bbox$ymax, crs = 4326L)
bbox_sf  <- project_to_bhutan_grid(bbox_sf)

log("02", "Study area bbox: %.4f, %.4f, %.4f, %.4f (WGS84)",
    bbox$xmin, bbox$ymin, bbox$xmax, bbox$ymax)

# ---- Load raster files ----
raster_files <- list.files(env_dir, pattern = "\\.(tif|TIF)$", full.names = TRUE)
log("02", "Found %d raster files", length(raster_files))

# Exclude visualisation-only rasters that are not environmental predictors:
#   StudyArea_TrueColor — large corrupted/incomplete satellite composite; basemaps
#                         are now fetched at runtime from ESRI/OSM web services.
skip_patterns <- c("StudyArea_TrueColor")
raster_files <- raster_files[!grepl(paste(skip_patterns, collapse = "|"), basename(raster_files))]
log("02", "After exclusions: %d raster files to process", length(raster_files))

raster_stack <- list()
raster_info <- list()

for (rf in raster_files) {
  if (!file.exists(rf)) next

  rast <- tryCatch(terra::rast(rf), error = function(e) {
    log("02", "Failed to load raster: %s — %s", basename(rf), e$message, level = "WARN")
    return(NULL)
  })

  if (is.null(rast) || inherits(rast, "try-error")) next

  rast_name <- tools::file_path_sans_ext(basename(rf))

  # Ensure CRS
  if (is.na(terra::crs(rast))) {
    log("02", "Raster %s has no CRS — skipping", rast_name, level = "WARN")
    next
  }

  if (terra::crs(rast) != target_crs) {
    log("02", "Reprojecting %s to %s", rast_name, target_crs)
    rast <- tryCatch(
      terra::project(rast, target_crs),
      error = function(e) {
        log("02", "Reprojection failed for %s: %s — skipping", rast_name, e$message, level = "WARN")
        NULL
      }
    )
    if (is.null(rast)) next
  }

  # Crop to study area with buffer
  rast <- terra::crop(rast, vect(bbox_sf))

  raster_stack[[rast_name]] <- rast
  raster_info[[rast_name]] <- list(
    file = basename(rf),
    ncol = ncol(rast),
    nrow = nrow(rast),
    nlyr = nlyr(rast),
    crs = terra::crs(rast),
    extent = as.list(terra::ext(rast)),
    min_val = as.numeric(minmax(rast)[1, 1]),
    max_val = as.numeric(minmax(rast)[2, 1])
  )

  log("02", "  [RASTER] %s: %d x %d cells, %d layer(s)",
      rast_name, ncol(rast), nrow(rast), nlyr(rast))
}

log("02", "Loaded %d rasters successfully", length(raster_stack))

# ---- Load vector files ----
vector_patterns <- c("\\.shp$", "\\.geojson$", "\\.GeoJSON$")
vector_files <- list.files(env_dir, pattern = paste(vector_patterns, collapse = "|"),
                            full.names = TRUE, ignore.case = TRUE)

# Handle Open Buildings pattern (multiple tiles)
ob_pattern <- file.path(env_dir, "OpenBuildings_tile_*.geojson")
ob_files <- list.files(env_dir, pattern = "OpenBuildings_tile_.*\\.geojson$",
                        full.names = TRUE, ignore.case = TRUE)
if (length(ob_files) > 0) {
  vector_files <- c(vector_files, ob_files)
}

vector_layers <- list()
vector_info <- list()

for (vf in unique(vector_files)) {
  if (!file.exists(vf)) next

  vec <- tryCatch(
    st_read(vf, quiet = TRUE),
    error = function(e) {
      log("02", "Failed to load vector: %s — %s", basename(vf), e$message, level = "WARN")
      return(NULL)
    }
  )

  if (is.null(vec)) next

  vec_name <- tools::file_path_sans_ext(basename(vf))

  # Project to Bhutan National Grid
  vec <- project_to_bhutan_grid(vec)

  # Crop to study area
  vec <- st_intersection(vec, st_buffer(bbox_sf, buffer_m))

  vector_layers[[vec_name]] <- vec
  vector_info[[vec_name]] <- list(
    file = basename(vf),
    n_features = nrow(vec),
    geometry_type = as.character(st_geometry_type(vec)[1]),
    crs = st_crs(vec)$input
  )

  log("02", "  [VECTOR] %s: %d features (%s)", vec_name, nrow(vec),
      as.character(st_geometry_type(vec)[1]))
}

log("02", "Loaded %d vector layers successfully", length(vector_layers))

# ---- Load conflict data ----
conflict_csv <- list.files(config$paths$conflict_data, pattern = "conflict.*\\.csv$",
                            full.names = TRUE, ignore.case = TRUE)
conflict_data <- NULL
conflict_n <- 0

if (length(conflict_csv) > 0) {
  conflict_data <- read.csv(conflict_csv[1], stringsAsFactors = FALSE, na.strings = c("", "NA", "na"))
  conflict_n <- nrow(conflict_data)

  lon_col <- if ("lon" %in% names(conflict_data)) "lon" else if ("longitude" %in% names(conflict_data)) "longitude" else NULL
  lat_col <- if ("lat" %in% names(conflict_data)) "lat" else if ("latitude"  %in% names(conflict_data)) "latitude"  else NULL

  if (!is.null(lat_col) && !is.null(lon_col)) {
    conflict_sf <- st_as_sf(conflict_data, coords = c(lon_col, lat_col), crs = 4326, remove = FALSE)
    conflict_sf <- project_to_bhutan_grid(conflict_sf)
    write_rds_safe(conflict_sf, file.path(step_dir, "conflict_sf.rds"))
    log("02", "Conflict data: %d incidents loaded and projected", conflict_n)
  } else {
    log("02", "Conflict CSV missing lat/lon columns — saving as-is", level = "WARN")
    write_rds_safe(conflict_data, file.path(step_dir, "conflict_sf.rds"))
  }
}

# ---- Write outputs ----
raster_cache_dir <- file.path(step_dir, "rasters")
dir.create(raster_cache_dir, recursive = TRUE, showWarnings = FALSE)

raster_cache_paths <- setNames(character(0), character(0))
for (rast_name in names(raster_stack)) {
  out_path <- file.path(raster_cache_dir, paste0(rast_name, ".tif"))
  terra::writeRaster(raster_stack[[rast_name]], out_path, overwrite = TRUE)
  raster_cache_paths[[rast_name]] <- out_path
}

write_rds_safe(raster_cache_paths, file.path(step_dir, "raster_stack.rds"))
write_rds_safe(vector_layers, file.path(step_dir, "vector_layers.rds"))

# ---- Summary ----
run_summary <- list(
  step = "02_spatial_prep",
  start_time = format(step_start, "%Y-%m-%dT%H:%M:%S%z"),
  end_time = format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z"),
  n_rasters_loaded = length(raster_stack),
  raster_names = names(raster_stack),
  raster_info = raster_info,
  n_vectors_loaded = length(vector_layers),
  vector_names = names(vector_layers),
  vector_info = vector_info,
  conflict_n_records = conflict_n,
  target_crs = target_crs,
  study_area_bbox = bbox,
  buffer_m = buffer_m
)
write_json(run_summary, file.path(step_dir, "run_summary.json"), auto_unbox = TRUE, pretty = TRUE)

capture_session_info(step_dir)

step_end <- Sys.time()
log("02", "Completed: spatial_prep (%.1f sec)",
    as.numeric(difftime(step_end, step_start, units = "secs")))
