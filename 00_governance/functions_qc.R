# =============================================================================
# Script:  00_governance/functions_qc.R
# Purpose: GPS data quality-control utilities for the Bhutan Elephant Movement
#          Ecology R pipeline — coordinate validation, haversine speed
#          checking, temporal gap detection, and duplicate timestamp removal.
# Outputs: (utility module — no direct file output; called by pipeline scripts)
#
# USAGE:
#   source("00_governance/functions_qc.R")
#   coord_result <- validate_coordinates(df, bbox = config$study_area)
#   speed_result <- validate_speed_haversine(df)
# =============================================================================

suppressPackageStartupMessages({
  library(dplyr)
  library(lubridate)
})

# =============================================================================
# Coordinate validation
# =============================================================================

#' Validate and clean GPS coordinates.
#'
#' Removes records with: (1) NA latitude or longitude; (2) near-zero
#' coordinates (|\code{lat}| < \code{invalid_threshold} AND
#' |\code{lon}| < \code{invalid_threshold}), which are sentinel values
#' produced by failed GPS fixes; (3) coordinates outside the supplied
#' bounding box (if \code{bbox} is non-NULL).
#'
#' @param df                 A data frame containing GPS records.
#' @param lat_col            Character — name of the latitude column.
#'   Defaults to \code{"latitude"}.
#' @param lon_col            Character — name of the longitude column.
#'   Defaults to \code{"longitude"}.
#' @param bbox               Named list with elements \code{xmin}, \code{xmax},
#'   \code{ymin}, \code{ymax} (WGS84 decimal degrees).  Use
#'   \code{config$study_area}.  Set to \code{NULL} to skip out-of-bounds
#'   filtering.
#' @param invalid_threshold  Numeric — absolute threshold for (0, 0) detection.
#'   Defaults to \code{0.001}.
#' @return Named list:
#'   \describe{
#'     \item{data}{Cleaned data frame.}
#'     \item{report}{List with fields \code{n_original},
#'       \code{n_removed_invalid} (NA + near-zero),
#'       \code{n_removed_oob} (out of bounds), \code{n_final}.}
#'   }
validate_coordinates <- function(df,
                                 lat_col            = "latitude",
                                 lon_col            = "longitude",
                                 bbox               = NULL,
                                 invalid_threshold  = 0.001) {
  n_original <- nrow(df)

  # --- Step 1: remove NA coordinates -----------------------------------------
  na_mask <- is.na(df[[lat_col]]) | is.na(df[[lon_col]])
  df_clean <- df[!na_mask, , drop = FALSE]
  n_removed_na <- sum(na_mask)

  # --- Step 2: remove near-zero (failed fix) coordinates --------------------
  zero_mask <- (abs(df_clean[[lat_col]]) < invalid_threshold) &
               (abs(df_clean[[lon_col]]) < invalid_threshold)
  df_clean <- df_clean[!zero_mask, , drop = FALSE]
  n_removed_zero <- sum(zero_mask)

  n_removed_invalid <- n_removed_na + n_removed_zero

  # --- Step 3: remove out-of-bounds coordinates ------------------------------
  n_removed_oob <- 0L
  if (!is.null(bbox)) {
    oob_mask <- df_clean[[lon_col]] < bbox$xmin |
                df_clean[[lon_col]] > bbox$xmax |
                df_clean[[lat_col]] < bbox$ymin |
                df_clean[[lat_col]] > bbox$ymax
    df_clean <- df_clean[!oob_mask, , drop = FALSE]
    n_removed_oob <- sum(oob_mask)
  }

  n_final <- nrow(df_clean)

  if (n_removed_invalid > 0 || n_removed_oob > 0) {
    message(sprintf(
      "[functions_qc.R] validate_coordinates: removed %d invalid + %d out-of-bounds = %d total (from %d).",
      n_removed_invalid, n_removed_oob, n_removed_invalid + n_removed_oob, n_original
    ))
  }

  return(list(
    data   = df_clean,
    report = list(
      n_original       = n_original,
      n_removed_invalid = n_removed_invalid,
      n_removed_oob    = n_removed_oob,
      n_final          = n_final
    )
  ))
}

# =============================================================================
# Haversine speed validation
# =============================================================================

