# ============================================================================
# Script: 04_workflows/17_conflict_hotspots.R
# Purpose: Kernel density estimation of HEC incidents to identify conflict hotspots.
#          Classify hotspot intensity levels and extract spatial statistics.
# Inputs:  04_outputs/r/runs/<run_id>/conflict/conflict_sf.rds
#          04_outputs/r/runs/<run_id>/08_home_range_ctmm/kde_95.gpkg
#          04_outputs/r/runs/<run_id>/02_spatial_prep/vector_layers.rds
#          00_governance/config.yml
# Outputs: 04_outputs/r/runs/<run_id>/17_conflict_hotspots/hotspot_surface.tif
#          04_outputs/r/runs/<run_id>/17_conflict_hotspots/hotspot_polygons.gpkg
#          04_outputs/r/runs/<run_id>/17_conflict_hotspots/hotspot_figures.png
#          04_outputs/r/runs/<run_id>/17_conflict_hotspots/run_summary.json
# Dependencies: sf, terra, spatstat, ggplot2, yaml, 00_governance/functions_io.R
# Key assumptions: Conflict incidents are georeferenced points.
#                  KDE bandwidth should reflect the spatial scale of conflict clustering.
#                  Hotspot polygons are derived from density threshold classification.
# Notes: Uses spatstat for KDE with edge correction.
#        Hotspot classification uses natural breaks or quantile thresholds.
#        [PLACEHOLDER] Bandwidth selection may need tuning based on data density.
# Status: CRITICAL — Phase 2
# ============================================================================

suppressPackageStartupMessages({
  library(sf)
  library(terra)
  library(ggplot2)
  library(yaml)
  library(jsonlite)
  library(spatstat.geom)
  library(spatstat.explore)
  library(grid)
})

source("00_governance/functions_io.R")
source("00_governance/functions_spatial.R")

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
  step_dir <- file.path(run_dir, "17_conflict_hotspots")
  # [PLACEHOLDER] Adjust conflict data path based on pipeline structure
  conflict_rds <- file.path(run_dir, "conflict", "conflict_sf.rds")
  if (!file.exists(conflict_rds)) {
    conflict_rds <- file.path(run_dir, "02_spatial_prep", "conflict_sf.rds")
  }
  kde_gpkg <- file.path(run_dir, "08_home_range_ctmm", "kde_95.gpkg")
  # Also try akde_95.gpkg as fallback
  if (!file.exists(kde_gpkg)) {
    kde_gpkg <- file.path(run_dir, "08_home_range_ctmm", "akde_95.gpkg")
  }
  vector_rds <- file.path(run_dir, "02_spatial_prep", "vector_layers.rds")
} else {
  run_id <- format(Sys.time(), "run_%Y%m%d_%H%M%S")
  step_dir <- file.path("04_outputs/r/runs", run_id, "17_conflict_hotspots")
  latest_run <- list.files("04_outputs/r/runs", pattern = "^run_", full.names = TRUE)
  if (length(latest_run) > 0) {
    latest_run <- latest_run[length(latest_run)]
    conflict_rds <- file.path(latest_run, "conflict", "conflict_sf.rds")
    if (!file.exists(conflict_rds)) {
      conflict_rds <- file.path(latest_run, "02_spatial_prep", "conflict_sf.rds")
    }
    kde_gpkg <- file.path(latest_run, "08_home_range_ctmm", "kde_95.gpkg")
    if (!file.exists(kde_gpkg)) {
      kde_gpkg <- file.path(latest_run, "08_home_range_ctmm", "akde_95.gpkg")
    }
    vector_rds <- file.path(latest_run, "02_spatial_prep", "vector_layers.rds")
  } else {
    stop("No run directory found. Run steps 02 and 08 first.")
  }
}

dir.create(step_dir, recursive = TRUE, showWarnings = FALSE)
dir.create(file.path(step_dir, "figures"), recursive = TRUE, showWarnings = FALSE)
step_start <- Sys.time()
log("17", "Starting: conflict_hotspots")

# ---- Check inputs ----
inputs_ok <- TRUE
if (!file.exists(conflict_rds)) {
  log("17", "Conflict data not found: %s", conflict_rds, level = "WARN")
  inputs_ok <- FALSE
}

