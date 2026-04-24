# =============================================================================
# Script:  00_governance/functions_spatial.R
# Purpose: Shared spatial utility functions for the Bhutan Elephant Movement
#          Ecology R pipeline — CRS transforms, raster extraction, buffer
#          statistics, distance calculations, and safe data loaders.
# Outputs: (utility module — no direct file output; called by pipeline scripts)
#
# USAGE:
#   source("00_governance/functions_spatial.R")
#   pts_bhutan <- transform_to_bhutan(pts_wgs84)
# =============================================================================

suppressPackageStartupMessages({
  library(sf)
  library(terra)
})

# Canonical EPSG codes used throughout the pipeline
.EPSG_WGS84   <- 4326L
.EPSG_BHUTAN  <- 5266L

# =============================================================================
# CRS transforms
# =============================================================================

#' Reproject an sf object to the Bhutan National Grid (EPSG:5266).
#'
#' Bhutan National Grid is the primary projected CRS for all area and distance
#' computations in this pipeline.  The function logs the input CRS before
#' transforming, using \code{message()} so the transition is traceable in
#' the JSONL run log.
#'
#' @param sf_obj An \code{sf} object in any defined CRS.
#' @return The same \code{sf} object reprojected to EPSG:5266.
#' @seealso \code{transform_to_wgs84()}
transform_to_bhutan <- function(sf_obj) {
  if (is.na(sf::st_crs(sf_obj))) {
    stop("[functions_spatial.R] transform_to_bhutan: input sf object has no CRS set.")
  }
  src_crs <- sf::st_crs(sf_obj)$input
  message(sprintf(
    "[functions_spatial.R] Reprojecting from %s to EPSG:5266 (Bhutan National Grid)",
    src_crs
  ))
  sf::st_transform(sf_obj, .EPSG_BHUTAN)
}

#' Reproject an sf object to WGS84 geographic coordinates (EPSG:4326).
#'
#' Used to return data to the raw GPS coordinate system, e.g. before writing
#' GeoJSON outputs or intersecting with web-sourced layers.
#'
#' @param sf_obj An \code{sf} object in any defined CRS.
#' @return The same \code{sf} object reprojected to EPSG:4326.
#' @seealso \code{transform_to_bhutan()}
transform_to_wgs84 <- function(sf_obj) {
  if (is.na(sf::st_crs(sf_obj))) {
    stop("[functions_spatial.R] transform_to_wgs84: input sf object has no CRS set.")
  }
  sf::st_transform(sf_obj, .EPSG_WGS84)
}

# =============================================================================
# Crop to study area
# =============================================================================

#' Crop a terra SpatRaster or sf object to the study area bounding box.
#'
#' Adds an optional buffer (in metres) around the bounding box before
#' cropping.  For sf objects the buffer is applied via \code{sf::st_buffer()}
#' in the Bhutan National Grid; for rasters it is applied by expanding the
#' terra \code{SpatExtent}.
#'
#' @param rast_or_sf A \code{terra::SpatRaster} or \code{sf} object.
#' @param config     Loaded config list (must contain \code{study_area} bbox
#'   fields: xmin, xmax, ymin, ymax).
#' @param buffer_m   Numeric — buffer in metres added around the bbox before
#'   cropping.  Defaults to 5000 m.
#' @return Object of the same class as \code{rast_or_sf}, cropped.
crop_to_study_area <- function(rast_or_sf, config, buffer_m = 5000) {
  sa <- config$study_area

  # Build study area polygon in WGS84 then project to Bhutan National Grid
  bbox_wgs84 <- sf::st_bbox(
    c(xmin = sa$xmin, xmax = sa$xmax, ymin = sa$ymin, ymax = sa$ymax),
    crs = sf::st_crs(.EPSG_WGS84)
  )
  bbox_sf <- sf::st_as_sfc(bbox_wgs84)
  bbox_sf <- sf::st_sf(geometry = bbox_sf)

  if (inherits(rast_or_sf, "SpatRaster")) {
    # Buffer via degree-approximate expansion for rasters in WGS84,
    # or via projected extent for metric CRSs
    rast_crs_str <- terra::crs(rast_or_sf, describe = TRUE)$code
    if (!is.na(rast_crs_str) && rast_crs_str == as.character(.EPSG_BHUTAN)) {
      bbox_proj  <- sf::st_transform(bbox_sf, .EPSG_BHUTAN)
      bbox_buf   <- sf::st_buffer(bbox_proj, buffer_m)
      crop_vect  <- terra::vect(bbox_buf)
    } else {
      # Approximate degree buffer for geographic CRS (1 deg ~ 111 km)
      deg_buf <- buffer_m / 111000
      ext_buf <- terra::ext(
        sa$xmin - deg_buf, sa$xmax + deg_buf,
        sa$ymin - deg_buf, sa$ymax + deg_buf
      )
      return(terra::crop(rast_or_sf, ext_buf))
    }
    return(terra::crop(rast_or_sf, crop_vect))
  }

  if (inherits(rast_or_sf, "sf")) {
    bbox_proj <- sf::st_transform(bbox_sf, sf::st_crs(rast_or_sf))
    bbox_buf  <- sf::st_buffer(bbox_proj, buffer_m)
    return(sf::st_intersection(rast_or_sf, bbox_buf))
  }

  stop("[functions_spatial.R] crop_to_study_area: input must be SpatRaster or sf object.")
}

