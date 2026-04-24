# ============================================================================
# Script: 04_workflows/18_home_range_dynamics.R
# Purpose: Analyze temporal home range changes (seasonal, monthly) and inter-individual
#          overlap. Compare home range size and location across time periods.
# Inputs:  04_outputs/r/runs/<run_id>/01_ingest_standardize/clean_track.rds
#          04_outputs/r/runs/<run_id>/08_home_range_ctmm/akde_95.gpkg
#          00_governance/config.yml
# Outputs: 04_outputs/r/runs/<run_id>/18_home_range_dynamics/temporal_hr.csv
#          04_outputs/r/runs/<run_id>/18_home_range_dynamics/overlap_matrix.csv
#          04_outputs/r/runs/<run_id>/18_home_range_dynamics/dynamics_figures.png
#          04_outputs/r/runs/<run_id>/18_home_range_dynamics/run_summary.json
# Dependencies: ctmm, adehabitatHR, sf, dplyr, ggplot2, yaml, 00_governance/functions_io.R
# Key assumptions: Sufficient GPS fixes exist within each temporal window for HR estimation.
#                  Seasonal definition aligns with local climate (e.g., monsoon vs dry).
#                  Overlap metrics (UDOI, PHR) capture meaningful inter-individual space use.
# Notes: Uses both ctmm (AKDE) and adehabitatHR (KDE/MCP) for temporal comparison.
#        [PLACEHOLDER] Temporal window definitions (seasonal, monthly) should match
#        the study region's phenological calendar.
#        Overlap computed using adehabitatHR::kerneloverlap and custom UDOI.
# Status: CRITICAL — Phase 2
# ============================================================================

suppressPackageStartupMessages({
  library(sf)
  library(dplyr)
  library(ggplot2)
  library(yaml)
  library(jsonlite)
  library(grid)
})

ctmm_available <- requireNamespace("ctmm", quietly = TRUE)
adehabitatHR_available <- requireNamespace("adehabitatHR", quietly = TRUE)

if (ctmm_available) suppressPackageStartupMessages(library(ctmm))
if (adehabitatHR_available) suppressPackageStartupMessages(library(adehabitatHR))

source("00_governance/functions_io.R")
source("00_governance/functions_spatial.R")

config <- load_config()
params <- config$analysis
target_crs <- config$crs$bhutan_national_grid
hr_levels <- config$analysis$hr_percentiles

args <- commandArgs(trailingOnly = TRUE)
run_dir <- if (length(args) >= 1 && nchar(args[1]) > 0) args[1] else NULL
log <- if (length(args) >= 2 && args[2] != "") {
  create_logger_simple(args[2])
} else {
  create_logger_simple("04_outputs/r/runs/temp/pipeline_log.jsonl")
}

if (!is.null(run_dir)) {
  step_dir <- file.path(run_dir, "18_home_range_dynamics")
  track_rds <- file.path(run_dir, "01_ingest_standardize", "clean_track.rds")
  akde_gpkg <- file.path(run_dir, "08_home_range_ctmm", "akde_95.gpkg")
} else {
  run_id <- format(Sys.time(), "run_%Y%m%d_%H%M%S")
  step_dir <- file.path("04_outputs/r/runs", run_id, "18_home_range_dynamics")
  latest_run <- list.files("04_outputs/r/runs", pattern = "^run_", full.names = TRUE)
  if (length(latest_run) > 0) {
    latest_run <- latest_run[length(latest_run)]
    track_rds <- file.path(latest_run, "01_ingest_standardize", "clean_track.rds")
    akde_gpkg <- file.path(latest_run, "08_home_range_ctmm", "akde_95.gpkg")
  } else {
    stop("No run directory found. Run steps 01 and 08 first.")
  }
}

dir.create(step_dir, recursive = TRUE, showWarnings = FALSE)
dir.create(file.path(step_dir, "figures"), recursive = TRUE, showWarnings = FALSE)
step_start <- Sys.time()
log("18", "Starting: home_range_dynamics")

# ---- Check inputs ----
if (!file.exists(track_rds)) {
  log("18", "Track not found: %s", track_rds, level = "WARN")
  run_summary <- list(
    step = "18_home_range_dynamics",
    status = "skipped",
    reason = "clean_track.rds not found",
    start_time = format(step_start, "%Y-%m-%dT%H:%M:%S%z"),
    end_time = format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z")
  )
  write_json(run_summary, file.path(step_dir, "run_summary.json"), auto_unbox = TRUE, pretty = TRUE)
  capture_session_info(step_dir)
  quit(save = "no", status = 0)
}

track_sf <- readRDS(track_rds)
elephant_ids <- unique(track_sf$elephant_id)
log("18", "Loaded track: %d fixes, %d elephants", nrow(track_sf), length(elephant_ids))

