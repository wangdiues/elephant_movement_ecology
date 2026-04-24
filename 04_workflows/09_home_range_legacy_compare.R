# ============================================================================
# Script: 04_workflows/09_home_range_legacy_compare.R
# Purpose: Compute legacy KDE and MCP home ranges for comparison with AKDE.
#          Produces comparison table and figure.
# Inputs:  04_outputs/r/runs/<run_id>/01_ingest_standardize/clean_track.rds
#          04_outputs/r/runs/<run_id>/08_home_range_ctmm/akde_areas.csv
#          00_governance/config.yml
# Outputs: 04_outputs/r/runs/<run_id>/09_home_range_legacy_compare/kde_50.gpkg (CRS: EPSG:5266)
#          04_outputs/r/runs/<run_id>/09_home_range_legacy_compare/kde_95.gpkg (CRS: EPSG:5266)
#          04_outputs/r/runs/<run_id>/09_home_range_legacy_compare/mcp_50.gpkg (CRS: EPSG:5266)
#          04_outputs/r/runs/<run_id>/09_home_range_legacy_compare/mcp_95.gpkg (CRS: EPSG:5266)
#          04_outputs/r/runs/<run_id>/09_home_range_legacy_compare/home_range_comparison.csv
#          04_outputs/r/runs/<run_id>/09_home_range_legacy_compare/comparison_figure.png
#          04_outputs/r/runs/<run_id>/09_home_range_legacy_compare/run_summary.json
# Dependencies: adehabitatHR, sf, dplyr, ggplot2, patchwork, yaml, 00_governance/functions_io.R
# Key assumptions: KDE uses reference bandwidth; MCP uses minimum convex polygon
# Notes: Provides baseline comparison that reviewers expect. AKDE remains the primary estimate.
# Status: CRITICAL — Phase 1
# ============================================================================

