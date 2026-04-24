# ============================================================================
# Script: 04_workflows/20_quarto_report.R
# Purpose: Render manuscript and supplementary material from analysis outputs.
#          Primary renderer: Quarto CLI (if available).
#          Fallback renderer: rmarkdown (always available, no install required).
#          Quarto-format YAML is converted to rmarkdown-compatible YAML on-the-fly.
# Inputs:  04_outputs/r/runs/<run_id>/ (all workflow outputs)
#          05_reports_quarto/manuscript.qmd
#          05_reports_quarto/supplementary.qmd
#          00_governance/config.yml
# Outputs: 05_reports_quarto/_output/manuscript.html
#          05_reports_quarto/_output/supplementary.html
#          04_outputs/r/runs/<run_id>/20_quarto_report/run_summary.json
# Dependencies: rmarkdown (base fallback), knitr, yaml, jsonlite
# ============================================================================

suppressPackageStartupMessages({
  library(yaml)
  library(jsonlite)
  library(rmarkdown)
})

source("00_governance/functions_io.R")

config <- load_config()

args    <- commandArgs(trailingOnly = TRUE)
run_dir <- if (length(args) >= 1 && nchar(args[1]) > 0) args[1] else NULL
log     <- if (length(args) >= 2 && args[2] != "") {
  create_logger_simple(args[2])
} else {
  create_logger_simple("04_outputs/r/runs/temp/pipeline_log.jsonl")
}

if (is.null(run_dir)) {
  latest_run <- list.files("04_outputs/r/runs", pattern = "^run_", full.names = TRUE)
  if (length(latest_run) > 0) {
    run_dir <- latest_run[length(latest_run)]
  } else {
    stop("No run directory found.")
  }
}

step_dir <- file.path(run_dir, "20_quarto_report")
dir.create(step_dir,                              recursive = TRUE, showWarnings = FALSE)
dir.create("05_reports_quarto/_output",           recursive = TRUE, showWarnings = FALSE)
step_start <- Sys.time()
log("20", "Starting: quarto_report")

# Set env vars so R chunks inside the templates can find their data
Sys.setenv(RUN_ID  = basename(run_dir))
Sys.setenv(RUN_DIR = normalizePath(run_dir))

# ---- Detect Quarto ----
quarto_available <- tryCatch(
  system("quarto --version", ignore.stdout = TRUE, ignore.stderr = TRUE) == 0,
  error   = function(e) FALSE,
  warning = function(w) FALSE
)
log("20", "Quarto CLI available: %s", quarto_available)

# ============================================================================
# Helper: convert a .qmd file to a temporary .Rmd for rmarkdown rendering.
#
# Quarto differences handled:
#   format: html: ...           → output: html_document: ...
#   format: pdf: ...            → output: pdf_document: ...
#   number-sections             → number_sections   (hyphen → underscore)
#   toc-depth / toc-float       → toc_depth / toc_float
#   fig-width / fig-height      → fig_width / fig_height
#   code-fold / code-tools      → dropped (not supported in rmarkdown)
#   crossref: / execute: blocks → dropped
# ============================================================================
qmd_to_rmd <- function(qmd_path) {
  lines <- readLines(qmd_path, warn = FALSE)

  # Locate YAML front matter (between first and second "---")
  yaml_end <- which(lines == "---")
  if (length(yaml_end) < 2) return(NULL)   # malformed — can't convert
  yaml_lines <- lines[2:(yaml_end[2] - 1)]
  body_lines <- lines[(yaml_end[2] + 1):length(lines)]

  # Parse YAML
  yml <- tryCatch(
    yaml::yaml.load(paste(yaml_lines, collapse = "\n")),
    error = function(e) NULL
  )
  if (is.null(yml)) return(NULL)

  # --- Convert format: → output: ---
  if (!is.null(yml$format)) {
    fmt <- yml$format

    # Quarto uses hyphenated keys; rmarkdown uses underscored keys
    normalise_keys <- function(x) {
      if (is.list(x)) {
        names(x) <- gsub("-", "_", names(x))
        lapply(x, normalise_keys)
      } else {
        x
      }
    }

    rmd_output <- list()
    if (!is.null(fmt$html))  rmd_output$html_document  <- normalise_keys(fmt$html)
    if (!is.null(fmt$pdf))   rmd_output$pdf_document   <- normalise_keys(fmt$pdf)
    if (!is.null(fmt$docx))  rmd_output$word_document  <- normalise_keys(fmt$docx)
    # If none of the above, fall back to html_document
    if (length(rmd_output) == 0) rmd_output$html_document <- list(toc = TRUE)

    yml$output <- rmd_output
    yml$format <- NULL
  }

  # Drop Quarto-only top-level keys
  drop_keys <- c("execute", "crossref", "jupyter", "filters", "knitr")
  yml[drop_keys] <- NULL

  # Ensure date is a string (not an R expression) — rmarkdown handles backtick expr
  if (is.null(yml$date)) yml$date <- format(Sys.Date(), "%Y-%m-%d")

  # Serialise back to YAML
  new_yaml <- yaml::as.yaml(yml)

  # Reassemble .Rmd content
  rmd_lines <- c("---", strsplit(new_yaml, "\n")[[1]], "---", "", body_lines)

  # Write to a temp file alongside the original
  tmp_path <- sub("\\.qmd$", "_rmd_tmp.Rmd", qmd_path)
  writeLines(rmd_lines, tmp_path)
  tmp_path
}

