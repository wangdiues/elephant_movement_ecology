#!/usr/bin/env python3
"""
Download Environmental Rasters for Bhutan Elephant Study

This script downloads or creates test environmental rasters:
- SRTM Elevation (30m)
- CHIRPS Rainfall
- MODIS NDVI

For production use, replace with actual data from:
- USGS EarthExplorer (SRTM)
- CHIRPS (UCSB)
- NASA LAADS DAAC (MODIS)
"""

import numpy as np
import pandas as pd
from pathlib import Path
import sys
from datetime import datetime, timedelta

# Add python directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

# Study area bounds (South-Central Bhutan)
STUDY_AREA = {
    'xmin': 89.74599, 'xmax': 91.14926,
    'ymin': 26.43761, 'ymax': 27.06734
}


def create_test_dem():
    """Create synthetic DEM for testing"""
    try:
        import rasterio
        from rasterio.transform import from_bounds
        
        bounds = (STUDY_AREA['xmin'], STUDY_AREA['ymin'], 
                  STUDY_AREA['xmax'], STUDY_AREA['ymax'])
        shape = (300, 300)
        
        # Create realistic elevation pattern for Bhutan
        x = np.linspace(0, 10, shape[1])
        y = np.linspace(0, 10, shape[0])
        xx, yy = np.meshgrid(x, y)
        
        # Bhutan elevation: 100-2000m in study area
        elevation = 300 + 500 * np.sin(xx) * np.cos(yy) + np.random.normal(0, 50, shape)
        elevation = np.clip(elevation, 100, 2000)
        
        transform = from_bounds(*bounds, shape[1], shape[0])
        
        output_dir = Path(__file__).parent.parent.parent / '02_data' / 'raw_data' / 'environmental_data' / 'elevation'
        output_dir.mkdir(parents=True, exist_ok=True)
        
        output_file = output_dir / 'srtm_elevation.tif'
        
        with rasterio.open(
            output_file,
            'w',
            driver='GTiff',
            height=shape[0],
            width=shape[1],
            count=1,
            dtype=elevation.dtype,
            crs='EPSG:4326',
            transform=transform,
        ) as dst:
            dst.write(elevation, 1)
        
        print(f"[OK] Created test DEM: {output_file}")
        print(f"     Elevation range: {elevation.min():.0f}m - {elevation.max():.0f}m")
        return True
        
    except ImportError:
        print("[WARNING] rasterio not installed. Skipping DEM creation.")
        print("          Install with: pip install rasterio")
        return False
    except Exception as e:
        print(f"[ERROR] Failed to create DEM: {e}")
        return False


def create_test_slope_aspect():
    """Create slope and aspect from DEM"""
    try:
        import rasterio
        from scipy.ndimage import gradient
        
        dem_file = Path(__file__).parent.parent.parent / '02_data' / 'raw_data' / 'environmental_data' / 'elevation' / 'srtm_elevation.tif'
        
        if not dem_file.exists():
            print("[WARNING] DEM not found. Run create_test_dem() first.")
            return False
        
        with rasterio.open(dem_file) as src:
            dem = src.read(1)
            transform = src.transform
            crs = src.crs
        
        # Calculate slope
        dy, dx = gradient(dem)
        slope = np.arctan(np.sqrt(dx**2 + dy**2)) * 180 / np.pi
        slope = np.clip(slope, 0, 90)
        
        # Calculate aspect
        aspect = np.arctan2(-dx, dy) * 180 / np.pi
        aspect = (aspect + 360) % 360
        
        # Save slope
        slope_dir = Path(__file__).parent.parent.parent / '02_data' / 'intermediate_data' / 'derived_layers'
        slope_dir.mkdir(parents=True, exist_ok=True)
        aspect_dir = slope_dir

        with rasterio.open(
            slope_dir / 'slope.tif',
            'w',
            driver='GTiff',
            height=slope.shape[0],
            width=slope.shape[1],
            count=1,
            dtype=slope.dtype,
            crs=crs,
            transform=transform,
        ) as dst:
            dst.write(slope, 1)
        
        print(f"[OK] Created slope raster")
        
        # Save aspect
        with rasterio.open(
            aspect_dir / 'aspect.tif',
            'w',
            driver='GTiff',
            height=aspect.shape[0],
            width=aspect.shape[1],
            count=1,
            dtype=aspect.dtype,
            crs=crs,
            transform=transform,
        ) as dst:
            dst.write(aspect, 1)
        
        print(f"[OK] Created aspect raster")
        return True
        
    except Exception as e:
        print(f"[WARNING] Could not create slope/aspect: {e}")
        return False


def create_test_rainfall():
    """Create synthetic rainfall data"""
    try:
        import rasterio
        from rasterio.transform import from_bounds
        
        bounds = (STUDY_AREA['xmin'], STUDY_AREA['ymin'], 
                  STUDY_AREA['xmax'], STUDY_AREA['ymax'])
        shape = (200, 200)
        
        # Bhutan monsoon pattern: 100-500mm/month
        np.random.seed(42)
        rainfall = 200 + 150 * np.random.random(shape)
        rainfall = np.clip(rainfall, 50, 600)
        
        transform = from_bounds(*bounds, shape[1], shape[0])
        
        output_dir = Path(__file__).parent.parent.parent / '02_data' / 'raw_data' / 'environmental_data' / 'climate' / 'rainfall'
        output_dir.mkdir(parents=True, exist_ok=True)
        
        output_file = output_dir / 'rainfall_test.tif'
        
        with rasterio.open(
            output_file,
            'w',
            driver='GTiff',
            height=shape[0],
            width=shape[1],
            count=1,
            dtype=rainfall.dtype,
            crs='EPSG:4326',
            transform=transform,
        ) as dst:
            dst.write(rainfall, 1)
        
        print(f"[OK] Created test rainfall: {output_file}")
        return True
        
    except Exception as e:
        print(f"[WARNING] Could not create rainfall: {e}")
        return False


