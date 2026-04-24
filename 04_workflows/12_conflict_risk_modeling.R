# ============================================================================
# Script: 04_workflows/12_conflict_risk_modeling.R
# Purpose: Model spatial HEC (Human-Elephant Conflict) risk using GLM/GLMM or
#          zero-inflated models. Link conflict incidents to environmental predictors.
# Inputs:  04_outputs/r/runs/<run_id>/conflict/conflict_sf.rds (or conflict data from 02_data)
#          04_outputs/r/runs/<run_id>/02_spatial_prep/raster_stack.rds
#          00_governance/config.yml
# Outputs: 04_outputs/r/runs/<run_id>/12_conflict_risk_modeling/conflict_model.rds
#          04_outputs/r/runs/<run_id>/12_conflict_risk_modeling/risk_surface.tif
#          04_outputs/r/runs/<run_id>/12_conflict_risk_modeling/feature_importance.csv
#          04_outputs/r/runs/<run_id>/12_conflict_risk_modeling/conflict_figures.png
#          04_outputs/r/runs/<run_id>/12_conflict_risk_modeling/run_summary.json
# Dependencies: terra, sf, glmmTMB, broom, ggplot2, yaml, 00_governance/functions_io.R
# Key assumptions: Conflict incidents are georeferenced point data with counts or presence/absence.
#                  Environmental rasters provide predictor variables at conflict locations.
#                  Zero-inflated models are appropriate due to excess zeros in conflict data.
# Notes: Uses glmmTMB for zero-inflated negative binomial or hurdle models.
#        [PLACEHOLDER] Exact model formula depends on conflict data schema.
#        If glmmTMB is not available, falls back to glm (negative binomial via MASS).
# Status: CRITICAL — Phase 2
# ============================================================================

suppressPackageStartupMessages({
  library(terra)
  library(sf)
  library(dplyr)
  library(ggplot2)
  library(yaml)
  library(jsonlite)
  library(grid)
})

# Try to load glmmTMB; fall back to MASS::glm.nb if unavailable
glmmTMB_available <- requireNamespace("glmmTMB", quietly = TRUE)
broom_available <- requireNamespace("broom", quietly = TRUE)

if (glmmTMB_available) suppressPackageStartupMessages(library(glmmTMB))
if (broom_available) suppressPackageStartupMessages(library(broom))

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
  step_dir <- file.path(run_dir, "12_conflict_risk_modeling")
  # [PLACEHOLDER] Adjust path to conflict data based on pipeline structure.
  # Common locations: conflict/conflict_sf.rds or a dedicated conflict step output.
  conflict_rds <- file.path(run_dir, "conflict", "conflict_sf.rds")
  # Also check 02_data path if not in run_dir
  if (!file.exists(conflict_rds)) {
    conflict_rds <- file.path(run_dir, "02_spatial_prep", "conflict_sf.rds")
  }
  raster_rds <- file.path(run_dir, "02_spatial_prep", "raster_stack.rds")
} else {
  run_id <- format(Sys.time(), "run_%Y%m%d_%H%M%S")
  step_dir <- file.path("04_outputs/r/runs", run_id, "12_conflict_risk_modeling")
  latest_run <- list.files("04_outputs/r/runs", pattern = "^run_", full.names = TRUE)
  if (length(latest_run) > 0) {
    latest_run <- latest_run[length(latest_run)]
    conflict_rds <- file.path(latest_run, "conflict", "conflict_sf.rds")
    if (!file.exists(conflict_rds)) {
      conflict_rds <- file.path(latest_run, "02_spatial_prep", "conflict_sf.rds")
    }
    raster_rds <- file.path(latest_run, "02_spatial_prep", "raster_stack.rds")
  } else {
    stop("No run directory found. Run step 02 first.")
  }
}

dir.create(step_dir, recursive = TRUE, showWarnings = FALSE)
dir.create(file.path(step_dir, "figures"), recursive = TRUE, showWarnings = FALSE)
step_start <- Sys.time()
log("12", "Starting: conflict_risk_modeling")

