# ============================================================================
# Script: 04_workflows/19_figures_publication.R
# Purpose: Assemble all publication-quality figures at journal standards (300 DPI,
#          Nature/Science sizing, Okabe-Ito colorblind palette, inward ticks).
# Inputs:  All prior workflow outputs (AKDE polygons, movement metrics, RSF coefficients,
#          conflict surfaces, connectivity maps, HMM state tracks)
#          00_governance/config.yml
# Outputs: 04_outputs/r/runs/<run_id>/19_figures_publication/fig01_*.png through figNN_*.png
#          04_outputs/r/runs/<run_id>/19_figures_publication/run_summary.json
# Dependencies: ggplot2, patchwork, cowplot, viridis, scales, tmap, sf, terra, yaml, 00_governance/functions_io.R
# Key assumptions: All upstream workflows have completed successfully
# Notes: Replaces 09_visualization.py. Figures are numbered for manuscript insertion.
# Status: CRITICAL — Phase 1
# ============================================================================

suppressPackageStartupMessages({
  library(sf)
  library(dplyr)
  library(ggplot2)
  library(patchwork)
  library(cowplot)
  library(viridis)
  library(scales)
  library(yaml)
  library(jsonlite)
  library(grid)
})

source("00_governance/functions_io.R")
source("00_governance/functions_spatial.R")

config <- load_config()
params <- config$analysis
output_cfg <- config$output

# Color palette
okabe_ito <- c("#E69F00", "#56B4E9", "#009E73", "#F0E442", "#0072B2", "#D55E00", "#CC79A7", "#999999")

args <- commandArgs(trailingOnly = TRUE)
run_dir <- if (length(args) >= 1 && nchar(args[1]) > 0) args[1] else NULL
log <- if (length(args) >= 2 && args[2] != "") {
  create_logger_simple(args[2])
} else {
  create_logger_simple("04_outputs/r/runs/temp/pipeline_log.jsonl")
}

if (!is.null(run_dir)) {
  step_dir <- file.path(run_dir, "19_figures_publication")
} else {
  run_id <- format(Sys.time(), "run_%Y%m%d_%H%M%S")
  step_dir <- file.path("04_outputs/r/runs", run_id, "19_figures_publication")
  latest_run <- list.files("04_outputs/r/runs", pattern = "^run_", full.names = TRUE)
  if (length(latest_run) > 0) run_dir <- latest_run[length(latest_run)]
}

dir.create(step_dir, recursive = TRUE, showWarnings = FALSE)
dir.create(file.path(step_dir, "figures"), recursive = TRUE, showWarnings = FALSE)
step_start <- Sys.time()
log("19", "Starting: figures_publication")

# ---- Load basemap (tiles via basemaps package) ----
# Derive extent from the GPS track; fall back gracefully if no internet / package missing.
basemap <- NULL
{
  track_rds_tmp <- file.path(run_dir, "01_ingest_standardize", "clean_track.rds")
  if (file.exists(track_rds_tmp)) {
    track_sf_tmp <- tryCatch(readRDS(track_rds_tmp), error = function(e) NULL)
    if (!is.null(track_sf_tmp)) {
      basemap <- load_basemap_tiles(
        track_sf_tmp,
        map_service = output_cfg$basemap_service %||% "esri",
        map_type    = output_cfg$basemap_type    %||% "world_imagery",
        target_crs  = "EPSG:5266"
      )
      rm(track_sf_tmp)
    }
  }
}
if (!is.null(basemap)) {
  log("19", "Basemap loaded: %.0f x %.0f m extent",
      basemap$xmax - basemap$xmin, basemap$ymax - basemap$ymin)
} else {
  log("19", "Basemap tiles not available — spatial figures will use plain background", level = "WARN")
}

# ---- Theme ----
pub_theme <- function() {
  theme_minimal(base_size = output_cfg$figure_dpi / 40) +
    theme(
      panel.grid = element_blank(),
      panel.border = element_rect(fill = NA, color = "black", size = 0.5),
      axis.line = element_line(color = "black", size = 0.3),
      axis.ticks = element_line(color = "black", size = 0.3),
      axis.ticks.length = unit(0.15, "cm"),
      strip.background = element_rect(fill = "grey90", color = NA),
      strip.text = element_text(size = 7, face = "bold"),
      legend.position = "bottom",
      legend.key.size = unit(0.3, "cm"),
      legend.text = element_text(size = 6),
      legend.title = element_text(size = 6, face = "bold"),
      plot.title = element_text(size = 8, face = "bold", hjust = 0.5),
      plot.subtitle = element_text(size = 7, hjust = 0.5, color = "grey40")
    )
}

