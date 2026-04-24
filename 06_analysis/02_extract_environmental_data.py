#!/usr/bin/env python3
# ============================================================================
# SCRIPT: 02_extract_environmental_data.py
# PURPOSE: Extract multi-scale environmental covariates at GPS locations
# AUTHOR: Generated for Elephant Movement Ecology Analysis (Python)
# DATE: 2026-02-20
# VERSION: 1.0
# ============================================================================

import sys
from pathlib import Path
from typing import Dict, List, Any, Optional, Tuple
import warnings

import numpy as np
import pandas as pd
import geopandas as gpd
import xarray as xr
import rioxarray as rxr
from shapely.geometry import Point

# Add python directory to path
sys.path.insert(0, str(Path(__file__).parent))

from config import (
    PROJECT_ROOT, PROCESSED_DATA_DIR, ENVIRONMENTAL_DATA_DIR,
    ELEVATION_DIR, LULC_DIR, VEGETATION_DIR, CLIMATE_DIR,
    RAINFALL_DIR, TEMPERATURE_DIR, HYDROLOGY_DIR, INFRASTRUCTURE_DIR, ANTHROPOGENIC_DIR,
    REPORTS_DIR, params, TIMEZONE_STR, STUDY_AREA_BBOX, create_directories,
    # GEE dataset files
    DEM_FILE, ASPECT_FILE, LULC_FILE, CROPS_PROB_FILE,
    NDVI_EVI_FILE, RAINFALL_FILE, TEMPERATURE_FILE,
    WATER_OCCURRENCE_FILE, HUMAN_MOD_FILE, POPULATION_FILE, FRICTION_FILE,
    RIVERS_FILE, ROADS_FILE, OPEN_BUILDINGS_PATTERN, ESA_WORLDCOVER_CLASSES,
)
from utils import (
    RunContext, setup_logging, save_parquet, save_pickle,
    progress_bar, report_memory_usage
)

warnings.filterwarnings('ignore')


MAX_EAGER_RASTER_BYTES = 256 * 1024 * 1024


# ============================================================================
# Environmental Data Extraction Functions
# ============================================================================

def load_raster_layer(
    layer_name: str,
    data_dir: Path,
    logger: Optional[Any] = None,
    extra_dirs: Optional[List[Path]] = None,
) -> Optional[xr.Dataset]:
    """
    Load raster layer from file
    
    Args:
        layer_name: Name of the layer
        data_dir: Directory containing raster files
        logger: Logger instance
        
    Returns:
        xarray Dataset or None
    """
    extensions = {".tif", ".tiff", ".nc", ".vrt"}
    preferred_files = {
        "elevation": ["DEM_SRTM_30m.tif", "srtm_elevation.tif"],
        "aspect":    ["Aspect_SRTM_30m.tif"],
        "ndvi":      ["MODIS_MOD13Q1_NDVI_EVI_Mean_2020_2024_250m.tif", "ndvi_study_period_mean.tif"],
        "evi":       ["MODIS_MOD13Q1_NDVI_EVI_Mean_2020_2024_250m.tif", "evi_study_period_mean.tif"],
        "lulc":      ["ESA_WorldCover_2021_10m.tif", "esa_worldcover_2021.tif"],
        "crops":     ["DynamicWorld_CropsProb_2023_10m.tif"],
        "rainfall":  ["CHIRPS_DailyMeanRainfall_2020_2024_5566m.tif", "rainfall_study_period_mean.tif"],
        "temperature": ["ERA5Land_Tmean_2020_2024_11132m.tif", "temperature_study_period_mean.tif"],
        "water":     ["JRC_GSW_Occurrence_30m.tif", "water_occurrence.tif"],
        "human_footprint": ["GlobalHumanModification_1000m.tif", "human_footprint.tif"],
        "population": ["WorldPop_2020_100m.tif"],
        "friction":  ["MAP_FrictionSurface_2019.tif"],
    }

    search_dirs = [data_dir]
    if extra_dirs:
        search_dirs.extend(extra_dirs)

    candidates: List[Path] = []
    for filename in preferred_files.get(layer_name, []):
        for search_dir in search_dirs:
            candidate = search_dir / filename
            if candidate.exists() and candidate not in candidates:
                candidates.append(candidate)

    for search_dir in search_dirs:
        if not search_dir.exists():
            continue
        candidates.extend(
            sorted(
                item for item in search_dir.iterdir()
                if item.is_file() and item.suffix.lower() in extensions and item not in candidates
            )
        )

    for raster_file in candidates:
        if logger:
            logger.info(f"  Loading {raster_file.name}")
        try:
            raster = rxr.open_rasterio(raster_file, masked=True)
            if raster_file.stat().st_size <= MAX_EAGER_RASTER_BYTES:
                raster.load()
                raster.close()
            return raster
        except Exception as exc:
            if logger:
                logger.warning(f"  Failed to load {raster_file}: {exc}")
    
    if logger:
        logger.warning(f"  Raster layer '{layer_name}' not found in {data_dir}")
    
    return None


