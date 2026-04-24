#!/usr/bin/env python3
"""
Comprehensive Earth Engine Downloader for Elephant Movement Ecology Study

Downloads all required environmental datasets for Asian elephant movement ecology
research in South-Central Bhutan (89.746-91.149°E, 26.438-27.067°N).

Required Datasets:
==================
1. VEGETATION: NDVI & EVI (MODIS MOD13Q1, 250m, 16-day)
2. ELEVATION: SRTM DEM (30m) + derived slope & aspect
3. CLIMATE - RAINFALL: CHIRPS Daily (0.05°, ~5.5km)
4. CLIMATE - TEMPERATURE: ERA5-Land Daily (0.25°, ~11km)
5. LAND COVER: ESA WorldCover 2021 (10m)
6. HYDROLOGY: JRC Global Surface Water (30m)
7. ANTHROPOGENIC: Global Human Modification (1km)
8. BOUNDARIES: Study area, protected areas (WDPA)

Features:
=========
- Automatic retry with exponential backoff (up to 3 attempts)
- Resume from checkpoint (skips successfully downloaded datasets)
- Persistent logging to file + console
- Integration with RunContext for consistent pipeline state
- Download manifest with full audit trail
- Graceful error isolation (one failure doesn't stop others)

Usage:
======
# Install dependencies first:
pip install earthengine-api geemap rasterio geopandas

# Authenticate Earth Engine (one-time):
earthengine authenticate

# Download all datasets:
python download_all_environmental_data.py --all

# Download specific datasets:
python download_all_environmental_data.py --datasets ndvi elevation rainfall

# Custom date range:
python download_all_environmental_data.py --all --start-date 2020-01-01 --end-date 2024-12-31

# Export monthly time-series (for temporal analysis):
python download_all_environmental_data.py --all --monthly

# Overwrite existing files:
python download_all_environmental_data.py --all --overwrite

# Resume from last checkpoint:
python download_all_environmental_data.py --all --resume

Author: Elephant Movement Ecology Project
Date: 2026-04-05
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
import traceback
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

# Add analysis directory to the import path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

try:
    from utils import RunContext, setup_logging  # noqa: E402
    from config import ERROR_LOGS_DIR, CHECKPOINTS_DIR, MANIFESTS_DIR  # noqa: E402
except ImportError:
    RunContext = None
    setup_logging = None
    ERROR_LOGS_DIR = None
    CHECKPOINTS_DIR = None
    MANIFESTS_DIR = None

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

# Study area bounding box (South-Central Bhutan)
STUDY_AREA_BBOX = {
    "xmin": 89.74599,
    "ymin": 26.43761,
    "xmax": 91.14926,
    "ymax": 27.06734,
}

# Default study period (adjust based on your GPS collar data)
DEFAULT_START_DATE = "2020-01-01"
DEFAULT_END_DATE = "2024-12-31"

# Earth Engine dataset asset IDs
EE_ASSETS = {
    "ndvi": "MODIS/061/MOD13Q1",
    "rainfall": "UCSB-CHG/CHIRPS/DAILY",
    "temperature": "ECMWF/ERA5_LAND/DAILY_AGGR",
    "elevation": "USGS/SRTMGL1_003",
    "land_cover": "ESA/WorldCover/v200/2021",
    "surface_water": "JRC/GSW1_4/GlobalSurfaceWater",
    "human_modification": "CSP/HM/GlobalHumanModification",
}

# Output resolutions (meters)
RESOLUTIONS = {
    "ndvi": 250,
    "rainfall": 5566,  # ~0.05 degrees
    "temperature": 11132,  # ~0.1 degrees
    "elevation": 30,
    "land_cover": 10,
    "surface_water": 30,
    "human_modification": 1000,
}

# Dataset display names
DATASET_NAMES = {
    "ndvi": "NDVI/EVI (MODIS)",
    "rainfall": "Rainfall (CHIRPS)",
    "temperature": "Temperature (ERA5-Land)",
    "elevation": "Elevation (SRTM DEM)",
    "land_cover": "Land Use/Land Cover (ESA WorldCover)",
    "surface_water": "Surface Water (JRC GSW)",
    "human_modification": "Human Modification Index",
}

ALL_DATASETS = list(EE_ASSETS.keys())


@dataclass
class DownloadResult:
    """Track download results for manifest."""

    dataset: str
    status: str  # "success", "skipped", "failed"
    output_path: Optional[str] = None
    error_message: Optional[str] = None
    traceback: Optional[str] = None
    duration_seconds: float = 0.0
    attempts: int = 1
    metadata: Dict[str, Any] = field(default_factory=dict)


class EarthEngineDownloader:
    """Main class for downloading environmental data from Earth Engine."""

    def __init__(
        self,
        output_dir: Path,
        start_date: date,
        end_date: date,
        bbox: Optional[Dict[str, float]] = None,
        monthly: bool = False,
        overwrite: bool = False,
        authenticate: bool = False,
        resume: bool = False,
        max_retries: int = 3,
    ):
        self.output_dir = Path(output_dir)
        self.start_date = start_date
        self.end_date = end_date
        self.bbox = bbox or STUDY_AREA_BBOX
        self.monthly = monthly
        self.overwrite = overwrite
        self.authenticate = authenticate
        self.resume = resume
        self.max_retries = max_retries

        self.ee = None
        self.geemap = None
        self.region = None
        self.results: List[DownloadResult] = []
        self.logger = None

    def _setup_logger(self, log_dir: Optional[Path] = None) -> logging.Logger:
        """Setup logging with both console and file handlers."""
        logger = logging.getLogger("ee_downloader")
        logger.setLevel(logging.INFO)

        # Clear existing handlers to avoid duplicates
        logger.handlers.clear()

        # Console handler
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setLevel(logging.INFO)
        console_formatter = logging.Formatter(
            "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
        )
        console_handler.setFormatter(console_formatter)
        logger.addHandler(console_handler)

        # File handler for general logs
        if log_dir:
            log_dir.mkdir(parents=True, exist_ok=True)
            log_file = log_dir / f"ee_download_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log"
            file_handler = logging.FileHandler(log_file, encoding="utf-8")
            file_handler.setLevel(logging.DEBUG)
            file_formatter = logging.Formatter(
                "%(asctime)s - %(name)s - %(levelname)s - %(funcName)s:%(lineno)d - %(message)s"
            )
            file_handler.setFormatter(file_formatter)
            logger.addHandler(file_handler)
            logger.info(f"Log file: {log_file}")

        # File handler for ERROR logs (centralized error folder)
        if ERROR_LOGS_DIR:
            error_log_dir = Path(ERROR_LOGS_DIR)
            error_log_dir.mkdir(parents=True, exist_ok=True)
            error_log_file = error_log_dir / f"ee_download_errors_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log"
            
            # Error-only file handler (WARNING and above)
            error_handler = logging.FileHandler(error_log_file, encoding="utf-8")
            error_handler.setLevel(logging.WARNING)
            error_formatter = logging.Formatter(
                "%(asctime)s - %(name)s - %(levelname)s - %(funcName)s:%(lineno)d - %(message)s\n"
                "%(asctime)s - TRACEBACK:\n%(exc_info)s" if "%(exc_info)s" else ""
            )
            error_handler.setFormatter(error_formatter)
            error_handler.addFilter(lambda record: record.levelno >= logging.WARNING)
            logger.addHandler(error_handler)
            logger.info(f"Error log: {error_log_file}")

        return logger

    # ------------------------------------------------------------------
    # Initialization
    # ------------------------------------------------------------------

    def initialize_earth_engine(self) -> None:
        """Initialize Earth Engine with optional authentication."""
        try:
            import ee
            import geemap
        except ImportError as e:
            raise ImportError(
                "Required packages not found. Install with:\n"
                "  pip install earthengine-api geemap"
            ) from e

        self.ee = ee
        self.geemap = geemap

        try:
            ee.Initialize()
            self.logger.info("✓ Earth Engine initialized successfully")
        except Exception as e:
            if self.authenticate:
                self.logger.info("Attempting interactive authentication...")
                try:
                    ee.Authenticate()
                    ee.Initialize()
                    self.logger.info("✓ Earth Engine authenticated and initialized")
                except Exception as auth_error:
                    raise RuntimeError(
                        f"Authentication failed: {auth_error}\n"
                        "Run 'earthengine authenticate' manually first."
                    ) from auth_error
            else:
                raise RuntimeError(
                    f"Earth Engine not initialized: {e}\n"
                    "Run with --authenticate or run 'earthengine authenticate' first."
                ) from e

    def create_output_directories(self) -> None:
        """Create output directory structure."""
        dirs = [
            self.output_dir / "vegetation",
            self.output_dir / "elevation",
            self.output_dir / "climate" / "rainfall",
            self.output_dir / "climate" / "temperature",
            self.output_dir / "land_cover",
            self.output_dir / "hydrology",
            self.output_dir / "anthropogenic",
            self.output_dir / "boundaries",
            self.output_dir / "intermediate" / "derived",
        ]

        for dir_path in dirs:
            dir_path.mkdir(parents=True, exist_ok=True)

        self.logger.info(f"✓ Output directories created under {self.output_dir}")

    def setup_region(self) -> None:
        """Convert bounding box to Earth Engine geometry."""
        bbox = self.bbox
        self.region = self.ee.Geometry.Rectangle(
            [bbox["xmin"], bbox["ymin"], bbox["xmax"], bbox["ymax"]]
        )
        self.logger.info(
            f"✓ Study region defined: {bbox['xmin']:.3f},{bbox['ymin']:.3f} to "
            f"{bbox['xmax']:.3f},{bbox['ymax']:.3f}"
        )

    # ------------------------------------------------------------------
    # Export helpers
    # ------------------------------------------------------------------

    def export_raster(
        self,
        image: Any,
        output_path: Path,
        scale: int,
        description: str = "",
    ) -> DownloadResult:
        """Export a single Earth Engine image to GeoTIFF with retry logic."""
        start_time = time.time()
        output_path = Path(output_path)

        # Check if file exists (checkpoint resume)
        if output_path.exists() and not self.overwrite:
            file_size = output_path.stat().st_size
            self.logger.info(f"⊘ Skipping {output_path.name} (exists, {file_size / 1024:.1f} KB)")
            return DownloadResult(
                dataset=output_path.stem,
                status="skipped",
                output_path=str(output_path),
                duration_seconds=0.0,
                attempts=0,
                metadata={"file_size_bytes": file_size},
            )

        # Retry with exponential backoff
        last_error = None
        for attempt in range(1, self.max_retries + 1):
            try:
                self.logger.info(
                    f"↓ Exporting {description or output_path.name} "
                    f"(attempt {attempt}/{self.max_retries})..."
                )
                output_path.parent.mkdir(parents=True, exist_ok=True)

                # Use geemap to export
                self.geemap.ee_export_image(
                    image=image,
                    filename=str(output_path),
                    scale=scale,
                    region=self.region,
                    crs="EPSG:4326",
                    file_per_band=False,
                )

                # Verify file was created and has content
                if not output_path.exists():
                    raise RuntimeError("File was not created after export")
                
                file_size = output_path.stat().st_size
                if file_size == 0:
                    raise RuntimeError("Export created empty file")

                duration = time.time() - start_time
                self.logger.info(
                    f"✓ Exported {output_path.name} ({duration:.1f}s, {file_size / 1024:.1f} KB)"
                )

                return DownloadResult(
                    dataset=output_path.stem,
                    status="success",
                    output_path=str(output_path),
                    duration_seconds=duration,
                    attempts=attempt,
                    metadata={"file_size_bytes": file_size},
                )

            except Exception as e:
                last_error = e
                duration = time.time() - start_time
                
                if attempt < self.max_retries:
                    wait_time = 2 ** (attempt - 1)  # Exponential backoff: 2s, 4s, 8s
                    self.logger.warning(
                        f"⚠ Attempt {attempt} failed: {e}\n"
                        f"   Retrying in {wait_time}s..."
                    )
                    time.sleep(wait_time)
                else:
                    self.logger.error(
                        f"✗ Failed to export {output_path.name} after {attempt} attempts: {e}"
                    )
                    self.logger.debug(f"Traceback:\n{traceback.format_exc()}")

        # All retries exhausted
        return DownloadResult(
            dataset=output_path.stem,
            status="failed",
            error_message=str(last_error),
            traceback=traceback.format_exc(),
            duration_seconds=time.time() - start_time,
            attempts=self.max_retries,
        )

    # ------------------------------------------------------------------
    # Dataset downloaders
    # ------------------------------------------------------------------

    def download_ndvi_evi(self) -> List[DownloadResult]:
        """Download NDVI and EVI from MODIS MOD13Q1."""
        self.logger.info("\n" + "=" * 60)
        self.logger.info("Downloading NDVI/EVI (MODIS MOD13Q1)")
        self.logger.info("=" * 60)

        results = []
        start_iso = self.start_date.isoformat()
        end_iso = (self.end_date + timedelta(days=1)).isoformat()

        try:
            # Build NDVI composite
            ndvi_collection = (
                self.ee.ImageCollection(EE_ASSETS["ndvi"])
                .filterBounds(self.region)
                .filterDate(start_iso, end_iso)
                .select(["NDVI", "EVI"])
            )

            count = int(ndvi_collection.size().getInfo())
            if count == 0:
                raise ValueError(
                    f"No MODIS imagery found for {start_iso} to {end_iso}"
                )

            self.logger.info(f"  Found {count} MODIS scenes")

            # Study period composite
            ndvi_mean = ndvi_collection.select("NDVI").mean().multiply(0.0001)
            evi_mean = ndvi_collection.select("EVI").mean().multiply(0.0001)

            # Combined NDVI-EVI image
            ndvi_evi = (
                ndvi_mean.rename("ndvi")
                .addBands(evi_mean.rename("evi"))
                .toFloat()
                .clip(self.region)
            )

            output_path = self.output_dir / "vegetation" / "ndvi_evi_study_period.tif"
            result = self.export_raster(
                ndvi_evi,
                output_path,
                RESOLUTIONS["ndvi"],
                "NDVI/EVI Study Period Composite",
            )
            results.append(result)

            # Annual composites (optional)
            if self.monthly:
                current = date(self.start_date.year, 1, 1)
                end_exclusive = self.end_date + timedelta(days=1)

                while current < end_exclusive:
                    if current.month == 12:
                        next_month = date(current.year + 1, 1, 1)
                    else:
                        next_month = date(current.year, current.month + 1, 1)

                    window_start = max(current, self.start_date).isoformat()
                    window_end = min(next_month, end_exclusive).isoformat()

                    if current < end_exclusive:
                        monthly_collection = ndvi_collection.filterDate(
                            window_start, window_end
                        )
                        if int(monthly_collection.size().getInfo()) > 0:
                            monthly_ndvi = (
                                monthly_collection.select("NDVI")
                                .mean()
                                .multiply(0.0001)
                            )
                            monthly_evi = (
                                monthly_collection.select("EVI")
                                .mean()
                                .multiply(0.0001)
                            )

                            monthly_image = (
                                monthly_ndvi.rename("ndvi")
                                .addBands(monthly_evi.rename("evi"))
                                .toFloat()
                                .clip(self.region)
                            )

                            output_path = (
                                self.output_dir
                                / "vegetation"
                                / f"ndvi_evi_{current.strftime('%Y-%m')}.tif"
                            )
                            result = self.export_raster(
                                monthly_image,
                                output_path,
                                RESOLUTIONS["ndvi"],
                                f"NDVI/EVI {current.strftime('%Y-%m')}",
                            )
                            results.append(result)

                    current = next_month

        except Exception as e:
            self.logger.error(f"✗ NDVI/EVI download failed: {e}")
            results.append(
                DownloadResult(
                    dataset="ndvi_evi", status="failed", error_message=str(e)
                )
            )

        return results

    def download_elevation(self) -> List[DownloadResult]:
        """Download SRTM DEM and derive slope/aspect."""
        self.logger.info("\n" + "=" * 60)
        self.logger.info("Downloading Elevation (SRTM DEM)")
        self.logger.info("=" * 60)

        results = []

        try:
            # Download DEM
            dem = (
                self.ee.Image(EE_ASSETS["elevation"])
                .select("elevation")
                .clip(self.region)
            )

            output_path = self.output_dir / "elevation" / "srtm_dem_30m.tif"
            result = self.export_raster(
                dem, output_path, RESOLUTIONS["elevation"], "SRTM DEM"
            )
            results.append(result)

            # Derive slope
            self.logger.info("  Computing slope from DEM...")
            slope = self.ee.Terrain.slope(dem).clip(self.region)

            output_path = self.output_dir / "intermediate" / "derived" / "slope.tif"
            result = self.export_raster(
                slope, output_path, RESOLUTIONS["elevation"], "Slope"
            )
            results.append(result)

            # Derive aspect
            self.logger.info("  Computing aspect from DEM...")
            aspect = self.ee.Terrain.aspect(dem).clip(self.region)

            output_path = self.output_dir / "intermediate" / "derived" / "aspect.tif"
            result = self.export_raster(
                aspect, output_path, RESOLUTIONS["elevation"], "Aspect"
            )
            results.append(result)

        except Exception as e:
            self.logger.error(f"✗ Elevation download failed: {e}")
            results.append(
                DownloadResult(
                    dataset="elevation", status="failed", error_message=str(e)
                )
            )

        return results

    def download_rainfall(self) -> List[DownloadResult]:
        """Download rainfall from CHIRPS Daily."""
        self.logger.info("\n" + "=" * 60)
        self.logger.info("Downloading Rainfall (CHIRPS Daily)")
        self.logger.info("=" * 60)

        results = []
        start_iso = self.start_date.isoformat()
        end_iso = (self.end_date + timedelta(days=1)).isoformat()

        try:
            collection = (
                self.ee.ImageCollection(EE_ASSETS["rainfall"])
                .filterBounds(self.region)
                .filterDate(start_iso, end_iso)
                .select("precipitation")
            )

            count = int(collection.size().getInfo())
            if count == 0:
                raise ValueError(
                    f"No CHIRPS imagery found for {start_iso} to {end_iso}"
                )

            self.logger.info(f"  Found {count} CHIRPS daily images")

            # Study period mean rainfall
            rainfall_mean = collection.mean().rename("rainfall_mean").toFloat().clip(self.region)

            output_path = (
                self.output_dir / "climate" / "rainfall" / "rainfall_mean.tif"
            )
            result = self.export_raster(
                rainfall_mean,
                output_path,
                RESOLUTIONS["rainfall"],
                "Rainfall Mean",
            )
            results.append(result)

            # Study period total rainfall
            rainfall_total = collection.sum().rename("rainfall_total").toFloat().clip(self.region)

            output_path = (
                self.output_dir / "climate" / "rainfall" / "rainfall_total.tif"
            )
            result = self.export_raster(
                rainfall_total,
                output_path,
                RESOLUTIONS["rainfall"],
                "Rainfall Total",
            )
            results.append(result)

            # Monthly exports (optional)
            if self.monthly:
                current = date(self.start_date.year, 1, 1)
                end_exclusive = self.end_date + timedelta(days=1)

                while current < end_exclusive:
                    if current.month == 12:
                        next_month = date(current.year + 1, 1, 1)
                    else:
                        next_month = date(current.year, current.month + 1, 1)

                    window_start = max(current, self.start_date).isoformat()
                    window_end = min(next_month, end_exclusive).isoformat()

                    if current < end_exclusive:
                        monthly_collection = collection.filterDate(
                            window_start, window_end
                        )
                        if int(monthly_collection.size().getInfo()) > 0:
                            monthly_rainfall = (
                                monthly_collection.sum()
                                .rename("rainfall")
                                .toFloat()
                                .clip(self.region)
                            )

                            output_path = (
                                self.output_dir
                                / "climate"
                                / "rainfall"
                                / f"rainfall_{current.strftime('%Y-%m')}.tif"
                            )
                            result = self.export_raster(
                                monthly_rainfall,
                                output_path,
                                RESOLUTIONS["rainfall"],
                                f"Rainfall {current.strftime('%Y-%m')}",
                            )
                            results.append(result)

                    current = next_month

        except Exception as e:
            self.logger.error(f"✗ Rainfall download failed: {e}")
            results.append(
                DownloadResult(
                    dataset="rainfall", status="failed", error_message=str(e)
                )
            )

        return results

    def download_temperature(self) -> List[DownloadResult]:
        """Download temperature from ERA5-Land."""
        self.logger.info("\n" + "=" * 60)
        self.logger.info("Downloading Temperature (ERA5-Land Daily)")
        self.logger.info("=" * 60)

        results = []
        start_iso = self.start_date.isoformat()
        end_iso = (self.end_date + timedelta(days=1)).isoformat()

        try:
            collection = (
                self.ee.ImageCollection(EE_ASSETS["temperature"])
                .filterBounds(self.region)
                .filterDate(start_iso, end_iso)
                .select("temperature_2m")
            )

            count = int(collection.size().getInfo())
            if count == 0:
                raise ValueError(
                    f"No ERA5-Land imagery found for {start_iso} to {end_iso}"
                )

            self.logger.info(f"  Found {count} ERA5-Land daily images")

            # Study period mean temperature (convert Kelvin to Celsius)
            temp_mean = (
                collection.mean()
                .subtract(273.15)
                .rename("temperature_mean")
                .toFloat()
                .clip(self.region)
            )

            output_path = (
                self.output_dir / "climate" / "temperature" / "temperature_mean.tif"
            )
            result = self.export_raster(
                temp_mean,
                output_path,
                RESOLUTIONS["temperature"],
                "Temperature Mean",
            )
            results.append(result)

            # Temperature min and max
            temp_min = (
                collection.min()
                .subtract(273.15)
                .rename("temperature_min")
                .toFloat()
                .clip(self.region)
            )

            output_path = (
                self.output_dir / "climate" / "temperature" / "temperature_min.tif"
            )
            result = self.export_raster(
                temp_min,
                output_path,
                RESOLUTIONS["temperature"],
                "Temperature Min",
            )
            results.append(result)

            temp_max = (
                collection.max()
                .subtract(273.15)
                .rename("temperature_max")
                .toFloat()
                .clip(self.region)
            )

            output_path = (
                self.output_dir / "climate" / "temperature" / "temperature_max.tif"
            )
            result = self.export_raster(
                temp_max,
                output_path,
                RESOLUTIONS["temperature"],
                "Temperature Max",
            )
            results.append(result)

            # Monthly exports (optional)
            if self.monthly:
                current = date(self.start_date.year, 1, 1)
                end_exclusive = self.end_date + timedelta(days=1)

                while current < end_exclusive:
                    if current.month == 12:
                        next_month = date(current.year + 1, 1, 1)
                    else:
                        next_month = date(current.year, current.month + 1, 1)

                    window_start = max(current, self.start_date).isoformat()
                    window_end = min(next_month, end_exclusive).isoformat()

                    if current < end_exclusive:
                        monthly_collection = collection.filterDate(
                            window_start, window_end
                        )
                        if int(monthly_collection.size().getInfo()) > 0:
                            monthly_temp = (
                                monthly_collection.mean()
                                .subtract(273.15)
                                .rename("temperature")
                                .toFloat()
                                .clip(self.region)
                            )

                            output_path = (
                                self.output_dir
                                / "climate"
                                / "temperature"
                                / f"temperature_{current.strftime('%Y-%m')}.tif"
                            )
                            result = self.export_raster(
                                monthly_temp,
                                output_path,
                                RESOLUTIONS["temperature"],
                                f"Temperature {current.strftime('%Y-%m')}",
                            )
                            results.append(result)

                    current = next_month

        except Exception as e:
            self.logger.error(f"✗ Temperature download failed: {e}")
            results.append(
                DownloadResult(
                    dataset="temperature", status="failed", error_message=str(e)
                )
            )

        return results

    def download_land_cover(self) -> List[DownloadResult]:
        """Download ESA WorldCover land use/land cover."""
        self.logger.info("\n" + "=" * 60)
        self.logger.info("Downloading Land Use/Land Cover (ESA WorldCover 2021)")
        self.logger.info("=" * 60)

        results = []

        try:
            lulc = (
                self.ee.Image(EE_ASSETS["land_cover"])
                .select("Map")
                .clip(self.region)
            )

            output_path = (
                self.output_dir / "land_cover" / "esa_worldcover_2021.tif"
            )
            result = self.export_raster(
                lulc,
                output_path,
                RESOLUTIONS["land_cover"],
                "ESA WorldCover 2021",
            )
            results.append(result)

        except Exception as e:
            self.logger.error(f"✗ Land cover download failed: {e}")
            results.append(
                DownloadResult(
                    dataset="land_cover", status="failed", error_message=str(e)
                )
            )

        return results

    def download_surface_water(self) -> List[DownloadResult]:
        """Download JRC Global Surface Water occurrence."""
        self.logger.info("\n" + "=" * 60)
        self.logger.info("Downloading Surface Water (JRC GSW)")
        self.logger.info("=" * 60)

        results = []

        try:
            # Water occurrence layer (shows % of time water is present)
            water = (
                self.ee.Image(EE_ASSETS["surface_water"])
                .select("occurrence")
                .clip(self.region)
            )

            output_path = (
                self.output_dir / "hydrology" / "water_occurrence.tif"
            )
            result = self.export_raster(
                water,
                output_path,
                RESOLUTIONS["surface_water"],
                "Water Occurrence",
            )
            results.append(result)

            # Seasonal layer (if available)
            try:
                seasonal = (
                    self.ee.Image(EE_ASSETS["surface_water"])
                    .select("seasonality")
                    .clip(self.region)
                )

                output_path = (
                    self.output_dir / "hydrology" / "water_seasonality.tif"
                )
                result = self.export_raster(
                    seasonal,
                    output_path,
                    RESOLUTIONS["surface_water"],
                    "Water Seasonality",
                )
                results.append(result)
            except Exception as e:
                self.logger.warning(f"  Could not download water seasonality: {e}")

        except Exception as e:
            self.logger.error(f"✗ Surface water download failed: {e}")
            results.append(
                DownloadResult(
                    dataset="surface_water", status="failed", error_message=str(e)
                )
            )

        return results

    def download_human_modification(self) -> List[DownloadResult]:
        """Download Global Human Modification index."""
        self.logger.info("\n" + "=" * 60)
        self.logger.info("Downloading Human Modification Index")
        self.logger.info("=" * 60)

        results = []

        try:
            human_mod = (
                self.ee.Image(EE_ASSETS["human_modification"])
                .select("gHM")
                .clip(self.region)
            )

            output_path = (
                self.output_dir / "anthropogenic" / "human_modification.tif"
            )
            result = self.export_raster(
                human_mod,
                output_path,
                RESOLUTIONS["human_modification"],
                "Human Modification",
            )
            results.append(result)

        except Exception as e:
            self.logger.error(f"✗ Human modification download failed: {e}")
            results.append(
                DownloadResult(
                    dataset="human_modification",
                    status="failed",
                    error_message=str(e),
                )
            )

        return results

    # ------------------------------------------------------------------
    # Download orchestrator
    # ------------------------------------------------------------------

    def download_datasets(self, datasets: List[str]) -> List[DownloadResult]:
        """Download requested datasets with checkpoint resume."""
        all_results = []
        completed_datasets = []

        # Load checkpoint if resume mode is enabled
        if self.resume:
            checkpoint = self.load_checkpoint()
            if checkpoint:
                completed = checkpoint.get("completed_datasets", [])
                self.logger.info(f"Resuming from checkpoint: {len(completed)} datasets already completed")
                
                # Skip completed datasets
                remaining_datasets = [d for d in datasets if d not in completed]
                if len(remaining_datasets) < len(datasets):
                    self.logger.info(f"Skipping: {', '.join(d for d in datasets if d in completed)}")
                    self.logger.info(f"Remaining: {', '.join(remaining_datasets) if remaining_datasets else 'none'}")
                    datasets = remaining_datasets
            else:
                self.logger.info("No valid checkpoint found, starting from scratch")

        downloaders = {
            "ndvi": self.download_ndvi_evi,
            "elevation": self.download_elevation,
            "rainfall": self.download_rainfall,
            "temperature": self.download_temperature,
            "land_cover": self.download_land_cover,
            "surface_water": self.download_surface_water,
            "human_modification": self.download_human_modification,
        }

        for dataset in datasets:
            if dataset not in downloaders:
                self.logger.error(f"✗ Unknown dataset: {dataset}")
                all_results.append(
                    DownloadResult(
                        dataset=dataset,
                        status="failed",
                        error_message=f"Unknown dataset: {dataset}",
                    )
                )
                continue

            try:
                self.logger.info(f"\n{'='*60}")
                self.logger.info(f"Processing dataset: {DATASET_NAMES.get(dataset, dataset)}")
                self.logger.info(f"{'='*60}")
                
                results = downloaders[dataset]()
                all_results.extend(results)
                
                # Check if all results for this dataset succeeded or were skipped
                dataset_success = all(r.status in ("success", "skipped") for r in results)
                if dataset_success:
                    completed_datasets.append(dataset)
                    self.save_checkpoint(completed_datasets)
                else:
                    self.logger.warning(f"Dataset {dataset} had failures, not saving checkpoint")
                    
            except Exception as e:
                self.logger.error(f"✗ Failed to download {dataset}: {e}")
                self.logger.debug(f"Traceback:\n{traceback.format_exc()}")
                all_results.append(
                    DownloadResult(
                        dataset=dataset,
                        status="failed",
                        error_message=str(e),
                        traceback=traceback.format_exc(),
                    )
                )

        return all_results

    # ------------------------------------------------------------------
    # Checkpoint management
    # ------------------------------------------------------------------

    def _get_checkpoint_path(self) -> Path:
        """Get checkpoint file path from centralized memory folder."""
        # Use centralized folder if available
        if CHECKPOINTS_DIR:
            checkpoint_dir = Path(CHECKPOINTS_DIR)
        else:
            checkpoint_dir = self.output_dir / ".checkpoints"
        
        checkpoint_dir.mkdir(parents=True, exist_ok=True)
        return checkpoint_dir / "ee_download_checkpoint.json"

    def save_checkpoint(self, completed_datasets: List[str]) -> None:
        """Save checkpoint of completed datasets to centralized memory folder."""
        checkpoint = {
            "timestamp": datetime.now().isoformat(),
            "script": "download_all_environmental_data",
            "completed_datasets": completed_datasets,
            "start_date": self.start_date.isoformat(),
            "end_date": self.end_date.isoformat(),
            "monthly": self.monthly,
            "max_retries": self.max_retries,
        }
        checkpoint_path = self._get_checkpoint_path()
        checkpoint_path.write_text(json.dumps(checkpoint, indent=2), encoding="utf-8")
        self.logger.debug(f"Checkpoint saved to {checkpoint_path}: {len(completed_datasets)} datasets completed")

    def load_checkpoint(self) -> Optional[Dict[str, Any]]:
        """Load checkpoint if exists and matches current configuration."""
        checkpoint_path = self._get_checkpoint_path()
        
        if not checkpoint_path.exists():
            return None

        try:
            checkpoint = json.loads(checkpoint_path.read_text(encoding="utf-8"))
            
            # Verify checkpoint matches current configuration
            if (
                checkpoint.get("start_date") != self.start_date.isoformat()
                or checkpoint.get("end_date") != self.end_date.isoformat()
                or checkpoint.get("monthly") != self.monthly
            ):
                self.logger.warning("Checkpoint configuration mismatch, ignoring")
                return None

            self.logger.info(f"Loaded checkpoint from {checkpoint_path}")
            return checkpoint
        except Exception as e:
            self.logger.warning(f"Failed to load checkpoint from {checkpoint_path}: {e}")
            return None

    # ------------------------------------------------------------------
    # Reporting
    # ------------------------------------------------------------------

    def save_manifest(self, results: List[DownloadResult]) -> Path:
        """Save download manifest to centralized memory folder."""
        manifest = {
            "download_date": datetime.now().isoformat(),
            "script": "download_all_environmental_data",
            "study_area": self.bbox,
            "study_period": {
                "start": self.start_date.isoformat(),
                "end": self.end_date.isoformat(),
            },
            "monthly_exports": self.monthly,
            "retry_config": {
                "max_retries": self.max_retries,
                "backoff_strategy": "exponential",
            },
            "datasets": [
                {
                    "dataset": r.dataset,
                    "status": r.status,
                    "output_path": r.output_path,
                    "error_message": r.error_message,
                    "traceback": r.traceback if r.status == "failed" else None,
                    "duration_seconds": round(r.duration_seconds, 2),
                    "attempts": r.attempts,
                    "metadata": r.metadata,
                }
                for r in results
            ],
            "summary": {
                "total": len(results),
                "success": sum(1 for r in results if r.status == "success"),
                "skipped": sum(1 for r in results if r.status == "skipped"),
                "failed": sum(1 for r in results if r.status == "failed"),
                "total_duration_seconds": round(sum(r.duration_seconds for r in results), 2),
            },
        }

        # Save to centralized manifests folder
        if MANIFESTS_DIR:
            manifest_dir = Path(MANIFESTS_DIR)
        else:
            manifest_dir = self.output_dir / "manifests"
        
        manifest_dir.mkdir(parents=True, exist_ok=True)
        manifest_path = manifest_dir / f"ee_download_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

        # Also save a copy in output dir for easy access
        output_manifest = self.output_dir / "download_manifest.json"
        output_manifest.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

        self.logger.info(f"✓ Manifest saved to {manifest_path}")
        self.logger.info(f"✓ Copy saved to {output_manifest}")
        return manifest_path

    def print_summary(self, results: List[DownloadResult]) -> None:
        """Print download summary."""
        self.logger.info("\n" + "=" * 60)
        self.logger.info("DOWNLOAD SUMMARY")
        self.logger.info("=" * 60)

        success = [r for r in results if r.status == "success"]
        skipped = [r for r in results if r.status == "skipped"]
        failed = [r for r in results if r.status == "failed"]

        self.logger.info(f"\n✓ Successful: {len(success)}")
        for r in success:
            retry_info = f" ({r.attempts} attempt{'s' if r.attempts != 1 else ''})" if r.attempts > 1 else ""
            file_size = r.metadata.get("file_size_bytes", 0)
            size_str = f", {file_size / 1024:.1f} KB" if file_size else ""
            self.logger.info(f"  ✓ {r.dataset}: {r.output_path}{retry_info}{size_str}")

        if skipped:
            self.logger.info(f"\n⊘ Skipped (exist): {len(skipped)}")
            for r in skipped:
                file_size = r.metadata.get("file_size_bytes", 0)
                size_str = f" ({file_size / 1024:.1f} KB)" if file_size else ""
                self.logger.info(f"  ⊘ {r.dataset}: {r.output_path}{size_str}")

        if failed:
            self.logger.info(f"\n✗ Failed: {len(failed)}")
            for r in failed:
                self.logger.info(f"  ✗ {r.dataset}: {r.error_message}")
                self.logger.info(f"     Attempts: {r.attempts}")
                if r.traceback:
                    self.logger.debug(f"  Traceback:\n{r.traceback}")

        total_duration = sum(r.duration_seconds for r in results)
        self.logger.info(f"\n⏱ Total time: {total_duration:.1f}s")
        self.logger.info("=" * 60)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def parse_args() -> argparse.Namespace:
    """Parse command line arguments."""
    parser = argparse.ArgumentParser(
        description="Download environmental datasets from Google Earth Engine",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Download all datasets
  python download_all_environmental_data.py --all

  # Download specific datasets
  python download_all_environmental_data.py --datasets ndvi elevation rainfall

  # Custom date range with monthly exports
  python download_all_environmental_data.py --all --start 2020-01-01 --end 2024-12-31 --monthly

  # Overwrite existing files
  python download_all_environmental_data.py --all --overwrite
        """,
    )

    parser.add_argument(
        "--all",
        action="store_true",
        help="Download all environmental datasets",
    )

    parser.add_argument(
        "--datasets",
        nargs="+",
        choices=ALL_DATASETS,
        help="Specific datasets to download",
    )

    parser.add_argument(
        "--start-date",
        type=str,
        default=DEFAULT_START_DATE,
        help=f"Study period start date (YYYY-MM-DD, default: {DEFAULT_START_DATE})",
    )

    parser.add_argument(
        "--end-date",
        type=str,
        default=DEFAULT_END_DATE,
        help=f"Study period end date (YYYY-MM-DD, default: {DEFAULT_END_DATE})",
    )

    parser.add_argument(
        "--monthly",
        action="store_true",
        help="Export monthly time-series in addition to study-period composites",
    )

    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Overwrite existing raster files",
    )

    parser.add_argument(
        "--authenticate",
        action="store_true",
        help="Attempt interactive Earth Engine authentication",
    )

    parser.add_argument(
        "--output-dir",
        type=str,
        default="environmental_data",
        help="Output directory (default: environmental_data)",
    )

    parser.add_argument(
        "--resume",
        action="store_true",
        help="Resume from last checkpoint (skips successfully downloaded datasets)",
    )

    parser.add_argument(
        "--max-retries",
        type=int,
        default=3,
        help="Maximum retry attempts per failed export (default: 3)",
    )

    return parser.parse_args()