figures_written <- list()

# ---- Figure 1: Study area map with elephant tracks ----
fig1_path <- file.path(step_dir, "figures", "fig01_study_area_map.png")
track_rds <- file.path(run_dir, "01_ingest_standardize", "clean_track.rds")

if (file.exists(track_rds)) {
  track_sf <- readRDS(track_rds)
  # Project to EPSG:5266 and extract XY — avoids geom_sf forcing coord_sf
  # (coord_sf re-transforms axes to WGS84, misaligning annotation_custom basemap)
  track_proj5266 <- sf::st_transform(track_sf, 5266)
  xy5266 <- sf::st_coordinates(track_proj5266)
  track_df5266 <- sf::st_drop_geometry(track_proj5266)
  track_df5266$x_m <- xy5266[, 1]
  track_df5266$y_m <- xy5266[, 2]
  n_elephants_fig1 <- length(unique(track_df5266$elephant_id))

  p_study <- ggplot() +
    basemap_annotation(basemap) +
    geom_point(data = track_df5266,
               aes(x = x_m, y = y_m, color = elephant_id),
               alpha = 0.8, size = 0.3) +
    scale_color_manual(values = okabe_ito[seq_len(n_elephants_fig1)]) +
    labs(title = "Study Area: Gelephu-Sarpang Corridor, Bhutan",
         subtitle = sprintf("GPS collar tracks of %d Asian elephants", n_elephants_fig1),
         x = "Easting (m)", y = "Northing (m)", color = "Elephant") +
    pub_theme() +
    theme(legend.position = "bottom")

  ggsave(fig1_path, p_study, width = output_cfg$figure_width_2col, height = 5,
         dpi = output_cfg$figure_dpi, bg = "white")
  figures_written[["fig01"]] <- "Study area map"
  log("19", "  Fig 01: Study area map")
}

# ---- Figure 2: Movement tracks by behavioral state ----
fig2_path <- file.path(step_dir, "figures", "fig02_movement_tracks_by_state.png")
state_csv <- file.path(run_dir, "05_behavioral_states_hmm", "state_assignments.csv")

if (file.exists(state_csv) && file.exists(track_rds)) {
  states <- read.csv(state_csv, stringsAsFactors = FALSE)
  track_sf <- readRDS(track_rds)

  if (all(c("elephant_id", "timestamp", "state_name") %in% names(states))) {
    # Project track to EPSG:5266 (same CRS as basemap) and extract XY
    track_proj <- sf::st_transform(track_sf, 5266)
    xy <- sf::st_coordinates(track_proj)
    track_states <- sf::st_drop_geometry(track_proj)
    track_states$x_proj <- xy[, 1]
    track_states$y_proj <- xy[, 2]

    track_states$timestamp <- as.character(track_states$timestamp)
    states$timestamp <- as.character(states$timestamp)
    track_states <- left_join(
      track_states,
      states %>% select(elephant_id, timestamp, state_name),
      by = c("elephant_id", "timestamp")
    )

    p_state <- ggplot() +
      basemap_annotation(basemap) +
      geom_point(data = track_states %>% filter(!is.na(state_name)),
                 aes(x = x_proj, y = y_proj, color = state_name),
                 size = 0.5, alpha = 0.8) +
      facet_wrap(~elephant_id) +
      scale_color_manual(values = c("Resting" = "#4C72B0", "Foraging" = "#55A868", "Traveling" = "#DD8452")) +
      labs(title = "Movement Tracks by Behavioral State",
           x = "Easting (m)", y = "Northing (m)", color = "State") +
      pub_theme()

    ggsave(fig2_path, p_state, width = output_cfg$figure_width_2col, height = 6,
           dpi = output_cfg$figure_dpi, bg = "white")
    figures_written[["fig02"]] <- "Movement tracks by state"
    log("19", "  Fig 02: Movement tracks by state")
  }
}