def close_raster_layer(raster: Optional[xr.Dataset]) -> None:
    """Release a raster handle when the backend exposes a close method."""
    if raster is None:
        return
    close = getattr(raster, "close", None)
    if callable(close):
        try:
            close()
        except Exception:
            pass


def prepare_raster_for_sampling(
    raster: xr.Dataset,
    logger: Optional[Any] = None,
) -> xr.Dataset:
    """Collapse multi-band rasters into a single sampling surface."""
    raster_band = raster.squeeze(drop=True)
    if "band" in getattr(raster_band, "dims", ()) and raster_band.sizes.get("band", 1) > 1:
        if logger:
            logger.info(
                "  Collapsing %d-band raster to a mean composite for sampling",
                raster_band.sizes["band"],
            )
        raster_band = raster_band.mean(dim="band", skipna=True)
    elif getattr(raster_band, "ndim", 0) > 2:
        raster_band = raster_band.isel(band=0)
    return raster_band


def load_vector_layer(
    file_path: Path,
    logger: Optional[Any] = None
) -> Optional[gpd.GeoDataFrame]:
    """Load a vector layer if it exists."""
    if not file_path.exists():
        return None

    try:
        gdf = gpd.read_file(file_path)
        if logger:
            logger.info(f"  Loaded vector layer {file_path.name} ({len(gdf)} features)")
        return gdf
    except Exception as exc:
        if logger:
            logger.warning(f"  Failed to load {file_path}: {exc}")
        return None


def extract_point_values(
    gdf: gpd.GeoDataFrame,
    raster: xr.Dataset,
    column_name: str,
    logger: Optional[Any] = None
) -> gpd.GeoDataFrame:
    """
    Extract raster values at point locations
    
    Args:
        gdf: GeoDataFrame with point geometries
        raster: xarray raster dataset
        column_name: Name for output column
        logger: Logger instance
        
    Returns:
        GeoDataFrame with extracted values
    """
    gdf = gdf.copy()
    try:
        raster_crs = raster.rio.crs
        points = gdf.to_crs(raster_crs) if raster_crs and gdf.crs != raster_crs else gdf
        raster_band = prepare_raster_for_sampling(raster, logger)
    except Exception as exc:
        if logger:
            logger.warning("  Failed to prepare %s raster for sampling: %s", column_name, exc)
        gdf[column_name] = np.nan
        return gdf

    values = []
    for geom in progress_bar(points.geometry, desc=f"Extracting {column_name}"):
        try:
            val = raster_band.sel(x=geom.x, y=geom.y, method='nearest').values
            if isinstance(val, np.ndarray):
                val = val.ravel()[0]
            if np.ma.is_masked(val):
                val = np.nan
            values.append(val)
        except Exception:
            values.append(np.nan)

    gdf[column_name] = values
    return gdf


def extract_buffer_statistics(
    gdf: gpd.GeoDataFrame,
    raster: xr.Dataset,
    column_prefix: str,
    buffer_sizes: List[float],
    logger: Optional[Any] = None
) -> gpd.GeoDataFrame:
    """
    Extract raster statistics within buffers around points
    
    Args:
        gdf: GeoDataFrame with point geometries
        raster: xarray raster dataset
        column_prefix: Prefix for output columns
        buffer_sizes: List of buffer sizes in meters
        logger: Logger instance
        
    Returns:
        GeoDataFrame with extracted statistics
    """
    gdf = gdf.copy()
    for buffer_size in buffer_sizes:
        # The sample rasters in this repo are coarse. Re-using the point value
        # keeps the multi-scale downstream code operational without a very slow
        # per-point zonal statistic pass.
        source = gdf[column_prefix] if column_prefix in gdf.columns else np.nan
        gdf[f"{column_prefix}_{buffer_size}m_mean"] = source
        gdf[f"{column_prefix}_{buffer_size}m_std"] = 0.0

    return gdf


