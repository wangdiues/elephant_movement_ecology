# ============================================================================
# Script: 04_workflows/10_step_selection_amt.R
# Purpose: Fit integrated Step Selection Function (iSSF) using amt.
#          Generate random steps, link to habitat covariates, fit conditional logistic regression.
# Inputs:  04_outputs/r/runs/<run_id>/01_ingest_standardize/clean_track.csv
#          04_outputs/r/runs/<run_id>/02_spatial_prep/raster_stack.rds
#          04_outputs/r/runs/<run_id>/06_environmental_extraction/gps_with_env.csv
#          00_governance/config.yml
# Outputs: 04_outputs/r/runs/<run_id>/10_step_selection_amt/issf_model.rds
#          04_outputs/r/runs/<run_id>/10_step_selection_amt/issf_coefficients.csv
#          04_outputs/r/runs/<run_id>/10_step_selection_amt/issf_figures.png
#          04_outputs/r/runs/<run_id>/10_step_selection_amt/run_summary.json
# Dependencies: amt, survival (clogit), dplyr, sf, terra, ggplot2, yaml, 00_governance/functions_io.R
# Key assumptions: amt::fit_issf() with 10 random steps per observed step
#                  Strata defined by individual elephant
# Notes: Replaces 17_integrated_step_selection.py. This is the reviewer-proof movement-habitat link.
# Status: CRITICAL — Phase 1 (FLAGSHIP)
# ============================================================================

suppressPackageStartupMessages({
  library(dplyr)
  library(sf)
  library(terra)
  library(ggplot2)
  library(tidyr)
  library(amt)
  library(survival)
  library(yaml)
  library(jsonlite)
  library(patchwork)
})

source("00_governance/functions_io.R")

config <- load_config()
params <- config$analysis
n_random <- params$issf_n_random_steps
max_observed_steps <- params$issf_max_observed_steps_per_animal
target_crs <- config$crs$bhutan_national_grid
target_epsg <- suppressWarnings(as.integer(sub("EPSG:", "", target_crs, fixed = TRUE)))

if (is.null(max_observed_steps) || !is.numeric(max_observed_steps)) {
  max_observed_steps <- 4000L
}

args <- commandArgs(trailingOnly = TRUE)
run_dir <- if (length(args) >= 1 && nchar(args[1]) > 0) args[1] else NULL
log <- if (length(args) >= 2 && args[2] != "") {
  create_logger_simple(args[2])
} else {
  create_logger_simple("04_outputs/r/runs/temp/pipeline_log.jsonl")
}

if (!is.null(run_dir)) {
  step_dir <- file.path(run_dir, "10_step_selection_amt")
  track_rds <- file.path(run_dir, "01_ingest_standardize", "clean_track.rds")
  track_csv <- file.path(run_dir, "01_ingest_standardize", "clean_track.csv")
  raster_rds <- file.path(run_dir, "02_spatial_prep", "raster_stack.rds")
} else {
  run_id <- format(Sys.time(), "run_%Y%m%d_%H%M%S")
  step_dir <- file.path("04_outputs/r/runs", run_id, "10_step_selection_amt")
  latest_run <- list.files("04_outputs/r/runs", pattern = "^run_", full.names = TRUE)
  if (length(latest_run) > 0) {
    latest_run <- latest_run[length(latest_run)]
    track_rds <- file.path(latest_run, "01_ingest_standardize", "clean_track.rds")
    track_csv <- file.path(latest_run, "01_ingest_standardize", "clean_track.csv")
    raster_rds <- file.path(latest_run, "02_spatial_prep", "raster_stack.rds")
  } else {
    stop("No run directory found. Run steps 01 and 02 first.")
  }
}

dir.create(step_dir, recursive = TRUE, showWarnings = FALSE)
dir.create(file.path(step_dir, "figures"), recursive = TRUE, showWarnings = FALSE)
step_start <- Sys.time()
log("10", "Starting: step_selection_amt (FLAGSHIP)")

# ---- Helper functions ----
sample_even_rows <- function(x, max_rows) {
  if (nrow(x) <= max_rows) {
    return(x)
  }
  keep_idx <- unique(round(seq(1, nrow(x), length.out = max_rows)))
  x[keep_idx, , drop = FALSE]
}

