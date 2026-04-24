# ============================================================================
# CONFIGURATION: Elephant Movement Ecology Analysis (Python)
# PURPOSE: Central configuration module for all analysis scripts
# ============================================================================

import os
from pathlib import Path
from dataclasses import dataclass, field
from typing import Dict, List, Any
import pytz


# ============================================================================
# Project Paths
# ============================================================================

# Derive root from this file's location so the project is portable
PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Raw data - Original source data (DO NOT MODIFY)
RAW_DATA_DIR = PROJECT_ROOT / "02_data" / "raw_data"
COLLARING_DATA_DIR = RAW_DATA_DIR / "raw_movement_data" / "collaring_data" / "Elephant_MEDATA"
CONFLICT_DATA_DIR = RAW_DATA_DIR / "raw_movement_data" / "conflict"

# Environmental data - Downloaded from external sources
ENVIRONMENTAL_DATA_DIR = RAW_DATA_DIR / "environmental_data"

# Legacy subdirectory aliases (kept for backward compatibility)
ELEVATION_DIR = ENVIRONMENTAL_DATA_DIR / "elevation"
LULC_DIR = ENVIRONMENTAL_DATA_DIR / "lulc"
VEGETATION_DIR = ENVIRONMENTAL_DATA_DIR / "vegetation"
CLIMATE_DIR = ENVIRONMENTAL_DATA_DIR / "climate"
RAINFALL_DIR = CLIMATE_DIR / "rainfall"
TEMPERATURE_DIR = CLIMATE_DIR / "temperature"
HYDROLOGY_DIR = ENVIRONMENTAL_DATA_DIR / "hydrology"
INFRASTRUCTURE_DIR = ENVIRONMENTAL_DATA_DIR / "infrastructure"
ANTHROPOGENIC_DIR = ENVIRONMENTAL_DATA_DIR / "anthropogenic"

# ── GEE dataset file paths (all files live directly in ENVIRONMENTAL_DATA_DIR) ──
DEM_FILE              = ENVIRONMENTAL_DATA_DIR / "DEM_SRTM_30m.tif"
ASPECT_FILE           = ENVIRONMENTAL_DATA_DIR / "Aspect_SRTM_30m.tif"
LULC_FILE             = ENVIRONMENTAL_DATA_DIR / "ESA_WorldCover_2021_10m.tif"
LULC_DW_FILE          = ENVIRONMENTAL_DATA_DIR / "DynamicWorld_LabelMode_2023_10m.tif"
CROPS_PROB_FILE       = ENVIRONMENTAL_DATA_DIR / "DynamicWorld_CropsProb_2023_10m.tif"
NDVI_EVI_FILE         = ENVIRONMENTAL_DATA_DIR / "MODIS_MOD13Q1_NDVI_EVI_Mean_2020_2024_250m.tif"
NDVI_STACK_FILE       = ENVIRONMENTAL_DATA_DIR / "MODIS_NDVI_Stack_2020_2024.tif"
RAINFALL_FILE         = ENVIRONMENTAL_DATA_DIR / "CHIRPS_DailyMeanRainfall_2020_2024_5566m.tif"
RAINFALL_TOTAL_FILE   = ENVIRONMENTAL_DATA_DIR / "CHIRPS_TotalRainfall_2020_2024_5566m.tif"
TEMPERATURE_FILE      = ENVIRONMENTAL_DATA_DIR / "ERA5Land_Tmean_2020_2024_11132m.tif"
WATER_OCCURRENCE_FILE = ENVIRONMENTAL_DATA_DIR / "JRC_GSW_Occurrence_30m.tif"
HUMAN_MOD_FILE        = ENVIRONMENTAL_DATA_DIR / "GlobalHumanModification_1000m.tif"
POPULATION_FILE       = ENVIRONMENTAL_DATA_DIR / "WorldPop_2020_100m.tif"
FRICTION_FILE         = ENVIRONMENTAL_DATA_DIR / "MAP_FrictionSurface_2019.tif"
BASEMAP_FILE          = ENVIRONMENTAL_DATA_DIR / "basemap_fixed.tif"
RIVERS_FILE           = ENVIRONMENTAL_DATA_DIR / "HydroSHEDS_FreeFlowingRivers.shp"
ROADS_FILE            = ENVIRONMENTAL_DATA_DIR / "GRIP4_Roads_StudyArea.shp"
OPEN_BUILDINGS_PATTERN = str(ENVIRONMENTAL_DATA_DIR / "OpenBuildings_tile_*.geojson")