#' Remove GPS fixes that imply biologically implausible travel speeds.
#'
#' For each individual (grouped by \code{id_col}), fixes are sorted by time,
#' consecutive haversine distances are computed, and any fix that would
#' require travel at > \code{max_speed_kmh} to reach from the previous fix
#' is removed.  The vectorised implementation avoids row-wise loops for
#' performance on large datasets.
#'
#' Haversine formula used (R = 6371 km):
#' \deqn{d = 2R \cdot \arcsin\!\left(\sqrt{\sin^2\!\tfrac{\Delta\phi}{2}
#'   + \cos\phi_1 \cos\phi_2 \sin^2\!\tfrac{\Delta\lambda}{2}}\right)}
#'
#' @param df            A data frame of GPS records, one row per fix.
#' @param lat_col       Character — latitude column name.
#'   Defaults to \code{"latitude"}.
#' @param lon_col       Character — longitude column name.
#'   Defaults to \code{"longitude"}.
#' @param datetime_col  Character — POSIXct datetime column name (UTC).
#'   Defaults to \code{"datetime_utc"}.
#' @param id_col        Character — individual identifier column name.
#'   Defaults to \code{"id"}.
#' @param max_speed_kmh Numeric — maximum biologically plausible speed (km/h).
#'   Defaults to \code{15.0}.
#' @return Named list:
#'   \describe{
#'     \item{data}{Cleaned data frame with speed violations removed.}
#'     \item{report}{List with fields \code{n_original}, \code{n_violations},
#'       \code{n_final}.}
#'   }
validate_speed_haversine <- function(df,
                                     lat_col       = "latitude",
                                     lon_col       = "longitude",
                                     datetime_col  = "datetime_utc",
                                     id_col        = "id",
                                     max_speed_kmh = 15.0) {
  n_original <- nrow(df)

  # Sort by individual and time
  df <- df[order(df[[id_col]], df[[datetime_col]]), , drop = FALSE]

  # Vectorised haversine distance computation per individual
  .haversine_km <- function(lat1, lon1, lat2, lon2) {
    R    <- 6371.0  # Earth radius in km
    dlat <- (lat2 - lat1) * pi / 180
    dlon <- (lon2 - lon1) * pi / 180
    a    <- sin(dlat / 2)^2 +
            cos(lat1 * pi / 180) * cos(lat2 * pi / 180) * sin(dlon / 2)^2
    2 * R * asin(pmin(1, sqrt(a)))  # pmin guards against floating-point > 1
  }

  ids        <- df[[id_col]]
  lats       <- df[[lat_col]]
  lons       <- df[[lon_col]]
  times      <- df[[datetime_col]]
  n          <- nrow(df)
  violation  <- logical(n)   # FALSE by default (first fix of each individual never violates)

  # Indices where the individual changes (start of each individual's track)
  same_id <- c(FALSE, ids[-1] == ids[-n])

  if (any(same_id)) {
    dist_km  <- .haversine_km(lats[!same_id & seq_along(same_id) > 1 |
                                   # vectorise: lag indices
                                   FALSE],    # placeholder; compute below
                              lons[1], lats[1], lons[1])
    # Re-implement fully vectorised using lag
    idx      <- which(same_id)   # indices where previous row is same individual
    dist_km  <- .haversine_km(lats[idx - 1], lons[idx - 1],
                               lats[idx],     lons[idx])
    dt_hours <- as.numeric(difftime(times[idx], times[idx - 1], units = "hours"))
    # Avoid division by zero for exact duplicate times
    dt_hours[dt_hours <= 0] <- NA_real_
    speed_kmh <- dist_km / dt_hours
    violation[idx] <- !is.na(speed_kmh) & speed_kmh > max_speed_kmh
  }

  n_violations <- sum(violation)
  df_clean     <- df[!violation, , drop = FALSE]
  n_final      <- nrow(df_clean)

  if (n_violations > 0) {
    message(sprintf(
      "[functions_qc.R] validate_speed_haversine: removed %d speed violation(s) > %.1f km/h (from %d).",
      n_violations, max_speed_kmh, n_original
    ))
  }

  return(list(
    data   = df_clean,
    report = list(
      n_original   = n_original,
      n_violations = n_violations,
      n_final      = n_final
    )
  ))
}

# =============================================================================
# Temporal gap detection
# =============================================================================