# =============================================================================
# Raster extraction at points
# =============================================================================

#' Extract raster values at point locations and attach as a new column.
#'
#' Automatically reprojects \code{pts_sf} to match the raster CRS before
#' extraction, then restores the original CRS before returning.  NA values
#' in the extracted column are logged via \code{message()}.
#'
#' @param pts_sf   An \code{sf} POINT object.
#' @param rast     A single-layer \code{terra::SpatRaster}.
#' @param col_name Character string — name for the new column added to
#'   \code{pts_sf}.
#' @param logger   Optional logging function with signature
#'   \code{function(msg, level, script_name, log_file)}.  When NULL,
#'   \code{message()} is used.
#' @return \code{pts_sf} with a new numeric column \code{col_name}.
extract_raster_at_points <- function(pts_sf, rast, col_name, logger = NULL) {
  .log <- function(msg, lvl = "INFO") {
    if (!is.null(logger)) {
      logger(msg, level = lvl, script_name = "functions_spatial.R")
    } else {
      message(sprintf("[functions_spatial.R] %s", msg))
    }
  }

  if (!inherits(rast, "SpatRaster")) {
    stop("[functions_spatial.R] extract_raster_at_points: rast must be a SpatRaster.")
  }
  if (terra::nlyr(rast) > 1) {
    .log(sprintf(
      "extract_raster_at_points: rast has %d layers; extracting layer 1 only for column '%s'.",
      terra::nlyr(rast), col_name
    ), "WARN")
    rast <- rast[[1]]
  }

  orig_crs <- sf::st_crs(pts_sf)
  rast_crs <- terra::crs(rast, describe = TRUE)$code

  # Reproject points to raster CRS for extraction
  if (!is.na(rast_crs) && !is.na(orig_crs$epsg) &&
      as.character(orig_crs$epsg) != rast_crs) {
    pts_proj <- sf::st_transform(pts_sf, terra::crs(rast))
  } else {
    pts_proj <- pts_sf
  }

  pts_vect   <- terra::vect(pts_proj)
  extracted  <- terra::extract(rast, pts_vect, ID = FALSE)
  vals       <- extracted[[1]]

  n_na <- sum(is.na(vals))
  if (n_na > 0) {
    .log(sprintf(
      "extract_raster_at_points: %d NA value(s) in column '%s'.", n_na, col_name
    ), "WARN")
  }

  pts_sf[[col_name]] <- vals
  return(pts_sf)
}

