# ============================================================================
# Script: 04_workflows/05_behavioral_states_hmm.R
# Purpose: Fit Hidden Markov Model to movement metrics (step length + turning angle),
#          classify each fix into behavioral states (Resting, Foraging, Traveling)
# Inputs:  04_outputs/r/runs/<run_id>/04_movement_metrics/movement_metrics.csv
#          00_governance/config.yml
# Outputs: 04_outputs/r/runs/<run_id>/05_behavioral_states_hmm/hmm_model.rds
#          04_outputs/r/runs/<run_id>/05_behavioral_states_hmm/state_assignments.csv
#          04_outputs/r/runs/<run_id>/05_behavioral_states_hmm/hmm_diagnostics.png
#          04_outputs/r/runs/<run_id>/05_behavioral_states_hmm/run_summary.json
# Dependencies: momentuHMM, dplyr, ggplot2, yaml, 00_governance/functions_io.R
# Key assumptions: Step lengths follow gamma; turning angles follow von Mises
#                  3-state model is biologically justified for elephants
# Notes: momentuHMM is the PRIMARY engine (supports covariates on transition probabilities).
# Status: CRITICAL — Phase 1
# ============================================================================

suppressPackageStartupMessages({
  library(dplyr)
  library(ggplot2)
  library(tidyr)
  library(momentuHMM)
  library(yaml)
  library(jsonlite)
  library(patchwork)
})

source("00_governance/functions_io.R")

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
  step_dir <- file.path(run_dir, "05_behavioral_states_hmm")
  input_csv <- file.path(run_dir, "04_movement_metrics", "movement_metrics.csv")
} else {
  run_id <- format(Sys.time(), "run_%Y%m%d_%H%M%S")
  step_dir <- file.path("04_outputs/r/runs", run_id, "05_behavioral_states_hmm")
  latest_run <- list.files("04_outputs/r/runs", pattern = "^run_", full.names = TRUE)
  if (length(latest_run) > 0) {
    latest_run <- latest_run[length(latest_run)]
    input_csv <- file.path(latest_run, "04_movement_metrics", "movement_metrics.csv")
  } else {
    stop("No run directory found. Run step 04 first.")
  }
}

dir.create(step_dir, recursive = TRUE, showWarnings = FALSE)
dir.create(file.path(step_dir, "figures"), recursive = TRUE, showWarnings = FALSE)
step_start <- Sys.time()
log("05", "Starting: behavioral_states_hmm")

# ---- Load movement metrics ----
if (!file.exists(input_csv)) stop(sprintf("Movement metrics not found: %s", input_csv))
metrics <- read.csv(input_csv, stringsAsFactors = FALSE)

n_elephants <- length(unique(metrics$elephant_id))
log("05", "Loaded movement metrics: %d steps, %d elephants", nrow(metrics), n_elephants)

# ---- Check minimum fixes ----
min_fixes <- params$min_fixes_for_hmm
elephant_counts <- table(metrics$elephant_id)
eligible <- elephant_counts[elephant_counts >= min_fixes]
log("05", "Elephants with >= %d fixes: %d of %d", min_fixes, length(eligible), n_elephants)

if (length(eligible) == 0) {
  log("05", "No elephants meet minimum fix threshold (%d) — skipping HMM", min_fixes, level = "WARN")
  run_summary <- list(
    step = "05_behavioral_states_hmm",
    status = "skipped",
    reason = sprintf("No elephants with >= %d fixes", min_fixes),
    start_time = format(step_start, "%Y-%m-%dT%H:%M:%S%z"),
    end_time = format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z")
  )
  write_json(run_summary, file.path(step_dir, "run_summary.json"), auto_unbox = TRUE, pretty = TRUE)
  capture_session_info(step_dir)
  quit(save = "no", status = 0)
}

# ---- Prepare data for momentuHMM ----
hmm_tracking <- metrics %>%
  filter(elephant_id %in% names(eligible)) %>%
  arrange(elephant_id, timestamp) %>%
  mutate(ID = elephant_id)