# Study area
STUDY_AREA_SHP = ENVIRONMENTAL_DATA_DIR / "study_area.shp"
STUDY_AREA_DIR = ENVIRONMENTAL_DATA_DIR  # files are in the root env dir

# ESA WorldCover class labels
ESA_WORLDCOVER_CLASSES = {
    10: "Tree cover",
    20: "Shrubland",
    30: "Grassland",
    40: "Cropland",
    50: "Built-up",
    60: "Bare/sparse vegetation",
    70: "Snow and ice",
    80: "Permanent water bodies",
    90: "Herbaceous wetland",
    95: "Mangroves",
    100: "Moss and lichen",
}

# Intermediate data - Processed/derived layers
INTERMEDIATE_DIR = PROJECT_ROOT / "02_data" / "intermediate_data"
DERIVED_LAYERS_DIR = INTERMEDIATE_DIR / "derived_layers"

# Processed data - Analysis-ready outputs
PROCESSED_DATA_DIR = PROJECT_ROOT / "02_data" / "processed_data"

# Scripts and outputs
SCRIPTS_DIR = PROJECT_ROOT / "06_analysis" / "scripts"
OUTPUTS_DIR = PROJECT_ROOT / "04_outputs"
PYTHON_OUTPUTS_DIR = OUTPUTS_DIR / "python"
FIGURES_DIR = PYTHON_OUTPUTS_DIR / "figures"
INTERACTIVE_MAPS_DIR = PYTHON_OUTPUTS_DIR / "interactive_maps"
MODELS_DIR = PYTHON_OUTPUTS_DIR / "models"
REPORTS_DIR = PYTHON_OUTPUTS_DIR / "reports"

# Centralized error tracking
ERROR_LOGS_DIR = PYTHON_OUTPUTS_DIR / "error_logs"

# Centralized memory/state tracking
MEMORY_DIR = PYTHON_OUTPUTS_DIR / "pipeline_state"
CHECKPOINTS_DIR = MEMORY_DIR / "checkpoints"
MANIFESTS_DIR = MEMORY_DIR / "manifests"
STATE_DIR = MEMORY_DIR / "state"


# ============================================================================
# CRS and Projection Settings
# ============================================================================

@dataclass
class CRSConfig:
    """Coordinate Reference System configurations"""
    WGS84: str = "EPSG:4326"           # Geographic coordinates
    BHUTAN_NATIONAL: str = "EPSG:5266" # Bhutan National Grid
    UTM_ZONE_46N: str = "EPSG:32646"   # UTM Zone 46N (alternative)


crs = CRSConfig()


# ============================================================================
# Timezone
# ============================================================================

TIMEZONE = pytz.timezone("Asia/Thimphu")
TIMEZONE_STR = "Asia/Thimphu"


# ============================================================================
# Study Area Bounding Box
# ============================================================================

STUDY_AREA_BBOX = {
    "xmin": 89.74599,
    "xmax": 91.14926,
    "ymin": 26.43761,
    "ymax": 27.06734
}


# ============================================================================
# Analysis Parameters
# ============================================================================

@dataclass
class AnalysisParams:
    """Analysis parameters for elephant movement ecology"""
    
    # Movement thresholds
    speed_threshold_kmh: float = 15.0       # Maximum biological speed for elephants
    min_step_length_m: float = 10.0         # Minimum meaningful step length
    max_gap_hours: float = 48.0             # Maximum temporal gap for trajectory
    
    # GPS quality thresholds
    min_satellites: int = 4                 # Minimum satellites for valid fix
    hdop_threshold: float = 5.0             # Maximum HDOP for acceptable accuracy
    invalid_coord_threshold: float = 0.001  # Threshold for (0,0) detection
    
    # Behavioral analysis
    n_behavioral_states: int = 3            # Resting, Foraging, Traveling
    min_fixes_for_hmm: int = 100            # Minimum fixes per individual for HMM
    state_names: List[str] = field(default_factory=lambda: ["Resting", "Foraging", "Traveling"])
    
    # Home range estimation
    hr_percentiles: List[float] = field(default_factory=lambda: [50, 95])
    kde_bandwidth: str = "reference"        # KDE bandwidth selector
    
    # Habitat selection
    buffer_sizes_m: List[int] = field(default_factory=lambda: [50, 100, 500, 1000])
    lag_days: List[int] = field(default_factory=lambda: [0, 3, 7, 14, 30])
    n_available_per_used: int = 20          # For RSF/SSF
    
    # Statistical modeling
    alpha: float = 0.05                     # Significance level
    confidence: float = 0.95                # Confidence level
    cv_folds: int = 5                       # Cross-validation folds
    bootstrap_n: int = 1000                 # Bootstrap iterations
    test_ratio: float = 0.3                 # Train/test split ratio
    
    # Social network
    spatial_threshold_m: float = 100.0      # Co-location spatial threshold
    temporal_threshold_min: float = 15.0    # Co-location temporal threshold
    
    # Connectivity
    cell_size_m: float = 100.0              # Raster cell size
    n_core_areas: int = 5                   # Number of core habitat areas
    corridor_threshold: float = 0.5         # Corridor identification threshold
    
    # Machine learning
    n_trees_rf: int = 500                   # Random Forest trees
    n_trees_gbm: int = 100                  # GBM trees
    learning_rate: float = 0.01
    interaction_depth: int = 3
    xgb_rounds: int = 100
    xgb_max_depth: int = 4
    
    # Random seed for reproducibility
    seed: int = 42