parse_track_timestamp <- function(x, tz) {
  if (inherits(x, "POSIXt")) {
    return(as.POSIXct(x, tz = tz))
  }
  x <- as.character(x)
  parsed <- as.POSIXct(x, format = "%Y-%m-%d %H:%M:%S", tz = tz)
  missing_idx <- is.na(parsed)
  if (any(missing_idx)) {
    parsed[missing_idx] <- as.POSIXct(x[missing_idx], format = "%Y/%m/%d %H:%M:%S", tz = tz)
  }
  parsed
}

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

select_predictors <- function(df, candidates, max_abs_cor = 0.7) {
  available <- candidates[candidates %in% names(df)]
  available <- available[vapply(df[available], function(x) {
    vals <- x[is.finite(x)]
    length(vals) >= 50 && stats::sd(vals) > 0
  }, logical(1))]

  if (length(available) <= 1) {
    return(available)
  }

  keep <- character(0)
  for (candidate in available) {
    if (!length(keep)) {
      keep <- c(keep, candidate)
      next
    }

    corr_ok <- TRUE
    for (existing in keep) {
      corr_value <- suppressWarnings(stats::cor(
        df[[candidate]],
        df[[existing]],
        use = "pairwise.complete.obs"
      ))
      if (is.finite(corr_value) && abs(corr_value) >= max_abs_cor) {
        corr_ok <- FALSE
        break
      }
    }

    if (corr_ok) {
      keep <- c(keep, candidate)
    }
  }

  keep
}

extract_at_points <- function(raster_obj, coords) {
  if (is.null(raster_obj)) {
    return(rep(NA_real_, nrow(coords)))
  }
  extracted <- terra::extract(raster_obj, coords)
  as.numeric(extracted[[ncol(extracted)]])
}

summarize_choice_counts <- function(choice_df) {
  choice_df %>%
    group_by(elephant_id) %>%
    summarise(
      n_observed_steps = sum(case_ == 1L, na.rm = TRUE),
      n_choice_rows = dplyr::n(),
      .groups = "drop"
    )
}

# ---- Load inputs ----
if (!file.exists(raster_rds)) {
  stop(sprintf("Raster stack not found: %s", raster_rds))
}
raster_stack <- load_raster_cache(raster_rds)
log("10", "Loaded raster cache: %d entries / %d layers", length(raster_stack), count_raster_layers(raster_stack))

track_sf <- NULL
if (file.exists(track_rds)) {
  track_sf <- readRDS(track_rds)
  log("10", "Loaded clean track RDS: %d fixes", nrow(track_sf))
} else if (file.exists(track_csv)) {
  track_df <- read.csv(track_csv, stringsAsFactors = FALSE)
  track_df$timestamp <- parse_track_timestamp(track_df$timestamp, tz = "UTC")
  track_sf <- st_as_sf(track_df, coords = c("lon", "lat"), crs = 4326, remove = FALSE)
  log("10", "Loaded clean track CSV: %d fixes", nrow(track_sf))
} else {
  stop("Neither clean_track.rds nor clean_track.csv was found.")
}

if (!inherits(track_sf, "sf")) {
  stop("Track input must be an sf object.")
}

if (!all(c("elephant_id", "timestamp") %in% names(track_sf))) {
  stop("Track data missing required columns: elephant_id and/or timestamp.")
}

track_sf$timestamp <- parse_track_timestamp(track_sf$timestamp, tz = "UTC")
track_sf <- track_sf[!is.na(track_sf$timestamp), , drop = FALSE]
track_proj <- st_transform(track_sf, target_crs)
track_coords <- st_coordinates(track_proj)

track_tbl <- st_drop_geometry(track_proj) %>%
  mutate(
    x = track_coords[, 1],
    y = track_coords[, 2]
  ) %>%
  arrange(elephant_id, timestamp)

elephant_ids <- unique(track_tbl$elephant_id)
log("10", "Preparing iSSF inputs for %d elephants", length(elephant_ids))

# ---- Build observed + available steps per elephant ----
choice_sets <- list()
observed_steps_list <- list()