# ---- Render one document (Quarto → rmarkdown fallback) ----
render_doc <- function(qmd_path, output_dir, label) {
  if (!file.exists(qmd_path)) {
    log("20", "  %s not found: %s", label, qmd_path, level = "WARN")
    return(list(source = qmd_path, status = "skipped", reason = "file not found"))
  }

  if (quarto_available) {
    log("20", "  Rendering %s with Quarto...", label)
    exit_code <- tryCatch(
      system(sprintf('quarto render "%s" --to html --output-dir "%s"', qmd_path, output_dir),
             ignore.stdout = FALSE, ignore.stderr = FALSE),
      error = function(e) -1L
    )
    if (exit_code == 0) {
      log("20", "  %s rendered successfully (Quarto)", label)
      return(list(source = qmd_path, status = "success", renderer = "quarto"))
    }
    log("20", "  Quarto failed (exit %d) — falling back to rmarkdown", exit_code, level = "WARN")
  }

  # --- rmarkdown fallback ---
  log("20", "  Rendering %s with rmarkdown...", label)
  tmp_rmd <- qmd_to_rmd(qmd_path)
  if (is.null(tmp_rmd)) {
    log("20", "  YAML conversion failed for %s — skipping", label, level = "WARN")
    return(list(source = qmd_path, status = "failed", reason = "YAML conversion error"))
  }

  on.exit(unlink(tmp_rmd), add = TRUE)

  out_file <- file.path(
    normalizePath(output_dir),
    paste0(tools::file_path_sans_ext(basename(qmd_path)), ".html")
  )

  result <- tryCatch({
    rmarkdown::render(
      input       = tmp_rmd,
      output_file = out_file,
      envir       = new.env(parent = globalenv()),
      quiet       = TRUE
    )
    log("20", "  %s rendered successfully (rmarkdown) → %s", label, out_file)
    list(source = qmd_path, status = "success", renderer = "rmarkdown",
         output = out_file)
  }, error = function(e) {
    log("20", "  rmarkdown render failed for %s: %s", label, conditionMessage(e), level = "WARN")
    list(source = qmd_path, status = "failed", reason = conditionMessage(e),
         renderer = "rmarkdown")
  })

  result
}

# ---- Render both documents ----
output_dir <- normalizePath("05_reports_quarto/_output", mustWork = FALSE)
dir.create(output_dir, recursive = TRUE, showWarnings = FALSE)

render_results <- list(
  manuscript    = render_doc("05_reports_quarto/manuscript.qmd",    output_dir, "manuscript"),
  supplementary = render_doc("05_reports_quarto/supplementary.qmd", output_dir, "supplementary")
)

# ---- Run summary ----
n_success <- sum(sapply(render_results, function(r) r$status == "success"))

run_summary <- list(
  step              = "20_quarto_report",
  start_time        = format(step_start, "%Y-%m-%dT%H:%M:%S%z"),
  end_time          = format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z"),
  quarto_available  = quarto_available,
  renderer_used     = if (quarto_available) "quarto" else "rmarkdown",
  n_rendered        = n_success,
  output_dir        = output_dir,
  run_id            = basename(run_dir),
  render_results    = render_results
)
write_json(run_summary, file.path(step_dir, "run_summary.json"),
           auto_unbox = TRUE, pretty = TRUE)

capture_session_info(step_dir)

step_end <- Sys.time()
log("20", "Completed: quarto_report — %d/2 documents rendered (%.1f sec)",
    n_success,
    as.numeric(difftime(step_end, step_start, units = "secs")))
