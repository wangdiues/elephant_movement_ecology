#!/usr/bin/env python3
# ============================================================================
# SCRIPT: 01_clean_gps_data.py
# PURPOSE: Load, validate, and clean GPS telemetry data from elephant collars
# AUTHOR: Generated for Elephant Movement Ecology Analysis (Python)
# DATE: 2026-02-20
# VERSION: 1.0
# ============================================================================

import re
import sys
from pathlib import Path
from typing import Dict, List, Any, Optional, Tuple
import warnings

import numpy as np
import pandas as pd
import geopandas as gpd
# Add python directory to path
sys.path.insert(0, str(Path(__file__).parent))

from config import (
    PROJECT_ROOT, RAW_DATA_DIR, COLLARING_DATA_DIR, PROCESSED_DATA_DIR, OUTPUTS_DIR,
    REPORTS_DIR, FIGURES_DIR, MODELS_DIR,
    params, TIMEZONE_STR, STUDY_AREA_BBOX, create_directories
)
from utils import (
    RunContext, setup_logging, check_dataframe_quality,
    validate_coordinates, validate_speed, save_parquet, save_pickle,
    parse_datetime, progress_bar
)

# Suppress warnings
warnings.filterwarnings('ignore')


# ============================================================================
# Helper Functions
# ============================================================================

def parse_coordinate(coord_str: str) -> Optional[float]:
    """
    Parse coordinate string from GPS collar data
    
    Args:
        coord_str: Coordinate string (may contain direction indicators)
        
    Returns:
        Parsed coordinate value or None
    """
    if coord_str is None or pd.isna(coord_str) or coord_str == "" or coord_str == "(-)":
        return None
    
    coord_str = str(coord_str).strip()
    
    # Remove encoding artifacts and extract numeric portion
    coord_str = re.sub(r'[^\d.\-NSEW\s]', '', coord_str)
    
    if not coord_str or coord_str.strip() == "":
        return None
    
    # Extract numeric value
    numeric_match = re.search(r'[\d.]+', coord_str)
    if not numeric_match:
        return None
    
    try:
        value = float(numeric_match.group())
        
        # Check direction indicators
        coord_str_upper = coord_str.upper()
        
        # Bhutan is in Northern (positive lat) and Eastern (positive lon) hemisphere
        # Values around 25-28 for lat and 88-92 for lon should be positive
        if 25 <= value <= 28:
            # Latitude - should be North
            if 'S' in coord_str_upper and 'N' not in coord_str_upper:
                value = -value  # South (shouldn't happen for Bhutan)
            else:
                value = abs(value)
        elif 88 <= value <= 92:
            # Longitude - should be East
            if 'W' in coord_str_upper and 'E' not in coord_str_upper:
                value = -value  # West (shouldn't happen for Bhutan)
            else:
                value = abs(value)
        else:
            # Default to positive for Bhutan region
            value = abs(value)
            
        return value
        
    except (ValueError, TypeError):
        return None


def extract_numeric(x) -> Optional[float]:
    """Extract numeric value from string"""
    if pd.isna(x):
        return None
    x_str = re.sub(r'[^\d.\-]', '', str(x))
    try:
        return float(x_str) if x_str else None
    except ValueError:
        return None