#' Identify temporal gaps between consecutive GPS fixes.
#'
#' For each individual, computes the time difference between consecutive fixes
#' (sorted by time) and returns all intervals where the gap exceeds
#' \code{max_gap_hours}.
#'
#' @param df                  A data frame of GPS records.
#' @param datetime_col        Character — POSIXct datetime column name.
#'   Defaults to \code{"datetime_utc"}.
#' @param id_col              Character — individual identifier column.
#'   Defaults to \code{"id"}.
#' @param expected_interval_min Numeric — nominal fix interval in minutes
#'   (used only for informational messages).  Defaults to 10.
#' @param max_gap_hours       Numeric — gaps longer than this (hours) are
#'   flagged and returned.  Defaults to 48.
#' @return Data frame with columns \code{id_col}, \code{datetime_start},
#'   \code{datetime_end}, \code{gap_hours}, and \code{n_expected_missing}
#'   (estimated number of missed fixes given \code{expected_interval_min}).
check_temporal_gaps <- function(df,
                                datetime_col        = "datetime_utc",
                                id_col              = "id",
                                expected_interval_min = 10,
                                max_gap_hours       = 48) {
  df_sorted <- df[order(df[[id_col]], df[[datetime_col]]), , drop = FALSE]

  ids   <- df_sorted[[id_col]]
  times <- df_sorted[[datetime_col]]
  n     <- nrow(df_sorted)

  same_id  <- c(FALSE, ids[-1] == ids[-n])
  idx      <- which(same_id)

  if (length(idx) == 0L) {
    return(data.frame(
      id             = character(0),
      datetime_start = as.POSIXct(character(0)),
      datetime_end   = as.POSIXct(character(0)),
      gap_hours      = numeric(0),
      n_expected_missing = integer(0),
      stringsAsFactors = FALSE
    ))
  }

  gap_hours <- as.numeric(difftime(times[idx], times[idx - 1], units = "hours"))
  big_gap   <- gap_hours > max_gap_hours
  idx_big   <- idx[big_gap]

  if (length(idx_big) == 0L) {
    message("[functions_qc.R] check_temporal_gaps: no gaps exceed threshold.")
    return(data.frame(
      id             = character(0),
      datetime_start = as.POSIXct(character(0)),
      datetime_end   = as.POSIXct(character(0)),
      gap_hours      = numeric(0),
      n_expected_missing = integer(0),
      stringsAsFactors = FALSE
    ))
  }

  n_expected <- floor(gap_hours[big_gap] * 60 / expected_interval_min) - 1L

  gaps_df <- data.frame(
    id                 = ids[idx_big],
    datetime_start     = times[idx_big - 1],
    datetime_end       = times[idx_big],
    gap_hours          = gap_hours[big_gap],
    n_expected_missing = pmax(0L, n_expected),
    stringsAsFactors   = FALSE
  )

  colnames(gaps_df)[1] <- id_col

  message(sprintf(
    "[functions_qc.R] check_temporal_gaps: found %d gap(s) > %.0f hours across all individuals.",
    nrow(gaps_df), max_gap_hours
  ))

  return(gaps_df)
}

# =============================================================================
# Duplicate timestamp removal
# =============================================================================

#' Identify and remove duplicate timestamp / individual combinations.
#'
#' A duplicate is defined as two or more rows sharing the same value in both
#' \code{datetime_col} and \code{id_col}.  Among duplicates, the first
#' occurrence is retained (matching the behaviour of \code{dplyr::distinct()}).
#'
#' @param df           A data frame of GPS records.
#' @param datetime_col Character — datetime column name.
#'   Defaults to \code{"datetime_utc"}.
#' @param id_col       Character — individual identifier column.
#'   Defaults to \code{"id"}.
#' @return Named list:
#'   \describe{
#'     \item{data}{De-duplicated data frame.}
#'     \item{n_removed}{Integer — number of duplicate rows removed.}
#'   }
check_duplicate_timestamps <- function(df,
                                       datetime_col = "datetime_utc",
                                       id_col       = "id") {
  n_original <- nrow(df)

  # Build a key from the two columns and find duplicated entries
  key        <- paste(df[[id_col]], df[[datetime_col]], sep = "|")
  dup_mask   <- duplicated(key)
  df_clean   <- df[!dup_mask, , drop = FALSE]
  n_removed  <- sum(dup_mask)

  if (n_removed > 0) {
    message(sprintf(
      "[functions_qc.R] check_duplicate_timestamps: removed %d duplicate timestamp row(s) (from %d).",
      n_removed, n_original
    ))
  } else {
    message("[functions_qc.R] check_duplicate_timestamps: no duplicates found.")
  }

  return(list(
    data      = df_clean,
    n_removed = n_removed
  ))
}

# =============================================================================
# QC report assembly
# =============================================================================