#' Extract mean raster values within circular buffers around each point.
#'
#' For each radius in \code{buffer_radii}, creates a circular buffer around
#' every point, extracts all pixel values within the buffer, and computes the
#' mean (ignoring NA).  Returns the original sf object with new columns named
#' \code{<col_prefix>_<radius>m_mean}.
#'
#' @param pts_sf       An \code{sf} POINT object.  Must have a defined,
#'   projected CRS (metres) for the buffer to be in correct units.
#' @param rast         A \code{terra::SpatRaster} (single layer).
#' @param col_prefix   Character string — prefix for the new columns, e.g.
#'   \code{"ndvi"} produces \code{"ndvi_100m_mean"}.
#' @param buffer_radii Numeric vector of buffer radii in metres.  Defaults to
#'   \code{c(100, 500, 1000)}.
#' @return \code{pts_sf} with one new numeric column per radius.
extract_raster_buffer_stats <- function(pts_sf, rast, col_prefix,
                                        buffer_radii = c(100, 500, 1000)) {
  if (terra::nlyr(rast) > 1) {
    message("[functions_spatial.R] extract_raster_buffer_stats: using layer 1 only.")
    rast <- rast[[1]]
  }

  # Ensure pts are in the raster CRS
  rast_crs_str <- terra::crs(rast)
  if (!is.na(sf::st_crs(pts_sf)) && nchar(rast_crs_str) > 0) {
    pts_proj <- tryCatch(
      sf::st_transform(pts_sf, rast_crs_str),
      error = function(e) pts_sf
    )
  } else {
    pts_proj <- pts_sf
  }

  for (r in buffer_radii) {
    col_name <- sprintf("%s_%dm_mean", col_prefix, r)
    bufs     <- sf::st_buffer(pts_proj, dist = r)
    buf_vect <- terra::vect(bufs)

    extracted <- tryCatch(
      terra::extract(rast, buf_vect, fun = mean, na.rm = TRUE, ID = FALSE),
      error = function(e) {
        message(sprintf(
          "[functions_spatial.R] Buffer extraction failed at radius %dm: %s",
          r, conditionMessage(e)
        ))
        data.frame(v = rep(NA_real_, nrow(pts_sf)))
      }
    )

    pts_sf[[col_name]] <- extracted[[1]]
  }

  return(pts_sf)
}

# =============================================================================
# Distance to features
# =============================================================================

#' Compute the distance from each point to the nearest feature.
#'
#' Uses \code{sf::st_distance()} (which honours the object CRS) to compute
#' the minimum distance from every point in \code{pts_sf} to any feature in
#' \code{features_sf}.  If the two objects have different CRSs,
#' \code{features_sf} is reprojected to match \code{pts_sf}.
#'
#' @param pts_sf      An \code{sf} POINT object.
#' @param features_sf An \code{sf} object representing the target features
#'   (e.g., roads, rivers, buildings).
#' @param col_name    Character string — name for the new distance column
#'   added to \code{pts_sf}.  Values are in the units of \code{pts_sf}'s CRS
#'   (metres if EPSG:5266).
#' @return \code{pts_sf} with a new numeric column \code{col_name}.
calc_distance_to_features <- function(pts_sf, features_sf, col_name) {
  # Align CRSs
  if (!isTRUE(sf::st_crs(pts_sf) == sf::st_crs(features_sf))) {
    features_sf <- sf::st_transform(features_sf, sf::st_crs(pts_sf))
  }

  dist_mat <- sf::st_distance(pts_sf, features_sf)
  # st_distance returns a matrix (n_pts x n_features); take row minimum
  min_dist <- apply(dist_mat, 1, min)

  pts_sf[[col_name]] <- as.numeric(min_dist)
  return(pts_sf)
}

# =============================================================================
# Safe loaders
# =============================================================================

#' Load a terra SpatRaster, returning NULL on failure.
#'
#' Wraps \code{terra::rast()} in \code{tryCatch()} so that a missing or
#' corrupt raster file does not halt the pipeline.  Logs the failure via
#' \code{message()} or the supplied logger.
#'
#' @param file_path Character string — path to the raster file (.tif, etc.).
#' @param col_name  Optional character string logged alongside the error.
#' @param logger    Optional logging function.
#' @return A \code{terra::SpatRaster} on success, or \code{NULL} on failure.
load_raster_safe <- function(file_path, col_name = NULL, logger = NULL) {
  .log <- function(msg, lvl = "WARN") {
    if (!is.null(logger)) {
      logger(msg, level = lvl, script_name = "functions_spatial.R")
    } else {
      message(sprintf("[functions_spatial.R] %s", msg))
    }
  }

  if (!file.exists(file_path)) {
    .log(sprintf("Raster file not found%s: %s",
                 if (!is.null(col_name)) paste0(" (", col_name, ")") else "",
                 file_path))
    return(NULL)
  }

  result <- tryCatch(
    terra::rast(file_path),
    error = function(e) {
      .log(sprintf("Failed to load raster '%s': %s", file_path, conditionMessage(e)))
      NULL
    }
  )
  return(result)
}