def process_gps_file(
    file_path: Path,
    elephant_id: str,
    logger: Optional[Any] = None
) -> pd.DataFrame:
    """
    Process a single GPS collar data file
    
    Args:
        file_path: Path to GPS data file
        elephant_id: Identifier for the elephant
        logger: Logger instance
        
    Returns:
        Processed DataFrame
    """
    if logger:
        logger.info(f"Processing {elephant_id}: {file_path.name}")
    
    # Read CSV with latin-1 encoding to handle special characters
    try:
        df = pd.read_csv(file_path, encoding='latin-1')
    except UnicodeDecodeError:
        df = pd.read_csv(file_path, encoding='cp1252')
    
    if logger:
        logger.info(f"  Loaded {len(df)} records from {elephant_id}")
    
    # Identify column names (they vary by collar manufacturer)
    column_mapping = {}
    
    for col in df.columns:
        col_lower = str(col).lower()
        if 'time' in col_lower or 'stamp' in col_lower or 'utc' in col_lower:
            column_mapping['datetime'] = col
        elif 'lat' in col_lower:
            column_mapping['latitude'] = col
        elif 'lon' in col_lower or 'long' in col_lower:
            column_mapping['longitude'] = col
        elif 'hdop' in col_lower or 'dop' in col_lower:
            column_mapping['hdop'] = col
        elif 'satellite' in col_lower:
            column_mapping['satellites'] = col
        elif 'battery' in col_lower or 'voltage' in col_lower:
            column_mapping['battery'] = col
        elif 'temperature' in col_lower or 'temp' in col_lower:
            column_mapping['temperature'] = col
        elif 'speed' in col_lower:
            column_mapping['speed'] = col
    
    # Create standardized DataFrame
    processed = pd.DataFrame(index=df.index.copy())
    processed['id'] = elephant_id
    
    # Parse datetime
    if 'datetime' in column_mapping:
        datetime_col = column_mapping['datetime']
        # Strip trailing " UTC" suffix from strings like "2026/04/01 13:42:37 UTC"
        raw_dt = df[datetime_col].astype(str).str.replace(r'\s*UTC\s*$', '', regex=True)
        # Try multiple datetime formats (most specific first)
        for fmt in [
            "%Y/%m/%d %H:%M:%S",
            "%Y-%m-%d %H:%M:%S",
            "%d-%m-%Y %H:%M:%S",
            "%d/%m/%Y %H:%M:%S",
        ]:
            try:
                processed['datetime_utc'] = pd.to_datetime(
                    raw_dt, format=fmt, utc=True
                )
                break
            except Exception:
                continue
        else:
            # Fallback to pandas inference
            processed['datetime_utc'] = pd.to_datetime(raw_dt, utc=True)
        
        # Convert to local timezone
        processed['datetime_local'] = processed['datetime_utc'].dt.tz_convert(TIMEZONE_STR)
    
    # Parse coordinates
    if 'latitude' in column_mapping:
        lat_raw = df[column_mapping['latitude']].apply(parse_coordinate)
        processed['latitude'] = lat_raw
    
    if 'longitude' in column_mapping:
        lon_raw = df[column_mapping['longitude']].apply(parse_coordinate)
        processed['longitude'] = lon_raw
    
    # Parse other fields
    if 'hdop' in column_mapping:
        processed['hdop'] = df[column_mapping['hdop']].apply(extract_numeric)
    
    if 'satellites' in column_mapping:
        processed['satellites'] = df[column_mapping['satellites']].apply(extract_numeric)
    
    if 'battery' in column_mapping:
        processed['battery_voltage'] = df[column_mapping['battery']].apply(extract_numeric)
    
    if 'temperature' in column_mapping:
        processed['temperature'] = df[column_mapping['temperature']].apply(extract_numeric)
    
    if 'speed' in column_mapping:
        processed['speed_kmh'] = df[column_mapping['speed']].apply(extract_numeric)
    
    return processed