# ---- Define temporal windows ----
# [PLACEHOLDER] Adjust season definitions to match local climate calendar.
# Default: Dry season (Nov-Apr), Monsoon (May-Oct)
season_definitions <- params$season_definitions %||% list(
  dry = c(11, 12, 1, 2, 3, 4),
  monsoon = c(5, 6, 7, 8, 9, 10)
)

track_sf$month <- as.numeric(format(track_sf$timestamp, "%m"))
track_sf$season <- ifelse(
  track_sf$month %in% season_definitions$dry, "dry",
  ifelse(track_sf$month %in% season_definitions$monsoon, "monsoon", "unknown")
)

# Also define yearly periods
track_sf$year <- as.numeric(format(track_sf$timestamp, "%Y"))

# Filter out unknown
track_sf <- track_sf %>% filter(season != "unknown")

log("18", "Temporal windows: %d seasons, %d years",
    length(unique(track_sf$season)), length(unique(track_sf$year)))

# ---- Compute home ranges per temporal window ----
temporal_hr_results <- list()
hr_polygons <- list()

# Method: Use KDE via adehabitatHR if available (simpler for temporal windows)
# For ctmm, would need to fit model per window which is computationally intensive.

hr_method <- if (adehabitatHR_available) "KDE" else "MCP"
log("18", "Computing home ranges using %s for each temporal window...", hr_method)

# Project track
track_proj <- project_to_bhutan_grid(track_sf)
coords <- st_coordinates(track_proj)

for (eid in elephant_ids) {
  log("18", "Processing %s...", eid)

  eid_data <- track_proj[track_proj$elephant_id == eid, ]

  for (season in unique(eid_data$season)) {
    eid_season <- eid_data[eid_data$season == season, ]
    n_fixes <- nrow(eid_season)

    if (n_fixes < 20) {
      log("18", "  %s / %s: too few fixes (%d) — skipping", eid, season, n_fixes, level = "WARN")
      next
    }

    season_coords <- st_coordinates(eid_season)

    hr_result <- tryCatch({
      if (hr_method == "KDE") {
        # KDE with adehabitatHR
        spdf <- SpatialPointsDataFrame(
          coords = season_coords[, 1:2, drop = FALSE],
          data = data.frame(id = eid_season$elephant_id,
                            timestamp = eid_season$timestamp),
          proj4string = CRS(st_crs(eid_season)$wkt)
        )

        # [PLACEHOLDER] Grid size and extent may need tuning.
        kde_hr <- adehabitatHR::kernelUD(spdf, h = "href", grid = 200)
        kde_95 <- adehabitatHR::getverticeshr(kde_hr, percent = 95)
        kde_50 <- adehabitatHR::getverticeshr(kde_hr, percent = 50)

        # Convert to sf
        hr_95_sf <- tryCatch(st_as_sf(kde_95), error = function(e) NULL)
        hr_50_sf <- tryCatch(st_as_sf(kde_50), error = function(e) NULL)

        # Compute areas
        area_95 <- if (!is.null(hr_95_sf)) as.numeric(st_area(hr_95_sf)) / 1e6 else NA_real_
        area_50 <- if (!is.null(hr_50_sf)) as.numeric(st_area(hr_50_sf)) / 1e6 else NA_real_

        list(
          hr_95 = hr_95_sf,
          hr_50 = hr_50_sf,
          area_95_km2 = area_95,
          area_50_km2 = area_50,
          method = "KDE_href"
        )
      } else {
        # MCP fallback
        spdf <- SpatialPointsDataFrame(
          coords = season_coords[, 1:2, drop = FALSE],
          data = data.frame(id = eid_season$elephant_id),
          proj4string = CRS(st_crs(eid_season)$wkt)
        )

        mcp_hr <- adehabitatHR::mcp(spdf, percent = 95)
        mcp_sf <- tryCatch(st_as_sf(mcp_hr), error = function(e) NULL)
        area_mcp <- if (!is.null(mcp_sf)) as.numeric(st_area(mcp_sf)) / 1e6 else NA_real_

        list(
          hr_95 = mcp_sf,
          hr_50 = NULL,
          area_95_km2 = area_mcp,
          area_50_km2 = NA_real_,
          method = "MCP"
        )
      }
    }, error = function(e) {
      log("18", "  %s / %s: HR computation failed: %s", eid, season, e$message, level = "WARN")
      NULL
    })

    if (!is.null(hr_result)) {
      key <- paste0(eid, "_", season)
      temporal_hr_results[[key]] <- data.frame(
        elephant_id = eid,
        season = season,
        n_fixes = n_fixes,
        area_95_km2 = round(hr_result$area_95_km2, 2),
        area_50_km2 = round(hr_result$area_50_km2, 2),
        method = hr_result$method,
        stringsAsFactors = FALSE
      )

      if (!is.null(hr_result$hr_95)) {
        hr_95_sf <- hr_result$hr_95
        hr_95_sf$elephant_id <- eid
        hr_95_sf$season <- season
        hr_95_sf$level <- 95
        hr_polygons[[paste0(key, "_95")]] <- hr_95_sf
      }

      if (!is.null(hr_result$hr_50)) {
        hr_50_sf <- hr_result$hr_50
        hr_50_sf$elephant_id <- eid
        hr_50_sf$season <- season
        hr_50_sf$level <- 50
        hr_polygons[[paste0(key, "_50")]] <- hr_50_sf
      }

      log("18", "  %s / %s: HR 95%% = %.1f km^2, HR 50%% = %.1f km^2",
          eid, season, hr_result$area_95_km2, hr_result$area_50_km2)
    }
  }
}