for (eid in elephant_ids) {
  elephant_track <- track_tbl %>%
    filter(elephant_id == eid) %>%
    filter(is.finite(x), is.finite(y)) %>%
    distinct(timestamp, .keep_all = TRUE) %>%
    arrange(timestamp)

  if (nrow(elephant_track) < 30) {
    log("10", "  %s: too few fixes (%d) for iSSF", eid, nrow(elephant_track), level = "WARN")
    next
  }

  track_obj <- tryCatch(
    amt::make_track(elephant_track, .x = x, .y = y, .t = timestamp, crs = target_epsg),
    error = function(e) {
      log("10", "  %s: make_track failed: %s", eid, e$message, level = "WARN")
      NULL
    }
  )
  if (is.null(track_obj)) next

  observed_steps <- tryCatch(
    amt::steps(track_obj),
    error = function(e) {
      log("10", "  %s: steps() failed: %s", eid, e$message, level = "WARN")
      NULL
    }
  )
  if (is.null(observed_steps) || nrow(observed_steps) < 20) {
    log("10", "  %s: insufficient observed steps after preprocessing", eid, level = "WARN")
    next
  }

  observed_steps <- observed_steps %>%
    filter(is.finite(sl_), is.finite(ta_), sl_ > 0)

  if (!is.null(max_observed_steps) && nrow(observed_steps) > max_observed_steps) {
    log("10", "  %s: thinning observed steps from %d to %d", eid, nrow(observed_steps), max_observed_steps, level = "WARN")
    observed_steps <- sample_even_rows(observed_steps, max_observed_steps)
  }

  observed_steps_df <- as.data.frame(observed_steps)
  observed_steps_df$elephant_id <- eid
  observed_steps_list[[eid]] <- observed_steps_df

  choice_df <- tryCatch(
    as.data.frame(amt::random_steps(observed_steps, n_control = n_random)),
    error = function(e) {
      log("10", "  %s: random_steps() failed: %s", eid, e$message, level = "WARN")
      NULL
    }
  )
  if (is.null(choice_df) || nrow(choice_df) == 0) {
    next
  }

  choice_df$elephant_id <- eid
  choice_df$stratum_id <- paste(eid, choice_df$step_id_, sep = "__")
  choice_sets[[eid]] <- choice_df

  log("10", "  %s: built %d observed steps and %d choice rows", eid, nrow(observed_steps_df), nrow(choice_df))
}

if (!length(choice_sets)) {
  run_summary <- list(
    step = "10_step_selection_amt",
    status = "failed",
    reason = "No elephants produced valid observed/random steps",
    start_time = format(step_start, "%Y-%m-%dT%H:%M:%S%z"),
    end_time = format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z")
  )
  write_json(run_summary, file.path(step_dir, "run_summary.json"), auto_unbox = TRUE, pretty = TRUE)
  capture_session_info(step_dir)
  quit(save = "no", status = 1)
}

choice_data <- bind_rows(choice_sets)
observed_steps_df <- bind_rows(observed_steps_list)
counts_df <- summarize_choice_counts(choice_data)
log("10", "Combined choice set: %d rows across %d elephants", nrow(choice_data), nrow(counts_df))

# ---- Extract endpoint covariates ----
point_coords <- choice_data[, c("x2_", "y2_")]
names(point_coords) <- c("x", "y")

candidate_rasters <- list(
  elevation = get_cache_layer(raster_stack, "DEM_SRTM_30m", "elevation"),
  NDVI = get_cache_layer(raster_stack, "MODIS_MOD13Q1_NDVI_EVI_Mean", "NDVI"),
  EVI = get_cache_layer(raster_stack, "MODIS_MOD13Q1_NDVI_EVI_Mean", "EVI"),
  dw_crops_prob = get_cache_layer(raster_stack, "DynamicWorld_CropsProb", "dw_crops_prob"),
  gHM = get_cache_layer(raster_stack, "GlobalHumanModification", "gHM"),
  occurrence = get_cache_layer(raster_stack, "JRC_GSW_Occurrence", "occurrence"),
  population = get_cache_layer(raster_stack, "WorldPop", "population")
)

for (nm in names(candidate_rasters)) {
  choice_data[[nm]] <- extract_at_points(candidate_rasters[[nm]], point_coords)
}

choice_data <- choice_data %>%
  mutate(
    log_sl_ = log1p(sl_),
    cos_ta_ = cos(ta_),
    population_log = log1p(pmax(population, 0))
  )

