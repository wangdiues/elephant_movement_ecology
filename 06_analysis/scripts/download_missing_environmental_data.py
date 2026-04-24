#!/usr/bin/env python3
"""
Download the project's Earth Engine-compatible environmental datasets.

This script audits the environmental requirements declared in the repository
and downloads the subset that can be sourced directly from Google Earth Engine.
It also records the remaining non-Earth-Engine dependencies in the output
manifest so the gap is explicit.

Earth Engine datasets covered here:

- Elevation: SRTM 30 m
- Land cover: ESA WorldCover 2021
- Vegetation indices: MODIS MOD13Q1 NDVI and EVI
- Rainfall: UCSB CHIRPS Daily
- Temperature: ECMWF ERA5-Land Daily Aggregated
- Surface water: JRC Global Surface Water occurrence
- Settlements proxy: GHSL built-up surface
- Anthropogenic pressure: CSP Global Human Modification
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

import geopandas as gpd
import pandas as pd
from shapely.geometry import box, mapping

# Add analysis directory to the import path.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config import (  # noqa: E402
    ANTHROPOGENIC_DIR,
    COLLARING_DATA_DIR,
    ELEVATION_DIR,
    HYDROLOGY_DIR,
    INFRASTRUCTURE_DIR,
    LULC_DIR,
    PROJECT_ROOT,
    PROCESSED_DATA_DIR,
    RAINFALL_DIR,
    REPORTS_DIR,
    STUDY_AREA_BBOX,
    STUDY_AREA_SHP,
    TEMPERATURE_DIR,
    TIMEZONE_STR,
    VEGETATION_DIR,
    create_directories,
    crs,
    params,
)
from utils import RunContext  # noqa: E402


SETTLEMENT_PROXY_DIR = INFRASTRUCTURE_DIR / "settlement_proxy"

REQUIRED_ENVIRONMENTAL_DATASETS: Dict[str, Dict[str, Any]] = {
    "elevation": {
        "delivery": "earth_engine",
        "source": "USGS/SRTMGL1_003",
        "description": "Digital elevation model (30 m SRTM DEM).",
        "output": str(ELEVATION_DIR / "srtm_elevation.tif"),
    },
    "lulc": {
        "delivery": "earth_engine",
        "source": "ESA/WorldCover/v200",
        "description": "Land use / land cover map (ESA WorldCover 2021, 10 m).",
        "output": str(LULC_DIR / "esa_worldcover_2021.tif"),
    },
    "ndvi": {
        "delivery": "earth_engine",
        "source": "MODIS/061/MOD13Q1",
        "description": "Mean NDVI composite over the study period.",
        "output": str(VEGETATION_DIR / "ndvi_study_period_mean.tif"),
    },
    "evi": {
        "delivery": "earth_engine",
        "source": "MODIS/061/MOD13Q1",
        "description": "Mean EVI composite over the study period.",
        "output": str(VEGETATION_DIR / "evi_study_period_mean.tif"),
    },
    "rainfall": {
        "delivery": "earth_engine",
        "source": "UCSB-CHG/CHIRPS/DAILY",
        "description": "Rainfall composite from CHIRPS Daily.",
        "output": str(RAINFALL_DIR / "rainfall_study_period_mean.tif"),
    },
    "temperature": {
        "delivery": "earth_engine",
        "source": "ECMWF/ERA5_LAND/DAILY_AGGR",
        "description": "Air temperature composite from ERA5-Land daily aggregates.",
        "output": str(TEMPERATURE_DIR / "temperature_study_period_mean.tif"),
    },
    "surface_water": {
        "delivery": "earth_engine",
        "source": "JRC/GSW1_4/GlobalSurfaceWater",
        "description": "Surface-water occurrence raster from JRC Global Surface Water.",
        "output": str(HYDROLOGY_DIR / "water_occurrence.tif"),
    },
    "settlements": {
        "delivery": "earth_engine_proxy",
        "source": "JRC/GHSL/P2023A/GHS_BUILT_S",
        "description": (
            "Settlement proxy from GHSL built-up surface. This is a raster proxy, "
            "not a building-footprint vector replacement."
        ),
        "output": str(SETTLEMENT_PROXY_DIR / "ghsl_built_surface_2020.tif"),
    },
    "human_footprint": {
        "delivery": "earth_engine",
        "source": "CSP/HM/GlobalHumanModification",
        "description": "Anthropogenic pressure raster from Global Human Modification.",
        "output": str(ANTHROPOGENIC_DIR / "human_footprint.tif"),
    },
    "roads": {
        "delivery": "external",
        "source": "OpenStreetMap",
        "description": "Road network vector for distance-to-road covariates.",
    },
}

DATASET_CHOICES = tuple(
    name
    for name, meta in REQUIRED_ENVIRONMENTAL_DATASETS.items()
    if meta["delivery"] in {"earth_engine", "earth_engine_proxy"}
)
EXTERNAL_DATASET_CHOICES = tuple(
    name
    for name, meta in REQUIRED_ENVIRONMENTAL_DATASETS.items()
    if meta["delivery"] == "external"
)


@dataclass(frozen=True)
class DateWindow:
    """Date window with an Earth Engine-friendly end-exclusive bound."""

    label: str
    start: date
    end_exclusive: date


def parse_args() -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(
        description=(
            "Download the Earth Engine-compatible environmental datasets required "
            "by the elephant movement ecology workflow."
        )
    )
    parser.add_argument(
        "--datasets",
        nargs="+",
        choices=DATASET_CHOICES + ("all",),
        default=["all"],
        help="Datasets to download. Default: every supported Earth Engine dataset.",
    )
    parser.add_argument(
        "--start-date",
        help="Inclusive start date in YYYY-MM-DD. Defaults to the collar-data minimum date.",
    )
    parser.add_argument(
        "--end-date",
        help="Inclusive end date in YYYY-MM-DD. Defaults to the collar-data maximum date.",
    )
    parser.add_argument(
        "--monthly",
        action="store_true",
        help="Also export monthly rasters for time-series datasets.",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Overwrite existing raster files instead of skipping them.",
    )
    parser.add_argument(
        "--authenticate",
        action="store_true",
        help="Attempt interactive Earth Engine authentication if initialization fails.",
    )
    parser.add_argument(
        "--project",
        default=None,
        help=(
            "Google Cloud project ID for Earth Engine (e.g. 'my-gee-project'). "
            "Required by modern GEE unless already set in application default credentials."
        ),
    )
    parser.add_argument(
        "--service-account-key",
        default=None,
        metavar="PATH",
        help=(
            "Path to a GEE service-account JSON key file. "
            "When provided, authentication uses the service account instead of OAuth."
        ),
    )
    parser.add_argument(
        "--settlement-year",
        type=int,
        default=2020,
        help=(
            "GHSL built-surface year for the settlement proxy. Must be one of "
            "1975, 1980, ..., 2030. Default: 2020."
        ),
    )
    parser.add_argument(
        "--human-footprint-asset",
        default="CSP/HM/GlobalHumanModification",
        help=(
            "Earth Engine asset ID for the anthropogenic pressure layer. "
            "Default: CSP/HM/GlobalHumanModification"
        ),
    )
    return parser.parse_args()


def ensure_download_directories() -> None:
    """Create the directories needed by the downloader."""
    create_directories()
    for path in (
        ELEVATION_DIR,
        LULC_DIR,
        VEGETATION_DIR,
        RAINFALL_DIR,
        TEMPERATURE_DIR,
        HYDROLOGY_DIR,
        SETTLEMENT_PROXY_DIR,
        ANTHROPOGENIC_DIR,
    ):
        path.mkdir(parents=True, exist_ok=True)


def load_study_area(logger: Any) -> gpd.GeoDataFrame:
    """Load the study-area polygon or fall back to the configured bounding box."""
    if STUDY_AREA_SHP.exists():
        gdf = gpd.read_file(STUDY_AREA_SHP)
        logger.info("Loaded study area from %s", STUDY_AREA_SHP)
    else:
        geometry = box(
            STUDY_AREA_BBOX["xmin"],
            STUDY_AREA_BBOX["ymin"],
            STUDY_AREA_BBOX["xmax"],
            STUDY_AREA_BBOX["ymax"],
        )
        gdf = gpd.GeoDataFrame({"name": ["study_area"]}, geometry=[geometry], crs=crs.WGS84)
        logger.warning(
            "Study area shapefile not found at %s; falling back to configured bounding box.",
            STUDY_AREA_SHP,
        )

    if gdf.crs is None:
        gdf = gdf.set_crs(crs.WGS84)

    return gdf.to_crs(crs.WGS84)


def study_area_to_ee_geometry(ee: Any, study_area: gpd.GeoDataFrame) -> Any:
    """Convert the study area GeoDataFrame into an Earth Engine geometry."""
    merged = study_area.union_all()
    return ee.Geometry(mapping(merged))


def _candidate_datetime_columns(columns: Iterable[str]) -> List[str]:
    """Return date-like columns ordered by relevance."""
    preferred = [
        "datetime_utc",
        "datetime_local",
        "datetime",
        "timestamp",
        "Timestamp",
        "Time Stamp UTC",
    ]
    dynamic = [
        column
        for column in columns
        if column not in preferred and any(token in column.lower() for token in ("time", "date"))
    ]
    return preferred + dynamic


def _extract_date_range(table: pd.DataFrame) -> Optional[Tuple[date, date]]:
    """Extract a minimum and maximum date from the first parseable datetime column."""
    for column in _candidate_datetime_columns(table.columns):
        try:
            parsed = pd.to_datetime(table[column], errors="coerce", utc=True)
        except Exception:
            continue

        parsed = parsed.dropna()
        if not parsed.empty:
            return parsed.min().date(), parsed.max().date()

    return None


def infer_study_period(logger: Any) -> Tuple[date, date]:
    """Infer the collaring date window from the cleaned or raw telemetry files."""
    candidates = [
        PROCESSED_DATA_DIR / "clean_gps_data.parquet",
        PROCESSED_DATA_DIR / "clean_gps_data.csv",
        COLLARING_DATA_DIR / "Elephant_MEDATA" / "Elephant_Tracking_data.csv",
    ]
    candidates.extend(sorted(COLLARING_DATA_DIR.glob("GMC_*.csv")))
    candidates.extend(sorted((COLLARING_DATA_DIR / "Elephant_MEDATA").glob("GMC_*.csv")))

    ranges: List[Tuple[date, date]] = []
    used_files: List[Path] = []

    for path in candidates:
        if not path.exists():
            continue

        try:
            table = pd.read_parquet(path) if path.suffix == ".parquet" else pd.read_csv(path)
        except Exception as exc:
            logger.warning("Skipping %s while inferring dates: %s", path, exc)
            continue

        date_range = _extract_date_range(table)
        if date_range is None:
            continue

        ranges.append(date_range)
        used_files.append(path)

    if not ranges:
        raise RuntimeError(
            "Unable to infer the study period from local telemetry data. "
            "Pass --start-date and --end-date explicitly."
        )

    start_date = min(item[0] for item in ranges)
    end_date = max(item[1] for item in ranges)
    logger.info(
        "Inferred study period %s to %s from %d file(s).",
        start_date,
        end_date,
        len(used_files),
    )
    return start_date, end_date


def resolve_date_window(args: argparse.Namespace, logger: Any) -> Tuple[date, date]:
    """Resolve the inclusive date window for time-varying downloads."""
    inferred_start: Optional[date] = None
    inferred_end: Optional[date] = None

    if not args.start_date or not args.end_date:
        inferred_start, inferred_end = infer_study_period(logger)

    start_date = date.fromisoformat(args.start_date) if args.start_date else inferred_start
    end_date = date.fromisoformat(args.end_date) if args.end_date else inferred_end

    if start_date is None or end_date is None:
        raise RuntimeError("Start or end date could not be resolved.")
    if end_date < start_date:
        raise ValueError("end-date must be on or after start-date.")

    return start_date, end_date


def monthly_windows(start_date: date, end_date: date) -> List[DateWindow]:
    """Build month-sized windows inside the inclusive study period."""
    windows: List[DateWindow] = []
    cursor = date(start_date.year, start_date.month, 1)
    end_exclusive = end_date + timedelta(days=1)

    while cursor < end_exclusive:
        if cursor.month == 12:
            next_month = date(cursor.year + 1, 1, 1)
        else:
            next_month = date(cursor.year, cursor.month + 1, 1)

        window_start = max(cursor, start_date)
        window_end = min(next_month, end_exclusive)

        if window_start < window_end:
            windows.append(
                DateWindow(
                    label=window_start.strftime("%Y-%m"),
                    start=window_start,
                    end_exclusive=window_end,
                )
            )

        cursor = next_month

    return windows


def validate_settlement_year(year: int) -> int:
    """Validate the GHSL built-surface year."""
    valid_years = set(range(1975, 2035, 5))
    if year not in valid_years:
        raise ValueError(
            f"settlement-year must be one of {sorted(valid_years)}; received {year}."
        )
    return year


def import_earth_engine_modules() -> Tuple[Any, Any]:
    """Import Earth Engine modules with a clear error if they are missing."""
    try:
        import ee
        import geemap
    except ImportError as exc:
        raise ImportError(
            "The downloader requires the optional packages "
            "`earthengine-api` and `geemap`. "
            "Install them with `python -m pip install -r 06_analysis/requirements-download.txt`."
        ) from exc

    return ee, geemap


def initialize_earth_engine(
    authenticate: bool,
    logger: Any,
    project: Optional[str] = None,
    service_account_key: Optional[str] = None,
) -> Tuple[Any, Any]:
    """Initialize the Earth Engine client.

    Priority:
    1. Service-account JSON key (--service-account-key)
    2. OAuth credentials already on disk, optionally with --project
    3. Interactive re-authentication when --authenticate is set
    """
    ee, geemap = import_earth_engine_modules()

    init_kwargs: Dict[str, Any] = {}
    if project:
        init_kwargs["project"] = project

    if service_account_key:
        key_path = Path(service_account_key)
        if not key_path.exists():
            raise FileNotFoundError(f"Service-account key not found: {key_path}")
        credentials = ee.ServiceAccountCredentials(
            email=None,  # read from the JSON key
            key_file=str(key_path),
        )
        init_kwargs["credentials"] = credentials
        logger.info("Using service-account credentials from %s", key_path)

    try:
        ee.Initialize(**init_kwargs)
    except Exception as exc:
        if not authenticate:
            raise RuntimeError(
                "Earth Engine is not initialized in this environment. "
                "Run `earthengine authenticate`, or rerun this script with --authenticate "
                "(and optionally --project YOUR_PROJECT_ID)."
            ) from exc

        logger.info("Attempting interactive Earth Engine authentication...")
        ee.Authenticate()
        ee.Initialize(**init_kwargs)

    logger.info("Earth Engine initialized successfully.")
    return ee, geemap


def dataset_names(args: argparse.Namespace) -> List[str]:
    """Expand dataset arguments into a concrete list."""
    if "all" in args.datasets:
        return list(DATASET_CHOICES)
    return list(dict.fromkeys(args.datasets))


def export_image(
    geemap: Any,
    image: Any,
    output_path: Path,
    region: Any,
    scale: int,
    overwrite: bool,
    logger: Any,
) -> Dict[str, Any]:
    """Export an Earth Engine image to a local GeoTIFF."""
    if output_path.exists() and not overwrite:
        logger.info("Skipping existing raster %s", output_path)
        return {"output": str(output_path), "status": "skipped"}

    output_path.parent.mkdir(parents=True, exist_ok=True)
    logger.info("Exporting %s", output_path)
    geemap.ee_export_image(
        image,
        filename=str(output_path),
        scale=scale,
        region=region,
        crs=crs.WGS84,
        file_per_band=False,
    )
    return {"output": str(output_path), "status": "downloaded"}


def _ensure_nonempty_collection(collection: Any, dataset_name: str, start_iso: str, end_iso: str) -> None:
    """Fail fast if the Earth Engine collection returns no imagery."""
    count = int(collection.size().getInfo())
    if count == 0:
        raise RuntimeError(
            f"No imagery found for {dataset_name} between {start_iso} and {end_iso}. "
            "Adjust the date range or the study area."
        )


def build_modis_index_image(
    ee: Any,
    region: Any,
    start_iso: str,
    end_iso: str,
    *,
    band_name: str,
    output_name: str,
) -> Any:
    """Build a MODIS vegetation-index composite."""
    collection = (
        ee.ImageCollection("MODIS/061/MOD13Q1")
        .filterBounds(region)
        .filterDate(start_iso, end_iso)
        .select(band_name)
    )
    _ensure_nonempty_collection(collection, output_name, start_iso, end_iso)
    return collection.mean().multiply(0.0001).rename(output_name).toFloat().clip(region)


def build_rainfall_image(ee: Any, region: Any, start_iso: str, end_iso: str, aggregate: str) -> Any:
    """Build a rainfall raster from CHIRPS Daily."""
    collection = (
        ee.ImageCollection("UCSB-CHG/CHIRPS/DAILY")
        .filterBounds(region)
        .filterDate(start_iso, end_iso)
        .select("precipitation")
    )
    _ensure_nonempty_collection(collection, "rainfall", start_iso, end_iso)
    image = collection.mean() if aggregate == "mean" else collection.sum()
    return image.rename("rainfall").toFloat().clip(region)


def build_temperature_image(ee: Any, region: Any, start_iso: str, end_iso: str) -> Any:
    """Build a temperature raster from ERA5-Land daily aggregates."""
    collection = (
        ee.ImageCollection("ECMWF/ERA5_LAND/DAILY_AGGR")
        .filterBounds(region)
        .filterDate(start_iso, end_iso)
        .select("temperature_2m")
    )
    _ensure_nonempty_collection(collection, "temperature", start_iso, end_iso)
    return collection.mean().subtract(273.15).rename("temperature").toFloat().clip(region)


def build_elevation_image(ee: Any, region: Any) -> Any:
    """Build the SRTM elevation image."""
    return (
        ee.Image("USGS/SRTMGL1_003")
        .select("elevation")
        .rename("elevation")
        .toFloat()
        .clip(region)
    )


def build_lulc_image(ee: Any, region: Any) -> Any:
    """Build the ESA WorldCover land-cover image."""
    return (
        ee.ImageCollection("ESA/WorldCover/v200")
        .first()
        .select("Map")
        .rename("lulc")
        .toInt16()
        .clip(region)
    )


def build_surface_water_image(ee: Any, region: Any) -> Any:
    """Build the JRC surface-water occurrence image."""
    return (
        ee.Image("JRC/GSW1_4/GlobalSurfaceWater")
        .select("occurrence")
        .rename("water_occurrence")
        .toFloat()
        .clip(region)
    )


def build_settlement_proxy_image(ee: Any, region: Any, settlement_year: int) -> Any:
    """Build the GHSL settlement proxy image."""
    year = validate_settlement_year(settlement_year)
    return (
        ee.Image(f"JRC/GHSL/P2023A/GHS_BUILT_S/{year}")
        .select("built_surface")
        .rename("built_surface")
        .toFloat()
        .clip(region)
    )


def build_human_footprint_image(ee: Any, region: Any, asset_id: str) -> Any:
    """Build the anthropogenic pressure raster from a static Earth Engine image."""
    if asset_id == "CSP/HM/GlobalHumanModification":
        image = ee.ImageCollection(asset_id).first().select("gHM")
    else:
        image = ee.Image(asset_id)
    return image.rename("human_footprint").toFloat().clip(region)


def download_time_series_dataset(
    *,
    dataset_name: str,
    output_dir: Path,
    composite_name: str,
    scale: int,
    ee: Any,
    geemap: Any,
    region: Any,
    start_date: date,
    end_date: date,
    monthly: bool,
    overwrite: bool,
    logger: Any,
) -> Dict[str, Any]:
    """Download a study-period composite and optional monthly rasters."""
    start_iso = start_date.isoformat()
    end_iso = (end_date + timedelta(days=1)).isoformat()

    if dataset_name == "ndvi":
        composite_image = build_modis_index_image(
            ee,
            region,
            start_iso,
            end_iso,
            band_name="NDVI",
            output_name="ndvi",
        )
    elif dataset_name == "evi":
        composite_image = build_modis_index_image(
            ee,
            region,
            start_iso,
            end_iso,
            band_name="EVI",
            output_name="evi",
        )
    elif dataset_name == "rainfall":
        composite_image = build_rainfall_image(ee, region, start_iso, end_iso, aggregate="mean")
    elif dataset_name == "temperature":
        composite_image = build_temperature_image(ee, region, start_iso, end_iso)
    else:
        raise ValueError(f"Unsupported time-series dataset: {dataset_name}")

    outputs: List[Dict[str, Any]] = []
    outputs.append(
        export_image(
            geemap=geemap,
            image=composite_image,
            output_path=output_dir / composite_name,
            region=region,
            scale=scale,
            overwrite=overwrite,
            logger=logger,
        )
    )

    if monthly:
        for window in monthly_windows(start_date, end_date):
            window_start = window.start.isoformat()
            window_end = window.end_exclusive.isoformat()
            if dataset_name == "ndvi":
                monthly_image = build_modis_index_image(
                    ee,
                    region,
                    window_start,
                    window_end,
                    band_name="NDVI",
                    output_name="ndvi",
                )
            elif dataset_name == "evi":
                monthly_image = build_modis_index_image(
                    ee,
                    region,
                    window_start,
                    window_end,
                    band_name="EVI",
                    output_name="evi",
                )
            elif dataset_name == "rainfall":
                monthly_image = build_rainfall_image(
                    ee,
                    region,
                    window_start,
                    window_end,
                    aggregate="sum",
                )
            else:
                monthly_image = build_temperature_image(ee, region, window_start, window_end)

            outputs.append(
                export_image(
                    geemap=geemap,
                    image=monthly_image,
                    output_path=output_dir / f"{dataset_name}_{window.label}.tif",
                    region=region,
                    scale=scale,
                    overwrite=overwrite,
                    logger=logger,
                )
            )

    return {
        "dataset": dataset_name,
        "delivery": REQUIRED_ENVIRONMENTAL_DATASETS[dataset_name]["delivery"],
        "source": REQUIRED_ENVIRONMENTAL_DATASETS[dataset_name]["source"],
        "period_start": start_iso,
        "period_end_exclusive": end_iso,
        "monthly": monthly,
        "outputs": outputs,
    }


def download_static_dataset(
    *,
    dataset_name: str,
    image: Any,
    output_path: Path,
    scale: int,
    ee: Any,
    geemap: Any,
    region: Any,
    overwrite: bool,
    logger: Any,
    extra_metadata: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Download a single static raster dataset."""
    _ = ee
    output = export_image(
        geemap=geemap,
        image=image,
        output_path=output_path,
        region=region,
        scale=scale,
        overwrite=overwrite,
        logger=logger,
    )

    record = {
        "dataset": dataset_name,
        "delivery": REQUIRED_ENVIRONMENTAL_DATASETS[dataset_name]["delivery"],
        "source": REQUIRED_ENVIRONMENTAL_DATASETS[dataset_name]["source"],
        "outputs": [output],
    }
    if extra_metadata:
        record.update(extra_metadata)
    return record