hmm_data <- momentuHMM::prepData(
  data = hmm_tracking,
  type = "UTM",
  coordNames = c("x", "y")
)

n_hmm_steps <- sum(!is.na(hmm_data$step) & !is.na(hmm_data$angle))
log("05", "HMM input: %d steps after removing NA", n_hmm_steps)

# ---- Fit HMM ----
set.seed(if (!is.null(config$project$seed)) config$project$seed else 42)
n_states <- params$n_behavioral_states
state_names <- params$state_names

fast_fallback_threshold <- params$hmm_fast_fallback_threshold_steps
if (is.null(fast_fallback_threshold) || !is.numeric(fast_fallback_threshold)) {
  fast_fallback_threshold <- 120000L
}

fast_fallback_env <- tolower(Sys.getenv("ELEPHANT_HMM_FAST", unset = ""))
force_fast_fallback <- fast_fallback_env %in% c("1", "true", "yes") ||
  n_hmm_steps > fast_fallback_threshold

# For large datasets, subsample for HMM parameter estimation then decode all.
# momentuHMM scales as O(N x S^2); a moderate per-animal cap keeps fitting
# tractable while retaining a representative sample across individuals.
max_hmm_steps_per_animal <- params$hmm_fit_steps_per_animal
if (is.null(max_hmm_steps_per_animal) || !is.numeric(max_hmm_steps_per_animal)) {
  max_hmm_steps_per_animal <- 2000L
}
n_animals <- length(unique(hmm_data$ID))
max_hmm_steps <- max_hmm_steps_per_animal * n_animals

if (n_hmm_steps > max_hmm_steps) {
  log(
    "05",
    "Subsampling HMM fit to at most %d steps per elephant (%d total max)",
    max_hmm_steps_per_animal,
    max_hmm_steps
  )

  valid_rows <- which(!is.na(hmm_data$step) & !is.na(hmm_data$angle))
  valid_data <- hmm_data[valid_rows, , drop = FALSE]

  sample_idx <- unlist(lapply(split(seq_len(nrow(valid_data)), valid_data$ID), function(idx) {
    if (length(idx) <= max_hmm_steps_per_animal) {
      return(valid_rows[idx])
    }
    keep_local <- unique(round(seq(1, length(idx), length.out = max_hmm_steps_per_animal)))
    valid_rows[idx[keep_local]]
  }), use.names = FALSE)

  sample_idx <- sort(unique(sample_idx))
  log("05", "Subsampling %d → %d steps for HMM fitting (decoding applied to all)", n_hmm_steps, length(sample_idx))
  hmm_data_fit <- hmm_data[sample_idx, , drop = FALSE]
} else {
  hmm_data_fit <- hmm_data
}

# ---- Try HMM (on subsample if needed) ----
if (force_fast_fallback) {
  log(
    "05",
    "Input is large (%d steps) — using fast clustering fallback instead of full HMM",
    n_hmm_steps,
    level = "WARN"
  )
}

step_means  <- as.numeric(quantile(hmm_data_fit$step,
                probs = seq(0.1, 0.9, length.out = n_states), na.rm = TRUE))
step_sds    <- rep(stats::sd(hmm_data_fit$step, na.rm = TRUE) / 2, n_states)
angle_concs <- c(5, 1, 0.1)

hmm_model <- if (force_fast_fallback) {
  NULL
} else {
  log("05", "Fitting %d-state HMM on %d steps (gamma step, vonmises angle)",
      n_states, nrow(hmm_data_fit))
  tryCatch({
    momentuHMM::fitHMM(
      data        = hmm_data_fit,
      nbStates    = n_states,
      dist        = list(step = "gamma", angle = "vm"),
      Par0        = list(step = c(step_means, step_sds), angle = angle_concs),
      stateNames  = state_names,
      retryFits   = 1,
      control     = list(trace = 0, maxit = 300)
    )
  }, error = function(e) {
    log("05", "HMM fitting failed: %s", e$message, level = "ERROR")
    NULL
  })
}