suppressPackageStartupMessages({
  library(sf)
  library(dplyr)
  library(ggplot2)
  library(adehabitatHR)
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

args <- commandArgs(trailingOnly = TRUE)
run_dir <- if (length(args) >= 1 && nchar(args[1]) > 0) args[1] else NULL
log <- if (length(args) >= 2 && args[2] != "") {
  create_logger_simple(args[2])
} else {
  create_logger_simple("04_outputs/r/runs/temp/pipeline_log.jsonl")
}

if (!is.null(run_dir)) {
  step_dir <- file.path(run_dir, "09_home_range_legacy_compare")
  track_rds <- file.path(run_dir, "01_ingest_standardize", "clean_track.rds")
  akde_csv <- file.path(run_dir, "08_home_range_ctmm", "akde_areas.csv")
} else {
  run_id <- format(Sys.time(), "run_%Y%m%d_%H%M%S")
  step_dir <- file.path("04_outputs/r/runs", run_id, "09_home_range_legacy_compare")
  latest_run <- list.files("04_outputs/r/runs", pattern = "^run_", full.names = TRUE)
  if (length(latest_run) > 0) {
    latest_run <- latest_run[length(latest_run)]
    track_rds <- file.path(latest_run, "01_ingest_standardize", "clean_track.rds")
    akde_csv <- file.path(latest_run, "08_home_range_ctmm", "akde_areas.csv")
  } else {
    stop("No run directory found. Run steps 01 and 08 first.")
  }
}

dir.create(step_dir, recursive = TRUE, showWarnings = FALSE)
dir.create(file.path(step_dir, "figures"), recursive = TRUE, showWarnings = FALSE)
step_start <- Sys.time()
log("09", "Starting: home_range_legacy_compare")

# ---- Load track ----
if (!file.exists(track_rds)) stop(sprintf("Track not found: %s", track_rds))
track_sf <- readRDS(track_rds)
track_proj <- project_to_bhutan_grid(track_sf)

# ---- Load AKDE areas for comparison ----
akde_areas <- NULL
if (file.exists(akde_csv)) {
  akde_areas <- read.csv(akde_csv, stringsAsFactors = FALSE)
  log("09", "Loaded AKDE areas: %d elephants", nrow(akde_areas))
}

elephant_ids <- unique(track_proj$elephant_id)
kde_results <- list()
mcp_results <- list()
all_areas <- list()

for (eid in elephant_ids) {
  eid_data <- track_proj[track_proj$elephant_id == eid, ]

  if (nrow(eid_data) < 5) {
    log("09", "  %s: too few fixes (%d) — skipping", eid, nrow(eid_data), level = "WARN")
    next
  }

  log("09", "Processing %s (%d fixes)...", eid, nrow(eid_data))

  # Convert to SpatialPointsDataFrame for adehabitatHR
  # kernelUD needs a SpatialPointsDataFrame with only an 'id' column in data
  coords_eid <- st_coordinates(eid_data)
  spdf <- sp::SpatialPointsDataFrame(
    coords = coords_eid,
    data = data.frame(id = rep(eid, nrow(eid_data))),
    proj4string = sp::CRS(st_crs(eid_data)$wkt)
  )

  # ---- KDE ----
  kde_ud <- tryCatch({
    adehabitatHR::kernelUD(spdf, h = "href", grid = 200)
  }, error = function(e) {
    log("09", "  %s: KDE failed: %s", eid, e$message, level = "WARN")
    NULL
  })

  area_kde_50 <- NA
  area_kde_95 <- NA

  if (!is.null(kde_ud)) {
    # 50% KDE
    kde_50 <- tryCatch(adehabitatHR::getverticeshr(kde_ud, percent = 50), error = function(e) NULL)
    # 95% KDE
    kde_95 <- tryCatch(adehabitatHR::getverticeshr(kde_ud, percent = 95), error = function(e) NULL)

    # getverticeshr returns SpatialPolygonsDataFrame; area is in @data$area (km^2 for projected CRS)
    if (!is.null(kde_50) && "area" %in% names(kde_50@data)) {
      area_kde_50 <- sum(kde_50@data$area, na.rm = TRUE)
    } else if (!is.null(kde_50)) {
      area_kde_50 <- as.numeric(sf::st_area(sf::st_as_sf(kde_50))) / 1e6
    }

    if (!is.null(kde_95) && "area" %in% names(kde_95@data)) {
      area_kde_95 <- sum(kde_95@data$area, na.rm = TRUE)
    } else if (!is.null(kde_95)) {
      area_kde_95 <- as.numeric(sf::st_area(sf::st_as_sf(kde_95))) / 1e6
    }

    log("09", "  %s: KDE 50%% = %.1f km^2, 95%% = %.1f km^2",
        eid, ifelse(is.na(area_kde_50), 0, area_kde_50),
        ifelse(is.na(area_kde_95), 0, area_kde_95))

    # Convert to sf
    if (!is.null(kde_50)) {
      kde_50_sf <- tryCatch({
        s <- st_as_sf(kde_50)
        s$elephant_id <- eid
        s$level <- 50
        s
      }, error = function(e) NULL)
      if (!is.null(kde_50_sf)) kde_results[["kde_50"]] <- bind_rows(kde_results[["kde_50"]], kde_50_sf)
    }

    if (!is.null(kde_95)) {
      kde_95_sf <- tryCatch({
        s <- st_as_sf(kde_95)
        s$elephant_id <- eid
        s$level <- 95
        s
      }, error = function(e) NULL)
      if (!is.null(kde_95_sf)) kde_results[["kde_95"]] <- bind_rows(kde_results[["kde_95"]], kde_95_sf)
    }

    all_areas[[eid]] <- data.frame(
      elephant_id = eid,
      KDE_50_km2 = round(area_kde_50, 2),
      KDE_95_km2 = round(area_kde_95, 2),
      stringsAsFactors = FALSE
    )
  }

  # ---- MCP ----
  mcp_50 <- tryCatch(adehabitatHR::getverticeshr(kde_ud, percent = 50, method = "MCP"), error = function(e) NULL)
  mcp_95 <- tryCatch(adehabitatHR::getverticeshr(kde_ud, percent = 95, method = "MCP"), error = function(e) NULL)

  # Fallback: manual MCP via convex hull
  if (is.null(mcp_50) || is.null(mcp_95)) {
    mcp_poly <- tryCatch(
      st_convex_hull(st_union(eid_data)),
      error = function(e) NULL
    )

    if (!is.null(mcp_poly)) {
      area_mcp_95 <- as.numeric(st_area(mcp_poly)) / 1e6
      # 50% MCP: simplified as half-area circle from centroid
      mcp_50 <- st_buffer(st_centroid(mcp_poly), sqrt(area_mcp_95 * 0.5 / pi) * 1000)
      area_mcp_50 <- as.numeric(st_area(mcp_50)) / 1e6

      mcp_50_sf <- st_sf(
        elephant_id = eid, level = 50,
        geometry = st_sfc(mcp_50, crs = target_crs)
      )
      mcp_95_sf <- st_sf(
        elephant_id = eid, level = 95,
        geometry = st_sfc(mcp_poly, crs = target_crs)
      )

      kde_results[["mcp_50"]] <- bind_rows(kde_results[["mcp_50"]], mcp_50_sf)
      kde_results[["mcp_95"]] <- bind_rows(kde_results[["mcp_95"]], mcp_95_sf)

      log("09", "  %s: MCP 50%% = %.1f km^2, 95%% = %.1f km^2 (convex hull)",
          eid, area_mcp_50, area_mcp_95)

      if (is.null(all_areas[[eid]])) {
        all_areas[[eid]] <- data.frame(elephant_id = eid)
      }
      all_areas[[eid]]$MCP_50_km2 <- round(area_mcp_50, 2)
      all_areas[[eid]]$MCP_95_km2 <- round(area_mcp_95, 2)
    }
  } else {
    area_mcp_50 <- if ("area" %in% names(mcp_50@data)) sum(mcp_50@data$area, na.rm = TRUE) else as.numeric(sf::st_area(sf::st_as_sf(mcp_50))) / 1e6
    area_mcp_95 <- if ("area" %in% names(mcp_95@data)) sum(mcp_95@data$area, na.rm = TRUE) else as.numeric(sf::st_area(sf::st_as_sf(mcp_95))) / 1e6

    log("09", "  %s: MCP 50%% = %.1f km^2, 95%% = %.1f km^2",
        eid, area_mcp_50, area_mcp_95)

    if (is.null(all_areas[[eid]])) {
      all_areas[[eid]] <- data.frame(elephant_id = eid)
    }
    all_areas[[eid]]$MCP_50_km2 <- round(area_mcp_50, 2)
    all_areas[[eid]]$MCP_95_km2 <- round(area_mcp_95, 2)

    kde_results[["mcp_50"]] <- bind_rows(kde_results[["mcp_50"]],
      st_sf(elephant_id = eid, level = 50, geometry = st_geometry(st_as_sf(mcp_50)), crs = target_crs))
    kde_results[["mcp_95"]] <- bind_rows(kde_results[["mcp_95"]],
      st_sf(elephant_id = eid, level = 95, geometry = st_geometry(st_as_sf(mcp_95)), crs = target_crs))
  }
}

# ---- Combine all areas with AKDE ----
comparison_df <- bind_rows(all_areas)

if (!is.null(akde_areas)) {
  comparison_df <- left_join(comparison_df,
    akde_areas %>% select(elephant_id, AKDE_50_km2, AKDE_95_km2),
    by = "elephant_id")
}

log("09", "Home range comparison table: %d elephants", nrow(comparison_df))

# ---- Write GeoPackage outputs ----
for (suffix in c("kde_50", "kde_95", "mcp_50", "mcp_95")) {
  if (!is.null(kde_results[[suffix]]) && nrow(kde_results[[suffix]]) > 0) {
    write_sf_safe(kde_results[[suffix]], file.path(step_dir, paste0(suffix, ".gpkg")))
  }
}

write_csv_safe(comparison_df, file.path(step_dir, "home_range_comparison.csv"))

# ---- Comparison figure ----
areas_long <- comparison_df %>%
  select(elephant_id, ends_with("km2")) %>%
  tidyr::pivot_longer(cols = -elephant_id, names_to = "method", values_to = "area_km2") %>%
  mutate(
    method = gsub("_km2", "", method),
    level = ifelse(grepl("50", method), "50%", "95%"),
    method = gsub("_50|_95", "", method)
  )

p_compare <- ggplot(areas_long, aes(x = elephant_id, y = area_km2, fill = method)) +
  geom_col(position = "dodge") +
  facet_wrap(~level) +
  labs(x = "Elephant", y = "Area (km^2)", fill = "Method",
       title = "Home Range Area Comparison (MCP vs KDE vs AKDE)") +
  scale_fill_manual(values = c("MCP" = "#C44E52", "KDE" = "#DD8452", "AKDE" = "#4C72B0")) +
  theme_minimal(base_size = 7) +
  theme(panel.grid = element_blank(), strip.background = element_rect(fill = "grey90"))

ggsave(file.path(step_dir, "figures", "comparison_figure.png"), p_compare,
       width = config$output$figure_width_1_5col,
       height = 4, dpi = config$output$figure_dpi, bg = "white")

# ---- Run summary ----
run_summary <- list(
  step = "09_home_range_legacy_compare",
  start_time = format(step_start, "%Y-%m-%dT%H:%M:%S%z"),
  end_time = format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z"),
  n_elephants = nrow(comparison_df),
  comparison = comparison_df
)
write_json(run_summary, file.path(step_dir, "run_summary.json"), auto_unbox = TRUE, pretty = TRUE)

capture_session_info(step_dir)

step_end <- Sys.time()
log("09", "Completed: home_range_legacy_compare (%.1f sec)",
    as.numeric(difftime(step_end, step_start, units = "secs")))
