#!/usr/bin/env python3
"""
Create Synthetic GPS Data for Bhutan Elephant Study

Generates realistic correlated-random-walk GPS tracks in Bhutan
(26.44–27.07 °N, 89.75–91.15 °E) that match the Elephant_MEDATA CSV
column schema exactly.  Useful for pipeline testing when real collar
data is unavailable.

Output: 4 CSV files written to
  02_data/raw_data/raw_movement_data/collaring_data/Elephant_MEDATA_synthetic/
"""

from __future__ import annotations

import math
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

# ---------------------------------------------------------------------------
# Project root (two levels up from this script)
# ---------------------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent

OUTPUT_DIR = (
    PROJECT_ROOT
    / "02_data"
    / "raw_data"
    / "raw_movement_data"
    / "collaring_data"
    / "Elephant_MEDATA_synthetic"
)

# ---------------------------------------------------------------------------
# Study-area bounds (South-Central Bhutan)
# ---------------------------------------------------------------------------
BBOX = {
    "lat_min": 26.44,
    "lat_max": 27.07,
    "lon_min": 89.75,
    "lon_max": 91.15,
}

# Elephant definitions matching real collar IDs
ELEPHANTS = [
    {"file": "GMC_01.csv", "tag_id": 8645, "start_lat": 26.720, "start_lon": 90.106},
    {"file": "GMC_02.csv", "tag_id": 8782, "start_lat": 26.810, "start_lon": 90.548},
    {"file": "GMC_03.csv", "tag_id": 9012, "start_lat": 26.585, "start_lon": 90.320},
    {"file": "GMC_04.csv", "tag_id": 9325, "start_lat": 26.950, "start_lon": 90.720},
]

FIXES_PER_ELEPHANT = 500          # ~3.5 days at 10-min intervals
FIX_INTERVAL_MIN    = 10          # minutes between fixes
SW_VERSION          = 73
LOG_INTERVAL        = "10_minutes"
DEVICE_TYPE         = "iridium"
BATTERY_VOLTAGE     = 3.66


def _correlated_random_walk(
    start_lat: float,
    start_lon: float,
    n_steps: int,
    rng: np.random.Generator,
    step_mean_km: float = 0.05,
    step_sd_km: float   = 0.03,
    turn_concentration: float = 3.0,
) -> tuple[np.ndarray, np.ndarray]:
    """
    Correlated random walk on a flat-earth approximation.

    Parameters
    ----------
    step_mean_km:
        Mean step length in km per 10-min fix.
    step_sd_km:
        Standard deviation of step length.
    turn_concentration:
        Von-Mises concentration (kappa) for turning angles.
        Higher values → straighter movement.

    Returns
    -------
    lats, lons : arrays of length n_steps + 1
    """
    KM_PER_LAT_DEG = 111.32
    km_per_lon_deg = KM_PER_LAT_DEG * math.cos(math.radians(start_lat))

    lats = np.empty(n_steps + 1)
    lons = np.empty(n_steps + 1)
    lats[0] = start_lat
    lons[0] = start_lon

    heading = rng.uniform(0, 2 * math.pi)  # initial bearing (radians)

    for i in range(1, n_steps + 1):
        # Correlated turning angle
        turn = rng.vonmises(0.0, turn_concentration)
        heading = (heading + turn) % (2 * math.pi)

        # Step length (half-normal ensures positive)
        step_km = abs(rng.normal(step_mean_km, step_sd_km))

        dlat = (step_km * math.cos(heading)) / KM_PER_LAT_DEG
        dlon = (step_km * math.sin(heading)) / km_per_lon_deg

        new_lat = lats[i - 1] + dlat
        new_lon = lons[i - 1] + dlon

        # Reflect off bounding-box edges
        if new_lat < BBOX["lat_min"] or new_lat > BBOX["lat_max"]:
            heading = math.pi - heading
            new_lat = np.clip(new_lat, BBOX["lat_min"], BBOX["lat_max"])
        if new_lon < BBOX["lon_min"] or new_lon > BBOX["lon_max"]:
            heading = -heading
            new_lon = np.clip(new_lon, BBOX["lon_min"], BBOX["lon_max"])

        lats[i] = new_lat
        lons[i] = new_lon

    return lats, lons


