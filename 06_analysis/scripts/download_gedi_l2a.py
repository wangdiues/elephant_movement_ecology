#!/usr/bin/env python3
"""
Download GEDI L2A data for the Bhutan study area and extract RH100 points.

Outputs:
- Raw GEDI granules: 02_data/raw_data/gedi/h5/*.h5
- Extracted canopy heights: 02_data/raw_data/gedi/gedi_l2a_rh100_bhutan_study_area.csv
- Search metadata: 02_data/raw_data/gedi/gedi_l2a_search_manifest.json
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Iterable, Sequence

import earthaccess
import h5py
import numpy as np
import pandas as pd
from shapely import Polygon, contains_xy


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "02_data" / "raw_data" / "gedi"
DEFAULT_H5_DIR = DEFAULT_OUTPUT_DIR / "h5"

GEDI_SHORT_NAME = "GEDI02_A"
GEDI_VERSION = "002"
DEFAULT_TEMPORAL = ("2024-01-01", "2026-04-01")
RH100_INDEX = 100

# User-provided study-area vertices in (latitude, longitude) order.
DEFAULT_STUDY_AREA_LAT_LON = [
    (27.199790, 89.687495),
    (27.202852, 91.107462),
    (26.293777, 91.129096),
    (26.273647, 89.693213),
]


def parse_args() -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(
        description=(
            "Download GEDI L2A granules for the Bhutan study area, save the raw "
            "HDF5 files, and export study-area RH100 canopy heights to CSV."
        )
    )
    parser.add_argument(
        "--start-date",
        default=DEFAULT_TEMPORAL[0],
        help="Inclusive start date in YYYY-MM-DD format.",
    )
    parser.add_argument(
        "--end-date",
        default=DEFAULT_TEMPORAL[1],
        help="Inclusive end date in YYYY-MM-DD format.",
    )
    parser.add_argument(
        "--count",
        type=int,
        default=None,
        help=(
            "Optional maximum number of granules to request. "
            "Omit this flag to request all matching granules."
        ),
    )
    parser.add_argument(
        "--output-dir",
        default=str(DEFAULT_OUTPUT_DIR),
        help="Directory for downloaded HDF5 files and extracted CSV output.",
    )
    parser.add_argument(
        "--skip-download",
        action="store_true",
        help="Reuse any existing .h5 files in the output folder and only rebuild the CSV.",
    )
    return parser.parse_args()


def build_study_area_polygon(
    lat_lon_vertices: Sequence[tuple[float, float]],
) -> Polygon:
    """Build the study-area polygon in lon/lat order expected by shapely."""
    lon_lat_vertices = [(lon, lat) for lat, lon in lat_lon_vertices]
    polygon = Polygon(lon_lat_vertices)

    if not polygon.is_valid:
        polygon = polygon.buffer(0)
    if polygon.is_empty:
        raise ValueError("Study-area polygon is invalid after repair.")

    return polygon


def search_granules(
    start_date: str,
    end_date: str,
    bbox: tuple[float, float, float, float],
    count: int | None,
):
    """Search GEDI L2A granules in Earthdata."""
    search_kwargs = {
        "short_name": GEDI_SHORT_NAME,
        "version": GEDI_VERSION,
        "bounding_box": bbox,
        "temporal": (start_date, end_date),
    }
    if count is not None:
        search_kwargs["count"] = count

    results = earthaccess.search_data(**search_kwargs)
    if not results:
        raise RuntimeError(
            "No GEDI L2A granules matched the study area and date range."
        )

    return results


def download_granules(results, h5_dir: Path) -> list[Path]:
    """Download GEDI granules into the local output directory."""
    h5_dir.mkdir(parents=True, exist_ok=True)
    earthaccess.download(results, local_path=str(h5_dir))
    local_files = sorted(h5_dir.glob("*.h5"))
    if not local_files:
        raise RuntimeError("The GEDI search succeeded but no .h5 files were found locally.")
    return local_files


def existing_h5_files(h5_dir: Path) -> list[Path]:
    """Return already-downloaded HDF5 files."""
    files = sorted(h5_dir.glob("*.h5"))
    if not files:
        raise RuntimeError(
            f"No existing .h5 files were found in {h5_dir}. "
            "Run without --skip-download first."
        )
    return files


def extract_rh100_points(h5_files: Iterable[Path], polygon: Polygon) -> pd.DataFrame:
    """Extract high-quality RH100 points from downloaded GEDI granules."""
    all_points: list[pd.DataFrame] = []
    filter_polygon = polygon.buffer(1e-9)

    for h5_file in h5_files:
        with h5py.File(h5_file, "r") as gedi:
            beam_names = sorted(name for name in gedi.keys() if name.startswith("BEAM"))

            for beam in beam_names:
                required_paths = [
                    f"{beam}/lat_lowestmode",
                    f"{beam}/lon_lowestmode",
                    f"{beam}/quality_flag",
                    f"{beam}/rh",
                    f"{beam}/shot_number",
                ]
                if any(path not in gedi for path in required_paths):
                    continue

                lat = gedi[f"{beam}/lat_lowestmode"][:]
                lon = gedi[f"{beam}/lon_lowestmode"][:]
                quality = gedi[f"{beam}/quality_flag"][:]
                rh100_m = gedi[f"{beam}/rh"][:, RH100_INDEX] / 100.0
                shot_number = gedi[f"{beam}/shot_number"][:]

                if f"{beam}/degrade_flag" in gedi:
                    degrade_flag = gedi[f"{beam}/degrade_flag"][:]
                else:
                    degrade_flag = np.zeros_like(quality)

                valid_mask = (
                    (quality == 1)
                    & (degrade_flag == 0)
                    & np.isfinite(lat)
                    & np.isfinite(lon)
                    & np.isfinite(rh100_m)
                )
                if not np.any(valid_mask):
                    continue

                lat = lat[valid_mask]
                lon = lon[valid_mask]
                rh100_m = rh100_m[valid_mask]
                shot_number = shot_number[valid_mask]

                in_study_area = contains_xy(filter_polygon, lon, lat)
                if not np.any(in_study_area):
                    continue

                beam_df = pd.DataFrame(
                    {
                        "granule": h5_file.name,
                        "beam": beam,
                        "shot_number": shot_number[in_study_area],
                        "lat": lat[in_study_area],
                        "lon": lon[in_study_area],
                        "rh100_m": rh100_m[in_study_area],
                    }
                )
                all_points.append(beam_df)

    if not all_points:
        raise RuntimeError(
            "No valid RH100 points were extracted inside the study-area polygon."
        )

    return pd.concat(all_points, ignore_index=True)


def write_manifest(
    manifest_path: Path,
    bbox: tuple[float, float, float, float],
    start_date: str,
    end_date: str,
    h5_files: Sequence[Path],
    csv_path: Path,
) -> None:
    """Write a small JSON manifest describing the download."""
    manifest = {
        "product": GEDI_SHORT_NAME,
        "version": GEDI_VERSION,
        "temporal": {
            "start_date": start_date,
            "end_date": end_date,
        },
        "study_area_vertices_lat_lon": DEFAULT_STUDY_AREA_LAT_LON,
        "search_bounding_box_lon_lat": {
            "xmin": bbox[0],
            "ymin": bbox[1],
            "xmax": bbox[2],
            "ymax": bbox[3],
        },
        "downloaded_granules": [path.name for path in h5_files],
        "downloaded_granule_count": len(h5_files),
        "extracted_csv": str(csv_path),
    }
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")


def main() -> None:
    """Run the GEDI search, download, and extraction workflow."""
    args = parse_args()

    output_dir = Path(args.output_dir)
    h5_dir = output_dir / "h5"
    csv_path = output_dir / "gedi_l2a_rh100_bhutan_study_area.csv"
    manifest_path = output_dir / "gedi_l2a_search_manifest.json"
    output_dir.mkdir(parents=True, exist_ok=True)

    study_area_polygon = build_study_area_polygon(DEFAULT_STUDY_AREA_LAT_LON)
    bbox = tuple(study_area_polygon.bounds)

    if args.skip_download:
        h5_files = existing_h5_files(h5_dir)
        print(f"Using {len(h5_files)} existing HDF5 files from {h5_dir}.")
    else:
        print("Logging into Earthdata...")
        earthaccess.login()

        print(
            "Searching GEDI L2A granules "
            f"for {args.start_date} to {args.end_date} within {bbox}..."
        )
        results = search_granules(
            start_date=args.start_date,
            end_date=args.end_date,
            bbox=bbox,
            count=args.count,
        )
        print(f"Found {len(results)} matching GEDI granules.")

        print(f"Downloading GEDI granules to {h5_dir}...")
        h5_files = download_granules(results, h5_dir)
        print(f"Downloaded or confirmed {len(h5_files)} HDF5 files.")

    print("Extracting high-quality RH100 points inside the study area...")
    rh100_points = extract_rh100_points(h5_files=h5_files, polygon=study_area_polygon)
    rh100_points.to_csv(csv_path, index=False)
    write_manifest(
        manifest_path=manifest_path,
        bbox=bbox,
        start_date=args.start_date,
        end_date=args.end_date,
        h5_files=h5_files,
        csv_path=csv_path,
    )

    print(f"Saved extracted RH100 points to: {csv_path}")
    print(f"Saved search manifest to: {manifest_path}")


if __name__ == "__main__":
    main()