def clean_gps_data(
    df: pd.DataFrame,
    params: Any,
    logger: Optional[Any] = None
) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    """
    Clean GPS telemetry data
    
    Args:
        df: Raw GPS DataFrame
        params: Analysis parameters
        logger: Logger instance
        
    Returns:
        Tuple of (cleaned DataFrame, cleaning report)
    """
    report = {
        "original_records": len(df),
        "invalid_coordinates_removed": 0,
        "out_of_bounds_removed": 0,
        "hdop_filtered": 0,
        "speed_violations_removed": 0,
        "duplicates_removed": 0,
        "final_records": 0
    }
    
    df_clean = df.copy()
    
    # 1. Remove invalid coordinates
    valid_coords = (
        df_clean['latitude'].notna() & 
        df_clean['longitude'].notna() &
        (df_clean['latitude'] != 0) &
        (df_clean['longitude'] != 0) &
        (df_clean['latitude'].abs() > params.invalid_coord_threshold) &
        (df_clean['longitude'].abs() > params.invalid_coord_threshold)
    )
    n_invalid = (~valid_coords).sum()
    if n_invalid > 0 and logger:
        logger.info(f"  Removing {n_invalid} invalid coordinate records")
    df_clean = df_clean[valid_coords]
    report["invalid_coordinates_removed"] = n_invalid
    
    # 2. Filter by study area bounding box
    in_bounds = (
        (df_clean['longitude'] >= STUDY_AREA_BBOX["xmin"]) &
        (df_clean['longitude'] <= STUDY_AREA_BBOX["xmax"]) &
        (df_clean['latitude'] >= STUDY_AREA_BBOX["ymin"]) &
        (df_clean['latitude'] <= STUDY_AREA_BBOX["ymax"])
    )
    n_out = (~in_bounds).sum()
    if n_out > 0 and logger:
        logger.info(f"  Removing {n_out} records outside study area")
    df_clean = df_clean[in_bounds]
    report["out_of_bounds_removed"] = n_out
    
    # 3. HDOP filtering
    if 'hdop' in df_clean.columns:
        hdop_valid = df_clean['hdop'] <= params.hdop_threshold
        n_hdop = (~hdop_valid).sum()
        if n_hdop > 0 and logger:
            logger.info(f"  Removing {n_hdop} records with HDOP > {params.hdop_threshold}")
        df_clean = df_clean[hdop_valid]
        report["hdop_filtered"] = n_hdop
    
    # 4. Remove duplicates
    n_duplicates = df_clean.duplicated(subset=['id', 'datetime_utc']).sum()
    if n_duplicates > 0 and logger:
        logger.info(f"  Removing {n_duplicates} duplicate records")
    df_clean = df_clean.drop_duplicates(subset=['id', 'datetime_utc'], keep='first')
    report["duplicates_removed"] = int(n_duplicates)
    
    # 5. Speed filtering (biological threshold)
    df_clean = df_clean.sort_values(['id', 'datetime_utc']).reset_index(drop=True)
    
    speed_violations = pd.Series(False, index=df_clean.index)
    
    for elephant_id in df_clean['id'].unique():
        mask = df_clean['id'] == elephant_id
        elephant_data = df_clean[mask].copy()
        
        if len(elephant_data) < 2:
            continue
        
        # Calculate distances between consecutive points
        coords = list(zip(elephant_data['latitude'], elephant_data['longitude']))
        times = elephant_data['datetime_utc']
        
        from geopy.distance import geodesic

        elephant_indices = elephant_data.index.tolist()
        for i in range(1, len(elephant_data)):
            try:
                dist_m = geodesic(coords[i-1], coords[i]).meters
                time_diff_h = (times.iloc[i] - times.iloc[i-1]).total_seconds() / 3600
                
                if time_diff_h > 0:
                    speed_kmh = (dist_m / 1000) / time_diff_h
                    if speed_kmh > params.speed_threshold_kmh:
                        speed_violations.loc[elephant_indices[i]] = True
            except Exception:
                continue
    
    n_speed = speed_violations.sum()
    if n_speed > 0 and logger:
        logger.info(f"  Removing {n_speed} speed violation records")
    df_clean = df_clean[~speed_violations]
    report["speed_violations_removed"] = int(n_speed)
    
    report["final_records"] = len(df_clean)
    
    return df_clean, report


def convert_to_sf(
    df: pd.DataFrame,
    crs: str = "EPSG:4326"
) -> gpd.GeoDataFrame:
    """
    Convert DataFrame to GeoDataFrame
    
    Args:
        df: DataFrame with latitude/longitude
        crs: Coordinate reference system
        
    Returns:
        GeoDataFrame
    """
    gdf = gpd.GeoDataFrame(
        df,
        geometry=gpd.points_from_xy(df.longitude, df.latitude),
        crs=crs
    )
    return gdf


def transform_crs(
    gdf: gpd.GeoDataFrame,
    target_crs: str = "EPSG:5266"
) -> gpd.GeoDataFrame:
    """
    Transform GeoDataFrame to target CRS
    
    Args:
        gdf: Input GeoDataFrame
        target_crs: Target CRS
        
    Returns:
        Transformed GeoDataFrame
    """
    gdf_transformed = gdf.to_crs(target_crs)
    gdf_transformed['x_utm'] = gdf_transformed.geometry.x
    gdf_transformed['y_utm'] = gdf_transformed.geometry.y
    return gdf_transformed


# ============================================================================
# Main Analysis
# ============================================================================

