# ============================================================================
# UTILITIES: Elephant Movement Ecology Analysis (Python)
# PURPOSE: Utility functions and helpers for analysis scripts
# ============================================================================

import json
import logging
import os
import pickle
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

import numpy as np
import pandas as pd
import pytz
import geopandas as gpd


# ============================================================================
# Logging Setup
# ============================================================================

def setup_logging(
    script_name: Union[str, Path],
    log_dir: Optional[Path] = None,
    level: int = logging.INFO
) -> logging.Logger:
    """
    Setup logging for analysis scripts.

    Can be called as:
      setup_logging("01_clean_gps_data", log_dir=some_dir)
      setup_logging(Path("reports/10_advanced_habitat_selection_20260101.log"))
    """
    # Support Path-as-first-arg calling convention used by scripts 10-23
    if isinstance(script_name, Path):
        log_file_override: Optional[Path] = script_name
        script_name = script_name.stem  # e.g. "10_advanced_habitat_selection_20260101"
        if log_dir is None:
            log_dir = log_file_override.parent
    else:
        log_file_override = None

    logger = logging.getLogger(script_name)
    logger.setLevel(level)
    
    # Clear existing handlers
    logger.handlers = []
    
    # Console handler
    console_handler = logging.StreamHandler()
    console_handler.setLevel(level)
    console_formatter = logging.Formatter(
        '%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    )
    console_handler.setFormatter(console_formatter)
    logger.addHandler(console_handler)
    
    # File handler
    if log_dir:
        log_dir.mkdir(parents=True, exist_ok=True)
        if log_file_override is not None:
            log_file = log_file_override
        else:
            log_file = log_dir / f"{script_name}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log"
        file_handler = logging.FileHandler(log_file)
        file_handler.setLevel(level)
        file_formatter = logging.Formatter(
            '%(asctime)s - %(name)s - %(levelname)s - %(funcName)s:%(lineno)d - %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S'
        )
        file_handler.setFormatter(file_formatter)
        logger.addHandler(file_handler)
    
    return logger


# ============================================================================
# Run Context
# ============================================================================

class RunContext:
    """Context manager for analysis script execution"""
    
    def __init__(
        self,
        script_id: str,
        project_root: Optional[Path] = None,
        seed: int = 42,
        timezone: str = "Asia/Thimphu"
    ):
        self.script_id = script_id
        self.project_root = project_root
        self.seed = seed
        self.timezone = pytz.timezone(timezone)
        self.start_time = None
        self.end_time = None
        self.logger = None
        self.results = {}
        self.errors = []
        
    def __enter__(self):
        self.start_time = datetime.now(self.timezone)
        np.random.seed(self.seed)

        # Route run logs to REPORTS_DIR; errors will be re-routed in __exit__
        from config import REPORTS_DIR
        self._reports_dir = REPORTS_DIR
        self.logger = setup_logging(self.script_id, log_dir=REPORTS_DIR)
        
        self.logger.info(f"Starting {self.script_id}")
        self.logger.info(f"Start time: {self.start_time}")
        self.logger.info(f"Random seed: {self.seed}")
        
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        self.end_time = datetime.now(self.timezone)
        duration = self.end_time - self.start_time
        
        if exc_type is not None:
            self.logger.error(f"Script failed with error: {exc_val}")
            self.errors.append({
                "type": str(exc_type),
                "value": str(exc_val),
                "traceback": str(exc_tb)
            })
        else:
            self.logger.info(f"Script completed successfully")
            
        self.logger.info(f"End time: {self.end_time}")
        self.logger.info(f"Duration: {duration}")
        
        # Save run summary
        self._save_run_summary(duration)
        
        return False  # Don't suppress exceptions
    
    def _save_run_summary(self, duration):
        """Save run summary JSON to REPORTS_DIR; on failure also copy to ERROR_LOGS_DIR."""
        from config import REPORTS_DIR, ERROR_LOGS_DIR

        summary = {
            "script_id": self.script_id,
            "start_time": str(self.start_time),
            "end_time": str(self.end_time),
            "duration_seconds": duration.total_seconds(),
            "status": "failed" if self.errors else "success",
            "seed": self.seed,
            "timezone": str(self.timezone),
            "results": self.results,
            "errors": self.errors,
        }

        # Always write to reports dir
        REPORTS_DIR.mkdir(parents=True, exist_ok=True)
        summary_file = REPORTS_DIR / f"{self.script_id}_run_summary.json"
        with open(summary_file, "w") as fh:
            json.dump(summary, fh, indent=2, default=str)

        # On failure, also write a copy to the dedicated error logs dir
        if self.errors:
            ERROR_LOGS_DIR.mkdir(parents=True, exist_ok=True)
            error_file = ERROR_LOGS_DIR / f"{self.script_id}_error.json"
            with open(error_file, "w") as fh:
                json.dump(summary, fh, indent=2, default=str)


# ============================================================================
# Canonical data loaders
# ============================================================================

def _canonical_utc_timestamp(series: pd.Series) -> pd.Series:
    """Return second-precision UTC timestamps as strings for safe joins."""
    ts = pd.to_datetime(series, errors="coerce", utc=True)
    return ts.dt.strftime("%Y-%m-%d %H:%M:%S")


def load_study_area(
    target_crs: Optional[str] = None,
    logger: Optional[logging.Logger] = None,
) -> Optional[gpd.GeoDataFrame]:
    """Load the study-area polygon, optionally projected to ``target_crs``."""
    from config import STUDY_AREA_SHP

    if not STUDY_AREA_SHP.exists():
        if logger:
            logger.warning("Study area file not found: %s", STUDY_AREA_SHP)
        return None

    study_area = gpd.read_file(STUDY_AREA_SHP)
    if target_crs and study_area.crs is not None:
        study_area = study_area.to_crs(target_crs)
    return study_area


def load_conflict_geodata(
    target_crs: str = "EPSG:5266",
    logger: Optional[logging.Logger] = None,
) -> gpd.GeoDataFrame:
    """Load the elephant conflict incident table as a projected GeoDataFrame."""
    from config import CONFLICT_DATA_DIR

    conflict_file = CONFLICT_DATA_DIR / "HWC_Species_Elephant_clean.csv"
    if not conflict_file.exists():
        raise FileNotFoundError(f"Conflict file not found: {conflict_file}")

    df = pd.read_csv(conflict_file)
    lon_col = "longitude" if "longitude" in df.columns else "lon"
    lat_col = "latitude" if "latitude" in df.columns else "lat"

    gdf = gpd.GeoDataFrame(
        df.copy(),
        geometry=gpd.points_from_xy(df[lon_col], df[lat_col]),
        crs="EPSG:4326",
    )
    if target_crs:
        gdf = gdf.to_crs(target_crs)
    return gdf


def load_canonical_movement_gdf(
    target_crs: str = "EPSG:5266",
    logger: Optional[logging.Logger] = None,
) -> gpd.GeoDataFrame:
    """
    Load analysis-ready movement data and harmonize old Python and current R schemas.

    The returned GeoDataFrame contains, when available:
    ``id``, ``datetime_local``, ``datetime_utc``, ``longitude``, ``latitude``,
    ``x``, ``y``, ``step_length_m``, ``turning_angle_rad``, ``speed_kmh``,
    and ``state_name``.
    """
    from config import PROCESSED_DATA_DIR, TIMEZONE_STR

    env_file = PROCESSED_DATA_DIR / "gps_with_environmental.parquet"
    clean_file = PROCESSED_DATA_DIR / "clean_gps_data.parquet"
    metrics_file = PROCESSED_DATA_DIR / "movement_metrics.parquet"
    states_csv = PROCESSED_DATA_DIR / "behavioral_states.csv"
    states_parquet = PROCESSED_DATA_DIR / "behavioral_states.parquet"

    base: pd.DataFrame
    if env_file.exists():
        base = pd.read_parquet(env_file)
    elif clean_file.exists():
        base = pd.read_parquet(clean_file)
    else:
        raise FileNotFoundError("Neither gps_with_environmental.parquet nor clean_gps_data.parquet exists")

    base = base.copy()
    rename_map = {
        "elephant_id": "id",
        "lon": "longitude",
        "lat": "latitude",
        "battery": "battery_voltage",
    }
    for old, new in rename_map.items():
        if old in base.columns and new not in base.columns:
            base = base.rename(columns={old: new})

    if "id" not in base.columns:
        raise KeyError("Canonical movement loader could not find an individual ID column")

    if "datetime_utc" in base.columns:
        base["datetime_utc"] = pd.to_datetime(base["datetime_utc"], errors="coerce", utc=True)
    elif "timestamp" in base.columns:
        base["datetime_utc"] = pd.to_datetime(base["timestamp"], errors="coerce", utc=True)
    else:
        base["datetime_utc"] = pd.NaT

    if "datetime_local" in base.columns:
        base["datetime_local"] = pd.to_datetime(base["datetime_local"], errors="coerce", utc=True).dt.tz_convert(TIMEZONE_STR)
    else:
        base["datetime_local"] = base["datetime_utc"].dt.tz_convert(TIMEZONE_STR)

    merge_source = base["datetime_utc"].copy()
    if merge_source.isna().any():
        merge_source = merge_source.where(
            merge_source.notna(),
            base["datetime_local"].dt.tz_convert("UTC"),
        )
    base["merge_timestamp"] = _canonical_utc_timestamp(merge_source)

    canonical = base

    if metrics_file.exists():
        metrics = pd.read_parquet(metrics_file).copy()
        metrics = metrics.rename(columns={
            "elephant_id": "id",
            "step_length_": "step_length_m",
            "turning_angle_": "turning_angle_rad",
            "time_step_": "time_step_h",
            "nsd_": "nsd_m2",
            "step": "step_length_m",
            "angle": "turning_angle_rad",
        })
        if "id" not in metrics.columns:
            metrics["id"] = metrics.get("elephant_id")
        metrics_time_col = (
            "timestamp" if "timestamp" in metrics.columns else
            "datetime_utc" if "datetime_utc" in metrics.columns else
            "datetime_local"
        )
        metrics["merge_timestamp"] = _canonical_utc_timestamp(metrics[metrics_time_col])

        keep_cols = [
            c for c in [
                "id", "merge_timestamp", "x", "y", "step_length_m",
                "turning_angle_rad", "time_step_h", "nsd_m2",
                "displacement_rate_m_min",
            ] if c in metrics.columns
        ]
        canonical = canonical.merge(
            metrics[keep_cols].drop_duplicates(subset=["id", "merge_timestamp"]),
            on=["id", "merge_timestamp"],
            how="left",
        )

    states: Optional[pd.DataFrame] = None
    if states_csv.exists():
        states = pd.read_csv(states_csv)
    elif states_parquet.exists():
        states = pd.read_parquet(states_parquet)

    if states is not None:
        states = states.copy()
        if "id" not in states.columns and "elephant_id" in states.columns:
            states = states.rename(columns={"elephant_id": "id"})
        elif "id" in states.columns and "elephant_id" in states.columns:
            states = states.drop(columns=["elephant_id"])
        if "id" not in states.columns:
            states["id"] = states.get("elephant_id")
        time_col = (
            "timestamp" if "timestamp" in states.columns else
            "datetime_utc" if "datetime_utc" in states.columns else
            "datetime_local"
        )
        states["merge_timestamp"] = _canonical_utc_timestamp(states[time_col])
        state_cols = [
            c for c in ["id", "merge_timestamp", "state", "behavioral_state", "state_name"]
            if c in states.columns
        ]
        canonical = canonical.merge(
            states[state_cols].drop_duplicates(subset=["id", "merge_timestamp"]),
            on=["id", "merge_timestamp"],
            how="left",
        )

    if {"x", "y"}.issubset(canonical.columns) and canonical[["x", "y"]].notna().any().all():
        gdf = gpd.GeoDataFrame(
            canonical,
            geometry=gpd.points_from_xy(canonical["x"], canonical["y"]),
            crs=target_crs,
        )
    elif {"longitude", "latitude"}.issubset(canonical.columns):
        gdf = gpd.GeoDataFrame(
            canonical,
            geometry=gpd.points_from_xy(canonical["longitude"], canonical["latitude"]),
            crs="EPSG:4326",
        ).to_crs(target_crs)
        canonical["x"] = gdf.geometry.x
        canonical["y"] = gdf.geometry.y
        gdf["x"] = canonical["x"]
        gdf["y"] = canonical["y"]
    else:
        raise KeyError("Canonical movement loader could not find usable coordinate columns")

    if "longitude" not in gdf.columns or "latitude" not in gdf.columns:
        lonlat = gdf.to_crs("EPSG:4326")
        gdf["longitude"] = lonlat.geometry.x
        gdf["latitude"] = lonlat.geometry.y

    gdf = gdf.sort_values(["id", "datetime_local", "merge_timestamp"]).reset_index(drop=True)

    if logger:
        logger.info(
            "Canonical movement data loaded: %d fixes, %d elephants",
            len(gdf), gdf["id"].nunique()
        )

    return gdf


# ============================================================================
# Data Quality Checks
# ============================================================================

def check_dataframe_quality(
    df: pd.DataFrame,
    required_columns: List[str],
    logger: Optional[logging.Logger] = None
) -> Dict[str, Any]:
    """
    Check data quality of a DataFrame
    
    Args:
        df: DataFrame to check
        required_columns: List of required column names
        logger: Logger for messages
        
    Returns:
        Dictionary with quality metrics
    """
    if logger is None:
        logger = logging.getLogger(__name__)
    
    quality_report = {
        "n_rows": len(df),
        "n_columns": len(df.columns),
        "required_columns_present": True,
        "missing_columns": [],
        "duplicate_rows": 0,
        "null_counts": {},
        "quality_score": 1.0
    }
    
    # Check required columns
    missing = [col for col in required_columns if col not in df.columns]
    if missing:
        quality_report["required_columns_present"] = False
        quality_report["missing_columns"] = missing
        logger.warning(f"Missing required columns: {missing}")
    
    # Check duplicates
    quality_report["duplicate_rows"] = df.duplicated().sum()
    
    # Check nulls
    null_counts = df.isnull().sum().to_dict()
    quality_report["null_counts"] = {k: v for k, v in null_counts.items() if v > 0}
    
    # Calculate quality score
    total_cells = df.shape[0] * df.shape[1]
    null_cells = df.isnull().sum().sum()
    quality_report["quality_score"] = 1.0 - (null_cells / total_cells) if total_cells > 0 else 0.0
    
    return quality_report


def validate_coordinates(
    df: pd.DataFrame,
    lat_col: str = "latitude",
    lon_col: str = "longitude",
    bbox: Optional[Dict[str, float]] = None,
    logger: Optional[logging.Logger] = None,
    invalid_coord_threshold: float = 0.001,
) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    """
    Validate coordinate data
    
    Args:
        df: DataFrame with coordinates
        lat_col: Latitude column name
        lon_col: Longitude column name
        bbox: Bounding box for validation {xmin, xmax, ymin, ymax}
        logger: Logger for messages
        
    Returns:
        Tuple of (cleaned DataFrame, validation report)
    """
    if logger is None:
        logger = logging.getLogger(__name__)
    
    report = {
        "original_rows": len(df),
        "invalid_coordinates_removed": 0,
        "out_of_bounds_removed": 0,
        "final_rows": 0
    }
    
    df_clean = df.copy()
    
    # Remove invalid coordinates (0, 0) or NaN
    valid_coords = (
        df_clean[lat_col].notna() & 
        df_clean[lon_col].notna() &
        (df_clean[lat_col].abs() > invalid_coord_threshold) &
        (df_clean[lon_col].abs() > invalid_coord_threshold)
    )
    n_invalid = (~valid_coords).sum()
    if n_invalid > 0:
        logger.info(f"Removing {n_invalid} invalid coordinate records")
        df_clean = df_clean[valid_coords]
        report["invalid_coordinates_removed"] = n_invalid
    
    # Check bounding box
    if bbox:
        in_bounds = (
            (df_clean[lon_col] >= bbox["xmin"]) &
            (df_clean[lon_col] <= bbox["xmax"]) &
            (df_clean[lat_col] >= bbox["ymin"]) &
            (df_clean[lat_col] <= bbox["ymax"])
        )
        n_out = (~in_bounds).sum()
        if n_out > 0:
            logger.info(f"Removing {n_out} records outside study area")
            df_clean = df_clean[in_bounds]
            report["out_of_bounds_removed"] = n_out
    
    report["final_rows"] = len(df_clean)
    
    return df_clean, report


def validate_speed(
    df: pd.DataFrame,
    lat_col: str = "latitude",
    lon_col: str = "longitude",
    datetime_col: str = "datetime",
    max_speed_kmh: float = 15.0,
    logger: Optional[logging.Logger] = None,
) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    """
    Validate movement speed against a biological threshold using a fully
    vectorised haversine calculation (O(n) instead of the previous O(n²) loop).

    Args:
        df: DataFrame with movement data.
        lat_col: Latitude column name.
        lon_col: Longitude column name.
        datetime_col: Timestamp column name.
        max_speed_kmh: Maximum biologically plausible speed (km/h).
        logger: Optional logger.

    Returns:
        Tuple of (cleaned DataFrame, validation report dict).
    """
    if logger is None:
        logger = logging.getLogger(__name__)

    report: Dict[str, Any] = {
        "original_rows": len(df),
        "speed_violations_removed": 0,
        "final_rows": 0,
    }

    df_clean = df.copy().sort_values(datetime_col).reset_index(drop=True)

    if len(df_clean) < 2:
        report["final_rows"] = len(df_clean)
        return df_clean, report

    # --- Vectorised haversine -------------------------------------------
    EARTH_RADIUS_KM = 6371.0

    lat_rad = np.radians(df_clean[lat_col].values)
    lon_rad = np.radians(df_clean[lon_col].values)

    dlat = np.diff(lat_rad)
    dlon = np.diff(lon_rad)

    a = (
        np.sin(dlat / 2.0) ** 2
        + np.cos(lat_rad[:-1]) * np.cos(lat_rad[1:]) * np.sin(dlon / 2.0) ** 2
    )
    # Guard against floating-point overshoot before arcsin
    a = np.clip(a, 0.0, 1.0)
    distances_km = 2.0 * EARTH_RADIUS_KM * np.arcsin(np.sqrt(a))

    # Time differences in hours
    times_ns = pd.to_datetime(df_clean[datetime_col]).values.astype(np.int64)
    time_diffs_h = np.diff(times_ns) / 3_600_000_000_000.0  # ns → hours

    # Speed for each step (prepend 0 for the first row which has no predecessor)
    with np.errstate(divide="ignore", invalid="ignore"):
        speeds_kmh = np.where(time_diffs_h > 0, distances_km / time_diffs_h, 0.0)

    all_speeds = np.concatenate([[0.0], speeds_kmh])
    df_clean["_calc_speed_kmh"] = all_speeds

    # Remove violations
    violations = df_clean["_calc_speed_kmh"] > max_speed_kmh
    n_violations = int(violations.sum())

    if n_violations > 0:
        logger.info(f"Removing {n_violations} speed violations (> {max_speed_kmh} km/h)")
        df_clean = df_clean[~violations].copy()
        report["speed_violations_removed"] = n_violations

    df_clean = df_clean.drop(columns=["_calc_speed_kmh"])
    report["final_rows"] = len(df_clean)

    return df_clean, report


# ============================================================================
# File I/O Utilities
# ============================================================================

def save_parquet(df: pd.DataFrame, filepath: Path, logger: Optional[logging.Logger] = None):
    """Save DataFrame to Parquet format"""
    if logger:
        logger.info(f"Saving to {filepath}")
    filepath.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(filepath, index=False)


def load_parquet(filepath: Path, logger: Optional[logging.Logger] = None) -> pd.DataFrame:
    """Load DataFrame from Parquet format"""
    if logger:
        logger.info(f"Loading from {filepath}")
    return pd.read_parquet(filepath)


def save_pickle(obj: Any, filepath: Path, logger: Optional[logging.Logger] = None):
    """Save object to pickle format"""
    if logger:
        logger.info(f"Saving to {filepath}")
    filepath.parent.mkdir(parents=True, exist_ok=True)
    with open(filepath, 'wb') as f:
        pickle.dump(obj, f)


def load_pickle(filepath: Path, logger: Optional[logging.Logger] = None) -> Any:
    """Load object from pickle format"""
    if logger:
        logger.info(f"Loading from {filepath}")
    with open(filepath, 'rb') as f:
        return pickle.load(f)


def save_geojson(gdf, filepath: Path, logger: Optional[logging.Logger] = None):
    """Save GeoDataFrame to GeoJSON format"""
    if logger:
        logger.info(f"Saving to {filepath}")
    filepath.parent.mkdir(parents=True, exist_ok=True)
    gdf.to_file(filepath, driver="GeoJSON")


def load_geojson(filepath: Path, logger: Optional[logging.Logger] = None):
    """Load GeoDataFrame from GeoJSON format"""
    if logger:
        logger.info(f"Loading from {filepath}")
    import geopandas as gpd
    return gpd.read_file(filepath)


# ============================================================================
# Progress Tracking
# ============================================================================

def progress_bar(iterable, total: Optional[int] = None, desc: str = "Processing"):
    """Progress bar wrapper using tqdm"""
    from tqdm import tqdm
    return tqdm(iterable, total=total, desc=desc)


# ============================================================================
# Memory Management
# ============================================================================

def report_memory_usage():
    """Report current memory usage"""
    import psutil
    process = psutil.Process(os.getpid())
    memory_mb = process.memory_info().rss / 1024 / 1024
    logging.info(f"Memory usage: {memory_mb:.2f} MB")
    return memory_mb


# ============================================================================
# Time Handling
# ============================================================================

def parse_datetime(
    dt_str: Union[str, pd.Series],
    format_str: str = "%Y-%m-%d %H:%M:%S",
    timezone: str = "Asia/Thimphu"
) -> Union[pd.Timestamp, pd.Series]:
    """
    Parse datetime string with timezone
    
    Args:
        dt_str: Datetime string or Series
        format_str: Datetime format
        timezone: Target timezone
        
    Returns:
        Parsed datetime with timezone
    """
    tz = pytz.timezone(timezone)
    
    if isinstance(dt_str, pd.Series):
        return pd.to_datetime(dt_str, format=format_str).dt.tz_localize('UTC').dt.tz_convert(timezone)
    else:
        return pd.Timestamp(dt_str, tz='UTC').tz_convert(timezone)


def parse_coordinate(coord_str: Optional[str]) -> Optional[float]:
    """
    Parse coordinate strings that may include hemisphere suffixes or artefacts.

    The collar CSVs include values like ``25.730593°S`` or ``028.219198°E``.
    For the Bhutan workflow we preserve hemisphere signs when explicitly present
    and otherwise return the numeric value.
    """
    if coord_str is None or pd.isna(coord_str):
        return None

    cleaned = str(coord_str).strip()
    if cleaned in {"", "(-)"}:
        return None

    cleaned = re.sub(r"[^\d.\-NSEWnsew\s]", "", cleaned)
    match = re.search(r"-?\d+(?:\.\d+)?", cleaned)
    if not match:
        return None

    try:
        value = float(match.group())
    except ValueError:
        return None

    upper = cleaned.upper()
    if "S" in upper and "N" not in upper:
        value = -abs(value)
    elif "W" in upper and "E" not in upper:
        value = -abs(value)
    else:
        value = abs(value) if not str(match.group()).startswith("-") else value

    return value


# ============================================================================
# Initialize Module
# ============================================================================

if __name__ == "__main__":
    # Test utilities
    print("Testing utilities module...")
    
    # Test logging
    logger = setup_logging("test_utils", log_dir=Path("./test_logs"))
    logger.info("Test log message")
    
    # Test context
    print("\nTesting RunContext...")
    with RunContext("test_script", Path(".")) as ctx:
        ctx.logger.info("Running test within context")
        ctx.results["test_metric"] = 0.95
    
    print("\nAll tests passed!")