raw_candidates <- c("NDVI", "EVI", "dw_crops_prob", "gHM", "occurrence", "population_log", "elevation")
predictor_inputs <- select_predictors(choice_data %>% filter(case_ == 1L), raw_candidates)
scaled_predictors <- character(0)

for (nm in predictor_inputs) {
  z_name <- paste0(nm, "_z")
  choice_data[[z_name]] <- as.numeric(scale(choice_data[[nm]]))
  scaled_predictors <- c(scaled_predictors, z_name)
}

base_terms <- c("log_sl_", "cos_ta_")
model_terms <- c(base_terms, scaled_predictors)
model_data <- choice_data %>%
  filter(complete.cases(across(all_of(c("case_", "stratum_id", "elephant_id", model_terms)))))

if (nrow(model_data) == 0) {
  run_summary <- list(
    step = "10_step_selection_amt",
    status = "failed",
    reason = "No complete cases after covariate extraction",
    start_time = format(step_start, "%Y-%m-%dT%H:%M:%S%z"),
    end_time = format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z")
  )
  write_json(run_summary, file.path(step_dir, "run_summary.json"), auto_unbox = TRUE, pretty = TRUE)
  capture_session_info(step_dir)
  quit(save = "no", status = 1)
}

log("10", "Model dataset: %d rows, %d strata", nrow(model_data), dplyr::n_distinct(model_data$stratum_id))
if (length(scaled_predictors)) {
  log("10", "Environmental predictors retained: %s", paste(scaled_predictors, collapse = ", "))
} else {
  log("10", "No stable environmental predictors retained after filtering", level = "WARN")
}

# ---- Fit iSSF ----
fit_clogit_model <- function(data, predictors) {
  rhs_terms <- c(base_terms, predictors, "strata(stratum_id)")
  formula_str <- paste("case_ ~", paste(rhs_terms, collapse = " + "))
  survival::clogit(as.formula(formula_str), data = data)
}

model_method <- "amt_random_steps_clogit"
issf_model <- tryCatch(
  fit_clogit_model(model_data, scaled_predictors),
  error = function(e) {
    log("10", "Environmental iSSF fit failed: %s", e$message, level = "WARN")
    NULL
  }
)

if (is.null(issf_model)) {
  model_method <- "movement_only_clogit"
  fallback_data <- choice_data %>%
    filter(complete.cases(across(all_of(c("case_", "stratum_id", "elephant_id", base_terms)))))
  log("10", "Falling back to movement-only conditional logistic model", level = "WARN")
  issf_model <- tryCatch(
    fit_clogit_model(fallback_data, character(0)),
    error = function(e) {
      log("10", "Movement-only fallback failed: %s", e$message, level = "ERROR")
      NULL
    }
  )
  model_data <- fallback_data
  scaled_predictors <- character(0)
}

if (is.null(issf_model)) {
  run_summary <- list(
    step = "10_step_selection_amt",
    status = "failed",
    reason = "Conditional logistic model did not converge",
    start_time = format(step_start, "%Y-%m-%dT%H:%M:%S%z"),
    end_time = format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z")
  )
  write_json(run_summary, file.path(step_dir, "run_summary.json"), auto_unbox = TRUE, pretty = TRUE)
  capture_session_info(step_dir)
  quit(save = "no", status = 1)
}

log("10", "iSSF fitted successfully using method: %s", model_method)

# ---- Extract coefficients ----
coeff_matrix <- tryCatch(
  coef(summary(issf_model)),
  error = function(e) {
    log("10", "Could not extract coefficients: %s", e$message, level = "WARN")
    NULL
  }
)