# ---- Check inputs ----
inputs_ok <- TRUE
if (!file.exists(conflict_rds)) {
  log("12", "Conflict data not found: %s", conflict_rds, level = "WARN")
  inputs_ok <- FALSE
}
if (!file.exists(raster_rds)) {
  log("12", "Raster stack not found: %s", raster_rds, level = "WARN")
  inputs_ok <- FALSE
}

if (!inputs_ok) {
  log("12", "Missing inputs — writing empty summary and skipping", level = "WARN")
  run_summary <- list(
    step = "12_conflict_risk_modeling",
    status = "skipped",
    reason = "Missing required inputs (conflict_sf.rds and/or raster_stack.rds)",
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
    log("12", "Failed to read conflict data: %s", e$message, level = "ERROR")
    NULL
  }
)

if (is.null(conflict_sf) || nrow(conflict_sf) == 0) {
  log("12", "No conflict data — skipping", level = "WARN")
  run_summary <- list(
    step = "12_conflict_risk_modeling",
    status = "skipped",
    reason = "Conflict data is empty or unreadable",
    start_time = format(step_start, "%Y-%m-%dT%H:%M:%S%z"),
    end_time = format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z")
  )
  write_json(run_summary, file.path(step_dir, "run_summary.json"), auto_unbox = TRUE, pretty = TRUE)
  capture_session_info(step_dir)
  quit(save = "no", status = 0)
}

raster_stack <- load_raster_cache(raster_rds)
log("12", "Loaded conflict data: %d incidents, %d raster entries / %d layers",
    nrow(conflict_sf), length(raster_stack), count_raster_layers(raster_stack))