# ---- Combine temporal HR results ----
if (length(temporal_hr_results) == 0) {
  log("18", "No temporal home ranges computed — writing empty summary", level = "WARN")
  run_summary <- list(
    step = "18_home_range_dynamics",
    status = "failed",
    reason = "No temporal home ranges could be computed",
    start_time = format(step_start, "%Y-%m-%dT%H:%M:%S%z"),
    end_time = format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z")
  )
  write_json(run_summary, file.path(step_dir, "run_summary.json"), auto_unbox = TRUE, pretty = TRUE)
  capture_session_info(step_dir)
  quit(save = "no", status = 1)
}

temporal_hr_df <- bind_rows(temporal_hr_results)
write_csv_safe(temporal_hr_df, file.path(step_dir, "temporal_hr.csv"))

# ---- Compute overlap matrix ----
log("18", "Computing inter-individual overlap...")

# Load AKDE 95% as reference if available
akde_sf <- NULL
if (file.exists(akde_gpkg)) {
  akde_sf <- tryCatch(
    st_read(akde_gpkg, quiet = TRUE),
    error = function(e) NULL
  )
}

# Overlap: pairwise between elephants using seasonal HR polygons
overlap_results <- list()

if (length(hr_polygons) > 0) {
  hr_95_all <- bind_rows(hr_polygons[grep("_95$", names(hr_polygons))])

  if (!is.null(hr_95_all) && nrow(hr_95_all) > 1) {
    unique_eids <- unique(hr_95_all$elephant_id)

    for (i in seq_along(unique_eids)) {
      for (j in seq_along(unique_eids)) {
        if (i >= j) next

        eid_i <- unique_eids[i]
        eid_j <- unique_eids[j]

        poly_i <- hr_95_all[hr_95_all$elephant_id == eid_i, ]
        poly_j <- hr_95_all[hr_95_all$elephant_id == eid_j, ]

        if (nrow(poly_i) == 0 || nrow(poly_j) == 0) next

        # Compute intersection area
        intersection <- tryCatch(
          st_intersection(poly_i, poly_j),
          error = function(e) NULL
        )

        if (!is.null(intersection) && nrow(intersection) > 0) {
          overlap_area <- sum(as.numeric(st_area(intersection)), na.rm = TRUE) / 1e6  # km^2
          area_i <- sum(as.numeric(st_area(poly_i)), na.rm = TRUE) / 1e6
          area_j <- sum(as.numeric(st_area(poly_j)), na.rm = TRUE) / 1e6

          # Proportional overlap (PHR): overlap / min(area_i, area_j)
          phr <- round(overlap_area / min(area_i, area_j) * 100, 1)

          # UDOI approximation: 2 * overlap / (area_i + area_j)
          udoi <- round(2 * overlap_area / (area_i + area_j), 3)

          overlap_results[[paste0(eid_i, "_", eid_j)]] <- data.frame(
            elephant_1 = eid_i,
            elephant_2 = eid_j,
            overlap_area_km2 = round(overlap_area, 2),
            area_1_km2 = round(area_i, 2),
            area_2_km2 = round(area_j, 2),
            PHR_pct = phr,
            UDOI = udoi,
            stringsAsFactors = FALSE
          )
        }
      }
    }
  }
}

if (length(overlap_results) > 0) {
  overlap_df <- bind_rows(overlap_results)
  write_csv_safe(overlap_df, file.path(step_dir, "overlap_matrix.csv"))

  log("18", "Overlap matrix (%d pairs):", nrow(overlap_df))
  for (i in seq_len(nrow(overlap_df))) {
    log("18", "  %s vs %s: overlap = %.1f km^2, PHR = %.1f%%, UDOI = %.3f",
        overlap_df$elephant_1[i], overlap_df$elephant_2[i],
        overlap_df$overlap_area_km2[i], overlap_df$PHR_pct[i], overlap_df$UDOI[i])
  }
} else {
  overlap_df <- data.frame(
    elephant_1 = character(0), elephant_2 = character(0),
    overlap_area_km2 = numeric(0), area_1_km2 = numeric(0),
    area_2_km2 = numeric(0), PHR_pct = numeric(0), UDOI = numeric(0),
    stringsAsFactors = FALSE
  )
}