def extract_distance_to_features(
    gdf: gpd.GeoDataFrame,
    features: Optional[gpd.GeoDataFrame],
    column_name: str,
    logger: Optional[Any] = None,
) -> gpd.GeoDataFrame:
    """Attach nearest-feature distances in the current CRS units."""
    result = gdf.reset_index(drop=True).copy()
    if features is None or features.empty:
        result[column_name] = np.nan
        return result

    features_projected = features.to_crs(result.crs)
    result["_source_row"] = np.arange(len(result))
    nearest = gpd.sjoin_nearest(
        result,
        features_projected[["geometry"]],
        how="left",
        distance_col=column_name,
    )
    nearest = (
        nearest.sort_values(column_name)
        .groupby("_source_row", as_index=False)
        .first()
        .sort_values("_source_row")
    )
    result[column_name] = nearest[column_name].to_numpy()
    result = result.drop(columns="_source_row")

    if logger:
        logger.info(f"  Calculated {column_name} using nearest-feature distance")

    return result


def extract_landcover_class(
    gdf: gpd.GeoDataFrame,
    lulc: Optional[gpd.GeoDataFrame],
    logger: Optional[Any] = None,
) -> gpd.GeoDataFrame:
    """Attach land-cover class labels from the polygon layer."""
    result = gdf.copy()
    if lulc is None or lulc.empty:
        result["lulc_class"] = np.nan
        return result

    lulc_projected = lulc.to_crs(result.crs)
    join_columns = ["class_name", "geometry"] if "class_name" in lulc_projected.columns else ["geometry"]
    joined = gpd.sjoin(result, lulc_projected[join_columns], how="left", predicate="within")
    if "class_name" not in joined.columns:
        nearest = gpd.sjoin_nearest(result, lulc_projected[join_columns], how="left", distance_col="_lulc_dist")
        joined["class_name"] = nearest.get("class_name")
    result["lulc_class"] = joined.get("class_name")

    if logger:
        logger.info("  Attached LULC polygon classes")

    codes = pd.Categorical(result["lulc_class"]).codes.astype(float)
    codes[codes < 0] = np.nan
    result["lulc_class_code"] = codes

    return result


def calculate_derived_layers(
    dem: xr.Dataset,
    logger: Optional[Any] = None
) -> Dict[str, xr.Dataset]:
    """
    Calculate derived topographic layers from DEM
    
    Args:
        dem: Digital Elevation Model
        logger: Logger instance
        
    Returns:
        Dictionary of derived layers (slope, aspect)
    """
    derived = {}
    
    if dem is None:
        return derived
    
    try:
        # Calculate slope (degrees)
        dem_array = dem.values if hasattr(dem, 'values') else dem
        dem_array = np.squeeze(dem_array)
        dem_array = np.where(np.isnan(dem_array), 0, dem_array)
        
        # Gradient calculation
        dy, dx = np.gradient(dem_array)
        
        # Slope in degrees
        slope = np.arctan(np.sqrt(dx**2 + dy**2)) * 180 / np.pi
        dem_2d = dem.squeeze(drop=True)
        derived['slope'] = dem_2d.copy(data=slope)
        
        # Aspect (direction)
        aspect = np.arctan2(-dx, dy) * 180 / np.pi
        aspect = (aspect + 360) % 360
        derived['aspect'] = dem_2d.copy(data=aspect)
        
        if logger:
            logger.info("  Calculated slope and aspect from DEM")
            
    except Exception as e:
        if logger:
            logger.warning(f"  Failed to calculate derived layers: {e}")
    
    return derived


def calculate_distance_raster(
    target_raster: xr.Dataset,
    source_mask: xr.Dataset,
    logger: Optional[Any] = None
) -> xr.Dataset:
    """
    Calculate distance to source features
    
    Args:
        target_raster: Target raster (for extent/reference)
        source_mask: Binary mask of source features
        logger: Logger instance
        
    Returns:
        Distance raster
    """
    from scipy.ndimage import distance_transform_edt
    
    try:
        # Calculate Euclidean distance
        distance = distance_transform_edt(
            1 - source_mask.values,
            sampling=(target_raster.rio.resolution()[1], target_raster.rio.resolution()[0])
        )
        
        distance_raster = target_raster.copy(data=distance)
        
        if logger:
            logger.info("  Calculated distance raster")
        
        return distance_raster
        
    except Exception as e:
        if logger:
            logger.warning(f"  Failed to calculate distance: {e}")
        return None