if (!inputs_ok) {
  log("17", "Missing conflict data — writing empty summary and skipping", level = "WARN")
  run_summary <- list(
    step = "17_conflict_hotspots",
    status = "skipped",
    reason = "conflict_sf.rds not found",
    start_time = format(step_start, "%Y-%m-%dT%H:%M:%S%z"),
    end_time = format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z")
  )
  write_json(run_summary, file.path(step_dir, "run_summary.json"), auto_unbox = TRUE, pretty = TRUE)
  capture_session_info(step_dir)
  quit(save = "no", status = 0)
}

# ---- Load inputs ----
conflict_sf <- tryCatch(
  readRDS(conflict_rds),
  error = function(e) {
    log("17", "Failed to read conflict data: %s", e$message, level = "ERROR")
    NULL
  }
)

if (is.null(conflict_sf) || nrow(conflict_sf) == 0) {
  log("17", "No conflict data — skipping", level = "WARN")
  run_summary <- list(
    step = "17_conflict_hotspots",
    status = "skipped",
    reason = "Conflict data is empty or unreadable",
    start_time = format(step_start, "%Y-%m-%dT%H:%M:%S%z"),
    end_time = format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z")
  )
  write_json(run_summary, file.path(step_dir, "run_summary.json"), auto_unbox = TRUE, pretty = TRUE)
  capture_session_info(step_dir)
  quit(save = "no", status = 0)
}

n_conflicts <- nrow(conflict_sf)
log("17", "Loaded conflict data: %d incidents", n_conflicts)

# Ensure sf object
if (!inherits(conflict_sf, "sf")) {
  if (all(c("lon", "lat") %in% names(conflict_sf))) {
    conflict_sf <- st_as_sf(conflict_sf, coords = c("lon", "lat"), crs = 4326, remove = FALSE)
  } else {
    log("17", "Cannot convert conflict data to sf — skipping", level = "ERROR")
    run_summary <- list(
      step = "17_conflict_hotspots",
      status = "failed",
      reason = "Conflict data cannot be converted to sf",
      start_time = format(step_start, "%Y-%m-%dT%H:%M:%S%z"),
      end_time = format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z")
    )
    write_json(run_summary, file.path(step_dir, "run_summary.json"), auto_unbox = TRUE, pretty = TRUE)
    capture_session_info(step_dir)
    quit(save = "no", status = 1)
  }
}

# Load KDE/AKDE boundary if available
boundary_sf <- NULL
if (file.exists(kde_gpkg)) {
  boundary_sf <- tryCatch(
    st_read(kde_gpkg, quiet = TRUE),
    error = function(e) NULL
  )
  if (!is.null(boundary_sf)) {
    log("17", "Loaded boundary (KDE/AKDE): %d features", nrow(boundary_sf))
  }
}

# Load vector layers if available
vector_layers <- NULL
if (file.exists(vector_rds)) {
  vector_layers <- tryCatch(
    readRDS(vector_rds),
    error = function(e) NULL
  )
  if (!is.null(vector_layers)) {
    log("17", "Loaded vector layers: %s", paste(names(vector_layers), collapse = ", "))
  }
}

# ---- Project to metric CRS ----
target_crs <- config$crs$bhutan_national_grid
conflict_proj <- tryCatch(
  st_transform(conflict_sf, target_crs),
  error = function(e) {
    log("17", "Failed to project conflict data — skipping", level = "ERROR")
    NULL
  }
)

if (is.null(conflict_proj)) {
  run_summary <- list(
    step = "17_conflict_hotspots",
    status = "failed",
    reason = "CRS projection failed",
    start_time = format(step_start, "%Y-%m-%dT%H:%M:%S%z"),
    end_time = format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z")
  )
  write_json(run_summary, file.path(step_dir, "run_summary.json"), auto_unbox = TRUE, pretty = TRUE)
  capture_session_info(step_dir)
  quit(save = "no", status = 1)
}