#' Load an sf vector layer, returning NULL on failure.
#'
#' Wraps \code{sf::st_read()} in \code{tryCatch()}.  Suitable for optional
#' vector inputs (e.g., OpenBuildings tiles that may not exist for all areas).
#'
#' @param file_path Character string — path to the vector file (.shp, .gpkg,
#'   .geojson, etc.).
#' @param logger    Optional logging function.
#' @return An \code{sf} object on success, or \code{NULL} on failure.
load_vector_safe <- function(file_path, logger = NULL) {
  .log <- function(msg, lvl = "WARN") {
    if (!is.null(logger)) {
      logger(msg, level = lvl, script_name = "functions_spatial.R")
    } else {
      message(sprintf("[functions_spatial.R] %s", msg))
    }
  }

  if (!file.exists(file_path)) {
    .log(sprintf("Vector file not found: %s", file_path))
    return(NULL)
  }

  result <- tryCatch(
    sf::st_read(file_path, quiet = TRUE),
    error = function(e) {
      .log(sprintf("Failed to load vector '%s': %s", file_path, conditionMessage(e)))
      NULL
    }
  )
  return(result)
}

# =============================================================================
# CRS alignment validation
# =============================================================================

#' Check that all rasters in a named list share the same CRS.
#'
#' Compares each raster's CRS string against \code{reference_crs}.  Emits a
#' \code{warning()} for any mismatch; does not stop execution.  Intended for
#' use after loading the full environmental raster stack.
#'
#' @param rast_list     Named list of \code{terra::SpatRaster} objects.  NULL
#'   entries (failed loads) are silently skipped.
#' @param reference_crs Character string — the expected CRS
#'   (default: \code{"EPSG:4326"}).
#' @return Invisible logical vector: TRUE = CRS matches, FALSE = mismatch,
#'   named by raster name.
validate_crs_alignment <- function(rast_list, reference_crs = "EPSG:4326") {
  results <- setNames(logical(length(rast_list)), names(rast_list))

  ref_crs_obj <- tryCatch(
    terra::crs(terra::rast(), crs = reference_crs),
    error = function(e) reference_crs
  )

  for (nm in names(rast_list)) {
    r <- rast_list[[nm]]
    if (is.null(r)) {
      results[[nm]] <- NA
      next
    }
    rast_crs_str <- terra::crs(r)
    # Simple string comparison; for authoritative comparison use GDAL
    ok <- grepl(
      gsub("EPSG:", "", reference_crs, fixed = TRUE),
      rast_crs_str,
      fixed = TRUE
    )
    results[[nm]] <- ok
    if (!ok) {
      warning(sprintf(
        "[functions_spatial.R] validate_crs_alignment: '%s' CRS does not match %s.",
        nm, reference_crs
      ))
    }
  }

  return(invisible(results))
}

# =============================================================================
# Study area polygon
# =============================================================================

# =============================================================================
# Convenience aliases used by 04_workflows/ scripts
# =============================================================================

#' Alias: create an sf POLYGON from bbox components.
#'
#' Equivalent to calling st_as_sfc(st_bbox(...)) so that workflow scripts
#' that call bbox_to_sf() still work without changes.
#'
#' @param xmin,ymin,xmax,ymax Bounding box corners (decimal degrees for WGS84).
#' @param crs EPSG code (numeric or character, default 4326).
#' @return A one-feature sf POLYGON.
bbox_to_sf <- function(xmin, ymin, xmax, ymax, crs = 4326L) {
  bb  <- sf::st_bbox(c(xmin = xmin, xmax = xmax, ymin = ymin, ymax = ymax),
                     crs = sf::st_crs(as.integer(crs)))
  sf::st_sf(geometry = sf::st_as_sfc(bb))
}

#' Alias: reproject an sf object to the Bhutan National Grid.
#'
#' Identical to \code{transform_to_bhutan()}.  Provided as an alias so
#' workflow scripts using either name continue to work.
#'
#' @param sf_obj An sf object.
#' @return sf object in EPSG:5266.
project_to_bhutan_grid <- function(sf_obj) transform_to_bhutan(sf_obj)

#' Alias: extract mean raster values in a buffer (different argument order).
#'
#' Workflow scripts call extract_buffer_stats(rast, pts_sf, radius_m).
#' Returns a data.frame with columns ID and <value>.
#'
#' @param rast     SpatRaster.
#' @param pts_sf   sf POINT object.
#' @param radius_m Numeric buffer radius in metres.
#' @param col_prefix Column name prefix (default "buf").
#' @return data.frame with columns ID and one value column.
extract_buffer_stats <- function(rast, pts_sf, radius_m, col_prefix = "buf") {
  col_nm <- sprintf("%s_%dm_mean", col_prefix, radius_m)
  out    <- extract_raster_buffer_stats(pts_sf, rast, col_prefix = col_prefix,
                                        buffer_radii = radius_m)
  data.frame(ID = seq_len(nrow(pts_sf)), value = out[[col_nm]])
}