def _make_accelerometer(rng: np.random.Generator) -> str:
    x = int(rng.integers(-6000, 6000))
    y = int(rng.integers(-6000, 6000))
    z = int(rng.integers(14000, 17000))
    return f"X:{x} Y:{y} Z:{z}"


def generate_elephant_csv(
    elephant: dict,
    rng: np.random.Generator,
    start_time: datetime,
) -> pd.DataFrame:
    """Build a synthetic DataFrame matching the Elephant_MEDATA schema."""
    lats, lons = _correlated_random_walk(
        elephant["start_lat"],
        elephant["start_lon"],
        FIXES_PER_ELEPHANT,
        rng,
    )

    rows = []
    for i in range(FIXES_PER_ELEPHANT):
        ts = start_time + timedelta(minutes=i * FIX_INTERVAL_MIN)
        ts_str = ts.strftime("%Y/%m/%d %H:%M:%S UTC")

        # Realistic speed based on step length
        if i == 0:
            speed_kmh = 0
        else:
            dlat = lats[i] - lats[i - 1]
            dlon = lons[i] - lons[i - 1]
            dist_km = math.sqrt(
                (dlat * 111.32) ** 2
                + (dlon * 111.32 * math.cos(math.radians(lats[i]))) ** 2
            )
            speed_kmh = round(dist_km / (FIX_INTERVAL_MIN / 60))

        temp = int(rng.integers(18, 36))
        movement = "yes" if speed_kmh > 0 else "no"
        retries = int(rng.choice([0, 0, 0, 1, 2]))

        rows.append({
            "TagId":            elephant["tag_id"],
            "Software Version": SW_VERSION,
            "Timestamp":        ts_str,
            "LogInterval":      LOG_INTERVAL,
            "latitude":         round(lats[i], 9),
            "longitude":        round(lons[i], 9),
            "altitude":         "na",
            "speed":            speed_kmh,
            "battery":          BATTERY_VOLTAGE,
            "temperature":      temp,
            "lightIntensity":   "na",
            "movement":         movement,
            "accelerometer":    _make_accelerometer(rng),
            "rssi":             "N/A",
            "coverage":         "yes",
            "retries":          retries,
            "deviceType":       DEVICE_TYPE,
            "alarm":            "no",
        })

    return pd.DataFrame(rows)


def main() -> int:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    # Stagger start times across elephants
    base_time = datetime(2026, 1, 1, 0, 0, 0, tzinfo=timezone.utc)

    print("=" * 60)
    print("Synthetic Bhutan GPS Data Generator")
    print("=" * 60)
    print(f"Output directory: {OUTPUT_DIR}")
    print()

    for idx, elephant in enumerate(ELEPHANTS):
        rng = np.random.default_rng(seed=42 + idx)
        start_time = base_time + timedelta(hours=idx * 6)

        df = generate_elephant_csv(elephant, rng, start_time)
        out_path = OUTPUT_DIR / elephant["file"]
        df.to_csv(out_path, index=False)

        lat_range = f"{df['latitude'].min():.4f} – {df['latitude'].max():.4f} °N"
        lon_range = f"{df['longitude'].min():.4f} – {df['longitude'].max():.4f} °E"
        print(f"[OK] {elephant['file']:12s}  {len(df):4d} fixes  lat {lat_range}  lon {lon_range}")

    print()
    print("All synthetic files written.")
    print("To use these files instead of real data, update COLLARING_DATA_DIR in")
    print("06_analysis/config.py to point to the Elephant_MEDATA_synthetic/ folder.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