# ---- Define study window ----
# Use boundary extent if available, otherwise use conflict point extent
if (!is.null(boundary_sf)) {
  window_sf <- boundary_sf
} else {
  # Create a bounding box with 5km buffer
  bbox <- st_bbox(conflict_proj)
  buffer_m <- 5000
  window_sf <- st_as_sf(data.frame(
    geometry = st_sfc(st_polygon(list(
      rbind(
        c(bbox["xmin"] - buffer_m, bbox["ymin"] - buffer_m),
        c(bbox["xmax"] + buffer_m, bbox["ymin"] - buffer_m),
        c(bbox["xmax"] + buffer_m, bbox["ymax"] + buffer_m),
        c(bbox["xmin"] - buffer_m, bbox["ymax"] + buffer_m),
        c(bbox["xmin"] - buffer_m, bbox["ymin"] - buffer_m)
      )
    )), crs = target_crs)
  ))
}

# ---- Kernel Density Estimation using spatstat ----
log("17", "Computing kernel density estimation...")

# Convert sf points to spatstat ppp
coords <- st_coordinates(conflict_proj)

# Create spatstat window from boundary
if (!is.null(boundary_sf)) {
  boundary_proj <- st_transform(boundary_sf, target_crs)
  # [PLACEHOLDER] Converting sf polygon to spatstat owin — simplified approach.
  # For complex multi-polygon boundaries, consider using as.owin from sf.
  boundary_coords <- st_coordinates(boundary_proj)[, 1:2]
  win <- tryCatch(
    spatstat.geom::as.owin(st_as_sf(window_sf)),
    error = function(e) {
      # Fallback: rectangular window
      bbox <- st_bbox(window_sf)
      spatstat.geom::owin(
        xrange = c(bbox["xmin"], bbox["xmax"]),
        yrange = c(bbox["ymin"], bbox["ymax"])
      )
    }
  )
} else {
  bbox <- st_bbox(window_sf)
  win <- spatstat.geom::owin(
    xrange = c(bbox["xmin"], bbox["xmax"]),
    yrange = c(bbox["ymin"], bbox["ymax"])
  )
}

# Create point pattern
pp <- tryCatch({
  spatstat.geom::ppp(
    x = coords[, 1],
    y = coords[, 2],
    window = win
  )
}, error = function(e) {
  log("17", "Failed to create point pattern: %s", e$message, level = "ERROR")
  NULL
})

if (is.null(pp)) {
  run_summary <- list(
    step = "17_conflict_hotspots",
    status = "failed",
    reason = "Failed to create spatstat point pattern",
    start_time = format(step_start, "%Y-%m-%dT%H:%M:%S%z"),
    end_time = format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z")
  )
  write_json(run_summary, file.path(step_dir, "run_summary.json"), auto_unbox = TRUE, pretty = TRUE)
  capture_session_info(step_dir)
  quit(save = "no", status = 1)
}

log("17", "Point pattern: %d points in window (%.1f km^2)",
    npoints(pp), spatstat.geom::area(pp) / 1e6)

# ---- Choose bandwidth ----
# [PLACEHOLDER] Bandwidth selection is critical. Options:
# - Silverman's rule of thumb: bw.nrd0
# - Cross-validation: bw.diggle, bw.ppl
# - Fixed value based on ecological knowledge (e.g., 1000m for elephant conflict)

bw_method <- params$hotspot_bw_method %||% "silverman"
bw_value <- NULL

if (is.numeric(bw_method)) {
  bw_value <- bw_method
  log("17", "Using fixed bandwidth: %.0f m", bw_value)
} else {
  bw_value <- tryCatch({
    switch(bw_method,
      "silverman" = spatstat.explore::bw.nrd(pp),
      "diggle" = spatstat.explore::bw.diggle(pp),
      "ppl" = spatstat.explore::bw.ppl(pp),
      spatstat.explore::bw.nrd(pp)  # Default
    )
  }, error = function(e) {
    log("17", "Bandwidth estimation failed: %s — using 1000m", e$message, level = "WARN")
    1000
  })
}

log("17", "KDE bandwidth: %.0f m (method: %s)", bw_value, bw_method)

# ---- Compute KDE ----
kde_result <- tryCatch({
  spatstat.explore::density.ppp(pp, sigma = bw_value, dimyx = 256, edge = TRUE)
}, error = function(e) {
  log("17", "KDE computation failed: %s", e$message, level = "ERROR")
  NULL
})