# ---- Figure 3: Home range comparison (AKDE vs KDE vs MCP) ----
fig3_path <- file.path(step_dir, "figures", "fig03_home_range_comparison.png")
hr_csv <- file.path(run_dir, "09_home_range_legacy_compare", "home_range_comparison.csv")

if (file.exists(hr_csv)) {
  hr_data <- read.csv(hr_csv, stringsAsFactors = FALSE)

  areas_long <- hr_data %>%
    tidyr::pivot_longer(cols = -elephant_id, names_to = "method", values_to = "area_km2") %>%
    mutate(
      level = ifelse(grepl("50", method), "50%", "95%"),
      method = gsub("_50|_95|_km2", "", method)
    )

  p_hr <- ggplot(areas_long, aes(x = elephant_id, y = area_km2, fill = method)) +
    geom_col(position = "dodge") +
    facet_wrap(~level, scales = "free_y") +
    scale_fill_manual(values = c("MCP" = "#C44E52", "KDE" = "#DD8452", "AKDE" = "#4C72B0")) +
    labs(x = "Elephant", y = "Area (km^2)", fill = "Method",
         title = "Home Range Area Comparison") +
    pub_theme()

  ggsave(fig3_path, p_hr, width = output_cfg$figure_width_1_5col, height = 4,
         dpi = output_cfg$figure_dpi, bg = "white")
  figures_written[["fig03"]] <- "Home range comparison"
  log("19", "  Fig 03: Home range comparison")
}

# ---- Figure 4: RSF forest plot ----
fig4_path <- file.path(step_dir, "figures", "fig04_rsf_forest_plot.png")
rsf_csv <- file.path(run_dir, "07_resource_selection", "rsf_coefficients.csv")

if (file.exists(rsf_csv)) {
  rsf <- read.csv(rsf_csv, stringsAsFactors = FALSE) %>%
    mutate(
      term = gsub("_", " ", term),
      term = reorder(term, estimate)
    )

  p_rsf <- ggplot(rsf, aes(x = estimate, xmin = conf.low, xmax = conf.high, y = term)) +
    geom_vline(xintercept = 1, linetype = "dashed", color = "grey50") +
    geom_errorbarh(height = 0.3, color = "#4C72B0") +
    geom_point(size = 2, color = "#4C72B0") +
    scale_x_log10(labels = number_format(accuracy = 0.01)) +
    labs(x = "Hazard Ratio (log scale)", y = "",
         title = "Resource Selection Function") +
    pub_theme() +
    theme(axis.text.y = element_text(size = 6))

  ggsave(fig4_path, p_rsf, width = output_cfg$figure_width_1_5col,
         height = max(3, nrow(rsf) * 0.35),
         dpi = output_cfg$figure_dpi, bg = "white")
  figures_written[["fig04"]] <- "RSF forest plot"
  log("19", "  Fig 04: RSF forest plot")
}

# ---- Figure 5: iSSF coefficients ----
fig5_path <- file.path(step_dir, "figures", "fig05_issf_coefficients.png")
issf_csv <- file.path(run_dir, "10_step_selection_amt", "issf_coefficients.csv")

if (file.exists(issf_csv)) {
  issf <- read.csv(issf_csv, stringsAsFactors = FALSE)
  se_col <- if ("Std. Error" %in% names(issf)) {
    "Std. Error"
  } else if ("Std..Error" %in% names(issf)) {
    "Std..Error"
  } else {
    NULL
  }
  issf <- issf %>% mutate(predictor = reorder(predictor, estimate))

  p_issf <- ggplot(issf, aes(x = estimate, y = predictor)) +
    geom_vline(xintercept = 0, linetype = "dashed", color = "grey50") +
    {if (!is.null(se_col)) geom_errorbarh(aes(xmin = estimate - 1.96 * .data[[se_col]],
                                              xmax = estimate + 1.96 * .data[[se_col]]),
                                          height = 0.3, color = "#DD8452")} +
    geom_point(size = 2, color = "#DD8452") +
    labs(x = "Coefficient", y = "", title = "Integrated Step Selection Function") +
    pub_theme() +
    theme(axis.text.y = element_text(size = 6))

  ggsave(fig5_path, p_issf, width = output_cfg$figure_width_1_5col, height = 4,
         dpi = output_cfg$figure_dpi, bg = "white")
  figures_written[["fig05"]] <- "iSSF coefficients"
  log("19", "  Fig 05: iSSF coefficients")
}