def required_dataset_audit() -> Dict[str, Any]:
    """Return a structured summary of required datasets and their delivery mode."""
    return {
        "supported_by_earth_engine": [
            {
                "dataset": name,
                "delivery": REQUIRED_ENVIRONMENTAL_DATASETS[name]["delivery"],
                "source": REQUIRED_ENVIRONMENTAL_DATASETS[name]["source"],
                "description": REQUIRED_ENVIRONMENTAL_DATASETS[name]["description"],
                "output": REQUIRED_ENVIRONMENTAL_DATASETS[name].get("output"),
            }
            for name in DATASET_CHOICES
        ],
        "requires_external_source": [
            {
                "dataset": name,
                "delivery": REQUIRED_ENVIRONMENTAL_DATASETS[name]["delivery"],
                "source": REQUIRED_ENVIRONMENTAL_DATASETS[name]["source"],
                "description": REQUIRED_ENVIRONMENTAL_DATASETS[name]["description"],
            }
            for name in EXTERNAL_DATASET_CHOICES
        ],
    }


def write_manifest(manifest: Dict[str, Any], logger: Any) -> Path:
    """Persist the download manifest for later reference."""
    manifest_path = REPORTS_DIR / "download_missing_environmental_data_manifest.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, indent=2, default=str), encoding="utf-8")
    logger.info("Wrote download manifest to %s", manifest_path)
    return manifest_path