#' Alias: compute distance to nearest feature, returning a numeric vector.
#'
#' Workflow scripts call distance_to_features(pts_sf, features_sf) expecting
#' a numeric vector.  Wraps calc_distance_to_features().
#'
#' @param pts_sf      sf POINT object.
#' @param features_sf sf object for target features.
#' @return Numeric vector of distances (units of pts_sf CRS).
distance_to_features <- function(pts_sf, features_sf) {
  tmp <- calc_distance_to_features(pts_sf, features_sf, col_name = ".dist_tmp")
  as.numeric(tmp$.dist_tmp)
}

#' Create the study area bounding-box polygon as an sf object (WGS84).
#'
#' Reads xmin/xmax/ymin/ymax from \code{config$study_area} and returns a
#' single-feature POLYGON sf object in EPSG:4326.  Useful for spatial
#' subsetting, map extents, and mask generation.
#'
#' @param config Loaded config list (from \code{load_config()}).
#' @return A one-row \code{sf} POLYGON in EPSG:4326.
make_study_area_sf <- function(config) {
  sa <- config$study_area

  bbox <- sf::st_bbox(
    c(xmin = sa$xmin, xmax = sa$xmax, ymin = sa$ymin, ymax = sa$ymax),
    crs = sf::st_crs(.EPSG_WGS84)
  )

  poly <- sf::st_as_sfc(bbox)
  sf::st_sf(name = "study_area", geometry = poly)
}

# =============================================================================
# Basemap helper
# =============================================================================

#' Load the true-colour basemap as a ggplot2 annotation_raster layer.
#'
#' Loads the RGB TIF, reprojects to \code{target_crs}, crops to \code{extent_vect}
#' (optional), normalises values to [0,1], and returns a list with:
#'   \describe{
#'     \item{grob}{a \code{grid::rasterGrob} ready for \code{ggplot2::annotation_custom()}}
#'     \item{xmin, xmax, ymin, ymax}{extent in the target CRS}
#'   }
#' Returns NULL silently if the file does not exist.
#'
#' @param basemap_path  Character — path to the RGB TIF file.
#' @param target_crs    Character — target CRS string, default "EPSG:5266".
#' @param extent_vect   terra SpatVector or SpatExtent to crop to (optional).
#' @return Named list with \code{grob} and extent slots, or NULL.
load_basemap_rgb <- function(basemap_path, target_crs = "EPSG:5266", extent_vect = NULL) {
  if (!file.exists(basemap_path)) return(NULL)

  r <- tryCatch(terra::rast(basemap_path), error = function(e) NULL)
  if (is.null(r)) return(NULL)

  # Downsample to <=1000 px on the longer axis BEFORE reprojecting.
  # terra::project() is O(ncell); projecting a 10K×14K RGB raster causes OOM.
  max_dim_pre <- max(terra::nrow(r), terra::ncol(r))
  if (max_dim_pre > 1000) {
    fact_pre <- ceiling(max_dim_pre / 1000)
    r <- tryCatch(terra::aggregate(r, fact = fact_pre, fun = "mean"),
                  error = function(e) NULL)
    if (is.null(r)) return(NULL)
  }

  # Reproject to target CRS (now on a manageable tile)
  if (!is.na(terra::crs(r)) && terra::crs(r) != terra::crs(terra::rast(crs = target_crs))) {
    r <- tryCatch(terra::project(r, target_crs, method = "bilinear"), error = function(e) NULL)
    if (is.null(r)) return(NULL)
  }

  # Crop to extent if provided
  if (!is.null(extent_vect)) {
    r <- tryCatch(terra::crop(r, extent_vect), error = function(e) r)
  }

  # Downsample further to <= 2000 px on the longer axis if still large
  max_dim <- max(terra::nrow(r), terra::ncol(r))
  if (max_dim > 2000) {
    factor <- ceiling(max_dim / 2000)
    r <- terra::aggregate(r, fact = factor, fun = "mean")
  }

  # Get extent before converting to array
  e <- terra::ext(r)

  # Convert to 3D array [nrow, ncol, bands] and normalise to [0,1]
  arr <- tryCatch(terra::as.array(r), error = function(e) NULL)
  if (is.null(arr)) return(NULL)

  vmax <- max(arr, na.rm = TRUE)
  if (is.finite(vmax) && vmax > 0) arr <- arr / vmax
  arr <- pmin(pmax(arr, 0, na.rm = FALSE), 1)
  arr <- arr + (1 - arr) * 0.12
  arr <- pmin(pmax(arr, 0, na.rm = FALSE), 1)
  arr[is.nan(arr) | is.na(arr)] <- 0

  # Build rasterGrob — grid expects array[row, col, channel] with values 0-1
  grob <- tryCatch(
    grid::rasterGrob(arr, width = grid::unit(1, "npc"), height = grid::unit(1, "npc"),
                     interpolate = TRUE),
    error = function(e) NULL
  )
  if (is.null(grob)) return(NULL)

  list(
    grob = grob,
    xmin = e[1], xmax = e[2],
    ymin = e[3], ymax = e[4]
  )
}