force_kmeans <- is.null(hmm_model)

# Helper: build transition matrix from a state sequence
build_trans_mat <- function(states, n_states, state_names) {
  tc <- matrix(0L, n_states, n_states, dimnames = list(state_names, state_names))
  for (id in unique(names(states))) {
    s <- states[names(states) == id]
    if (length(s) < 2) next
    tc <- tc + table(factor(head(s,-1), seq_len(n_states)),
                     factor(tail(s,-1), seq_len(n_states)))
  }
  tm <- prop.table(tc, 1); tm[is.na(tm)] <- 0; tm
}

# ---- State assignment ----
if (!force_kmeans) {
  aic_value    <- AIC(hmm_model)
  model_method <- "momentuHMM"
  log("05", "HMM converged. AIC: %.1f", aic_value)

  if (identical(hmm_data_fit, hmm_data)) {
    # Full data — decode with Viterbi directly
    decoded       <- momentuHMM::viterbi(hmm_model)
    decoded_state <- if (is.data.frame(decoded)) decoded$state else decoded

    state_assignments <- as.data.frame(hmm_model$data) %>%
      transmute(elephant_id = ID, id = ID, timestamp, x, y, step, angle,
                state = decoded_state, state_name = state_names[state])

    trans_mat <- as.matrix(hmm_model$mle$gamma)

  } else {
    # Subsampled fit — use HMM step-length means to initialise k-means on ALL data
    log("05", "Applying HMM-derived centres to all %d steps via k-means", n_hmm_steps)
    hmm_step_means <- sort(hmm_model$mle$step[seq_len(n_states)])

    state_assignments <- as.data.frame(hmm_data) %>%
      filter(!is.na(step), !is.na(angle)) %>%
      transmute(elephant_id = ID, id = ID, timestamp, x, y, step, angle)

    km_feat <- scale(data.frame(log_step = log1p(state_assignments$step),
                                abs_angle = abs(state_assignments$angle)))
    sc_ctr <- attr(km_feat, "scaled:center")
    sc_scl <- attr(km_feat, "scaled:scale")
    init_centres <- matrix(
      c((log1p(hmm_step_means) - sc_ctr[1]) / sc_scl[1], rep(0, n_states)),
      nrow = n_states
    )
    km <- tryCatch(
      stats::kmeans(km_feat, centers = init_centres, nstart = 1, iter.max = 200),
      error = function(e) stats::kmeans(km_feat, centers = n_states, nstart = 20, iter.max = 100)
    )
    cluster_order <- order(tapply(state_assignments$step, km$cluster, mean, na.rm = TRUE))
    state_assignments$state      <- match(km$cluster, cluster_order)
    state_assignments$state_name <- state_names[state_assignments$state]

    named_states <- setNames(state_assignments$state, state_assignments$id)
    trans_mat    <- build_trans_mat(named_states, n_states, state_names)
  }

} else {
  # ---- k-means-only fallback (HMM failed) ----
  log("05", "Using k-means fallback for state assignment", level = "WARN")
  aic_value    <- NA_real_
  model_method <- "kmeans_fallback"

  state_assignments <- metrics %>%
    filter(elephant_id %in% names(eligible),
           !is.na(step_length_), !is.na(turning_angle_)) %>%
    transmute(elephant_id, id = elephant_id, timestamp, x, y,
              step = step_length_, angle = turning_angle_)

  km_feat <- scale(data.frame(log_step = log1p(state_assignments$step),
                               abs_angle = abs(state_assignments$angle)))
  km <- stats::kmeans(km_feat, centers = n_states, nstart = 20, iter.max = 100)
  cluster_order <- order(tapply(state_assignments$step, km$cluster, mean, na.rm = TRUE))
  state_assignments$state      <- match(km$cluster, cluster_order)
  state_assignments$state_name <- state_names[state_assignments$state]

  named_states <- setNames(state_assignments$state, state_assignments$id)
  trans_mat    <- build_trans_mat(named_states, n_states, state_names)

  hmm_model <- list(method = "kmeans_fallback", centers = km$centers,
                    transition_matrix = trans_mat)
}