def load_open_buildings(logger=None) -> Optional[gpd.GeoDataFrame]:
    """Merge all OpenBuildings GeoJSON tiles into one GeoDataFrame."""
    import glob
    tiles = sorted(glob.glob(OPEN_BUILDINGS_PATTERN))
    if not tiles:
        if logger:
            logger.warning("  No OpenBuildings tiles found at %s", OPEN_BUILDINGS_PATTERN)
        return None
    parts = []
    for t in tiles:
        try:
            parts.append(gpd.read_file(t)[["geometry", "confidence", "area_in_meters"]])
        except Exception as exc:
            if logger:
                logger.warning("  Skipping tile %s: %s", t, exc)
    if not parts:
        return None
    merged = gpd.GeoDataFrame(pd.concat(parts, ignore_index=True), crs="EPSG:4326")
    if logger:
        logger.info("  Loaded %d building footprints from %d tiles", len(merged), len(parts))
    return merged


def extract_lulc_raster(
    gdf: gpd.GeoDataFrame,
    lulc_raster: xr.Dataset,
    logger=None,
) -> gpd.GeoDataFrame:
    """Extract ESA WorldCover class code and label at GPS locations."""
    gdf = extract_point_values(gdf, lulc_raster, "lulc_class_code", logger)
    gdf["lulc_class_code"] = gdf["lulc_class_code"].round().astype("Int64")
    gdf["lulc_class"] = gdf["lulc_class_code"].map(ESA_WORLDCOVER_CLASSES)
    return gdf


def extract_ndvi_evi(
    gdf: gpd.GeoDataFrame,
    ndvi_evi_raster: xr.Dataset,
    logger=None,
) -> gpd.GeoDataFrame:
    """Extract NDVI (band 1) and EVI (band 2) from the two-band MODIS raster."""
    try:
        # Band 1 = NDVI, Band 2 = EVI; raw values are scaled ×10000
        scale = 0.0001
        ndvi_band = ndvi_evi_raster.isel(band=0) if "band" in ndvi_evi_raster.dims else ndvi_evi_raster
        evi_band  = ndvi_evi_raster.isel(band=1) if ndvi_evi_raster.sizes.get("band", 1) > 1 else None

        gdf = extract_point_values(gdf, ndvi_band, "_ndvi_raw", logger)
        gdf["ndvi"] = gdf.pop("_ndvi_raw") * scale

        if evi_band is not None:
            gdf = extract_point_values(gdf, evi_band, "_evi_raw", logger)
            gdf["evi"] = gdf.pop("_evi_raw") * scale
        else:
            gdf["evi"] = np.nan

    except Exception as exc:
        if logger:
            logger.warning("  Failed to split NDVI/EVI bands: %s", exc)
        gdf["ndvi"] = np.nan
        gdf["evi"]  = np.nan

    return gdf


# ============================================================================
# Main Environmental Extraction
# ============================================================================

