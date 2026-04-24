# =============================================================================
# Script:  00_governance/packages.R
# Purpose: Install missing R packages, verify minimum versions, and capture
#          a full package-version manifest to CSV for reproducibility.
# Outputs: 04_outputs/r/reports/r_package_versions.csv
#
# USAGE (standalone):
#   Rscript 00_governance/packages.R
#
# USAGE (from pipeline):
#   source("00_governance/packages.R"); main()
# =============================================================================

# Required packages with minimum version strings (named character vector).
# Version strings follow the MAJOR.MINOR.PATCH convention used by
# utils::compareVersion().  A value of NA_character_ means any version is
# acceptable.
REQUIRED_PACKAGES <- c(
  yaml         = "2.3.7",
  sf           = "1.0.14",
  terra        = "1.7.46",
  dplyr        = "1.1.4",
  tidyr        = "1.3.0",
  lubridate    = "1.9.3",
  ggplot2      = "3.4.4",
  patchwork    = "1.1.3",
  tmap         = "3.3.4",
  ctmm         = "1.2.0",
  amt          = "0.2.1",
  momentuHMM   = "1.5.5",
  adehabitatHR = "0.4.21",
  adehabitatLT = "0.3.27",
  move2        = "0.2.7",
  survival     = "3.5.7",
  broom        = "1.0.5",
  glmmTMB      = "1.1.8",
  gdistance    = "1.6.4",
  spatstat     = "3.0.6",
  dtw          = "1.23.1",
  arrow        = "14.0.0",
  jsonlite     = "1.8.8",
  digest       = "0.6.33",
  data.table   = "1.14.10",
  readr        = "2.1.4",
  stringr      = "1.5.1",
  forcats      = "1.0.0",
  scales       = "1.3.0",
  viridis      = "0.6.4",
  cowplot      = "1.1.2",
  ggforce      = "0.4.1",
  lme4         = "1.1.35",
  MuMIn        = "1.47.5",
  MASS         = "7.3.60",
  mgcv         = "1.9.0"
)

# Packages distributed via Bioconductor (not CRAN).
# Currently none required, but listed for future use.
BIOC_PACKAGES <- character(0)

# Default CRAN mirror used for all install.packages() calls
CRAN_MIRROR <- "https://cloud.r-project.org"

# =============================================================================
# install_if_missing
# =============================================================================

#' Install packages that are not yet available in the current R library.
#'
#' Iterates over \code{REQUIRED_PACKAGES}, attempts
#' \code{install.packages()} for any package that cannot be loaded with
#' \code{requireNamespace()}.  Bioconductor packages listed in
#' \code{BIOC_PACKAGES} are installed via \code{BiocManager::install()}.
#'
#' @param pkgs Named character vector of package names to minimum versions.
#'   Defaults to the module-level \code{REQUIRED_PACKAGES}.
#' @param bioc_pkgs Character vector of Bioconductor package names.
#'   Defaults to the module-level \code{BIOC_PACKAGES}.
#' @param repos CRAN mirror URL.
#' @return Invisible named logical vector: TRUE = available after call,
#'   FALSE = installation failed.
install_if_missing <- function(pkgs = REQUIRED_PACKAGES,
                               bioc_pkgs = BIOC_PACKAGES,
                               repos = CRAN_MIRROR) {
  results <- setNames(logical(length(pkgs)), names(pkgs))

  for (pkg in names(pkgs)) {
    if (requireNamespace(pkg, quietly = TRUE)) {
      results[[pkg]] <- TRUE
      next
    }

    message(sprintf("[packages.R] Installing missing package: %s", pkg))

    # Attempt CRAN install
    ok <- tryCatch({
      install.packages(pkg, repos = repos, dependencies = TRUE, quiet = TRUE)
      requireNamespace(pkg, quietly = TRUE)
    }, error = function(e) {
      message(sprintf("[packages.R] ERROR installing %s: %s", pkg, conditionMessage(e)))
      FALSE
    }, warning = function(w) {
      message(sprintf("[packages.R] WARNING installing %s: %s", pkg, conditionMessage(w)))
      requireNamespace(pkg, quietly = TRUE)
    })

    results[[pkg]] <- ok
  }

  # Bioconductor packages
  if (length(bioc_pkgs) > 0) {
    if (!requireNamespace("BiocManager", quietly = TRUE)) {
      install.packages("BiocManager", repos = repos, quiet = TRUE)
    }
    for (pkg in bioc_pkgs) {
      if (!requireNamespace(pkg, quietly = TRUE)) {
        message(sprintf("[packages.R] Installing Bioconductor package: %s", pkg))
        tryCatch(
          BiocManager::install(pkg, ask = FALSE, update = FALSE),
          error = function(e) message(sprintf("[packages.R] ERROR: %s", conditionMessage(e)))
        )
      }
    }
  }

  n_failed <- sum(!results)
  if (n_failed > 0) {
    warning(sprintf(
      "[packages.R] %d package(s) could not be installed: %s",
      n_failed,
      paste(names(results)[!results], collapse = ", ")
    ))
  } else {
    message("[packages.R] All required packages are available.")
  }

  return(invisible(results))
}

# =============================================================================
# check_versions
# =============================================================================