def create_test_ndvi():
    """Create synthetic NDVI data"""
    try:
        import rasterio
        from rasterio.transform import from_bounds
        
        bounds = (STUDY_AREA['xmin'], STUDY_AREA['ymin'], 
                  STUDY_AREA['xmax'], STUDY_AREA['ymax'])
        shape = (250, 250)
        
        # NDVI range: 0.1-0.8 (vegetation)
        np.random.seed(42)
        ndvi = 0.3 + 0.4 * np.random.random(shape)
        ndvi = np.clip(ndvi, 0.1, 0.8)
        
        transform = from_bounds(*bounds, shape[1], shape[0])
        
        output_dir = Path(__file__).parent.parent.parent / '02_data' / 'raw_data' / 'environmental_data' / 'vegetation'
        output_dir.mkdir(parents=True, exist_ok=True)
        
        output_file = output_dir / 'ndvi_test.tif'
        
        with rasterio.open(
            output_file,
            'w',
            driver='GTiff',
            height=shape[0],
            width=shape[1],
            count=1,
            dtype=ndvi.dtype,
            crs='EPSG:4326',
            transform=transform,
        ) as dst:
            dst.write(ndvi, 1)
        
        print(f"[OK] Created test NDVI: {output_file}")
        return True
        
    except Exception as e:
        print(f"[WARNING] Could not create NDVI: {e}")
        return False


def create_distance_rasters():
    """Create distance rasters from vector data"""
    try:
        import rasterio
        from rasterio.transform import from_bounds
        import geopandas as gpd
        from scipy.ndimage import distance_transform_edt
        
        bounds = (STUDY_AREA['xmin'], STUDY_AREA['ymin'], 
                  STUDY_AREA['xmax'], STUDY_AREA['ymax'])
        shape = (200, 200)
        transform = from_bounds(*bounds, shape[1], shape[0])
        
        output_dir = Path(__file__).parent.parent.parent / '02_data' / 'intermediate_data' / 'derived_layers'
        output_dir.mkdir(parents=True, exist_ok=True)
        
        # Create synthetic distance to road
        np.random.seed(42)
        road_mask = np.random.random(shape) > 0.95  # Sparse roads
        dist_road = distance_transform_edt(1 - road_mask) * 100  # meters
        dist_road = np.clip(dist_road, 0, 10000)
        
        with rasterio.open(
            output_dir / 'dist_road.tif',
            'w',
            driver='GTiff',
            height=shape[0],
            width=shape[1],
            count=1,
            dtype=dist_road.dtype,
            crs='EPSG:4326',
            transform=transform,
        ) as dst:
            dst.write(dist_road, 1)
        
        print(f"[OK] Created distance to road raster")
        
        # Create distance to settlement
        settlement_mask = np.random.random(shape) > 0.98  # Very sparse
        dist_settlement = distance_transform_edt(1 - settlement_mask) * 100
        dist_settlement = np.clip(dist_settlement, 0, 15000)
        
        with rasterio.open(
            output_dir / 'dist_settlement.tif',
            'w',
            driver='GTiff',
            height=shape[0],
            width=shape[1],
            count=1,
            dtype=dist_settlement.dtype,
            crs='EPSG:4326',
            transform=transform,
        ) as dst:
            dst.write(dist_settlement, 1)
        
        print(f"[OK] Created distance to settlement raster")
        
        # Create distance to water
        water_mask = np.random.random(shape) > 0.90  # More common
        dist_water = distance_transform_edt(1 - water_mask) * 50
        dist_water = np.clip(dist_water, 0, 5000)
        
        with rasterio.open(
            output_dir / 'dist_water.tif',
            'w',
            driver='GTiff',
            height=shape[0],
            width=shape[1],
            count=1,
            dtype=dist_water.dtype,
            crs='EPSG:4326',
            transform=transform,
        ) as dst:
            dst.write(dist_water, 1)
        
        print(f"[OK] Created distance to water raster")
        return True
        
    except Exception as e:
        print(f"[WARNING] Could not create distance rasters: {e}")
        return False


def main():
    """Main function"""
    print("=" * 60)
    print("Environmental Raster Creation/Download")
    print("=" * 60)
    print()
    
    results = {
        'DEM': create_test_dem(),
        'Rainfall': create_test_rainfall(),
        'NDVI': create_test_ndvi(),
        'Distance Rasters': create_distance_rasters(),
    }
    
    print()
    print("=" * 60)
    print("Summary")
    print("=" * 60)
    
    for name, success in results.items():
        status = "[OK]" if success else "[FAILED]"
        print(f"  {status} {name}")
    
    print()
    print("Note: These are TEST rasters for development.")
    print("For publication, download real data from:")
    print("  - SRTM: https://earthexplorer.usgs.gov/")
    print("  - CHIRPS: http://chg.geog.ucsb.edu/data/chirps/")
    print("  - MODIS: https://lpdaac.usgs.gov/")
    print()


if __name__ == "__main__":
    main()