coeffs_df <- NULL
if (!is.null(coeff_matrix)) {
  coeffs_df <- as.data.frame(coeff_matrix)
  coeffs_df$predictor <- rownames(coeffs_df)
  rownames(coeffs_df) <- NULL

  rename_map <- c("coef" = "estimate", "se(coef)" = "Std. Error", "robust se" = "Std. Error")
  for (old_name in names(rename_map)) {
    if (old_name %in% names(coeffs_df) && !rename_map[[old_name]] %in% names(coeffs_df)) {
      names(coeffs_df)[names(coeffs_df) == old_name] <- rename_map[[old_name]]
    }
  }
  if ("z" %in% names(coeffs_df) && !"z value" %in% names(coeffs_df)) {
    names(coeffs_df)[names(coeffs_df) == "z"] <- "z value"
  }

  coeffs_df <- coeffs_df %>%
    mutate(
      HR = round(exp(estimate), 3),
      HR_lower = round(exp(estimate - 1.96 * `Std. Error`), 3),
      HR_upper = round(exp(estimate + 1.96 * `Std. Error`), 3)
    )

  write_csv_safe(coeffs_df, file.path(step_dir, "issf_coefficients.csv"))

  for (i in seq_len(nrow(coeffs_df))) {
    p_col <- if ("Pr(>|z|)" %in% names(coeffs_df)) "Pr(>|z|)" else NA_character_
    p_value <- if (!is.na(p_col)) coeffs_df[[p_col]][i] else NA_real_
    log(
      "10",
      "  %s: HR=%.3f (95%% CI: %.3f-%.3f), p=%s",
      coeffs_df$predictor[i],
      coeffs_df$HR[i],
      coeffs_df$HR_lower[i],
      coeffs_df$HR_upper[i],
      if (is.finite(p_value)) sprintf("%.4f", p_value) else "NA"
    )
  }
}

write_rds_safe(issf_model, file.path(step_dir, "issf_model.rds"))

# ---- Figures ----
p1 <- ggplot(observed_steps_df, aes(x = sl_)) +
  geom_histogram(bins = 50, fill = "#4C72B0", color = "white", na.rm = TRUE) +
  facet_wrap(~elephant_id, scales = "free_y") +
  labs(x = "Observed step length (m)", y = "Count", title = "Observed Step Distributions for iSSF") +
  theme_minimal(base_size = 7) +
  theme(panel.grid.minor = element_blank(), strip.background = element_rect(fill = "grey90"))

if (!is.null(coeffs_df) && nrow(coeffs_df) > 0) {
  coeff_plot_df <- coeffs_df %>%
    mutate(predictor = reorder(predictor, estimate))

  p2 <- ggplot(coeff_plot_df, aes(x = estimate, y = predictor)) +
    geom_vline(xintercept = 0, linetype = "dashed", color = "grey50") +
    geom_errorbar(
      aes(xmin = estimate - 1.96 * `Std. Error`, xmax = estimate + 1.96 * `Std. Error`),
      width = 0.3,
      orientation = "y",
      color = "#DD8452"
    ) +
    geom_point(size = 2, color = "#DD8452") +
    labs(x = "Coefficient", y = "", title = "iSSF Selection Coefficients") +
    theme_minimal(base_size = 7) +
    theme(panel.grid.minor = element_blank(), axis.text.y = element_text(size = 6))
} else {
  p2 <- ggplot() +
    labs(title = "No coefficients available") +
    theme_minimal(base_size = 7)
}

fig_combined <- p1 / p2 + plot_layout(ncol = 1, heights = c(1, 1))
ggsave(
  file.path(step_dir, "figures", "issf_figures.png"),
  fig_combined,
  width = config$output$figure_width_1_5col,
  height = 6,
  dpi = config$output$figure_dpi,
  bg = "white"
)

# ---- Run summary ----
run_summary <- list(
  step = "10_step_selection_amt",
  start_time = format(step_start, "%Y-%m-%dT%H:%M:%S%z"),
  end_time = format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z"),
  method = model_method,
  n_elephants = nrow(counts_df),
  n_observed_steps = sum(counts_df$n_observed_steps),
  n_choice_rows = nrow(model_data),
  n_random_steps = n_random,
  covariates_used = length(scaled_predictors) > 0,
  predictors = if (!is.null(coeffs_df)) coeffs_df$predictor else character(0),
  selected_environmental_predictors = scaled_predictors,
  elephant_counts = counts_df,
  coefficients = if (!is.null(coeffs_df)) coeffs_df else list()
)
write_json(run_summary, file.path(step_dir, "run_summary.json"), auto_unbox = TRUE, pretty = TRUE)

capture_session_info(step_dir)

step_end <- Sys.time()
log("10", "Completed: step_selection_amt (%.1f sec)", as.numeric(difftime(step_end, step_start, units = "secs")))
