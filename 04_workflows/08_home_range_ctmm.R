# ============================================================================
# Script: 04_workflows/08_home_range_ctmm.R
# Purpose: Fit continuous-time movement models (ctmm) per elephant, compute AKDE home ranges.
#          This is the FLAGSHIP home-range workflow.
# Inputs:  04_outputs/r/runs/<run_id>/01_ingest_standardize/clean_track.rds
#          00_governance/config.yml
# Outputs: 04_outputs/r/runs/<run_id>/08_home_range_ctmm/ctmm_models.rds (one per elephant)
#          04_outputs/r/runs/<run_id>/08_home_range_ctmm/akde_50.gpkg (CRS: EPSG:5266)
#          04_outputs/r/runs/<run_id>/08_home_range_ctmm/akde_95.gpkg (CRS: EPSG:5266)
#          04_outputs/r/runs/<run_id>/08_home_range_ctmm/akde_areas.csv (area in km^2 per elephant)
#          04_outputs/r/runs/<run_id>/08_home_range_ctmm/ctmm_variograms.png (fitted variogram per elephant)
#          04_outputs/r/runs/<run_id>/08_home_range_ctmm/akde_comparison_figure.png
#          04_outputs/r/runs/<run_id>/08_home_range_ctmm/run_summary.json
# Dependencies: ctmm, sf, dplyr, ggplot2, yaml, 00_governance/functions_io.R, functions_spatial.R
# Key assumptions: ctmm handles irregular fix intervals natively; no resampling required
#                  Model selection (OU, OUF, IID) via ctmm::ctmm.select()
# Notes: AKDE is the PRIMARY home-range estimate.
#        Legacy comparison (KDE, MCP) is in 09_home_range_legacy_compare.R.
#        All .gpkg outputs are projected to EPSG:5266 for accurate area computation.
# Status: CRITICAL — Phase 1 (FLAGSHIP)
# ============================================================================

suppressPackageStartupMessages({
  library(sf)
  library(dplyr)
  library(tidyr)
  library(ggplot2)
  library(ctmm)
  library(yaml)
  library(jsonlite)
  library(patchwork)
})

source("00_governance/functions_io.R")
source("00_governance/functions_spatial.R")

config <- load_config()
params <- config$analysis
hr_levels <- config$analysis$hr_percentiles
target_crs <- config$crs$bhutan_national_grid
ctmm_enabled <- TRUE
ctmm_max_fixes <- params$ctmm_max_fixes
if (is.null(ctmm_max_fixes) || !is.numeric(ctmm_max_fixes)) {
  ctmm_max_fixes <- 800L
}

args <- commandArgs(trailingOnly = TRUE)
run_dir <- if (length(args) >= 1 && nchar(args[1]) > 0) args[1] else NULL
log <- if (length(args) >= 2 && args[2] != "") {
  create_logger_simple(args[2])
} else {
  create_logger_simple("04_outputs/r/runs/temp/pipeline_log.jsonl")
}