#' Add a pre-loaded basemap annotation to a ggplot2 map.
#'
#' Wraps \code{ggplot2::annotation_custom()} for the rasterGrob returned by
#' \code{load_basemap_rgb()}.  Returns an empty list() if \code{basemap} is NULL
#' (safe to add with \code{+} regardless).
#'
#' @param basemap List returned by \code{load_basemap_rgb()}, or NULL.
#' @return A \code{ggplot2::annotation_custom} layer, or an empty list.
basemap_annotation <- function(basemap) {
  if (is.null(basemap)) return(list())
  ggplot2::annotation_custom(
    basemap$grob,
    xmin = basemap$xmin, xmax = basemap$xmax,
    ymin = basemap$ymin, ymax = basemap$ymax
  )
}


#' Download a basemap image and return a rasterGrob for ggplot annotation.
#'
#' Fetches a single composited map image from a web service using base R's
#' \code{download.file()} (WinInet on Windows), which avoids the libcurl /
#' libssl DLL conflict that causes segfaults when the \code{curl} R package or
#' tile-stitching packages (basemaps, maptiles) are loaded alongside terra on
#' Windows.
#'
#' Supported map_service / map_type combinations (all free, no API token):
#'   "esri" / "world_imagery"     — satellite imagery (default)
#'   "esri" / "natgeo_world_map"  — National Geographic terrain
#'   "esri" / "world_topo_map"    — topographic
#'   "esri" / "world_street_map"  — street map
#'   "carto" / "light"            — minimalist light background
#'   "carto" / "dark"             — dark background
#'
#' @param track_sf    sf object — used only to derive the bounding box.
#' @param map_service Character — map service key (default "esri").
#' @param map_type    Character — map type key    (default "world_imagery").
#' @param target_crs  Character — target CRS string (default "EPSG:5266").
#' @param px          Integer — image width/height in pixels (default 1024).
#' @param pad_deg     Numeric — degrees of padding around the bounding box (default 0.05).
#' @return Named list with \code{grob} and extent slots (xmin, xmax, ymin, ymax)
#'         in \code{target_crs}, or NULL on failure.
load_basemap_tiles <- function(track_sf,
                               map_service = "esri",
                               map_type    = "world_imagery",
                               target_crs  = "EPSG:5266",
                               px          = 1024L,
                               pad_deg     = 0.05) {

  # --- Build WGS84 bounding box ------------------------------------------------
  bb <- tryCatch(sf::st_bbox(sf::st_transform(track_sf, 4326)), error = function(e) NULL)
  if (is.null(bb)) return(NULL)
  xmin <- unname(bb["xmin"]) - pad_deg
  xmax <- unname(bb["xmax"]) + pad_deg
  ymin <- unname(bb["ymin"]) - pad_deg
  ymax <- unname(bb["ymax"]) + pad_deg

  # Aspect ratio → use rectangular image
  asp   <- (xmax - xmin) / ((ymax - ymin) * cos(mean(c(ymin, ymax)) * pi / 180))
  px_w  <- as.integer(round(px * min(asp, 2)))
  px_h  <- as.integer(round(px / max(asp, 0.5)))

  # --- Build URL ---------------------------------------------------------------
  # URL templates use base R's download.file (WinInet) — no curl/libssl conflict.
  esri_services <- list(
    world_imagery    = "World_Imagery",
    natgeo_world_map = "NatGeo_World_Map",
    world_topo_map   = "World_Topo_Map",
    world_street_map = "World_Street_Map",
    world_shaded_relief = "World_Shaded_Relief"
  )
  carto_types <- list(
    light = "light_all",
    dark  = "dark_all",
    voyager = "rastertiles/voyager"
  )

  url <- if (map_service == "esri" && map_type %in% names(esri_services)) {
    svc <- esri_services[[map_type]]
    sprintf(
      "https://services.arcgisonline.com/arcgis/rest/services/%s/MapServer/export?bbox=%.6f,%.6f,%.6f,%.6f&bboxSR=4326&size=%d,%d&imageSR=4326&format=png&f=image",
      svc, xmin, ymin, xmax, ymax, px_w, px_h
    )
  } else if (map_service == "carto" && map_type %in% names(carto_types)) {
    # CartoDB tile at zoom 9 — compose a single representative tile for the bbox centre
    zoom  <- 9L
    clat  <- mean(c(ymin, ymax))
    clon  <- mean(c(xmin, xmax))
    xt    <- as.integer(floor((clon + 180) / 360 * 2^zoom))
    yt    <- as.integer(floor((1 - log(tan(clat * pi / 180) + 1 / cos(clat * pi / 180)) / pi) / 2 * 2^zoom))
    ctype <- carto_types[[map_type]]
    sprintf("https://basemaps.cartocdn.com/%s/%d/%d/%d.png", ctype, zoom, xt, yt)
  } else {
    message(sprintf("[basemaps] Unsupported service/type: %s/%s", map_service, map_type))
    return(NULL)
  }

  # --- Download image ----------------------------------------------------------
  tmp <- tempfile(fileext = ".png")
  on.exit(unlink(tmp), add = TRUE)

  rc <- tryCatch(
    utils::download.file(url, tmp, mode = "wb", quiet = TRUE),
    error   = function(e) { message("[basemaps] Download error: ", e$message); -1L },
    warning = function(w) { message("[basemaps] Download warning: ", w$message); -1L }
  )
  if (rc != 0 || !file.exists(tmp) || file.size(tmp) < 100) {
    message("[basemaps] Download failed or empty file for: ", url)
    return(NULL)
  }

  # --- Load PNG as array -------------------------------------------------------
  if (!requireNamespace("png", quietly = TRUE)) {
    message("[basemaps] png package required — install.packages('png')")
    return(NULL)
  }
  arr <- tryCatch(png::readPNG(tmp), error = function(e) NULL)
  if (is.null(arr) || length(dim(arr)) < 3) return(NULL)

  # Normalise to [0,1] (readPNG already returns 0-1 for 8-bit, but guard float)
  if (max(arr, na.rm = TRUE) > 1) arr <- arr / 255
  arr <- pmin(pmax(arr, 0), 1)
  arr <- arr[, , 1:3, drop = FALSE]  # keep only RGB, drop alpha if present

  # --- Compute extent in target CRS -------------------------------------------
  # Build a two-point sf, project to target CRS, extract bbox
  corners <- sf::st_sfc(
    sf::st_point(c(xmin, ymin)),
    sf::st_point(c(xmax, ymax)),
    crs = 4326
  )
  corners_proj <- tryCatch(sf::st_transform(corners, target_crs), error = function(e) NULL)
  if (is.null(corners_proj)) return(NULL)
  e_proj <- sf::st_bbox(corners_proj)

  # --- Build rasterGrob --------------------------------------------------------
  grob <- tryCatch(
    grid::rasterGrob(arr, width = grid::unit(1, "npc"), height = grid::unit(1, "npc"),
                     interpolate = TRUE),
    error = function(e) NULL
  )
  if (is.null(grob)) return(NULL)

  message(sprintf("[basemaps] Loaded %s/%s — %dx%d px, extent [%.0f, %.0f, %.0f, %.0f] %s",
                  map_service, map_type, px_w, px_h,
                  e_proj["xmin"], e_proj["xmax"], e_proj["ymin"], e_proj["ymax"], target_crs))

  list(grob = grob,
       xmin = unname(e_proj["xmin"]), xmax = unname(e_proj["xmax"]),
       ymin = unname(e_proj["ymin"]), ymax = unname(e_proj["ymax"]))
}