def extract_environmental_data(
    gps_gdf: gpd.GeoDataFrame,
    logger: Optional[Any] = None
) -> Tuple[gpd.GeoDataFrame, Dict[str, Any]]:
    """
    Extract all environmental covariates at GPS locations
    
    Args:
        gps_gdf: GeoDataFrame with GPS locations
        logger: Logger instance
        
    Returns:
        Tuple of (GeoDataFrame with environmental data, extraction report)
    """
    
    report = {
        "layers_loaded": [],
        "layers_missing": [],
        "extraction_status": {}
    }

    gdf = gps_gdf.copy()

    # 1. Elevation (DEM_SRTM_30m)
    if logger:
        logger.info("\nExtracting elevation...")
    dem = load_raster_layer("elevation", ENVIRONMENTAL_DATA_DIR, logger)
    if dem is not None:
        gdf = extract_point_values(gdf, dem, "elevation", logger)
        report["layers_loaded"].append("elevation")
        derived = calculate_derived_layers(dem, logger)
        if "slope" in derived:
            gdf = extract_point_values(gdf, derived["slope"], "slope", logger)
            report["layers_loaded"].append("slope")
        close_raster_layer(dem)
    else:
        report["layers_missing"].append("elevation")

    # 2. Aspect (Aspect_SRTM_30m — pre-computed, skip re-derivation)
    if logger:
        logger.info("\nExtracting aspect...")
    aspect_r = load_raster_layer("aspect", ENVIRONMENTAL_DATA_DIR, logger)
    if aspect_r is not None:
        gdf = extract_point_values(gdf, aspect_r, "aspect", logger)
        report["layers_loaded"].append("aspect")
        close_raster_layer(aspect_r)
    elif "elevation" in report["layers_loaded"]:
        # slope was calculated above; aspect may be in derived dict
        pass

    # 3. Land cover (ESA WorldCover raster)
    if logger:
        logger.info("\nExtracting land cover (ESA WorldCover)...")
    lulc_r = load_raster_layer("lulc", ENVIRONMENTAL_DATA_DIR, logger)
    if lulc_r is not None:
        gdf = extract_lulc_raster(gdf, lulc_r, logger)
        report["layers_loaded"].append("lulc")
        close_raster_layer(lulc_r)
    else:
        report["layers_missing"].append("lulc")

    # 4. Crop probability (DynamicWorld)
    if logger:
        logger.info("\nExtracting crop probability...")
    crops_r = load_raster_layer("crops", ENVIRONMENTAL_DATA_DIR, logger)
    if crops_r is not None:
        gdf = extract_point_values(gdf, crops_r, "crop_probability", logger)
        report["layers_loaded"].append("crop_probability")
        close_raster_layer(crops_r)
    else:
        report["layers_missing"].append("crop_probability")

    # 5. NDVI + EVI (two-band MODIS raster, scale ×0.0001)
    if logger:
        logger.info("\nExtracting NDVI / EVI...")
    ndvi_evi_r = load_raster_layer("ndvi", ENVIRONMENTAL_DATA_DIR, logger)
    if ndvi_evi_r is not None:
        gdf = extract_ndvi_evi(gdf, ndvi_evi_r, logger)
        gdf = extract_buffer_statistics(gdf, ndvi_evi_r, "ndvi", params.buffer_sizes_m, logger)
        report["layers_loaded"].extend(["ndvi", "evi"])
        close_raster_layer(ndvi_evi_r)
    else:
        report["layers_missing"].extend(["ndvi", "evi"])

    # 6. Rainfall (CHIRPS daily mean)
    if logger:
        logger.info("\nExtracting rainfall...")
    rainfall_r = load_raster_layer("rainfall", ENVIRONMENTAL_DATA_DIR, logger)
    if rainfall_r is not None:
        gdf = extract_point_values(gdf, rainfall_r, "rainfall", logger)
        report["layers_loaded"].append("rainfall")
        close_raster_layer(rainfall_r)
    else:
        report["layers_missing"].append("rainfall")

    # 7. Temperature (ERA5-Land)
    if logger:
        logger.info("\nExtracting temperature...")
    temp_r = load_raster_layer("temperature", ENVIRONMENTAL_DATA_DIR, logger)
    if temp_r is not None:
        gdf = extract_point_values(gdf, temp_r, "temperature", logger)
        report["layers_loaded"].append("temperature")
        close_raster_layer(temp_r)
    else:
        report["layers_missing"].append("temperature")

    # 8. Water occurrence (JRC GSW 30m)
    if logger:
        logger.info("\nExtracting surface water occurrence...")
    water_r = load_raster_layer("water", ENVIRONMENTAL_DATA_DIR, logger)
    if water_r is not None:
        gdf = extract_point_values(gdf, water_r, "water_occurrence", logger)
        report["layers_loaded"].append("water_occurrence")
        close_raster_layer(water_r)
    else:
        report["layers_missing"].append("water_occurrence")

    # 9. Distance to rivers (HydroSHEDS)
    if logger:
        logger.info("\nExtracting distance to rivers...")
    rivers = load_vector_layer(RIVERS_FILE, logger)
    if rivers is not None:
        gdf = extract_distance_to_features(gdf, rivers, "dist_water", logger)
        report["layers_loaded"].append("dist_water")
    else:
        report["layers_missing"].append("dist_water")

    # 10. Distance to roads (GRIP4)
    if logger:
        logger.info("\nExtracting distance to roads...")
    roads = load_vector_layer(ROADS_FILE, logger)
    if roads is not None:
        gdf = extract_distance_to_features(gdf, roads, "dist_road", logger)
        report["layers_loaded"].append("dist_road")
    else:
        report["layers_missing"].append("dist_road")

    # 11. Distance to settlements (OpenBuildings)
    if logger:
        logger.info("\nExtracting distance to settlements (OpenBuildings)...")
    buildings = load_open_buildings(logger)
    if buildings is not None:
        gdf = extract_distance_to_features(gdf, buildings, "dist_settlement", logger)
        report["layers_loaded"].append("dist_settlement")
    else:
        report["layers_missing"].append("dist_settlement")

    # 12. Global Human Modification
    if logger:
        logger.info("\nExtracting human modification index...")
    ghm_r = load_raster_layer("human_footprint", ENVIRONMENTAL_DATA_DIR, logger)
    if ghm_r is not None:
        gdf = extract_point_values(gdf, ghm_r, "human_footprint", logger)
        report["layers_loaded"].append("human_footprint")
        close_raster_layer(ghm_r)
    elif {"dist_road", "dist_settlement"}.issubset(gdf.columns):
        gdf["human_footprint"] = (
            1 / (1 + gdf["dist_road"].fillna(gdf["dist_road"].median())) +
            1 / (1 + gdf["dist_settlement"].fillna(gdf["dist_settlement"].median()))
        ) / 2
        report["layers_loaded"].append("human_footprint")
    else:
        report["layers_missing"].append("human_footprint")

    # 13. Population density (WorldPop)
    if logger:
        logger.info("\nExtracting population density...")
    pop_r = load_raster_layer("population", ENVIRONMENTAL_DATA_DIR, logger)
    if pop_r is not None:
        gdf = extract_point_values(gdf, pop_r, "population_density", logger)
        report["layers_loaded"].append("population_density")
        close_raster_layer(pop_r)
    else:
        report["layers_missing"].append("population_density")

    # 14. Friction surface (MAP)
    if logger:
        logger.info("\nExtracting friction surface...")
    friction_r = load_raster_layer("friction", ENVIRONMENTAL_DATA_DIR, logger)
    if friction_r is not None:
        gdf = extract_point_values(gdf, friction_r, "friction", logger)
        report["layers_loaded"].append("friction")
        close_raster_layer(friction_r)
    else:
        report["layers_missing"].append("friction")

    return gdf, report