# ---- Visualization ----
log("18", "Creating dynamics figures...")
basemap <- load_basemap_rgb(file.path(config$paths$environmental_data_dir, "basemap_fixed.tif"), target_crs = "EPSG:5266")

# Figure 1: Seasonal HR area comparison
if (nrow(temporal_hr_df) > 0) {
  hr_long <- temporal_hr_df %>%
    select(elephant_id, season, area_95_km2, area_50_km2) %>%
    tidyr::pivot_longer(cols = c(area_95_km2, area_50_km2),
                         names_to = "level", values_to = "area_km2")

  p_area <- ggplot(hr_long, aes(x = season, y = area_km2, fill = level)) +
    geom_col(position = "dodge") +
    geom_text(aes(label = round(area_km2, 1)),
              position = position_dodge(0.9), vjust = -0.5, size = 2.5) +
    facet_wrap(~elephant_id, scales = "free_y") +
    scale_fill_manual(values = c("area_95_km2" = "#4C72B0", "area_50_km2" = "#DD8452")) +
    labs(x = "Season", y = "Area (km^2)", fill = "Level",
         title = "Seasonal Home Range Area") +
    theme_minimal(base_size = 7) +
    theme(panel.grid = element_blank())
} else {
  p_area <- ggplot() + labs(title = "No home range data") + theme_minimal()
}

# Figure 2: Over heatmap
if (nrow(overlap_df) > 0) {
  overlap_long <- overlap_df %>%
    select(elephant_1, elephant_2, PHR_pct) %>%
    tidyr::pivot_wider(names_from = elephant_2, values_from = PHR_pct, values_fill = 0)

  # Convert to long format for heatmap
  overlap_heatmap <- overlap_df %>%
    select(elephant_1, elephant_2, PHR_pct)

  p_overlap <- ggplot(overlap_heatmap, aes(x = elephant_2, y = elephant_1, fill = PHR_pct)) +
    geom_tile() +
    geom_text(aes(label = round(PHR_pct, 1)), size = 3) +
    scale_fill_viridis_c(option = "D", name = "PHR (%)") +
    labs(x = "", y = "", title = "Pairwise Home Range Overlap (PHR %)") +
    theme_minimal(base_size = 7) +
    theme(panel.grid = element_blank())
} else {
  p_overlap <- ggplot() + labs(title = "No overlap data") + theme_minimal()
}

# Figure 3: HR polygons overlay (if available)
if (length(hr_polygons) > 1) {
  hr_all_sf <- bind_rows(hr_polygons)

  p_map <- ggplot() +
    basemap_annotation(basemap) +
    geom_sf(data = hr_all_sf, aes(fill = interaction(elephant_id, season)),
            alpha = 0.4, color = "grey50", linewidth = 0.3) +
    scale_fill_viridis_d(option = "D") +
    labs(title = "Temporal Home Range Polygons", fill = "Elephant-Season") +
    theme_minimal(base_size = 7) +
    theme(panel.grid = element_blank(), legend.position = "right")
} else {
  p_map <- ggplot() + labs(title = "No HR polygons to display") + theme_minimal()
}

library(patchwork)
fig_combined <- (p_area | p_overlap) / p_map + plot_layout(ncol = 1, heights = c(1, 1))
ggsave(file.path(step_dir, "figures", "dynamics_figures.png"), fig_combined,
       width = 7, height = 8, dpi = config$output$figure_dpi, bg = "white")

# ---- Run summary ----
run_summary <- list(
  step = "18_home_range_dynamics",
  start_time = format(step_start, "%Y-%m-%dT%H:%M:%S%z"),
  end_time = format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z"),
  hr_method = hr_method,
  seasons = unique(temporal_hr_df$season),
  n_temporal_windows = length(unique(paste(temporal_hr_df$elephant_id, temporal_hr_df$season))),
  temporal_home_ranges = temporal_hr_df,
  n_overlap_pairs = nrow(overlap_df),
  overlap_pairs = if (nrow(overlap_df) > 0) split(overlap_df, seq_len(nrow(overlap_df))) else list()
)
write_json(run_summary, file.path(step_dir, "run_summary.json"), auto_unbox = TRUE, pretty = TRUE)

capture_session_info(step_dir)

step_end <- Sys.time()
log("18", "Completed: home_range_dynamics (%.1f sec)",
    as.numeric(difftime(step_end, step_start, units = "secs")))