if (is.null(kde_result)) {
  run_summary <- list(
    step = "17_conflict_hotspots",
    status = "failed",
    reason = "KDE computation failed",
    start_time = format(step_start, "%Y-%m-%dT%H:%M:%S%z"),
    end_time = format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z")
  )
  write_json(run_summary, file.path(step_dir, "run_summary.json"), auto_unbox = TRUE, pretty = TRUE)
  capture_session_info(step_dir)
  quit(save = "no", status = 1)
}

log("17", "KDE computed: intensity range [%.6f, %.6f] per m^2",
    min(kde_result), max(kde_result))

# ---- Convert KDE to raster ----
log("17", "Converting KDE to raster...")

kde_raster <- tryCatch({
  terra::rast(kde_result)
}, error = function(e) {
  # Manual conversion
  mat <- as.matrix(kde_result)
  x_range <- kde_result$xrange
  y_range <- kde_result$yrange
  x_seq <- seq(x_range[1], x_range[2], length.out = ncol(mat))
  y_seq <- seq(y_range[1], y_range[2], length.out = nrow(mat))

  r <- terra::rast(
    nrow = nrow(mat), ncol = ncol(mat),
    xmin = x_range[1], xmax = x_range[2],
    ymin = y_range[1], ymax = y_range[2],
    crs = target_crs
  )
  terra::values(r) <- as.numeric(t(mat))
  r
})

names(kde_raster) <- "conflict_density"

# Write hotspot surface
hotspot_path <- file.path(step_dir, "hotspot_surface.tif")
writeRaster(kde_raster, hotspot_path, overwrite = TRUE)
log("17", "Written: hotspot_surface.tif")

# ---- Classify hotspots ----
# [PLACEHOLDER] Classification method and thresholds should be tuned.
# Options: quantile, natural breaks (jenenks), fixed threshold.
classification_method <- params$hotspot_classification_method %||% "quantile"
n_classes <- params$hotspot_n_classes %||% 4

density_vals <- terra::values(kde_raster)
density_vals <- density_vals[density_vals > 0]

hotspot_stats <- data.frame()

if (length(density_vals) > 0) {
  if (classification_method == "quantile") {
    breaks <- quantile(density_vals, probs = seq(0, 1, length.out = n_classes + 1), na.rm = TRUE)
  } else {
    # Equal interval
    breaks <- seq(min(density_vals), max(density_vals), length.out = n_classes + 1)
  }
  breaks <- unique(breaks)

  # Classify raster
  class_raster <- classify(kde_raster, cbind(breaks[-length(breaks)], breaks[-1], seq_len(length(breaks) - 1)))
  names(class_raster) <- "hotspot_class"

  # Convert to polygons
  hotspot_poly <- tryCatch(
    as.polygons(class_raster, dissolve = TRUE),
    error = function(e) NULL
  )

  if (!is.null(hotspot_poly) && length(hotspot_poly) > 0) {
    hotspot_sf <- st_as_sf(hotspot_poly)
    value_col <- setdiff(names(hotspot_sf), attr(st_geometry(hotspot_sf), "sf_column"))[1]
    hotspot_sf$class <- as.integer(hotspot_sf[[value_col]])
    hotspot_sf$intensity <- cut(hotspot_sf$class,
                                 breaks = seq_len(length(breaks)),
                                 labels = paste0("level_", seq_len(length(breaks) - 1)),
                                 include.lowest = TRUE)

    hotspot_path <- file.path(step_dir, "hotspot_polygons.gpkg")
    write_sf_safe(hotspot_sf, hotspot_path)
    log("17", "Written: hotspot_polygons.gpkg (%d polygons)", nrow(hotspot_sf))
  } else {
    log("17", "Could not create hotspot polygons — writing empty", level = "WARN")
    hotspot_sf <- st_sf(
      class = integer(0),
      intensity = character(0),
      geometry = st_sfc(crs = target_crs),
      stringsAsFactors = FALSE
    )
    hotspot_path <- file.path(step_dir, "hotspot_polygons.gpkg")
    write_sf_safe(hotspot_sf, hotspot_path)
  }
} else {
  log("17", "No positive density values — skipping classification", level = "WARN")
}