#' Compare installed package versions against required minimums.
#'
#' Uses \code{utils::compareVersion()} to determine whether each installed
#' version satisfies the minimum specified in \code{pkgs}.  Emits a
#' \code{warning()} for each package below its minimum; does not stop
#' execution.
#'
#' @param pkgs Named character vector of package names to minimum versions.
#' @return Invisible data frame with columns: package, installed_version,
#'   required_version, ok (logical).
check_versions <- function(pkgs = REQUIRED_PACKAGES) {
  rows <- vector("list", length(pkgs))

  for (i in seq_along(pkgs)) {
    pkg     <- names(pkgs)[i]
    req_ver <- pkgs[[i]]

    if (!requireNamespace(pkg, quietly = TRUE)) {
      inst_ver <- NA_character_
      ok       <- FALSE
    } else {
      inst_ver <- as.character(utils::packageVersion(pkg))
      if (is.na(req_ver)) {
        ok <- TRUE
      } else {
        ok <- utils::compareVersion(inst_ver, req_ver) >= 0
      }
    }

    if (!ok) {
      warning(sprintf(
        "[packages.R] %s: installed %s is below required %s",
        pkg,
        if (is.na(inst_ver)) "NOT INSTALLED" else inst_ver,
        if (is.na(req_ver)) "any" else req_ver
      ))
    }

    rows[[i]] <- data.frame(
      package           = pkg,
      installed_version = if (is.na(inst_ver)) "NOT_INSTALLED" else inst_ver,
      required_version  = if (is.na(req_ver)) "any" else req_ver,
      ok                = ok,
      stringsAsFactors  = FALSE
    )
  }

  result <- do.call(rbind, rows)

  n_fail <- sum(!result$ok)
  if (n_fail == 0) {
    message("[packages.R] Version check passed: all packages meet minimum versions.")
  } else {
    message(sprintf(
      "[packages.R] Version check: %d package(s) below minimum version.", n_fail
    ))
  }

  return(invisible(result))
}

# =============================================================================
# capture_versions
# =============================================================================

#' Write a CSV manifest of installed package versions.
#'
#' Columns written: \code{package}, \code{installed_version},
#' \code{required_version}, \code{source} (CRAN or Bioconductor, inferred
#' from the package's \code{Repository} DESCRIPTION field).
#'
#' @param pkgs Named character vector of package names to minimum versions.
#' @param bioc_pkgs Character vector of Bioconductor package names.
#' @param out_dir Directory to write \code{r_package_versions.csv}.
#' @return Invisible path to the written CSV.
capture_versions <- function(pkgs     = REQUIRED_PACKAGES,
                             bioc_pkgs = BIOC_PACKAGES,
                             out_dir  = file.path("04_outputs", "r", "reports")) {
  dir.create(out_dir, recursive = TRUE, showWarnings = FALSE)

  all_pkg_names <- union(names(pkgs), bioc_pkgs)
  rows <- vector("list", length(all_pkg_names))

  for (i in seq_along(all_pkg_names)) {
    pkg <- all_pkg_names[[i]]

    if (!requireNamespace(pkg, quietly = TRUE)) {
      inst_ver <- "NOT_INSTALLED"
      src      <- NA_character_
    } else {
      inst_ver <- as.character(utils::packageVersion(pkg))

      # Infer installation source from DESCRIPTION Repository field
      desc_repo <- tryCatch(
        utils::packageDescription(pkg, fields = "Repository"),
        error = function(e) NA_character_
      )
      src <- if (pkg %in% bioc_pkgs) {
        "Bioconductor"
      } else if (identical(desc_repo, "CRAN")) {
        "CRAN"
      } else if (!is.na(desc_repo) && nchar(desc_repo) > 0) {
        desc_repo
      } else {
        "unknown"
      }
    }

    req_ver <- if (pkg %in% names(pkgs)) {
      v <- pkgs[[pkg]]
      if (is.na(v)) "any" else v
    } else {
      NA_character_
    }

    rows[[i]] <- data.frame(
      package           = pkg,
      installed_version = inst_ver,
      required_version  = req_ver,
      source            = src,
      stringsAsFactors  = FALSE
    )
  }

  out_df  <- do.call(rbind, rows)
  out_path <- file.path(out_dir, "r_package_versions.csv")
  write.csv(out_df, out_path, row.names = FALSE)

  message(sprintf("[packages.R] Package version manifest written: %s", out_path))
  return(invisible(out_path))
}

# =============================================================================
# main
# =============================================================================

#' Run the full package management workflow.
#'
#' Calls \code{install_if_missing()}, \code{check_versions()}, and
#' \code{capture_versions()} in sequence.  Intended to be called once at
#' the start of the pipeline or interactively before first use.
#'
#' @param pkgs Named character vector passed to sub-functions.
#' @param bioc_pkgs Character vector of Bioconductor packages.
#' @param out_dir Directory for the version CSV.
#' @return Invisible NULL.
main <- function(pkgs     = REQUIRED_PACKAGES,
                 bioc_pkgs = BIOC_PACKAGES,
                 out_dir  = file.path("04_outputs", "r", "reports")) {
  message("=== packages.R: starting package management ===")

  install_if_missing(pkgs = pkgs, bioc_pkgs = bioc_pkgs)
  check_versions(pkgs = pkgs)
  capture_versions(pkgs = pkgs, bioc_pkgs = bioc_pkgs, out_dir = out_dir)

  message("=== packages.R: complete ===")
  return(invisible(NULL))
}

# =============================================================================
# Entry point
# Run main() when the script is executed directly via Rscript.
# Does NOT run when sourced() from another script (sys.nframe() > 0).
# =============================================================================
if (sys.nframe() == 0L) {
  main()
}
