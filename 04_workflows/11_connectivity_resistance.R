# ============================================================================
# Script: 04_workflows/11_connectivity_resistance.R
# Purpose: Build landscape resistance surface from environmental layers and identify
#          corridors using circuit theory / least-cost path analysis.
# Inputs:  04_outputs/r/runs/<run_id>/02_spatial_prep/raster_stack.rds
#          04_outputs/r/runs/<run_id>/08_home_range_ctmm/akde_95.gpkg
#          00_governance/config.yml
# Outputs: 04_outputs/r/runs/<run_id>/11_connectivity_resistance/resistance_surface.tif
#          04_outputs/r/runs/<run_id>/11_connectivity_resistance/corridors.gpkg
#          04_outputs/r/runs/<run_id>/11_connectivity_resistance/pinch_points.gpkg
#          04_outputs/r/runs/<run_id>/11_connectivity_resistance/connectivity_figure.png
#          04_outputs/r/runs/<run_id>/11_connectivity_resistance/run_summary.json
# Dependencies: terra, sf, gdistance, dplyr, ggplot2, yaml, 00_governance/functions_io.R
# Key assumptions: Raster stack contains habitat / landcover layers suitable for deriving resistance.
#                  Home-range polygons (AKDE 95%) serve as core habitat patches / nodes.
#                  Resistance values are inversely related to habitat suitability.
# Notes: Uses gdistance for transition graphs and least-cost paths.
#        Pinch points are identified as cells with high current density in the circuit model.
#        Placeholder logic marked with [PLACEHOLDER] where data-specific tuning is needed.
# Status: CRITICAL — Phase 2
# ============================================================================

suppressPackageStartupMessages({
  library(terra)
  library(raster)   # required by gdistance for resistance/corridor rasterization
  library(sf)
  library(gdistance)
  library(dplyr)
  library(ggplot2)
  library(yaml)
  library(jsonlite)
  library(grid)
})

source("00_governance/functions_io.R")
source("00_governance/functions_spatial.R")

config <- load_config()
params <- config$analysis
target_crs <- config$crs$bhutan_national_grid
target_resolution_m <- params$connectivity_target_resolution_m
if (is.null(target_resolution_m) || !is.numeric(target_resolution_m)) {
  target_resolution_m <- 1000
}

args <- commandArgs(trailingOnly = TRUE)
run_dir <- if (length(args) >= 1 && nchar(args[1]) > 0) args[1] else NULL
log <- if (length(args) >= 2 && args[2] != "") {
  create_logger_simple(args[2])
} else {
  create_logger_simple("04_outputs/r/runs/temp/pipeline_log.jsonl")
}