def main() -> None:
    """Entry point for the downloader."""
    args = parse_args()
    ensure_download_directories()
    settlement_year = validate_settlement_year(args.settlement_year)

    with RunContext(
        script_id="download_missing_environmental_data",
        project_root=PROJECT_ROOT,
        seed=params.seed,
        timezone=TIMEZONE_STR,
    ) as ctx:
        logger = ctx.logger
        logger.info("Starting Earth Engine environmental data download workflow.")

        start_date, end_date = resolve_date_window(args, logger)
        study_area = load_study_area(logger)
        ee, geemap = initialize_earth_engine(
            authenticate=args.authenticate,
            logger=logger,
            project=args.project,
            service_account_key=args.service_account_key,
        )
        region = study_area_to_ee_geometry(ee, study_area)

        manifest: Dict[str, Any] = {
            "study_period_start": start_date.isoformat(),
            "study_period_end": end_date.isoformat(),
            "study_area_source": str(STUDY_AREA_SHP if STUDY_AREA_SHP.exists() else "configured_bbox"),
            "required_dataset_audit": required_dataset_audit(),
            "datasets": [],
        }

        for dataset_name in dataset_names(args):
            if dataset_name == "elevation":
                record = download_static_dataset(
                    dataset_name="elevation",
                    image=build_elevation_image(ee, region),
                    output_path=ELEVATION_DIR / "srtm_elevation.tif",
                    scale=90,
                    ee=ee,
                    geemap=geemap,
                    region=region,
                    overwrite=args.overwrite,
                    logger=logger,
                )
            elif dataset_name == "lulc":
                record = download_static_dataset(
                    dataset_name="lulc",
                    image=build_lulc_image(ee, region),
                    output_path=LULC_DIR / "esa_worldcover_2021.tif",
                    scale=100,
                    ee=ee,
                    geemap=geemap,
                    region=region,
                    overwrite=args.overwrite,
                    logger=logger,
                )
            elif dataset_name == "ndvi":
                record = download_time_series_dataset(
                    dataset_name="ndvi",
                    output_dir=VEGETATION_DIR,
                    composite_name="ndvi_study_period_mean.tif",
                    scale=250,
                    ee=ee,
                    geemap=geemap,
                    region=region,
                    start_date=start_date,
                    end_date=end_date,
                    monthly=args.monthly,
                    overwrite=args.overwrite,
                    logger=logger,
                )
            elif dataset_name == "evi":
                record = download_time_series_dataset(
                    dataset_name="evi",
                    output_dir=VEGETATION_DIR,
                    composite_name="evi_study_period_mean.tif",
                    scale=250,
                    ee=ee,
                    geemap=geemap,
                    region=region,
                    start_date=start_date,
                    end_date=end_date,
                    monthly=args.monthly,
                    overwrite=args.overwrite,
                    logger=logger,
                )
            elif dataset_name == "rainfall":
                record = download_time_series_dataset(
                    dataset_name="rainfall",
                    output_dir=RAINFALL_DIR,
                    composite_name="rainfall_study_period_mean.tif",
                    scale=5566,
                    ee=ee,
                    geemap=geemap,
                    region=region,
                    start_date=start_date,
                    end_date=end_date,
                    monthly=args.monthly,
                    overwrite=args.overwrite,
                    logger=logger,
                )
            elif dataset_name == "temperature":
                record = download_time_series_dataset(
                    dataset_name="temperature",
                    output_dir=TEMPERATURE_DIR,
                    composite_name="temperature_study_period_mean.tif",
                    scale=11132,
                    ee=ee,
                    geemap=geemap,
                    region=region,
                    start_date=start_date,
                    end_date=end_date,
                    monthly=args.monthly,
                    overwrite=args.overwrite,
                    logger=logger,
                )
            elif dataset_name == "surface_water":
                record = download_static_dataset(
                    dataset_name="surface_water",
                    image=build_surface_water_image(ee, region),
                    output_path=HYDROLOGY_DIR / "water_occurrence.tif",
                    scale=90,
                    ee=ee,
                    geemap=geemap,
                    region=region,
                    overwrite=args.overwrite,
                    logger=logger,
                )
            elif dataset_name == "settlements":
                record = download_static_dataset(
                    dataset_name="settlements",
                    image=build_settlement_proxy_image(ee, region, settlement_year),
                    output_path=SETTLEMENT_PROXY_DIR / f"ghsl_built_surface_{settlement_year}.tif",
                    scale=100,
                    ee=ee,
                    geemap=geemap,
                    region=region,
                    overwrite=args.overwrite,
                    logger=logger,
                    extra_metadata={"settlement_year": settlement_year},
                )
            elif dataset_name == "human_footprint":
                record = download_static_dataset(
                    dataset_name="human_footprint",
                    image=build_human_footprint_image(ee, region, args.human_footprint_asset),
                    output_path=ANTHROPOGENIC_DIR / "human_footprint.tif",
                    scale=1000,
                    ee=ee,
                    geemap=geemap,
                    region=region,
                    overwrite=args.overwrite,
                    logger=logger,
                    extra_metadata={"asset_id": args.human_footprint_asset},
                )
            else:
                raise ValueError(f"Unsupported dataset: {dataset_name}")

            manifest["datasets"].append(record)

        manifest_path = write_manifest(manifest, logger)
        ctx.results["download_manifest"] = str(manifest_path)
        ctx.results["datasets"] = [record["dataset"] for record in manifest["datasets"]]


if __name__ == "__main__":
    main()
