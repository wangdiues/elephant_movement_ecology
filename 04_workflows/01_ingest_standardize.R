# ============================================================================
# Script: 04_workflows/01_ingest_standardize.R
# Purpose: Import raw collar CSVs, validate coordinates, standardize datetimes,
#          enforce bounding box, remove invalid fixes, write clean sf object + CSV
# Inputs:  02_data/raw_data/raw_movement_data/collaring_data/Elephant_MEDATA/{GMC_*.csv}
#          00_governance/config.yml
# Outputs: 04_outputs/r/runs/<run_id>/01_ingest_standardize/clean_track.rds (sf, WGS84)
#          04_outputs/r/runs/<run_id>/01_ingest_standardize/clean_track.csv
#          04_outputs/r/runs/<run_id>/01_ingest_standardize/qc_removals.csv
#          04_outputs/r/runs/<run_id>/01_ingest_standardize/run_summary.json
# Dependencies: sf, dplyr, lubridate, yaml, data.table, 00_governance/functions_io.R,
#               00_governance/functions_qc.R
# Schema: TagId, Timestamp, latitude, longitude, altitude, speed, battery,
#         temperature, movement, accelerometer  (plus ignored columns)
# Status: CRITICAL — Phase 1
# ============================================================================

suppressPackageStartupMessages({
  library(sf)
  library(dplyr)
  library(lubridate)
  library(data.table)
  library(yaml)
  library(jsonlite)
})

source("00_governance/functions_io.R")
source("00_governance/functions_qc.R")

config <- load_config()
params <- config$analysis
bbox   <- config$study_area

set.seed(config$project$seed)

# ---- Arguments for standalone or pipeline use ----
args    <- commandArgs(trailingOnly = TRUE)
run_dir <- if (length(args) >= 1 && nchar(args[1]) > 0) args[1] else NULL
log     <- if (length(args) >= 2 && nchar(args[2]) > 0) {
  create_logger_simple(args[2])
} else {
  create_logger_simple("04_outputs/r/runs/temp/pipeline_log.jsonl")
}

step_dir <- if (!is.null(run_dir)) {
  file.path(run_dir, "01_ingest_standardize")
} else {
  file.path("04_outputs/r/runs",
            format(Sys.time(), "run_%Y%m%d_%H%M%S"),
            "01_ingest_standardize")
}
dir.create(step_dir, recursive = TRUE, showWarnings = FALSE)
step_start <- Sys.time()
log("01", "Starting: ingest_standardize")

# ---- Discover raw collar CSVs ----
collar_dir     <- config$paths$collaring_data_dir
collar_pattern <- config$paths$collar_pattern
if (is.null(collar_pattern) || !nchar(collar_pattern)) collar_pattern <- "GMC_*.csv"

csv_files <- Sys.glob(file.path(collar_dir, collar_pattern))
if (length(csv_files) == 0L) {
  stop(sprintf("[01] No collar CSVs matching '%s' in: %s", collar_pattern, collar_dir))
}
log("01", "Found %d collar CSV(s) in: %s", length(csv_files), collar_dir)

# ---- Load and bind ----
all_raw <- vector("list", length(csv_files))

for (i in seq_along(csv_files)) {
  csv_path <- csv_files[i]
  eid      <- tools::file_path_sans_ext(basename(csv_path))

  raw <- tryCatch(
    data.table::fread(csv_path, stringsAsFactors = FALSE,
                      na.strings = c("na", "N/A", "NA", "")),
    error = function(e) {
      log("01", "Failed to read %s: %s", csv_path, e$message, level = "WARN")
      return(NULL)
    }
  )
  if (is.null(raw) || nrow(raw) == 0L) next

  df <- data.frame(
    elephant_id   = eid,
    tag_id        = as.character(raw[["TagId"]]),
    timestamp_raw = as.character(raw[["Timestamp"]]),
    latitude      = suppressWarnings(as.numeric(raw[["latitude"]])),
    longitude     = suppressWarnings(as.numeric(raw[["longitude"]])),
    altitude      = suppressWarnings(as.numeric(raw[["altitude"]])),
    speed_raw     = suppressWarnings(as.numeric(raw[["speed"]])),
    battery       = suppressWarnings(as.numeric(raw[["battery"]])),
    temperature   = suppressWarnings(as.numeric(raw[["temperature"]])),
    movement      = as.character(raw[["movement"]]),
    accelerometer = as.character(raw[["accelerometer"]]),
    stringsAsFactors = FALSE
  )

  log("01", "Loaded %s: %d rows", eid, nrow(df))
  all_raw[[i]] <- df
}

combined   <- dplyr::bind_rows(all_raw)
original_n <- nrow(combined)

if (original_n == 0L) {
  stop("[01] No rows loaded from any collar CSV — cannot continue.")
}
log("01", "Combined raw data: %d rows across %d elephants", original_n,
    length(unique(combined$elephant_id)))