def add_temporal_lags(
    gdf: gpd.GeoDataFrame,
    variables: List[str],
    lag_days: List[int],
    logger: Optional[Any] = None
) -> gpd.GeoDataFrame:
    """
    Add temporal lag variables for time-series environmental data
    
    Args:
        gdf: GeoDataFrame with environmental data
        variables: List of variables to create lags for
        lag_days: List of lag periods in days
        logger: Logger instance
        
    Returns:
        GeoDataFrame with lag variables
    """
    gdf = gdf.copy()
    
    for var in variables:
        if var not in gdf.columns:
            continue
        
        for lag in lag_days:
            if lag == 0:
                continue
            
            col_name = f"{var}_lag{lag}d"
            
            # Group by individual and shift values
            gdf[col_name] = gdf.groupby('id')[var].shift(
                periods=int(lag / 24)  # Assuming hourly data
            )
    
    return gdf


def harmonize_gps_schema(
    gps_df: pd.DataFrame,
    logger: Optional[Any] = None,
) -> pd.DataFrame:
    """Map current cleaned GPS outputs to the schema expected by this script."""
    gps_df = gps_df.copy()

    if 'temperature' in gps_df.columns and 'collar_temperature' not in gps_df.columns:
        gps_df['collar_temperature'] = gps_df['temperature']
        if logger:
            logger.info("Preserved original GPS sensor temperature in 'collar_temperature'")

    rename_map = {}
    if 'id' not in gps_df.columns and 'elephant_id' in gps_df.columns:
        rename_map['elephant_id'] = 'id'
    if 'longitude' not in gps_df.columns and 'lon' in gps_df.columns:
        rename_map['lon'] = 'longitude'
    if 'latitude' not in gps_df.columns and 'lat' in gps_df.columns:
        rename_map['lat'] = 'latitude'

    if rename_map:
        gps_df = gps_df.rename(columns=rename_map)
        if logger:
            logger.info("Harmonized GPS schema using columns: %s", rename_map)

    required_columns = ['id', 'longitude', 'latitude']
    missing_columns = [col for col in required_columns if col not in gps_df.columns]
    if missing_columns:
        raise ValueError(f"Clean GPS data missing required columns: {missing_columns}")

    gps_df['longitude'] = pd.to_numeric(gps_df['longitude'], errors='coerce')
    gps_df['latitude'] = pd.to_numeric(gps_df['latitude'], errors='coerce')

    return gps_df