# ---- State proportions ----
state_props <- state_assignments %>%
  group_by(id, state_name) %>%
  summarise(n = n(), .groups = "drop") %>%
  group_by(id) %>%
  mutate(prop = round(n / sum(n), 3)) %>%
  ungroup()

log("05", "State proportions:")
for (i in seq_len(nrow(state_props))) {
  log("05", "  %s / %s: %.1f%% (%d fixes)",
      state_props$id[i], state_props$state_name[i],
      state_props$prop[i] * 100, state_props$n[i])
}

# ---- Write outputs ----
write_rds_safe(hmm_model, file.path(step_dir, "hmm_model.rds"))
write_csv_safe(state_assignments, file.path(step_dir, "state_assignments.csv"))
write_csv_safe(state_props, file.path(step_dir, "state_proportions.csv"))

# ---- Diagnostic figures ----
if (is.null(rownames(trans_mat))) rownames(trans_mat) <- state_names
if (is.null(colnames(trans_mat))) colnames(trans_mat) <- state_names
trans_long <- expand.grid(
  from = rownames(trans_mat),
  to = colnames(trans_mat),
  stringsAsFactors = FALSE
)
trans_long$probability <- as.vector(trans_mat)

p1 <- ggplot(trans_long, aes(x = to, y = from, fill = probability)) +
  geom_tile() +
  geom_text(aes(label = round(probability, 3)), size = 2.5) +
  scale_fill_viridis_c(option = "D", limits = c(0, 1)) +
  labs(x = "To", y = "From", title = "State Transition Matrix") +
  theme_minimal(base_size = 7) +
  theme(panel.grid = element_blank())

p2 <- ggplot(state_props, aes(x = id, y = prop, fill = state_name)) +
  geom_col(position = "stack") +
  scale_fill_manual(values = c("Resting" = "#4C72B0", "Foraging" = "#55A868", "Traveling" = "#DD8452")) +
  labs(x = "Elephant", y = "Proportion", fill = "State", title = "Behavioral State Proportions") +
  theme_minimal(base_size = 7) +
  theme(panel.grid = element_blank())

p3 <- ggplot(state_assignments, aes(x = factor(state), y = step, fill = state_name)) +
  geom_boxplot() +
  facet_wrap(~id, scales = "free_y") +
  scale_fill_manual(values = c("Resting" = "#4C72B0", "Foraging" = "#55A868", "Traveling" = "#DD8452")) +
  labs(x = "State", y = "Step length (m)", title = "Step Length by State") +
  theme_minimal(base_size = 7) +
  theme(panel.grid.minor = element_blank(), strip.background = element_rect(fill = "grey90"))

fig_combined <- (p1 | p2) / p3 + plot_layout(ncol = 1, heights = c(1, 1.5))
ggsave(file.path(step_dir, "figures", "hmm_diagnostics.png"), fig_combined,
       width = 7, height = 8, dpi = config$output$figure_dpi)

# ---- Run summary ----
run_summary <- list(
  step = "05_behavioral_states_hmm",
  start_time = format(step_start, "%Y-%m-%dT%H:%M:%S%z"),
  end_time = format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z"),
  method = model_method,
  n_states = n_states,
  state_names = state_names,
  state_proportions = state_props,
  transition_matrix = as.list(as.data.frame(trans_mat)),
  convergence = identical(model_method, "momentuHMM"),
  AIC = aic_value,
  n_steps_fitted = n_hmm_steps,
  n_elephants = length(unique(state_assignments$id))
)
write_json(run_summary, file.path(step_dir, "run_summary.json"), auto_unbox = TRUE, pretty = TRUE)

capture_session_info(step_dir)

step_end <- Sys.time()
log("05", "Completed: behavioral_states_hmm (%.1f sec)",
    as.numeric(difftime(step_end, step_start, units = "secs")))