params = AnalysisParams()


# ============================================================================
# Package Requirements
# ============================================================================

REQUIRED_PACKAGES = [
    # Core Data Science
    "numpy", "pandas", "scipy", "sklearn",
    # Spatial Analysis
    "geopandas", "rasterio", "rioxarray", "xarray", "shapely", "pyproj",
    # Statistical Modeling
    "statsmodels", "pygam",
    # Machine Learning
    "xgboost", "lightgbm",
    # Network Analysis
    "networkx",
    # Visualization
    "matplotlib", "seaborn", "contextily", "folium", "plotly",
    # Utilities
    "tqdm", "joblib", "yaml", "dateutil", "pytz", "geopy", "psutil",
]


def check_packages() -> Dict[str, bool]:
    """Check if required packages are installed"""
    import importlib
    package_status = {}
    
    for pkg in REQUIRED_PACKAGES:
        try:
            importlib.import_module(pkg)
            package_status[pkg] = True
        except ImportError:
            package_status[pkg] = False
    
    return package_status


def print_package_status():
    """Print status of required packages"""
    status = check_packages()
    
    installed = [pkg for pkg, ok in status.items() if ok]
    missing = [pkg for pkg, ok in status.items() if not ok]
    
    print(f"Installed packages: {len(installed)}/{len(status)}")
    if missing:
        print(f"Missing packages: {', '.join(missing)}")
        print(f"\nInstall with: pip install {' '.join(missing)}")
    else:
        print("All required packages are installed.")


# ============================================================================
# Utility Functions
# ============================================================================

def create_directories():
    """Create all necessary directories if they don't exist"""
    dirs_to_create = [
        PROCESSED_DATA_DIR,
        PYTHON_OUTPUTS_DIR,
        FIGURES_DIR,
        INTERACTIVE_MAPS_DIR,
        MODELS_DIR,
        REPORTS_DIR,
        INTERMEDIATE_DIR,
        DERIVED_LAYERS_DIR,
        # Centralized error and memory folders
        ERROR_LOGS_DIR,
        MEMORY_DIR,
        CHECKPOINTS_DIR,
        MANIFESTS_DIR,
        STATE_DIR,
    ]

    for dir_path in dirs_to_create:
        dir_path.mkdir(parents=True, exist_ok=True)

    print(f"Verified/created {len(dirs_to_create)} directories")


def set_random_seed(seed: int = 42):
    """Set random seed for reproducibility across all libraries"""
    import numpy as np
    import random
    
    np.random.seed(seed)
    random.seed(seed)
    print(f"Random seed set to: {seed}")


def print_config():
    """Print configuration summary"""
    print("=" * 60)
    print("Elephant Movement Ecology Analysis Configuration (Python)")
    print("=" * 60)
    print(f"Project root: {PROJECT_ROOT}")
    print(f"Raw data dir: {RAW_DATA_DIR}")
    print(f"Environmental data dir: {ENVIRONMENTAL_DATA_DIR}")
    print(f"Processed data dir: {PROCESSED_DATA_DIR}")
    print(f"Outputs dir: {OUTPUTS_DIR}")
    print(f"CRS: Bhutan National Grid (EPSG:5266)")
    print(f"Timezone: {TIMEZONE_STR}")
    print(f"Study area bbox: {STUDY_AREA_BBOX}")
    print(f"Number of behavioral states: {params.n_behavioral_states}")
    print(f"Speed threshold: {params.speed_threshold_kmh} km/h")
    print("=" * 60)


# ============================================================================
# Initialize Configuration
# ============================================================================

if __name__ == "__main__":
    print_config()
    print_package_status()
    create_directories()