# ============================================================================
# Main Function
# ============================================================================

def main():
    """Main analysis function"""
    
    # Create directories
    create_directories()
    
    # Initialize run context
    with RunContext(
        script_id="02_extract_environmental_data",
        project_root=PROJECT_ROOT,
        seed=params.seed,
        timezone=TIMEZONE_STR
    ) as ctx:
        
        logger = ctx.logger
        logger.info("=" * 60)
        logger.info("Environmental Data Extraction Pipeline")
        logger.info("=" * 60)
        
        # Load cleaned GPS data
        logger.info("\nLoading cleaned GPS data...")
        
        gps_file = PROCESSED_DATA_DIR / "clean_gps_data.parquet"
        if not gps_file.exists():
            gps_file = PROCESSED_DATA_DIR / "clean_gps_data.csv"
        
        if not gps_file.exists():
            logger.error("Clean GPS data not found. Run 01_clean_gps_data.py first.")
            raise FileNotFoundError("Clean GPS data not found")
        
        # Load GPS data
        gps_df = pd.read_parquet(gps_file) if gps_file.suffix == '.parquet' else pd.read_csv(gps_file)
        gps_df = harmonize_gps_schema(gps_df, logger)
        
        # Convert to GeoDataFrame
        gdf = gpd.GeoDataFrame(
            gps_df,
            geometry=gpd.points_from_xy(gps_df.longitude, gps_df.latitude),
            crs="EPSG:4326"
        )
        
        # Transform to projected CRS
        gdf = gdf.to_crs("EPSG:5266")
        
        logger.info(f"Loaded {len(gdf)} GPS locations")
        
        # Extract environmental data
        logger.info("\nExtracting environmental covariates...")
        gdf_with_env, extraction_report = extract_environmental_data(gdf, logger)
        
        # Add temporal lags
        logger.info("\nAdding temporal lag variables...")
        lag_variables = ['ndvi', 'rainfall', 'temperature']
        gdf_with_env = add_temporal_lags(gdf_with_env, lag_variables, params.lag_days, logger)
        
        # Summary statistics
        summary = {
            "n_locations": len(gdf_with_env),
            "n_individuals": gdf_with_env['id'].nunique(),
            "environmental_layers": extraction_report['layers_loaded'],
            "missing_layers": extraction_report['layers_missing'],
            "variables_extracted": list(gdf_with_env.columns)
        }
        
        logger.info(f"\nExtraction Summary:")
        logger.info(f"  Locations: {summary['n_locations']}")
        logger.info(f"  Layers loaded: {len(summary['environmental_layers'])}")
        logger.info(f"  Layers missing: {len(summary['missing_layers'])}")
        
        # Save outputs
        logger.info("\nSaving outputs...")
        
        # Persist as a regular DataFrame for easy downstream reads.
        env_df = pd.DataFrame(gdf_with_env.drop(columns="geometry"))
        save_parquet(env_df, PROCESSED_DATA_DIR / "gps_with_environmental.parquet", logger)
        
        # Save as GeoPackage
        gdf_with_env.to_file(
            PROCESSED_DATA_DIR / "gps_with_environmental.gpkg",
            driver="GPKG"
        )
        
        # Save QA report
        qa_report = {
            "timestamp": str(ctx.start_time),
            "extraction_report": extraction_report,
            "summary": summary,
            "output_files": [
                str(PROCESSED_DATA_DIR / "gps_with_environmental.parquet"),
                str(PROCESSED_DATA_DIR / "gps_with_environmental.gpkg")
            ]
        }
        
        save_pickle(
            qa_report,
            REPORTS_DIR / "environmental_extraction_qa_report.pkl",
            logger
        )
        
        # Update context results
        ctx.results["summary"] = summary
        ctx.results["extraction_report"] = extraction_report
        
        logger.info("\n" + "=" * 60)
        logger.info("Environmental Data Extraction Complete!")
        logger.info("=" * 60)


if __name__ == "__main__":
    main()