if (!is.null(run_dir)) {
  step_dir <- file.path(run_dir, "11_connectivity_resistance")
  raster_rds <- file.path(run_dir, "02_spatial_prep", "raster_stack.rds")
  akde_gpkg <- file.path(run_dir, "08_home_range_ctmm", "akde_95.gpkg")
} else {
  run_id <- format(Sys.time(), "run_%Y%m%d_%H%M%S")
  step_dir <- file.path("04_outputs/r/runs", run_id, "11_connectivity_resistance")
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
log("11", "Starting: connectivity_resistance")

# ---- Check inputs ----
inputs_ok <- TRUE
if (!file.exists(raster_rds)) {
  log("11", "Raster stack not found: %s", raster_rds, level = "WARN")
  inputs_ok <- FALSE
}
if (!file.exists(akde_gpkg)) {
  log("11", "AKDE 95%% not found: %s", akde_gpkg, level = "WARN")
  inputs_ok <- FALSE
}

if (!inputs_ok) {
  log("11", "Missing inputs — writing empty summary and skipping", level = "WARN")
  run_summary <- list(
    step = "11_connectivity_resistance",
    status = "skipped",
    reason = "Missing required inputs (raster_stack.rds and/or akde_95.gpkg)",
    start_time = format(step_start, "%Y-%m-%dT%H:%M:%S%z"),
    end_time = format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z")
  )
  write_json(run_summary, file.path(step_dir, "run_summary.json"), auto_unbox = TRUE, pretty = TRUE)
  capture_session_info(step_dir)
  quit(save = "no", status = 0)
}

# ---- Load inputs ----
raster_stack <- load_raster_cache(raster_rds)
log("11", "Loaded raster cache: %d entries / %d layers — %s",
    length(raster_stack), count_raster_layers(raster_stack),
    paste(raster_cache_names(raster_stack), collapse = ", "))

akde_sf <- tryCatch(
  st_read(akde_gpkg, quiet = TRUE),
  error = function(e) {
    log("11", "Failed to read AKDE GeoPackage: %s", e$message, level = "ERROR")
    NULL
  }
)

if (is.null(akde_sf) || nrow(akde_sf) == 0) {
  log("11", "No AKDE polygons — cannot build connectivity graph, skipping", level = "WARN")
  run_summary <- list(
    step = "11_connectivity_resistance",
    status = "skipped",
    reason = "No AKDE 95% polygons available as habitat nodes",
    start_time = format(step_start, "%Y-%m-%dT%H:%M:%S%z"),
    end_time = format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z")
  )
  write_json(run_summary, file.path(step_dir, "run_summary.json"), auto_unbox = TRUE, pretty = TRUE)
  capture_session_info(step_dir)
  quit(save = "no", status = 0)
}

akde_sf <- st_transform(akde_sf, target_crs)
log("11", "Loaded AKDE 95%% polygons: %d features", nrow(akde_sf))

get_cache_layer <- function(raster_cache, cache_pattern, layer_name = NULL) {
  cache_names <- raster_cache_names(raster_cache)
  hit_idx <- grep(cache_pattern, cache_names, ignore.case = TRUE)
  if (!length(hit_idx)) {
    return(NULL)
  }

  raster_obj <- raster_cache[[cache_names[hit_idx[1]]]]
  if (!inherits(raster_obj, "SpatRaster")) {
    raster_obj <- terra::rast(raster_obj)
  }
  if (!is.null(layer_name)) {
    layer_idx <- which(names(raster_obj) == layer_name)
    if (!length(layer_idx)) {
      return(NULL)
    }
    raster_obj <- raster_obj[[layer_idx[1]]]
  } else if (terra::nlyr(raster_obj) > 1) {
    raster_obj <- raster_obj[[1]]
  }

  raster_obj
}

project_to_template <- function(raster_obj, template, categorical = FALSE) {
  if (is.null(raster_obj)) {
    return(NULL)
  }
  if (!inherits(raster_obj, "SpatRaster")) {
    raster_obj <- terra::rast(raster_obj)
  }
  terra::project(
    raster_obj,
    template,
    method = if (categorical) "near" else "bilinear"
  )
}

scale01_spatraster <- function(x) {
  min_val <- as.numeric(terra::global(x, "min", na.rm = TRUE)[1, 1])
  max_val <- as.numeric(terra::global(x, "max", na.rm = TRUE)[1, 1])
  if (!is.finite(min_val) || !is.finite(max_val) || max_val <= min_val) {
    return(x * 0 + 0.5)
  }
  terra::clamp((x - min_val) / (max_val - min_val), lower = 0, upper = 1, values = TRUE)
}

# ---- Build coarse analysis template ----
buffer_dist <- max(20000, target_resolution_m * 5)
bbox_vals <- sf::st_bbox(sf::st_buffer(akde_sf, dist = buffer_dist))
analysis_template <- terra::rast(
  xmin = as.numeric(bbox_vals["xmin"]),
  xmax = as.numeric(bbox_vals["xmax"]),
  ymin = as.numeric(bbox_vals["ymin"]),
  ymax = as.numeric(bbox_vals["ymax"]),
  resolution = target_resolution_m,
  crs = target_crs
)
log("11", "Connectivity template built at %.0f m resolution", target_resolution_m)

# ---- Derive composite habitat suitability ----
component_layers <- list()
component_weights <- c(
  vegetation = 0.25,
  worldcover = 0.20,
  water = 0.10,
  crops = 0.10,
  human_modification = 0.15,
  population = 0.10,
  friction = 0.10
)

ndvi <- project_to_template(get_cache_layer(raster_stack, "MODIS_MOD13Q1_NDVI_EVI_Mean", "NDVI"), analysis_template)
evi <- project_to_template(get_cache_layer(raster_stack, "MODIS_MOD13Q1_NDVI_EVI_Mean", "EVI"), analysis_template)
if (!is.null(ndvi) || !is.null(evi)) {
  vegetation_layers <- Filter(Negate(is.null), list(
    if (!is.null(ndvi)) scale01_spatraster(ndvi) else NULL,
    if (!is.null(evi)) scale01_spatraster(evi) else NULL
  ))
  vegetation <- vegetation_layers[[1]]
  if (length(vegetation_layers) > 1) {
    for (k in 2:length(vegetation_layers)) {
      vegetation <- vegetation + vegetation_layers[[k]]
    }
    vegetation <- vegetation / length(vegetation_layers)
  }
  component_layers$vegetation <- vegetation
}

worldcover <- project_to_template(get_cache_layer(raster_stack, "ESA_WorldCover", "worldcover"), analysis_template, categorical = TRUE)
if (!is.null(worldcover)) {
  worldcover_scores <- matrix(
    c(
      10, 1.00,
      20, 0.80,
      30, 0.70,
      40, 0.35,
      50, 0.05,
      60, 0.20,
      80, 0.01,
      90, 0.60
    ),
    ncol = 2,
    byrow = TRUE
  )
  component_layers$worldcover <- terra::classify(worldcover, rcl = worldcover_scores, others = 0.25)
}

water_occurrence <- project_to_template(get_cache_layer(raster_stack, "JRC_GSW_Occurrence", "occurrence"), analysis_template)
if (!is.null(water_occurrence)) {
  component_layers$water <- scale01_spatraster(water_occurrence)
}

crop_prob <- project_to_template(get_cache_layer(raster_stack, "DynamicWorld_CropsProb", "dw_crops_prob"), analysis_template)
if (!is.null(crop_prob)) {
  component_layers$crops <- 1 - scale01_spatraster(crop_prob)
}

human_mod <- project_to_template(get_cache_layer(raster_stack, "GlobalHumanModification", "gHM"), analysis_template)
if (!is.null(human_mod)) {
  component_layers$human_modification <- 1 - scale01_spatraster(human_mod)
}

population <- project_to_template(get_cache_layer(raster_stack, "WorldPop", "population"), analysis_template)
if (!is.null(population)) {
  component_layers$population <- 1 - scale01_spatraster(base::log(population + 1))
}

friction <- project_to_template(get_cache_layer(raster_stack, "MAP_FrictionSurface", "friction"), analysis_template)
if (!is.null(friction)) {
  component_layers$friction <- 1 - scale01_spatraster(base::log(friction + 1))
}

if (!length(component_layers)) {
  run_summary <- list(
    step = "11_connectivity_resistance",
    status = "failed",
    reason = "No habitat-suitability components could be derived from raster cache",
    start_time = format(step_start, "%Y-%m-%dT%H:%M:%S%z"),
    end_time = format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z")
  )
  write_json(run_summary, file.path(step_dir, "run_summary.json"), auto_unbox = TRUE, pretty = TRUE)
  capture_session_info(step_dir)
  quit(save = "no", status = 1)
}

weights_used <- component_weights[names(component_layers)]
weight_sum <- sum(weights_used)
suitability <- component_layers[[1]] * 0
for (nm in names(component_layers)) {
  suitability <- suitability + component_layers[[nm]] * weights_used[[nm]]
}
suitability <- terra::clamp(suitability / weight_sum, lower = 0, upper = 1, values = TRUE)
names(suitability) <- "suitability"

resistance <- 1 + (1 - suitability) * 99
names(resistance) <- "resistance"
resistance_path <- file.path(step_dir, "resistance_surface.tif")
terra::writeRaster(resistance, resistance_path, overwrite = TRUE)
log("11", "Resistance surface computed from components: %s", paste(names(component_layers), collapse = ", "))

# ---- Build transition graph ----
resistance_rl <- raster::raster(resistance)
transition <- gdistance::transition(
  resistance_rl,
  transitionFunction = function(x) 1 / mean(x, na.rm = TRUE),
  directions = 8
)
transition_corr <- gdistance::geoCorrection(transition, type = "c", multpl = FALSE)
log("11", "Transition graph built on coarse resistance surface")

# ---- Compute least-cost corridors between AKDE cores ----
core_nodes <- st_sf(
  elephant_id = akde_sf$elephant_id,
  geometry = st_point_on_surface(st_geometry(akde_sf)),
  crs = st_crs(akde_sf)
)
n_nodes <- nrow(core_nodes)
log("11", "Computing least-cost paths between %d habitat patches...", n_nodes)

if (n_nodes < 2) {
  log("11", "Fewer than 2 patches — cannot compute corridors, skipping", level = "WARN")
  run_summary <- list(
    step = "11_connectivity_resistance",
    status = "skipped",
    reason = "Fewer than 2 habitat patches for connectivity analysis",
    start_time = format(step_start, "%Y-%m-%dT%H:%M:%S%z"),
    end_time = format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z")
  )
  write_json(run_summary, file.path(step_dir, "run_summary.json"), auto_unbox = TRUE, pretty = TRUE)
  capture_session_info(step_dir)
  quit(save = "no", status = 0)
}

coords <- st_coordinates(core_nodes)
node_ids <- akde_sf$elephant_id
corridor_list <- list()

for (i in seq_len(n_nodes - 1)) {
  for (j in (i + 1):n_nodes) {
    origin <- matrix(coords[i, 1:2], ncol = 2)
    destination <- matrix(coords[j, 1:2], ncol = 2)

    accumulated_cost <- tryCatch(
      as.numeric(gdistance::costDistance(transition_corr, origin, destination)[1, 1]),
      error = function(e) NA_real_
    )

    lcp <- tryCatch(
      gdistance::shortestPath(transition_corr, origin = origin, goal = destination, output = "SpatialLines"),
      error = function(e) {
        log("11", "  LCP %s → %s failed: %s", node_ids[i], node_ids[j], e$message, level = "WARN")
        NULL
      }
    )

    if (!is.null(lcp)) {
      lcp_sf <- tryCatch(st_as_sf(lcp), error = function(e) NULL)
      if (!is.null(lcp_sf) && nrow(lcp_sf) > 0) {
        st_crs(lcp_sf) <- st_crs(akde_sf)
        lcp_sf$from_node <- node_ids[i]
        lcp_sf$to_node <- node_ids[j]
        lcp_sf$cost <- accumulated_cost
        lcp_sf$length_km <- as.numeric(st_length(lcp_sf)) / 1000
        corridor_list[[paste0(node_ids[i], "_", node_ids[j])]] <- lcp_sf
        log("11", "  LCP %s → %s computed (cost %.1f)", node_ids[i], node_ids[j], accumulated_cost)
      }
    }
  }
}

if (!length(corridor_list)) {
  run_summary <- list(
    step = "11_connectivity_resistance",
    status = "failed",
    reason = "All least-cost path computations failed",
    start_time = format(step_start, "%Y-%m-%dT%H:%M:%S%z"),
    end_time = format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z")
  )
  write_json(run_summary, file.path(step_dir, "run_summary.json"), auto_unbox = TRUE, pretty = TRUE)
  capture_session_info(step_dir)
  quit(save = "no", status = 1)
}

corridors_combined <- bind_rows(corridor_list)
st_crs(corridors_combined) <- st_crs(akde_sf)
write_sf_safe(corridors_combined, file.path(step_dir, "corridors.gpkg"))

# ---- Identify pinch points from corridor overlap ----
log("11", "Identifying pinch points from overlapping least-cost corridors")
corridor_density <- raster::rasterize(
  as(corridors_combined, "Spatial"),
  resistance_rl,
  field = 1,
  fun = "sum",
  background = 0
)

density_vals <- raster::getValues(corridor_density)
density_vals <- density_vals[is.finite(density_vals) & density_vals > 0]
density_threshold <- if (length(density_vals)) {
  max(2, as.numeric(stats::quantile(density_vals, 0.90, na.rm = TRUE)))
} else {
  Inf
}

pinch_sf <- st_sf(pinch_id = integer(0), geometry = st_sfc(crs = st_crs(akde_sf)))
if (is.finite(density_threshold)) {
  pinch_cells <- corridor_density >= density_threshold
  pinch_sp <- tryCatch(
    raster::rasterToPolygons(pinch_cells, fun = function(x) x == 1, dissolve = TRUE),
    error = function(e) NULL
  )
  if (!is.null(pinch_sp) && length(pinch_sp) > 0) {
    pinch_sf <- st_as_sf(pinch_sp)
    pinch_sf$pinch_id <- seq_len(nrow(pinch_sf))
    st_crs(pinch_sf) <- st_crs(akde_sf)
  }
}

write_sf_safe(pinch_sf, file.path(step_dir, "pinch_points.gpkg"))
n_pinches <- nrow(pinch_sf)
log("11", "Pinch points identified: %d regions", n_pinches)

# ---- Visualization ----
log("11", "Creating connectivity figure...")
basemap_path <- file.path(config$paths$environmental_data_dir, "basemap_fixed.tif")
basemap <- if (file.exists(basemap_path)) {
  load_basemap_rgb(basemap_path, target_crs = target_crs)
} else {
  NULL
}

res_sample <- as.data.frame(resistance, na.rm = TRUE, xy = TRUE)
if (nrow(res_sample) > 50000) {
  set.seed(if (!is.null(config$project$seed)) config$project$seed else 42)
  res_sample <- res_sample[sample.int(nrow(res_sample), 50000), , drop = FALSE]
}

p_res <- ggplot() +
  basemap_annotation(basemap) +
  geom_raster(data = res_sample, aes(x = x, y = y, fill = resistance)) +
  scale_fill_viridis_c(option = "D", name = "Resistance") +
  geom_sf(data = akde_sf, fill = NA, color = "white", linewidth = 0.5, inherit.aes = FALSE) +
  geom_sf(data = corridors_combined, color = "#FF6B6B", linewidth = 0.8, inherit.aes = FALSE) +
  geom_sf(data = core_nodes, fill = "white", color = "black", shape = 21, size = 2, inherit.aes = FALSE) +
  {if (n_pinches > 0) geom_sf(data = pinch_sf, fill = "yellow", alpha = 0.6, inherit.aes = FALSE)} +
  labs(x = "Easting", y = "Northing", title = "Composite Resistance Surface and Least-Cost Corridors") +
  theme_minimal(base_size = 7) +
  theme(panel.grid = element_blank())

ggsave(
  file.path(step_dir, "figures", "connectivity_figure.png"),
  p_res,
  width = 7,
  height = 5,
  dpi = config$output$figure_dpi,
  bg = "white"
)

# ---- Run summary ----
run_summary <- list(
  step = "11_connectivity_resistance",
  start_time = format(step_start, "%Y-%m-%dT%H:%M:%S%z"),
  end_time = format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z"),
  target_resolution_m = target_resolution_m,
  suitability_components = names(component_layers),
  suitability_weights = as.list(weights_used / weight_sum),
  resistance_range = list(
    min = round(as.numeric(terra::global(resistance, "min", na.rm = TRUE)[1, 1]), 3),
    max = round(as.numeric(terra::global(resistance, "max", na.rm = TRUE)[1, 1]), 3)
  ),
  n_habitat_patches = n_nodes,
  n_corridors = nrow(corridors_combined),
  n_pinch_points = n_pinches,
  corridor_density_threshold = if (is.finite(density_threshold)) density_threshold else NA_real_,
  corridor_pairs = lapply(seq_len(nrow(corridors_combined)), function(i) list(
    from = corridors_combined$from_node[i],
    to = corridors_combined$to_node[i],
    cost = corridors_combined$cost[i],
    length_km = corridors_combined$length_km[i]
  ))
)
write_json(run_summary, file.path(step_dir, "run_summary.json"), auto_unbox = TRUE, pretty = TRUE)

capture_session_info(step_dir)

step_end <- Sys.time()
log("11", "Completed: connectivity_resistance (%.1f sec)", as.numeric(difftime(step_end, step_start, units = "secs")))