# ---- Validate coordinates ----
coord_result <- validate_coordinates(
  combined,
  lat_col           = "latitude",
  lon_col           = "longitude",
  bbox              = bbox,
  invalid_threshold = params$invalid_coord_threshold
)
clean         <- coord_result$data
coord_report  <- coord_result$report
log("01", "After coordinate QC: removed %d invalid + %d OOB, %d remaining",
    coord_report$n_removed_invalid, coord_report$n_removed_oob, coord_report$n_final)

# ---- Parse timestamps ----
suffix_strip <- config$data$timestamp_suffix_to_strip
if (is.null(suffix_strip)) suffix_strip <- " UTC"

ts_string <- gsub(paste0(suffix_strip, "$"), "", clean$timestamp_raw)
ts_parsed <- suppressWarnings(
  lubridate::parse_date_time(ts_string, orders = "Ymd HMS", tz = "UTC")
)
na_ts <- sum(is.na(ts_parsed))
if (na_ts > 0L) {
  log("01", "%d timestamps could not be parsed — removing", na_ts, level = "WARN")
}

clean$datetime_utc <- ts_parsed
clean <- clean[!is.na(clean$datetime_utc), ]

# ---- Speed validation ----
speed_result <- validate_speed_haversine(
  clean,
  lat_col       = "latitude",
  lon_col       = "longitude",
  datetime_col  = "datetime_utc",
  id_col        = "elephant_id",
  max_speed_kmh = params$speed_threshold_kmh
)
clean            <- speed_result$data
speed_violations <- speed_result$report$n_violations
log("01", "Speed QC: removed %d violations (>%.0f km/h), %d remaining",
    speed_violations, params$speed_threshold_kmh, speed_result$report$n_final)

# ---- Duplicate timestamp removal ----
dup_result <- check_duplicate_timestamps(clean,
                                          datetime_col = "datetime_utc",
                                          id_col       = "elephant_id")
clean      <- dup_result$data

# ---- Sort ----
clean <- clean[order(clean$elephant_id, clean$datetime_utc), ]

# Add timestamp alias so downstream scripts can use either column name
clean$timestamp <- clean$datetime_utc

# ---- Create sf object ----
clean_sf <- sf::st_as_sf(
  clean,
  coords = c("longitude", "latitude"),
  crs    = 4326L,
  remove = FALSE
)

# ---- Per-elephant summary ----
per_elephant <- clean %>%
  dplyr::group_by(elephant_id) %>%
  dplyr::summarise(
    n_fixes            = dplyr::n(),
    date_min           = min(datetime_utc),
    date_max           = max(datetime_utc),
    date_range_days    = as.numeric(difftime(max(datetime_utc), min(datetime_utc), units = "days")),
    .groups            = "drop"
  )

final_n        <- nrow(clean_sf)
retention_rate <- if (original_n > 0) round(final_n / original_n * 100, 1) else 0
log("01", "Final clean track: %d fixes (%.1f%% retention)", final_n, retention_rate)

# ---- Write outputs ----
write_rds_safe(clean_sf, file.path(step_dir, "clean_track.rds"))

clean_csv <- clean_sf %>%
  dplyr::mutate(lon = sf::st_coordinates(.)[, 1],
                lat = sf::st_coordinates(.)[, 2]) %>%
  dplyr::select(elephant_id, tag_id, timestamp, timestamp_raw, datetime_utc,
                 lon, lat, altitude, speed_raw, battery, temperature,
                 movement, accelerometer) %>%
  sf::st_drop_geometry()
write_csv_safe(clean_csv, file.path(step_dir, "clean_track.csv"))
write_csv_safe(per_elephant, file.path(step_dir, "per_elephant_summary.csv"))

run_summary <- list(
  step            = "01_ingest_standardize",
  start_time      = format(step_start, "%Y-%m-%dT%H:%M:%S"),
  end_time        = format(Sys.time(), "%Y-%m-%dT%H:%M:%S"),
  n_csv_files     = length(csv_files),
  n_input_fixes   = original_n,
  n_removed_invalid_coords = coord_report$n_removed_invalid,
  n_removed_oob            = coord_report$n_removed_oob,
  n_removed_speed          = speed_violations,
  n_removed_dup_timestamps = dup_result$n_removed,
  n_unparseable_timestamps = na_ts,
  n_clean_fixes   = final_n,
  retention_rate_pct = retention_rate,
  per_elephant    = as.list(per_elephant)
)
jsonlite::write_json(run_summary, file.path(step_dir, "run_summary.json"),
                     auto_unbox = TRUE, pretty = TRUE)

capture_session_info(step_dir)
step_end <- Sys.time()
log("01", "Completed: ingest_standardize (%.1f sec)",
    as.numeric(difftime(step_end, step_start, units = "secs")))