def main():
    """Main analysis function"""
    
    # Create directories
    create_directories()
    
    # Initialize run context
    with RunContext(
        script_id="01_clean_gps_data",
        project_root=PROJECT_ROOT,
        seed=params.seed,
        timezone=TIMEZONE_STR
    ) as ctx:
        
        logger = ctx.logger
        logger.info("=" * 60)
        logger.info("GPS Data Cleaning Pipeline")
        logger.info("=" * 60)
        
        # Find all GPS files
        gps_files = sorted(COLLARING_DATA_DIR.glob("GMC_*.csv"))
        logger.info(f"Found {len(gps_files)} GPS files")
        
        if not gps_files:
            logger.error("No GPS files found in collaring_data directory")
            raise FileNotFoundError("No GPS data files found")
        
        # Process each file
        all_data = []
        processing_reports = {}
        
        for gps_file in progress_bar(gps_files, desc="Processing GPS files"):
            elephant_id = gps_file.stem  # e.g., "GMC_01"
            
            try:
                df = process_gps_file(gps_file, elephant_id, logger)
                all_data.append(df)
                processing_reports[elephant_id] = {
                    "records_loaded": len(df),
                    "status": "success"
                }
            except Exception as e:
                logger.error(f"Error processing {gps_file}: {e}")
                processing_reports[elephant_id] = {
                    "status": "error",
                    "error": str(e)
                }
        
        # Combine all data
        if not all_data:
            raise RuntimeError("No GPS files were processed successfully")

        logger.info("\nCombining data from all elephants...")
        combined_data = pd.concat(all_data, ignore_index=True)
        logger.info(f"Total records: {len(combined_data)}")
        
        # Clean combined data
        logger.info("\nCleaning GPS data...")
        cleaned_data, cleaning_report = clean_gps_data(combined_data, params, logger)
        
        # Convert to GeoDataFrame
        logger.info("\nConverting to GeoDataFrame...")
        gdf = convert_to_sf(cleaned_data, crs="EPSG:4326")
        gdf = transform_crs(gdf, target_crs="EPSG:5266")
        
        # Summary statistics
        summary_stats = {
            "n_individuals": cleaned_data['id'].nunique(),
            "n_records": len(cleaned_data),
            "date_range": {
                "start": str(cleaned_data['datetime_local'].min()),
                "end": str(cleaned_data['datetime_local'].max())
            },
            "individuals": cleaned_data['id'].unique().tolist(),
            "records_per_individual": cleaned_data.groupby('id').size().to_dict()
        }
        
        logger.info(f"\nSummary Statistics:")
        logger.info(f"  Individuals: {summary_stats['n_individuals']}")
        logger.info(f"  Total records: {summary_stats['n_records']}")
        logger.info(f"  Date range: {summary_stats['date_range']['start']} to {summary_stats['date_range']['end']}")
        
        # Save outputs
        logger.info("\nSaving outputs...")

        # Save as Parquet (preferred format)
        try:
            save_parquet(
                cleaned_data,
                PROCESSED_DATA_DIR / "clean_gps_data.parquet",
                logger
            )
        except ImportError as e:
            logger.warning(f"Parquet save failed: {e}")
            logger.warning("Falling back to CSV only")
        except Exception as e:
            logger.error(f"Unexpected error saving parquet: {e}")
            logger.warning("Falling back to CSV only")

        # Save as CSV (for compatibility)
        try:
            cleaned_data.to_csv(
                PROCESSED_DATA_DIR / "clean_gps_data.csv",
                index=False
            )
            logger.info(f"Saved CSV: {PROCESSED_DATA_DIR / 'clean_gps_data.csv'}")
        except Exception as e:
            logger.error(f"Error saving CSV: {e}")

        # Save GeoDataFrame
        try:
            gdf.to_file(
                PROCESSED_DATA_DIR / "clean_gps_data.gpkg",
                driver="GPKG"
            )
            logger.info(f"Saved GeoPackage: {PROCESSED_DATA_DIR / 'clean_gps_data.gpkg'}")
        except Exception as e:
            logger.error(f"Error saving GeoPackage: {e}")

        # Save QA report
        try:
            qa_report = {
                "timestamp": str(ctx.start_time),
                "processing_reports": processing_reports,
                "cleaning_report": cleaning_report,
                "summary_stats": summary_stats,
                "output_files": [
                    str(PROCESSED_DATA_DIR / "clean_gps_data.parquet"),
                    str(PROCESSED_DATA_DIR / "clean_gps_data.csv"),
                    str(PROCESSED_DATA_DIR / "clean_gps_data.gpkg")
                ]
            }

            save_pickle(
                qa_report,
                REPORTS_DIR / "gps_cleaning_qa_report.pkl",
                logger
            )
        except Exception as e:
            logger.error(f"Error saving QA report: {e}")
        
        # Update context results
        ctx.results["summary_stats"] = summary_stats
        ctx.results["cleaning_report"] = cleaning_report
        
        logger.info("\n" + "=" * 60)
        logger.info("GPS Data Cleaning Complete!")
        logger.info("=" * 60)


if __name__ == "__main__":
    main()