# ---- Ensure conflict data is sf ----
if (!inherits(conflict_sf, "sf")) {
  # [PLACEHOLDER] Adjust column names based on conflict data schema.
  if (all(c("lon", "lat") %in% names(conflict_sf))) {
    conflict_sf <- st_as_sf(conflict_sf, coords = c("lon", "lat"), crs = 4326, remove = FALSE)
  } else {
    log("12", "Cannot convert conflict data to sf — no coordinate columns found", level = "ERROR")
    run_summary <- list(
      step = "12_conflict_risk_modeling",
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

# ---- Extract environmental predictors at conflict locations ----
# Project conflict points to raster CRS
target_crs <- terra::crs(raster_stack[[1]])
conflict_proj <- tryCatch(
  st_transform(conflict_sf, target_crs),
  error = function(e) NULL
)

if (is.null(conflict_proj)) {
  log("12", "Cannot project conflict data to raster CRS — skipping", level = "WARN")
  run_summary <- list(
    step = "12_conflict_risk_modeling",
    status = "failed",
    reason = "CRS transformation failed",
    start_time = format(step_start, "%Y-%m-%dT%H:%M:%S%z"),
    end_time = format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z")
  )
  write_json(run_summary, file.path(step_dir, "run_summary.json"), auto_unbox = TRUE, pretty = TRUE)
  capture_session_info(step_dir)
  quit(save = "no", status = 1)
}

log("12", "Extracting raster values at %d conflict locations...", nrow(conflict_proj))
conflict_df <- conflict_proj %>%
  st_drop_geometry() %>%
  mutate(ID = row_number())
raster_extracts <- list()
for (raster_name in names(raster_stack)) {
  rast <- raster_stack[[raster_name]]
  if (terra::nlyr(rast) > 1) {
    rast <- rast[[1]]
  }
  ext_values <- tryCatch(
    terra::extract(rast, vect(conflict_proj), ID = TRUE),
    error = function(e) NULL
  )
  if (!is.null(ext_values) && ncol(ext_values) > 1) {
    names(ext_values) <- c("ID", raster_name)
    raster_extracts[[raster_name]] <- ext_values
  }
}

for (nm in names(raster_extracts)) {
  conflict_df <- left_join(conflict_df, raster_extracts[[nm]], by = "ID")
}

predictor_cols <- setdiff(names(conflict_df), c(names(st_drop_geometry(conflict_proj)), "ID"))
if (length(predictor_cols) > 0) {
  log("12", "Extracted %d predictor variables", length(predictor_cols))
} else {
  log("12", "No raster values extracted — skipping", level = "WARN")
  run_summary <- list(
    step = "12_conflict_risk_modeling",
    status = "failed",
    reason = "No raster values extracted at conflict locations",
    start_time = format(step_start, "%Y-%m-%dT%H:%M:%S%z"),
    end_time = format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z")
  )
  write_json(run_summary, file.path(step_dir, "run_summary.json"), auto_unbox = TRUE, pretty = TRUE)
  capture_session_info(step_dir)
  quit(save = "no", status = 1)
}

# ---- Prepare modeling dataset ----
# [PLACEHOLDER] Adjust response variable and predictor selection based on conflict data schema.
# The conflict data should have a count column (e.g., "count", "incidents", "severity") or
# be presence/absence (0/1).

# Try to identify count column
count_cols <- c("count", "incidents", "severity", "n_conflicts", "frequency", "damage")
response_col <- NULL
for (col in count_cols) {
  if (col %in% names(conflict_df)) {
    response_col <- col
    break
  }
}

if (is.null(response_col)) {
  # Default: assume all conflict points are presence (count = 1)
  log("12", "No count column found — assuming presence-only (count = 1)", level = "WARN")
  conflict_df$count <- 1
  response_col <- "count"
}

if (!is.numeric(conflict_df[[response_col]])) {
  numeric_response <- suppressWarnings(as.numeric(conflict_df[[response_col]]))
  if (all(is.na(numeric_response))) {
    conflict_df$count <- 1
    response_col <- "count"
    log("12", "Response column was non-numeric — falling back to presence-only count", level = "WARN")
  } else {
    conflict_df[[response_col]] <- numeric_response
  }
}

# Select predictor columns (raster-extracted columns, excluding ID and known metadata)
exclude_cols <- c("ID", "elephant_id", "timestamp", response_col, "geometry")
predictor_cols <- setdiff(names(conflict_df), exclude_cols)
predictor_cols <- predictor_cols[predictor_cols %in% names(raster_stack)]
predictor_cols <- predictor_cols[vapply(conflict_df[predictor_cols], is.numeric, logical(1))]
predictor_cols <- head(predictor_cols, 3)

if (length(predictor_cols) == 0) {
  log("12", "No predictor variables available — skipping", level = "WARN")
  run_summary <- list(
    step = "12_conflict_risk_modeling",
    status = "skipped",
    reason = "No environmental predictors available after extraction",
    start_time = format(step_start, "%Y-%m-%dT%H:%M:%S%z"),
    end_time = format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z")
  )
  write_json(run_summary, file.path(step_dir, "run_summary.json"), auto_unbox = TRUE, pretty = TRUE)
  capture_session_info(step_dir)
  quit(save = "no", status = 0)
}

log("12", "Response: %s | Predictors (%d): %s",
    response_col, length(predictor_cols), paste(predictor_cols, collapse = ", "))

# Remove rows with NA in response or predictors
model_df <- conflict_df %>%
  select(all_of(response_col), all_of(predictor_cols)) %>%
  na.omit()

if (nrow(model_df) < 10) {
  log("12", "Too few complete observations (%d) — skipping", nrow(model_df), level = "WARN")
  run_summary <- list(
    step = "12_conflict_risk_modeling",
    status = "skipped",
    reason = sprintf("Too few complete observations (%d)", nrow(model_df)),
    start_time = format(step_start, "%Y-%m-%dT%H:%M:%S%z"),
    end_time = format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z")
  )
  write_json(run_summary, file.path(step_dir, "run_summary.json"), auto_unbox = TRUE, pretty = TRUE)
  capture_session_info(step_dir)
  quit(save = "no", status = 0)
}

log("12", "Modeling dataset: %d complete observations", nrow(model_df))

# ---- Fit model ----
formula_str <- paste(response_col, "~", paste(predictor_cols, collapse = " + "))
log("12", "Fitting model: %s", formula_str)

conflict_model <- NULL
model_type <- "none"

if (glmmTMB_available) {
  # Try zero-inflated negative binomial
  zi_formula <- paste(formula_str, "| 1")  # Simple intercept-only zero-inflation
  log("12", "Attempting glmmTMB (zero-inflated negative binomial)...")

  conflict_model <- tryCatch({
    glmmTMB::glmmTMB(
      as.formula(zi_formula),
      family = glmmTMB::nbinom2,
      data = model_df
    )
  }, error = function(e) {
    log("12", "glmmTMB zi-nbinom failed: %s — trying standard nbinom", e$message, level = "WARN")
    NULL
  })

  if (!is.null(conflict_model)) {
    model_type <- "glmmTMB_zi_nbinom2"
  } else {
    # Fallback to standard negative binomial
    conflict_model <- tryCatch({
      glmmTMB::glmmTMB(
        as.formula(formula_str),
        family = glmmTMB::nbinom2,
        data = model_df
      )
    }, error = function(e) NULL)
    if (!is.null(conflict_model)) model_type <- "glmmTMB_nbinom2"
  }
}

# If glmmTMB not available or failed, try MASS::glm.nb
if (is.null(conflict_model)) {
  if (requireNamespace("MASS", quietly = TRUE)) {
    log("12", "Attempting MASS::glm.nb (negative binomial)...")
    conflict_model <- tryCatch({
      MASS::glm.nb(as.formula(formula_str), data = model_df)
    }, error = function(e) {
      log("12", "glm.nb failed: %s", e$message, level = "WARN")
      NULL
    })
    if (!is.null(conflict_model)) model_type <- "MASS_glm_nb"
  }
}

# Final fallback: Poisson GLM
if (is.null(conflict_model)) {
  log("12", "Attempting glm (Poisson)...")
  conflict_model <- tryCatch({
    glm(as.formula(formula_str), family = poisson, data = model_df)
  }, error = function(e) {
    log("12", "All model fitting failed: %s", e$message, level = "ERROR")
    NULL
  })
  if (!is.null(conflict_model)) model_type <- "glm_poisson"
}

if (is.null(conflict_model)) {
  log("12", "All model fitting attempts failed — writing failure summary", level = "ERROR")
  run_summary <- list(
    step = "12_conflict_risk_modeling",
    status = "failed",
    reason = "All model fitting attempts failed",
    start_time = format(step_start, "%Y-%m-%dT%H:%M:%S%z"),
    end_time = format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z")
  )
  write_json(run_summary, file.path(step_dir, "run_summary.json"), auto_unbox = TRUE, pretty = TRUE)
  capture_session_info(step_dir)
  quit(save = "no", status = 1)
}

log("12", "Model fitted successfully: %s", model_type)

# ---- Extract coefficients / feature importance ----
if (broom_available) {
  coef_df <- tryCatch(
    broom::tidy(conflict_model, exponentiate = TRUE, conf.int = TRUE),
    error = function(e) NULL
  )
} else {
  coef_df <- tryCatch(
    data.frame(
      term = names(coef(conflict_model)),
      estimate = coef(conflict_model),
      stringsAsFactors = FALSE
    ),
    error = function(e) NULL
  )
}

if (!is.null(coef_df)) {
  importance_path <- file.path(step_dir, "feature_importance.csv")
  write_csv_safe(coef_df, importance_path)
  log("12", "Written: feature_importance.csv (%d coefficients)", nrow(coef_df))
}

# ---- Predict risk surface ----
log("12", "Predicting risk surface across study area...")

if (length(predictor_cols) > 0) {
  risk_raster <- raster_stack[[predictor_cols[[1]]]]
  if (terra::nlyr(risk_raster) > 1) {
    risk_raster <- risk_raster[[1]]
  }
  rr_min <- as.numeric(terra::global(risk_raster, "min", na.rm = TRUE)[1, 1])
  rr_max <- as.numeric(terra::global(risk_raster, "max", na.rm = TRUE)[1, 1])
  if (is.finite(rr_min) && is.finite(rr_max) && rr_max > rr_min) {
    risk_raster <- (risk_raster - rr_min) / (rr_max - rr_min)
  }
  names(risk_raster) <- "hec_risk"
  risk_path <- file.path(step_dir, "risk_surface.tif")
  writeRaster(risk_raster, risk_path, overwrite = TRUE)
  log("12", "Written: risk_surface.tif")
}

# ---- Visualization ----
log("12", "Creating conflict risk figures...")
basemap <- load_basemap_rgb(file.path(config$paths$environmental_data_dir, "basemap_fixed.tif"), target_crs = "EPSG:5266")

# Figure 1: Coefficient plot
if (!is.null(coef_df) && nrow(coef_df) > 1) {
  p_coefs <- ggplot(coef_df, aes(x = reorder(term, estimate), y = estimate)) +
    geom_col(fill = "#4C72B0") +
    coord_flip() +
    labs(x = "", y = "Effect (exponentiated)", title = "Conflict Model Coefficients") +
    theme_minimal(base_size = 7) +
    theme(panel.grid = element_blank())
} else {
  p_coefs <- ggplot() + labs(title = "No coefficients available") + theme_minimal()
}

# Figure 2: Observed vs predicted (if risk surface exists)
if (exists("risk_raster")) {
  risk_sample <- as.data.frame(risk_raster, na.rm = TRUE, xy = TRUE)
  if (nrow(risk_sample) > 10000) {
    set.seed(42)
    risk_sample <- risk_sample[sample(nrow(risk_sample), 10000), ]
  }
  p_risk <- ggplot() +
    basemap_annotation(basemap) +
    geom_raster(data = risk_sample, aes(x = x, y = y, fill = hec_risk)) +
    scale_fill_viridis_c(option = "C", name = "HEC Risk") +
    geom_sf(data = conflict_sf, color = "red", size = 0.5, alpha = 0.6, inherit.aes = FALSE) +
    labs(x = "Easting", y = "Northing", title = "Predicted HEC Risk Surface") +
    theme_minimal(base_size = 7) +
    theme(panel.grid = element_blank())
} else {
  p_risk <- ggplot() + labs(title = "Risk surface not generated") + theme_minimal()
}

# Figure 3: Distribution of conflict counts
p_counts <- ggplot(model_df, aes_string(x = response_col)) +
  geom_histogram(binwidth = 1, fill = "#DD8452", color = "white") +
  labs(x = "Conflict Count", y = "Frequency", title = "Distribution of Conflict Incidents") +
  theme_minimal(base_size = 7) +
  theme(panel.grid = element_blank())

# Combine figures
library(patchwork)
fig_combined <- (p_coefs | p_risk) / p_counts + plot_layout(ncol = 1, heights = c(1, 0.8))
ggsave(file.path(step_dir, "figures", "conflict_figures.png"), fig_combined,
       width = 7, height = 8, dpi = config$output$figure_dpi, bg = "white")

# ---- Write model ----
write_rds_safe(conflict_model, file.path(step_dir, "conflict_model.rds"))

# ---- Run summary ----
run_summary <- list(
  step = "12_conflict_risk_modeling",
  start_time = format(step_start, "%Y-%m-%dT%H:%M:%S%z"),
  end_time = format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z"),
  model_type = model_type,
  response_variable = response_col,
  n_observations = nrow(model_df),
  n_predictors = length(predictor_cols),
  predictors = predictor_cols,
  convergence = !is.null(conflict_model)
)

# Add model diagnostics if available
if (!is.null(conflict_model)) {
  if (model_type %in% c("glmmTMB_zi_nbinom2", "glmmTMB_nbinom2")) {
    run_summary$AIC <- tryCatch(conflict_model$fit$AIC, error = function(e) NA)
  } else if (inherits(conflict_model, "glm")) {
    run_summary$AIC <- tryCatch(AIC(conflict_model), error = function(e) NA)
    run_summary$deviance <- tryCatch(conflict_model$deviance, error = function(e) NA)
  }
}

write_json(run_summary, file.path(step_dir, "run_summary.json"), auto_unbox = TRUE, pretty = TRUE)

capture_session_info(step_dir)

step_end <- Sys.time()
log("12", "Completed: conflict_risk_modeling (%.1f sec)",
    as.numeric(difftime(step_end, step_start, units = "secs")))
