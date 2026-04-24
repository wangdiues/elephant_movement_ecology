#!/usr/bin/env python3
"""Audit environmental datasets for spatial analysis readiness."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from itertools import islice
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import fiona
import numpy as np
import pandas as pd
import rasterio
from pyproj import CRS, Transformer
from rasterio.enums import Resampling
from shapely.geometry import box, shape
from shapely.ops import transform, unary_union

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config import (  # noqa: E402
    ASPECT_FILE,
    BASEMAP_FILE,
    CROPS_PROB_FILE,
    DEM_FILE,
    ENVIRONMENTAL_DATA_DIR,
    FRICTION_FILE,
    HUMAN_MOD_FILE,
    LULC_DW_FILE,
    LULC_FILE,
    NDVI_EVI_FILE,
    NDVI_STACK_FILE,
    OPEN_BUILDINGS_PATTERN,
    POPULATION_FILE,
    PROJECT_ROOT,
    RAINFALL_FILE,
    RAINFALL_TOTAL_FILE,
    REPORTS_DIR,
    RIVERS_FILE,
    ROADS_FILE,
    STUDY_AREA_SHP,
    TEMPERATURE_FILE,
    WATER_OCCURRENCE_FILE,
)
from utils import RunContext  # noqa: E402


RASTER_SUFFIXES = {".tif", ".tiff", ".vrt", ".nc"}
VECTOR_SUFFIXES = {".geojson", ".json", ".gpkg", ".kml", ".shp"}
SHAPEFILE_REQUIRED_COMPANIONS = {".dbf", ".shx", ".prj"}
SHAPEFILE_OPTIONAL_COMPANIONS = {".cpg"}

CORE_DATASET_NAMES = {
    STUDY_AREA_SHP.name,
    DEM_FILE.name,
    ASPECT_FILE.name,
    LULC_FILE.name,
    NDVI_EVI_FILE.name,
    RAINFALL_FILE.name,
    TEMPERATURE_FILE.name,
    WATER_OCCURRENCE_FILE.name,
    HUMAN_MOD_FILE.name,
    POPULATION_FILE.name,
    FRICTION_FILE.name,
    RIVERS_FILE.name,
    ROADS_FILE.name,
}

SUPPLEMENTARY_DATASET_NAMES = {
    BASEMAP_FILE.name,
    CROPS_PROB_FILE.name,
    LULC_DW_FILE.name,
    NDVI_STACK_FILE.name,
    RAINFALL_TOTAL_FILE.name,
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Check whether environmental spatial layers are ready for analysis."
    )
    parser.add_argument(
        "paths",
        nargs="*",
        help=(
            "Optional file paths to inspect. If omitted, the script scans the "
            "configured environmental data directory."
        ),
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=ENVIRONMENTAL_DATA_DIR,
        help="Directory to scan when explicit file paths are not provided.",
    )
    parser.add_argument(
        "--report-prefix",
        default="environmental_data_readiness",
        help="Prefix for output files written to 04_outputs/reports.",
    )
    parser.add_argument(
        "--vector-sample-limit",
        type=int,
        default=200,
        help="Maximum number of vector features to sample for validity checks.",
    )
    parser.add_argument(
        "--raster-sample-size",
        type=int,
        default=256,
        help="Maximum sampled width/height used for raster validity checks.",
    )
    return parser.parse_args()


def dataset_role(path: Path) -> str:
    if path.name in CORE_DATASET_NAMES:
        return "core"
    if path.name in SUPPLEMENTARY_DATASET_NAMES or path.match("OpenBuildings_tile_*.geojson"):
        return "supplementary"
    return "auxiliary"


def classify_status(issues: Sequence[str], warnings: Sequence[str], info_only: bool = False) -> str:
    if info_only:
        return "INFO"
    if issues:
        return "FAIL"
    if warnings:
        return "WARN"
    return "PASS"


def normalize_path(path_str: str) -> Path:
    candidate = Path(path_str)
    if candidate.is_absolute():
        return candidate.resolve()
    return (PROJECT_ROOT / candidate).resolve()


def coerce_crs(path: Path, crs_obj: Any = None, crs_wkt: Optional[str] = None) -> Tuple[Optional[CRS], List[str]]:
    warnings: List[str] = []
    candidate = crs_wkt or crs_obj

    if candidate:
        try:
            return CRS.from_user_input(candidate), warnings
        except Exception as exc:
            warnings.append(f"Failed to parse CRS metadata: {exc}")
            return None, warnings

    if path.suffix.lower() in {".geojson", ".json"}:
        warnings.append("GeoJSON/JSON had no explicit CRS; assumed EPSG:4326.")
        return CRS.from_epsg(4326), warnings

    return None, warnings


def safe_transform_geometry(geom, src_crs: CRS, dst_crs: CRS):
    if src_crs == dst_crs:
        return geom
    transformer = Transformer.from_crs(src_crs, dst_crs, always_xy=True)
    return transform(transformer.transform, geom)


def safe_float(value: Any) -> Optional[float]:
    if value is None:
        return None
    try:
        numeric_value = float(value)
    except (TypeError, ValueError):
        return None
    if not np.isfinite(numeric_value):
        return None
    return numeric_value


def load_study_area_reference(study_area_path: Path) -> Tuple[Optional[Any], Optional[CRS], List[str]]:
    warnings: List[str] = []
    if not study_area_path.exists():
        return None, None, [f"Study area file not found: {study_area_path}"]

    with fiona.open(study_area_path) as src:
        crs, crs_warnings = coerce_crs(study_area_path, src.crs, src.crs_wkt)
        warnings.extend(crs_warnings)
        geoms = [shape(feature["geometry"]) for feature in src if feature.get("geometry")]

    if not geoms:
        warnings.append("Study area contains no geometries.")
        return None, crs, warnings

    study_area_geom = unary_union(geoms)
    if study_area_geom.is_empty:
        warnings.append("Study area geometry is empty.")
        return None, crs, warnings

    if not study_area_geom.is_valid:
        repaired = study_area_geom.buffer(0)
        if repaired.is_valid and not repaired.is_empty:
            study_area_geom = repaired
            warnings.append("Study area geometry was invalid and was repaired with buffer(0).")
        else:
            warnings.append("Study area geometry is invalid.")

    return study_area_geom, crs, warnings


def inspect_auxiliary_file(path: Path, role: str) -> Dict[str, Any]:
    warnings: List[str] = []
    if not path.exists():
        warnings.append("Auxiliary file is missing.")
    elif path.stat().st_size == 0:
        warnings.append("Auxiliary file is empty.")

    notes: List[str] = []
    if path.name.endswith(".tif.aux.xml"):
        notes.append("Auxiliary raster metadata file; not a primary analysis dataset.")
    elif path.suffix.lower() in {".fix", ".qmd", ".cpg"}:
        notes.append("Sidecar metadata file; checked for presence only.")
    else:
        notes.append("Non-spatial support file; checked for presence only.")

    return {
        "dataset_name": path.name,
        "path": str(path),
        "kind": "auxiliary",
        "role": role,
        "status": classify_status([], warnings, info_only=True),
        "exists": path.exists(),
        "size_mb": round(path.stat().st_size / (1024 * 1024), 3) if path.exists() else None,
        "issues": [],
        "warnings": warnings,
        "notes": notes,
        "details": {},
    }


def inspect_raster(
    path: Path,
    role: str,
    study_area_geom,
    study_area_crs: Optional[CRS],
    sample_size: int,
) -> Dict[str, Any]:
    issues: List[str] = []
    warnings: List[str] = []
    details: Dict[str, Any] = {}

    if not path.exists():
        issues.append("Raster file is missing.")
        return {
            "dataset_name": path.name,
            "path": str(path),
            "kind": "raster",
            "role": role,
            "status": classify_status(issues, warnings),
            "exists": False,
            "size_mb": None,
            "issues": issues,
            "warnings": warnings,
            "notes": [],
            "details": details,
        }

    try:
        with rasterio.open(path) as src:
            crs = CRS.from_user_input(src.crs) if src.crs else None
            bounds_geom = box(*src.bounds)
            sample_rows = max(1, min(src.height, sample_size))
            sample_cols = max(1, min(src.width, sample_size))
            sample = src.read(
                1,
                out_shape=(sample_rows, sample_cols),
                masked=True,
                resampling=Resampling.nearest,
            )
            sample_array = np.asarray(sample.filled(np.nan), dtype="float64")
            finite_mask = np.isfinite(sample_array)
            finite_sample_values = sample_array[finite_mask]

            if src.width <= 0 or src.height <= 0:
                issues.append("Raster width/height is invalid.")

            if crs is None:
                issues.append("Raster CRS is missing.")

            if src.transform.a == 0 or src.transform.e == 0:
                issues.append("Raster has zero pixel size in its affine transform.")

            if finite_sample_values.size == 0:
                issues.append("Raster sample contains no finite cells.")

            if src.width * src.height < 100:
                warnings.append("Raster has fewer than 100 cells; this layer is extremely coarse.")

            if study_area_geom is not None and study_area_crs is not None and crs is not None:
                study_area_in_raster_crs = safe_transform_geometry(study_area_geom, study_area_crs, crs)
                if not bounds_geom.intersects(study_area_in_raster_crs):
                    issues.append("Raster bounds do not overlap the study area.")

            details = {
                "bands": src.count,
                "width": src.width,
                "height": src.height,
                "dtype": src.dtypes[0] if src.dtypes else None,
                "crs": crs.to_string() if crs else None,
                "bounds": [round(value, 6) for value in src.bounds],
                "resolution": [abs(round(src.res[0], 6)), abs(round(src.res[1], 6))],
                "nodata": safe_float(src.nodata),
                "sample_valid_fraction": round(finite_sample_values.size / sample.size, 4),
                "sample_nonfinite_fraction": round((sample.size - finite_sample_values.size) / sample.size, 4),
                "sample_min": safe_float(finite_sample_values.min()) if finite_sample_values.size else None,
                "sample_max": safe_float(finite_sample_values.max()) if finite_sample_values.size else None,
            }
    except Exception as exc:
        issues.append(f"Raster could not be opened with rasterio: {exc}")

    return {
        "dataset_name": path.name,
        "path": str(path),
        "kind": "raster",
        "role": role,
        "status": classify_status(issues, warnings),
        "exists": path.exists(),
        "size_mb": round(path.stat().st_size / (1024 * 1024), 3),
        "issues": issues,
        "warnings": warnings,
        "notes": [],
        "details": details,
    }


def inspect_vector(
    path: Path,
    role: str,
    study_area_geom,
    study_area_crs: Optional[CRS],
    sample_limit: int,
    companions: Optional[Dict[str, Path]] = None,
) -> Dict[str, Any]:
    issues: List[str] = []
    warnings: List[str] = []
    details: Dict[str, Any] = {}
    notes: List[str] = []

    if not path.exists():
        issues.append("Vector file is missing.")
        return {
            "dataset_name": path.name,
            "path": str(path),
            "kind": "vector",
            "role": role,
            "status": classify_status(issues, warnings),
            "exists": False,
            "size_mb": None,
            "issues": issues,
            "warnings": warnings,
            "notes": notes,
            "details": details,
        }

    if path.suffix.lower() == ".shp":
        companion_map = companions or {}
        missing_required = sorted(
            suffix for suffix in SHAPEFILE_REQUIRED_COMPANIONS if suffix not in companion_map
        )
        missing_optional = sorted(
            suffix for suffix in SHAPEFILE_OPTIONAL_COMPANIONS if suffix not in companion_map
        )
        if missing_required:
            issues.append(f"Missing shapefile companion files: {', '.join(missing_required)}")
        if missing_optional:
            warnings.append(f"Optional shapefile sidecars not found: {', '.join(missing_optional)}")

    try:
        with fiona.open(path) as src:
            crs, crs_warnings = coerce_crs(path, src.crs, src.crs_wkt)
            warnings.extend(crs_warnings)

            sampled_geometries = 0
            invalid_geometries = 0
            empty_geometries = 0
            sampled_types: Counter[str] = Counter()

            for feature in islice(src, sample_limit):
                sampled_geometries += 1
                geom_mapping = feature.get("geometry")
                if not geom_mapping:
                    empty_geometries += 1
                    continue
                geom = shape(geom_mapping)
                if geom.is_empty:
                    empty_geometries += 1
                    continue
                sampled_types[geom.geom_type] += 1
                if not geom.is_valid:
                    invalid_geometries += 1

            if sampled_geometries == 0:
                issues.append("Vector appears empty; no features were sampled.")

            if invalid_geometries:
                invalid_share = invalid_geometries / max(sampled_geometries - empty_geometries, 1)
                if invalid_share >= 0.5:
                    issues.append(
                        f"At least {invalid_geometries} sampled geometries were invalid "
                        f"({invalid_share:.0%} of non-empty sampled features)."
                    )
                else:
                    warnings.append(
                        f"{invalid_geometries} sampled geometries were invalid "
                        f"({invalid_share:.0%} of non-empty sampled features)."
                    )

            if empty_geometries and empty_geometries == sampled_geometries:
                issues.append("All sampled vector features were empty geometries.")
            elif empty_geometries:
                warnings.append(f"{empty_geometries} sampled vector features were empty geometries.")

            if crs is None:
                issues.append("Vector CRS is missing.")

            if study_area_geom is not None and study_area_crs is not None and crs is not None:
                bounds_geom = box(*src.bounds)
                bounds_in_study_area_crs = safe_transform_geometry(bounds_geom, crs, study_area_crs)
                if not bounds_in_study_area_crs.intersects(study_area_geom):
                    issues.append("Vector bounds do not overlap the study area.")

            if path.suffix.lower() == ".geojson":
                notes.append("Feature count is sampled, not exhaustive, to keep large GeoJSON checks lightweight.")

            details = {
                "driver": src.driver,
                "schema_geometry": src.schema.get("geometry"),
                "sampled_geometry_types": dict(sampled_types),
                "sampled_feature_count": sampled_geometries,
                "sampled_invalid_count": invalid_geometries,
                "sampled_empty_count": empty_geometries,
                "crs": crs.to_string() if crs else None,
                "bounds": [round(value, 6) for value in src.bounds],
            }
            if path.suffix.lower() == ".shp":
                details["companions_present"] = sorted(companions.keys()) if companions else []
    except Exception as exc:
        issues.append(f"Vector could not be opened with fiona: {exc}")

    return {
        "dataset_name": path.name,
        "path": str(path),
        "kind": "vector",
        "role": role,
        "status": classify_status(issues, warnings),
        "exists": path.exists(),
        "size_mb": round(path.stat().st_size / (1024 * 1024), 3),
        "issues": issues,
        "warnings": warnings,
        "notes": notes,
        "details": details,
    }


def build_inventory(paths: Sequence[Path]) -> List[Dict[str, Any]]:
    records: List[Dict[str, Any]] = []
    shapefile_groups: Dict[Path, Dict[str, Path]] = {}
    shapefile_orphans: List[Path] = []

    for path in sorted(paths):
        lower_name = path.name.lower()
        if lower_name.endswith(".tif.aux.xml"):
            records.append({"kind": "auxiliary", "path": path})
            continue

        suffix = path.suffix.lower()
        if suffix == ".shp":
            shapefile_groups.setdefault(path, {})
            continue
        if suffix in SHAPEFILE_REQUIRED_COMPANIONS | SHAPEFILE_OPTIONAL_COMPANIONS:
            shp_path = path.with_suffix(".shp")
            if shp_path in paths:
                shapefile_groups.setdefault(shp_path, {})[suffix] = path
            elif shp_path.exists():
                shapefile_groups.setdefault(shp_path, {})[suffix] = path
            else:
                shapefile_orphans.append(path)
            continue

        if suffix in RASTER_SUFFIXES:
            records.append({"kind": "raster", "path": path})
        elif suffix in VECTOR_SUFFIXES:
            records.append({"kind": "vector", "path": path})
        else:
            records.append({"kind": "auxiliary", "path": path})

    for shp_path, companions in sorted(shapefile_groups.items()):
        records.append({"kind": "shapefile", "path": shp_path, "companions": companions})

    for orphan in sorted(shapefile_orphans):
        records.append({"kind": "orphan_sidecar", "path": orphan})

    return sorted(records, key=lambda record: str(record["path"]).lower())


def inspect_inventory(
    inventory: Sequence[Dict[str, Any]],
    study_area_geom,
    study_area_crs: Optional[CRS],
    vector_sample_limit: int,
    raster_sample_size: int,
) -> List[Dict[str, Any]]:
    results: List[Dict[str, Any]] = []
    for item in inventory:
        path = item["path"]
        role = dataset_role(path)
        kind = item["kind"]
        if kind == "raster":
            results.append(inspect_raster(path, role, study_area_geom, study_area_crs, raster_sample_size))
        elif kind == "vector":
            results.append(inspect_vector(path, role, study_area_geom, study_area_crs, vector_sample_limit))
        elif kind == "shapefile":
            results.append(
                inspect_vector(
                    path,
                    role,
                    study_area_geom,
                    study_area_crs,
                    vector_sample_limit,
                    companions=item.get("companions"),
                )
            )
        elif kind == "orphan_sidecar":
            results.append(
                {
                    "dataset_name": path.name,
                    "path": str(path),
                    "kind": "auxiliary",
                    "role": "auxiliary",
                    "status": "WARN",
                    "exists": path.exists(),
                    "size_mb": round(path.stat().st_size / (1024 * 1024), 3) if path.exists() else None,
                    "issues": [],
                    "warnings": ["Shapefile sidecar exists without a matching .shp file."],
                    "notes": [],
                    "details": {},
                }
            )
        else:
            results.append(inspect_auxiliary_file(path, role))
    return results


def summarize_results(results: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    status_counts = Counter(record["status"] for record in results)
    core_results = [record for record in results if record["role"] == "core"]
    supplementary_results = [record for record in results if record["role"] == "supplementary"]

    core_failures = [record["dataset_name"] for record in core_results if record["status"] == "FAIL"]
    core_warnings = [record["dataset_name"] for record in core_results if record["status"] == "WARN"]
    supplementary_failures = [
        record["dataset_name"] for record in supplementary_results if record["status"] == "FAIL"
    ]

    if core_failures:
        readiness = "NOT_READY"
    elif core_warnings or supplementary_failures or status_counts.get("WARN", 0):
        readiness = "READY_WITH_WARNINGS"
    else:
        readiness = "READY"

    return {
        "overall_readiness": readiness,
        "status_counts": dict(status_counts),
        "core_dataset_failures": core_failures,
        "core_dataset_warnings": core_warnings,
        "supplementary_failures": supplementary_failures,
        "total_records": len(results),
        "core_records": len(core_results),
        "supplementary_records": len(supplementary_results),
    }


def write_reports(report_prefix: str, results: Sequence[Dict[str, Any]], summary: Dict[str, Any]) -> Dict[str, str]:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    json_path = REPORTS_DIR / f"{report_prefix}_report.json"
    csv_path = REPORTS_DIR / f"{report_prefix}_table.csv"
    markdown_path = REPORTS_DIR / f"{report_prefix}_summary.md"

    json_path.write_text(
        json.dumps({"summary": summary, "datasets": list(results)}, indent=2, default=str),
        encoding="utf-8",
    )

    table_rows = []
    for record in results:
        table_rows.append(
            {
                "dataset_name": record["dataset_name"],
                "kind": record["kind"],
                "role": record["role"],
                "status": record["status"],
                "path": record["path"],
                "size_mb": record["size_mb"],
                "crs": record["details"].get("crs") if isinstance(record["details"], dict) else None,
                "issues": " | ".join(record["issues"]),
                "warnings": " | ".join(record["warnings"]),
                "notes": " | ".join(record["notes"]),
            }
        )
    pd.DataFrame(table_rows).to_csv(csv_path, index=False)

    lines = [
        f"# Environmental Data Readiness",
        "",
        f"- Overall readiness: **{summary['overall_readiness']}**",
        f"- Records inspected: **{summary['total_records']}**",
        f"- Status counts: `{summary['status_counts']}`",
        "",
    ]
    if summary["core_dataset_failures"]:
        lines.append(f"- Core failures: `{', '.join(summary['core_dataset_failures'])}`")
    if summary["core_dataset_warnings"]:
        lines.append(f"- Core warnings: `{', '.join(summary['core_dataset_warnings'])}`")
    if summary["supplementary_failures"]:
        lines.append(f"- Supplementary failures: `{', '.join(summary['supplementary_failures'])}`")
    if not (
        summary["core_dataset_failures"]
        or summary["core_dataset_warnings"]
        or summary["supplementary_failures"]
    ):
        lines.append("- No core or supplementary failures detected.")
    lines.append("")
    markdown_path.write_text("\n".join(lines), encoding="utf-8")

    return {
        "json": str(json_path),
        "csv": str(csv_path),
        "markdown": str(markdown_path),
    }


def gather_paths(explicit_paths: Sequence[str], data_dir: Path) -> List[Path]:
    if explicit_paths:
        return [normalize_path(path_str) for path_str in explicit_paths]

    if not data_dir.exists():
        raise FileNotFoundError(f"Environmental data directory not found: {data_dir}")

    return [path.resolve() for path in data_dir.iterdir() if path.is_file()]


def main() -> int:
    args = parse_args()

    with RunContext("environmental_data_readiness_check", project_root=PROJECT_ROOT) as run:
        paths = gather_paths(args.paths, args.data_dir)
        inventory = build_inventory(paths)
        study_area_geom, study_area_crs, study_area_warnings = load_study_area_reference(STUDY_AREA_SHP)
        results = inspect_inventory(
            inventory,
            study_area_geom,
            study_area_crs,
            vector_sample_limit=args.vector_sample_limit,
            raster_sample_size=args.raster_sample_size,
        )

        if study_area_warnings:
            results.insert(
                0,
                {
                    "dataset_name": "study_area_reference",
                    "path": str(STUDY_AREA_SHP),
                    "kind": "reference",
                    "role": "core",
                    "status": "WARN" if study_area_geom is not None else "FAIL",
                    "exists": STUDY_AREA_SHP.exists(),
                    "size_mb": round(STUDY_AREA_SHP.stat().st_size / (1024 * 1024), 3)
                    if STUDY_AREA_SHP.exists()
                    else None,
                    "issues": study_area_warnings if study_area_geom is None else [],
                    "warnings": study_area_warnings if study_area_geom is not None else [],
                    "notes": ["Reference geometry used for overlap checks."],
                    "details": {"crs": study_area_crs.to_string() if study_area_crs else None},
                }
            )

        summary = summarize_results(results)
        report_paths = write_reports(args.report_prefix, results, summary)
        run.results = {
            "summary": summary,
            "report_paths": report_paths,
            "inspected_paths": [str(path) for path in paths],
        }

        print(f"Overall readiness: {summary['overall_readiness']}")
        print(f"Status counts: {summary['status_counts']}")
        if summary["core_dataset_failures"]:
            print(f"Core failures: {', '.join(summary['core_dataset_failures'])}")
        if summary["core_dataset_warnings"]:
            print(f"Core warnings: {', '.join(summary['core_dataset_warnings'])}")
        if summary["supplementary_failures"]:
            print(f"Supplementary failures: {', '.join(summary['supplementary_failures'])}")
        print(f"JSON report: {report_paths['json']}")
        print(f"CSV table: {report_paths['csv']}")
        print(f"Markdown summary: {report_paths['markdown']}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