def main():
    """Main entry point."""
    args = parse_args()

    # Determine datasets to download
    if args.all:
        datasets = ALL_DATASETS
    elif args.datasets:
        datasets = args.datasets
    else:
        print("Error: Specify --all or --datasets")
        print(f"Available datasets: {', '.join(ALL_DATASETS)}")
        sys.exit(1)

    print("\n" + "=" * 60)
    print("Earth Engine Environmental Data Downloader")
    print("=" * 60)
    print(f"Datasets: {', '.join(datasets)}")
    print(f"Date range: {args.start_date} to {args.end_date}")
    print(f"Monthly exports: {args.monthly}")
    print(f"Overwrite existing: {args.overwrite}")
    print(f"Resume from checkpoint: {args.resume}")
    print(f"Max retries: {args.max_retries}")
    print(f"Output directory: {args.output_dir}")
    print("=" * 60 + "\n")

    # Parse dates
    start_date = date.fromisoformat(args.start_date)
    end_date = date.fromisoformat(args.end_date)

    output_dir = Path(args.output_dir)
    
    # Use centralized folders if available
    if ERROR_LOGS_DIR:
        logs_dir = Path(ERROR_LOGS_DIR)
    else:
        logs_dir = output_dir / "reports"
    
    logs_dir.mkdir(parents=True, exist_ok=True)

    # Use RunContext if available
    if RunContext:
        ctx = RunContext(
            script_id="ee_download_all",
            project_root=Path(__file__).resolve().parent.parent.parent,
            seed=42,
            timezone="Asia/Thimphu",
        )
        ctx.__enter__()
        logger = ctx.logger
    else:
        ctx = None
        logger = logging.getLogger("ee_download")

    downloader = None
    try:
        # Create downloader
        downloader = EarthEngineDownloader(
            output_dir=output_dir,
            start_date=start_date,
            end_date=end_date,
            monthly=args.monthly,
            overwrite=args.overwrite,
            authenticate=args.authenticate,
            resume=args.resume,
            max_retries=args.max_retries,
        )
        
        # Setup logger with file output (uses centralized error folder)
        downloader.logger = downloader._setup_logger(log_dir=logs_dir)

        # Initialize
        downloader.create_output_directories()
        downloader.initialize_earth_engine()
        downloader.setup_region()

        # Download
        results = downloader.download_datasets(datasets)

        # Report
        downloader.print_summary(results)
        manifest_path = downloader.save_manifest(results)

        # Save to RunContext results if available
        if ctx:
            ctx.results["download_manifest"] = str(manifest_path)
            ctx.results["datasets"] = datasets
            ctx.results["summary"] = {
                "total": len(results),
                "success": sum(1 for r in results if r.status == "success"),
                "skipped": sum(1 for r in results if r.status == "skipped"),
                "failed": sum(1 for r in results if r.status == "failed"),
            }

        # Exit code
        failed_count = sum(1 for r in results if r.status == "failed")
        if failed_count > 0:
            sys.exit(1)

    except Exception as e:
        print(f"\n✗ Download failed: {e}")
        if downloader and downloader.logger:
            downloader.logger.debug(f"Traceback:\n{traceback.format_exc()}")
        sys.exit(1)
    finally:
        # Clean up RunContext
        if ctx:
            ctx.__exit__(None, None, None)


if __name__ == "__main__":
    main()