# ---- Figure 6: HMM diagnostics ----
fig6_path <- file.path(step_dir, "figures", "fig06_hmm_diagnostics.png")
hmm_diag <- file.path(run_dir, "05_behavioral_states_hmm", "figures", "hmm_diagnostics.png")

if (file.exists(hmm_diag)) {
  file.copy(hmm_diag, fig6_path, overwrite = TRUE)
  figures_written[["fig06"]] <- "HMM diagnostics"
  log("19", "  Fig 06: HMM diagnostics (copied)")
}

# ---- Figure 7: Comprehensive summary ----
fig7_path <- file.path(step_dir, "figures", "fig07_comprehensive_summary.png")

# Build multi-panel summary from available data
panels <- list()
p_idx <- 1

# Panel A: Step length distribution
metrics_csv <- file.path(run_dir, "04_movement_metrics", "movement_metrics.csv")
if (file.exists(metrics_csv)) {
  metrics <- read.csv(metrics_csv, stringsAsFactors = FALSE)
  panels[[p_idx]] <- ggplot(metrics, aes(x = step_length_)) +
    geom_histogram(bins = 50, fill = okabe_ito[1], color = "white", na.rm = TRUE) +
    facet_wrap(~elephant_id) +
    labs(x = "Step length (m)", y = "Count", title = "A) Step Lengths") +
    pub_theme() +
    theme(strip.text = element_text(size = 6))
  p_idx <- p_idx + 1
}

# Panel B: Home range bar chart
if (file.exists(hr_csv)) {
  hr_akde <- hr_data %>% select(elephant_id, AKDE_50_km2, AKDE_95_km2) %>%
    tidyr::pivot_longer(cols = -elephant_id, names_to = "level", values_to = "area_km2") %>%
    mutate(level = gsub("_km2", "", level))

  panels[[p_idx]] <- ggplot(hr_akde, aes(x = elephant_id, y = area_km2, fill = level)) +
    geom_col(position = "dodge") +
    labs(x = "Elephant", y = "Area (km^2)", fill = "AKDE", title = "B) Home Range (AKDE)") +
    pub_theme()
  p_idx <- p_idx + 1
}

# Panel C: State proportions
if (file.exists(state_csv)) {
  state_props <- read.csv(state_csv, stringsAsFactors = FALSE) %>%
    count(elephant_id = id, state_name) %>%
    group_by(elephant_id) %>%
    mutate(prop = n / sum(n))

  panels[[p_idx]] <- ggplot(state_props, aes(x = elephant_id, y = prop, fill = state_name)) +
    geom_col(position = "stack") +
    scale_fill_manual(values = c("Resting" = "#4C72B0", "Foraging" = "#55A868", "Traveling" = "#DD8452")) +
    labs(x = "Elephant", y = "Proportion", fill = "State", title = "C) Behavioral States") +
    pub_theme()
  p_idx <- p_idx + 1
}

if (length(panels) >= 2) {
  fig_combined <- wrap_plots(panels, ncol = 1)
  ggsave(fig7_path, fig_combined, width = output_cfg$figure_width_2col,
         height = length(panels) * 2.5, dpi = output_cfg$figure_dpi, bg = "white")
  figures_written[["fig07"]] <- "Comprehensive summary"
  log("19", "  Fig 07: Comprehensive summary (%d panels)", length(panels))
}

# ---- Run summary ----
run_summary <- list(
  step = "19_figures_publication",
  start_time = format(step_start, "%Y-%m-%dT%H:%M:%S%z"),
  end_time = format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z"),
  n_figures_written = length(figures_written),
  figures = figures_written,
  dpi = output_cfg$figure_dpi,
  width_1col = output_cfg$figure_width_1col,
  width_1_5col = output_cfg$figure_width_1_5col,
  width_2col = output_cfg$figure_width_2col,
  color_palette = output_cfg$color_palette
)
write_json(run_summary, file.path(step_dir, "run_summary.json"), auto_unbox = TRUE, pretty = TRUE)

capture_session_info(step_dir)

step_end <- Sys.time()
log("19", "Completed: figures_publication (%.1f sec)",
    as.numeric(difftime(step_end, step_start, units = "secs")))