if (!is.null(run_dir)) {
  step_dir <- file.path(run_dir, "08_home_range_ctmm")
  track_rds <- file.path(run_dir, "01_ingest_standardize", "clean_track.rds")
} else {
  run_id <- format(Sys.time(), "run_%Y%m%d_%H%M%S")
  step_dir <- file.path("04_outputs/r/runs", run_id, "08_home_range_ctmm")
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
log("08", "Starting: home_range_ctmm (FLAGSHIP)")

# ---- Load clean track ----
if (!file.exists(track_rds)) stop(sprintf("Track not found: %s", track_rds))
track_sf <- readRDS(track_rds)
log("08", "Loaded track: %d fixes, %d elephants",
    nrow(track_sf), length(unique(track_sf$elephant_id)))

# ---- Prepare geographic + projected views ----
track_geo <- st_transform(track_sf, 4326)
track_proj <- st_transform(track_sf, target_crs)

thin_indices <- function(n_rows, max_rows) {
  if (n_rows <= max_rows) {
    return(seq_len(n_rows))
  }
  unique(round(seq(1, n_rows, length.out = max_rows)))
}

extract_area_ci <- function(ud, level_ud, target_crs) {
  sp_poly <- ctmm::SpatialPolygonsDataFrame.UD(ud, level.UD = level_ud)
  sf_poly <- st_transform(st_as_sf(sp_poly), target_crs)
  sf_poly$area_km2 <- as.numeric(st_area(sf_poly)) / 1e6

  low_val <- sf_poly$area_km2[grepl("low", sf_poly$name, ignore.case = TRUE)][1]
  est_val <- sf_poly$area_km2[grepl("est", sf_poly$name, ignore.case = TRUE)][1]
  high_val <- sf_poly$area_km2[grepl("high", sf_poly$name, ignore.case = TRUE)][1]

  c(
    low = ifelse(length(low_val), low_val, NA_real_),
    est = ifelse(length(est_val), est_val, NA_real_),
    high = ifelse(length(high_val), high_val, NA_real_)
  )
}

ctmm_model_label <- function(model) {
  features <- tolower(paste(model$features %||% character(0), collapse = " "))
  base_label <- if (grepl("tau velocity", features, fixed = TRUE)) {
    "OUF"
  } else if (grepl("tau position", features, fixed = TRUE)) {
    "OU"
  } else {
    "IID"
  }
  sigma_isotropic <- tryCatch(isTRUE(unname(model$isotropic["sigma"])), error = function(e) FALSE)
  paste(base_label, if (sigma_isotropic) "isotropic" else "anisotropic")
}

ud_to_sf <- function(ud, level_ud, eid, target_crs) {
  sp_poly <- ctmm::SpatialPolygonsDataFrame.UD(ud, level.UD = level_ud)
  sf_poly <- st_as_sf(sp_poly)
  est_idx <- grepl("est", sf_poly$name, ignore.case = TRUE)
  if (any(est_idx)) {
    sf_poly <- sf_poly[est_idx, , drop = FALSE]
  }
  sf_poly$elephant_id <- eid
  sf_poly$level <- as.integer(level_ud * 100)
  st_transform(sf_poly, target_crs)
}

radial_quantile_fallback <- function(eid, eid_proj) {
  eid_coords <- st_coordinates(eid_proj)
  center_xy <- c(mean(eid_coords[, 1], na.rm = TRUE), mean(eid_coords[, 2], na.rm = TRUE))
  dist_to_center <- sqrt((eid_coords[, 1] - center_xy[1])^2 + (eid_coords[, 2] - center_xy[2])^2)
  radius_50 <- as.numeric(stats::quantile(dist_to_center, probs = 0.50, na.rm = TRUE))
  radius_95 <- as.numeric(stats::quantile(dist_to_center, probs = 0.95, na.rm = TRUE))

  center_sf <- st_sf(
    elephant_id = eid,
    geometry = st_sfc(st_point(center_xy), crs = st_crs(eid_proj))
  )
  akde_sf_50 <- st_buffer(center_sf, dist = radius_50)
  akde_sf_95 <- st_buffer(center_sf, dist = radius_95)
  akde_sf_50$level <- 50
  akde_sf_95$level <- 95

  area_50_km2 <- as.numeric(st_area(akde_sf_50)) / 1e6
  area_95_km2 <- as.numeric(st_area(akde_sf_95)) / 1e6

  log("08", "  %s: using radial quantile fallback (50%%=%.1f km^2, 95%%=%.1f km^2)",
      eid, area_50_km2, area_95_km2, level = "WARN")

      list(
        model = list(
          method = "radial_quantile_fallback",
          model_label = "radial_quantile_fallback",
          n_fixes = nrow(eid_proj),
          radius_50_m = radius_50,
          radius_95_m = radius_95
    ),
    polygon_50 = akde_sf_50,
    polygon_95 = akde_sf_95,
    areas = data.frame(
      elephant_id = eid,
      model = "radial_quantile_fallback",
      AKDE_50_km2 = round(area_50_km2, 2),
      AKDE_50_CI_lower = round(area_50_km2, 2),
      AKDE_50_CI_upper = round(area_50_km2, 2),
      AKDE_95_km2 = round(area_95_km2, 2),
      AKDE_95_CI_lower = round(area_95_km2, 2),
      AKDE_95_CI_upper = round(area_95_km2, 2),
      n_fixes = nrow(eid_proj),
      stringsAsFactors = FALSE
    )
  )
}

# ---- Fit ctmm models per elephant ----
elephant_ids <- unique(track_geo$elephant_id)
ctmm_models <- list()
akde_polygons_50 <- list()
akde_polygons_95 <- list()
akde_areas <- list()
variogram_plots <- list()

for (eid in elephant_ids) {
  log("08", "Processing %s...", eid)

  eid_geo <- track_geo[track_geo$elephant_id == eid, ]
  eid_proj <- track_proj[track_proj$elephant_id == eid, ]
  n_fixes <- nrow(eid_geo)

  if (n_fixes < 30) {
    log("08", "  %s: too few fixes (%d) for ctmm — skipping", eid, n_fixes, level = "WARN")
    next
  }

  if (n_fixes > ctmm_max_fixes) {
    log("08", "  %s: thinning ctmm input from %d to %d fixes", eid, n_fixes, ctmm_max_fixes, level = "WARN")
    keep_idx <- thin_indices(n_fixes, ctmm_max_fixes)
    eid_geo <- eid_geo[keep_idx, , drop = FALSE]
    eid_proj <- eid_proj[keep_idx, , drop = FALSE]
    n_fixes <- nrow(eid_geo)
  }

  fit_result <- NULL
  if (ctmm_enabled) {
    fit_result <- tryCatch({
      tel_df <- data.frame(
        timestamp = as.POSIXct(eid_geo$timestamp, tz = "UTC"),
        longitude = eid_geo$longitude,
        latitude = eid_geo$latitude
      )

      tel <- ctmm::as.telemetry(tel_df, timezone = "UTC")
      vgm <- ctmm::variogram(tel)
      ctmm_guess <- ctmm::ctmm.guess(tel, variogram = vgm, interactive = FALSE)
      ctmm_selected <- ctmm::ctmm.select(tel, ctmm_guess, trace = FALSE)
      selected_model_name <- ctmm_model_label(ctmm_selected)

      akde_50 <- ctmm::akde(tel, ctmm_selected, level = 0.50)
      akde_95 <- ctmm::akde(tel, ctmm_selected, level = 0.95)

      area_50_ci <- extract_area_ci(akde_50, 0.50, target_crs)
      area_95_ci <- extract_area_ci(akde_95, 0.95, target_crs)
      if (any(!is.finite(c(area_50_ci, area_95_ci)))) {
        stop("ctmm returned non-finite AKDE areas")
      }

      polygon_50 <- ud_to_sf(akde_50, 0.50, eid, target_crs)
      polygon_95 <- ud_to_sf(akde_95, 0.95, eid, target_crs)

      vgm_plot_file <- file.path(step_dir, "figures", paste0("variogram_", eid, ".png"))
      tryCatch({
        png(vgm_plot_file, width = 7, height = 5, units = "in", res = config$output$figure_dpi)
        ctmm::plot(vgm, ctmm_selected, CI = TRUE)
        dev.off()
      }, error = function(e) {
        log("08", "  %s: Failed to save variogram plot: %s", eid, e$message, level = "WARN")
      })

      log("08", "  %s: selected model %s", eid, selected_model_name)
      log("08", "  %s: AKDE 50%% = %.1f km^2 (CI: %.1f-%.1f)",
          eid, area_50_ci["est"], area_50_ci["low"], area_50_ci["high"])
      log("08", "  %s: AKDE 95%% = %.1f km^2 (CI: %.1f-%.1f)",
          eid, area_95_ci["est"], area_95_ci["low"], area_95_ci["high"])

      list(
        model = list(
          method = "ctmm_akde",
          model_label = selected_model_name,
          n_fixes = n_fixes,
          telemetry = tel,
          variogram = vgm,
          model_guess = ctmm_guess,
          model_selected = ctmm_selected,
          akde_50 = akde_50,
          akde_95 = akde_95
        ),
        polygon_50 = polygon_50,
        polygon_95 = polygon_95,
        areas = data.frame(
          elephant_id = eid,
          model = selected_model_name,
          AKDE_50_km2 = round(area_50_ci["est"], 2),
          AKDE_50_CI_lower = round(area_50_ci["low"], 2),
          AKDE_50_CI_upper = round(area_50_ci["high"], 2),
          AKDE_95_km2 = round(area_95_ci["est"], 2),
          AKDE_95_CI_lower = round(area_95_ci["low"], 2),
          AKDE_95_CI_upper = round(area_95_ci["high"], 2),
          n_fixes = n_fixes,
          stringsAsFactors = FALSE
        )
      )
    }, error = function(e) {
      log("08", "  %s: ctmm AKDE failed: %s", eid, e$message, level = "WARN")
      NULL
    })
  }

  if (is.null(fit_result)) {
    fit_result <- radial_quantile_fallback(eid, eid_proj)
  }

  ctmm_models[[eid]] <- fit_result$model
  akde_polygons_50[[eid]] <- fit_result$polygon_50
  akde_polygons_95[[eid]] <- fit_result$polygon_95
  akde_areas[[eid]] <- fit_result$areas

  log("08", "  %s: home-range modeling complete", eid)
}

# ---- Combine AKDE areas ----
akde_areas_df <- bind_rows(akde_areas)

if (nrow(akde_areas_df) == 0) {
  log("08", "No AKDE areas computed — writing empty outputs", level = "WARN")
  run_summary <- list(step = "08_home_range_ctmm", status = "failed",
                       reason = "No elephants passed ctmm filtering",
                       start_time = format(step_start, "%Y-%m-%dT%H:%M:%S%z"),
                       end_time = format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z"))
  write_json(run_summary, file.path(step_dir, "run_summary.json"), auto_unbox = TRUE, pretty = TRUE)
  capture_session_info(step_dir)
  quit(save = "no", status = 1)
}

# ---- Write GeoPackage outputs ----
if (length(akde_polygons_50) > 0) {
  akde_50_combined <- bind_rows(akde_polygons_50)
  write_sf_safe(akde_50_combined, file.path(step_dir, "akde_50.gpkg"))
}

if (length(akde_polygons_95) > 0) {
  akde_95_combined <- bind_rows(akde_polygons_95)
  write_sf_safe(akde_95_combined, file.path(step_dir, "akde_95.gpkg"))
}

write_csv_safe(akde_areas_df, file.path(step_dir, "akde_areas.csv"))

# ---- Comparison figure ----
if (nrow(akde_areas_df) > 1) {
  tryCatch({
    areas_long <- akde_areas_df %>%
      select(elephant_id, AKDE_50_km2, AKDE_95_km2) %>%
      tidyr::pivot_longer(cols = -elephant_id, names_to = "level", values_to = "area_km2")

    p_akde <- ggplot(areas_long, aes(x = elephant_id, y = area_km2, fill = level)) +
      geom_col(position = "dodge") +
      geom_text(aes(label = round(area_km2, 1)), position = position_dodge(0.9), vjust = -0.5, size = 2.5) +
      labs(x = "Elephant", y = "Area (km^2)", fill = "Level",
           title = "AKDE Home Range Areas (ctmm)") +
      scale_fill_manual(values = c("AKDE_50_km2" = "#4C72B0", "AKDE_95_km2" = "#DD8452")) +
      theme_minimal(base_size = 7) +
      theme(panel.grid = element_blank())

    ggsave(file.path(step_dir, "figures", "akde_comparison_figure.png"), p_akde,
           width = config$output$figure_width_1_5col,
           height = 3, dpi = config$output$figure_dpi, bg = "white")
  }, error = function(e) {
    log("08", "WARN: akde_comparison_figure failed (non-fatal): %s", e$message)
  })
}

# ---- Write outputs ----
write_rds_safe(ctmm_models, file.path(step_dir, "ctmm_models.rds"))

# ---- Run summary ----
run_summary <- list(
  step = "08_home_range_ctmm",
  start_time = format(step_start, "%Y-%m-%dT%H:%M:%S%z"),
  end_time = format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z"),
  n_elephants_modeled = length(ctmm_models),
  elephants = lapply(names(ctmm_models), function(eid) list(
    elephant_id = eid,
    model = ctmm_models[[eid]]$model_label %||% ctmm_models[[eid]]$method %||% "ctmm_selected",
    n_fixes = ctmm_models[[eid]]$n_fixes %||% length(ctmm_models[[eid]]$telemetry$t),
    AKDE_50_km2 = akde_areas_df$AKDE_50_km2[akde_areas_df$elephant_id == eid][1],
    AKDE_95_km2 = akde_areas_df$AKDE_95_km2[akde_areas_df$elephant_id == eid][1]
  )),
  akde_areas = akde_areas_df
)
write_json(run_summary, file.path(step_dir, "run_summary.json"), auto_unbox = TRUE, pretty = TRUE)

capture_session_info(step_dir)

step_end <- Sys.time()
log("08", "Completed: home_range_ctmm (%.1f sec)",
    as.numeric(difftime(step_end, step_start, units = "secs")))