#' Assemble a unified QC summary from all per-check reports.
#'
#' Combines the output lists from \code{validate_coordinates()},
#' \code{validate_speed_haversine()}, \code{check_temporal_gaps()}, and
#' \code{check_duplicate_timestamps()} into a single flat list suitable for
#' serialisation to JSON via \code{write_run_summary()}.
#'
#' @param coord_report Named list — the \code{$report} element from
#'   \code{validate_coordinates()}.
#' @param speed_report Named list — the \code{$report} element from
#'   \code{validate_speed_haversine()}.
#' @param gap_report   Data frame — returned by \code{check_temporal_gaps()}.
#' @param dup_report   Named list — returned by
#'   \code{check_duplicate_timestamps()}.
#' @return Named list with all QC metrics merged for JSON output.
qc_report_summary <- function(coord_report, speed_report, gap_report, dup_report) {
  list(
    # Coordinate validation
    n_original              = coord_report$n_original,
    n_removed_invalid_coord = coord_report$n_removed_invalid,
    n_removed_oob           = coord_report$n_removed_oob,
    n_after_coord_qc        = coord_report$n_final,

    # Speed validation
    n_speed_violations      = speed_report$n_violations,
    n_after_speed_qc        = speed_report$n_final,

    # Temporal gaps
    n_temporal_gaps         = nrow(gap_report),
    gap_details             = if (nrow(gap_report) > 0) {
      lapply(seq_len(nrow(gap_report)), function(i) {
        list(
          id         = gap_report[i, 1],
          start      = format(gap_report$datetime_start[i], "%Y-%m-%dT%H:%M:%S"),
          end        = format(gap_report$datetime_end[i],   "%Y-%m-%dT%H:%M:%S"),
          gap_hours  = round(gap_report$gap_hours[i], 2)
        )
      })
    } else {
      list()
    },

    # Duplicate timestamps
    n_duplicate_timestamps  = dup_report$n_removed,
    n_final_clean           = speed_report$n_final - dup_report$n_removed,

    # Metadata
    qc_timestamp            = format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z")
  )
}

# =============================================================================
# Aliases used by 04_workflows/ scripts (alternate naming conventions)
# =============================================================================

#' Alias: detect_temporal_gaps() → check_temporal_gaps()
detect_temporal_gaps <- function(...) check_temporal_gaps(...)

#' Alias: detect_duplicate_timestamps() → check_duplicate_timestamps()
detect_duplicate_timestamps <- function(...) check_duplicate_timestamps(...)

#' Vectorised haversine distance (km) between consecutive points.
#'
#' @param lat1,lon1,lat2,lon2 Numeric vectors (decimal degrees, WGS84).
#' @return Numeric vector of distances in km.
haversine_dist <- function(lat1, lon1, lat2, lon2) {
  R    <- 6371.0
  dlat <- (lat2 - lat1) * pi / 180
  dlon <- (lon2 - lon1) * pi / 180
  a    <- sin(dlat / 2)^2 + cos(lat1 * pi / 180) * cos(lat2 * pi / 180) * sin(dlon / 2)^2
  2 * R * asin(pmin(1, sqrt(a)))
}

#' Detect spatial outliers using Mahalanobis distance.
#'
#' Flags points whose Mahalanobis distance from the centroid exceeds
#' \code{threshold} (chi-squared 99.9th percentile by default).
#'
#' @param df      Data frame with lat/lon columns.
#' @param lat_col Character — latitude column name (default "latitude").
#' @param lon_col Character — longitude column name (default "longitude").
#' @param threshold Numeric — chi-squared threshold (2 df). Default 13.82
#'   (0.001 tail probability).
#' @return Named list: data (cleaned), n_removed, outlier_idx.
detect_spatial_outliers <- function(df,
                                    lat_col   = "latitude",
                                    lon_col   = "longitude",
                                    threshold = 13.82) {
  n_original <- nrow(df)
  coords     <- cbind(df[[lon_col]], df[[lat_col]])

  # Robust centroid and covariance
  mu    <- colMeans(coords, na.rm = TRUE)
  S     <- tryCatch(cov(coords), error = function(e) diag(2))
  S_inv <- tryCatch(solve(S),    error = function(e) diag(2))

  # Mahalanobis distance
  d2 <- tryCatch({
    mahalanobis(coords, center = mu, cov = S)
  }, error = function(e) rep(0, nrow(coords)))

  outlier_mask <- d2 > threshold & !is.na(d2)
  n_removed    <- sum(outlier_mask)

  if (n_removed > 0) {
    message(sprintf(
      "[functions_qc.R] detect_spatial_outliers: removed %d outlier(s) (Mahalanobis > %.2f).",
      n_removed, threshold
    ))
  }

  list(
    data        = df[!outlier_mask, , drop = FALSE],
    n_removed   = n_removed,
    outlier_idx = which(outlier_mask)
  )
}