# ---- Compute hotspot statistics ----
if (exists("breaks") && exists("class_raster")) {
  class_vals <- terra::values(class_raster)
  class_vals <- class_vals[!is.na(class_vals)]
  hotspot_stats <- data.frame(
    class = seq_len(length(breaks) - 1),
    density_min = breaks[-length(breaks)],
    density_max = breaks[-1],
    n_pixels = tabulate(as.integer(class_vals), nbins = length(breaks) - 1),
    stringsAsFactors = FALSE
  )
  hotspot_stats$pct_area <- round(hotspot_stats$n_pixels / sum(hotspot_stats$n_pixels) * 100, 1)
}

# ---- Visualization ----
log("17", "Creating hotspot figures...")
basemap <- load_basemap_rgb(file.path(config$paths$environmental_data_dir, "basemap_fixed.tif"), target_crs = "EPSG:5266")

# Figure 1: KDE surface with conflict points
kde_sample <- as.data.frame(kde_raster, na.rm = TRUE, xy = TRUE)
if (nrow(kde_sample) > 30000) {
  set.seed(42)
  kde_sample <- kde_sample[sample(nrow(kde_sample), 30000), ]
}

p_kde <- ggplot() +
  basemap_annotation(basemap) +
  geom_raster(data = kde_sample, aes(x = x, y = y, fill = conflict_density)) +
  scale_fill_viridis_c(option = "C", name = "Density", trans = "log10") +
  geom_sf(data = conflict_proj, color = "red", size = 0.5, alpha = 0.5, inherit.aes = FALSE) +
  {if (!is.null(boundary_sf)) geom_sf(data = boundary_sf, fill = NA, color = "white", linewidth = 0.5, inherit.aes = FALSE)} +
  labs(x = "Easting", y = "Northing", title = "Conflict Density Surface (KDE)") +
  theme_minimal(base_size = 7) +
  theme(panel.grid = element_blank())

# Figure 2: Hotspot classification
if (exists("hotspot_sf") && nrow(hotspot_sf) > 0) {
  p_hotspot <- ggplot() +
    basemap_annotation(basemap) +
    geom_sf(data = hotspot_sf, aes(fill = factor(class)), color = NA) +
    scale_fill_manual(values = c("1" = "#FFFFCC", "2" = "#FED976",
                                  "3" = "#FD8D3C", "4" = "#E31A1C"),
                       name = "Intensity") +
    labs(title = "Conflict Hotspot Classification") +
    theme_minimal(base_size = 7) +
    theme(panel.grid = element_blank(), legend.position = "right")
} else {
  p_hotspot <- ggplot() + labs(title = "No hotspot polygons") + theme_minimal()
}

# Figure 3: Distribution of density values
p_hist <- ggplot(kde_sample, aes(x = conflict_density)) +
  geom_histogram(bins = 50, fill = "#DD8452", color = "white") +
  scale_x_log10() +
  labs(x = "Conflict Density (log scale)", y = "Count",
       title = "Distribution of KDE Values") +
  theme_minimal(base_size = 7) +
  theme(panel.grid = element_blank())

library(patchwork)
fig_combined <- (p_kde | p_hotspot) / p_hist + plot_layout(ncol = 1, heights = c(1.2, 0.8))
ggsave(file.path(step_dir, "figures", "hotspot_figures.png"), fig_combined,
       width = 7, height = 8, dpi = config$output$figure_dpi, bg = "white")

# ---- Run summary ----
run_summary <- list(
  step = "17_conflict_hotspots",
  start_time = format(step_start, "%Y-%m-%dT%H:%M:%S%z"),
  end_time = format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z"),
  n_conflict_points = n_conflicts,
  bandwidth_m = round(bw_value, 1),
  bandwidth_method = bw_method,
  classification_method = classification_method,
  n_hotspot_classes = n_classes,
  hotspot_statistics = hotspot_stats
)
write_json(run_summary, file.path(step_dir, "run_summary.json"), auto_unbox = TRUE, pretty = TRUE)

capture_session_info(step_dir)

step_end <- Sys.time()
log("17", "Completed: conflict_hotspots (%.1f sec)",
    as.numeric(difftime(step_end, step_start, units = "secs")))
