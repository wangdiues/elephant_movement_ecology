#!/usr/bin/env python3
# ============================================================================
# SCRIPT: 04_home_range_analysis.py
# PURPOSE: Home range estimation using MCP, KDE, and AKDE
# AUTHOR: Generated for Elephant Movement Ecology Analysis (Python)
# DATE: 2026-02-20
# VERSION: 1.0
# ============================================================================

import sys
from pathlib import Path
from typing import Dict, List, Any, Optional, Tuple
import warnings

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import geopandas as gpd
from scipy.spatial import ConvexHull
from scipy.stats import gaussian_kde
from shapely.geometry import Polygon, MultiPolygon, Point

# Add python directory to path
sys.path.insert(0, str(Path(__file__).parent))

from config import (
    PROJECT_ROOT, PROCESSED_DATA_DIR, OUTPUTS_DIR, MODELS_DIR,
    REPORTS_DIR, FIGURES_DIR, params, TIMEZONE_STR, create_directories
)
from plotting_utils import (
    set_pub_style, save_figure, CB_PALETTE, get_cb_palette,
    add_map_elements, add_colorbar, format_axes, label_panel,
    add_spatial_context, load_spatial_context_layers, set_spatial_extent,
    PLOT_SIZES, JOURNAL_SIZES,
)
from utils import (
    RunContext, setup_logging, save_parquet, save_pickle,
    save_geojson, progress_bar
)

warnings.filterwarnings('ignore')


# ============================================================================
# Minimum Convex Polygon (MCP)
# ============================================================================

def calculate_mcp(
    gdf: gpd.GeoDataFrame,
    percentile: float = 95,
    logger: Optional[Any] = None
) -> gpd.GeoDataFrame:
    """
    Calculate Minimum Convex Polygon home range
    
    Args:
        gdf: GeoDataFrame with GPS locations
        percentile: Percentile for MCP (e.g., 95 for 95% MCP)
        logger: Logger instance
        
    Returns:
        GeoDataFrame with MCP polygon
    """
    mcp_list = []
    
    for elephant_id in progress_bar(gdf['id'].unique(), desc="Calculating MCP"):
        elephant_data = gdf[gdf['id'] == elephant_id]
        
        if len(elephant_data) < 3:
            if logger:
                logger.warning(f"  {elephant_id}: Insufficient points for MCP (need >= 3)")
            continue
        
        # Extract coordinates
        coords = np.array(list(zip(
            elephant_data.geometry.x.values,
            elephant_data.geometry.y.values
        )))
        
        # Calculate centroid
        centroid = coords.mean(axis=0)
        
        # Calculate distances from centroid
        distances = np.sqrt(np.sum((coords - centroid) ** 2, axis=1))
        
        # Keep points within percentile
        threshold = np.percentile(distances, percentile)
        included_points = coords[distances <= threshold]
        
        if len(included_points) < 3:
            if logger:
                logger.warning(f"  {elephant_id}: Too few points after filtering")
            continue
        
        # Calculate convex hull
        try:
            hull = ConvexHull(included_points)
            hull_points = included_points[hull.vertices]
            
            # Create polygon
            polygon = Polygon(hull_points)
            
            # Calculate area (in km²)
            area_km2 = polygon.area / 1_000_000
            
            mcp_list.append({
                'id': elephant_id,
                'percentile': percentile,
                'geometry': polygon,
                'area_km2': area_km2,
                'n_points': len(included_points)
            })
            
        except Exception as e:
            if logger:
                logger.warning(f"  {elephant_id}: Failed to calculate MCP: {e}")
            continue
    
    if mcp_list:
        return gpd.GeoDataFrame(mcp_list, crs=gdf.crs)
    else:
        return gpd.GeoDataFrame(columns=['id', 'percentile', 'geometry', 'area_km2', 'n_points'], crs=gdf.crs)


# ============================================================================
# Kernel Density Estimation (KDE)
# ============================================================================

def calculate_kde(
    gdf: gpd.GeoDataFrame,
    percentile: float = 95,
    grid_size: int = 100,
    logger: Optional[Any] = None
) -> gpd.GeoDataFrame:
    """
    Calculate Kernel Density Estimation home range
    
    Args:
        gdf: GeoDataFrame with GPS locations
        percentile: Percentile contour (e.g., 95 for 95% KDE)
        grid_size: Number of grid cells per dimension
        logger: Logger instance
        
    Returns:
        GeoDataFrame with KDE polygon
    """
    kde_list = []
    
    for elephant_id in progress_bar(gdf['id'].unique(), desc="Calculating KDE"):
        elephant_data = gdf[gdf['id'] == elephant_id]
        
        if len(elephant_data) < 10:
            if logger:
                logger.warning(f"  {elephant_id}: Insufficient points for KDE (need >= 10)")
            continue
        
        # Extract coordinates
        coords = np.array(list(zip(
            elephant_data.geometry.x.values,
            elephant_data.geometry.y.values
        )))
        
        # Create grid
        x_min, y_min = coords.min(axis=0)
        x_max, y_max = coords.max(axis=0)
        
        # Add buffer
        x_range = x_max - x_min
        y_range = y_max - y_min
        x_min -= 0.1 * x_range
        x_max += 0.1 * x_range
        y_min -= 0.1 * y_range
        y_max += 0.1 * y_range
        
        xx, yy = np.mgrid[x_min:x_max:grid_size*1j, y_min:y_max:grid_size*1j]
        positions = np.vstack([xx.ravel(), yy.ravel()])
        
        # Calculate KDE
        try:
            # Use Scott's rule for bandwidth
            kernel = gaussian_kde(coords.T, bw_method='scott')
            zz = np.reshape(kernel(positions).T, xx.shape)
            
            # Find contour level for desired percentile
            sorted_z = np.sort(zz.ravel())
            cumulative = np.cumsum(sorted_z)
            total = cumulative[-1]
            
            # Find the value at which cumulative probability reaches (100 - percentile)%
            threshold_idx = np.searchsorted(cumulative, total * (100 - percentile) / 100)
            threshold = sorted_z[threshold_idx] if threshold_idx < len(sorted_z) else sorted_z[0]
            
            # Create contour polygon
            contours = []
            try:
                from skimage import measure

                raw_contours = measure.find_contours(zz, threshold)
                for contour in raw_contours:
                    contour_x = x_min + (contour[:, 1] / (grid_size - 1)) * (x_max - x_min)
                    contour_y = y_min + (contour[:, 0] / (grid_size - 1)) * (y_max - y_min)
                    contours.append(np.column_stack([contour_x, contour_y]))
            except ImportError:
                fig_tmp, ax_tmp = plt.subplots()
                contour_set = ax_tmp.contour(xx, yy, zz, levels=[threshold])
                for segment_group in contour_set.allsegs:
                    for verts in segment_group:
                        if len(verts) > 3:
                            contours.append(verts)
                plt.close(fig_tmp)
            
            if len(contours) == 0:
                if logger:
                    logger.warning(f"  {elephant_id}: No contours found")
                continue
            
            # Use largest contour
            largest_contour = max(contours, key=len)
            polygon_points = [(float(x), float(y)) for x, y in largest_contour]
            polygon = Polygon(polygon_points)
            
            # Calculate area
            area_km2 = polygon.area / 1_000_000
            
            kde_list.append({
                'id': elephant_id,
                'percentile': percentile,
                'geometry': polygon,
                'area_km2': area_km2,
                'bandwidth': kernel.factor.mean()
            })
            
        except Exception as e:
            if logger:
                logger.warning(f"  {elephant_id}: Failed to calculate KDE: {e}")
            continue
    
    if kde_list:
        return gpd.GeoDataFrame(kde_list, crs=gdf.crs)
    else:
        return gpd.GeoDataFrame(columns=['id', 'percentile', 'geometry', 'area_km2', 'bandwidth'], crs=gdf.crs)


# ============================================================================
# Home Range Comparison
# ============================================================================

def compare_home_ranges(
    mcp_95: gpd.GeoDataFrame,
    mcp_50: gpd.GeoDataFrame,
    kde_95: gpd.GeoDataFrame,
    kde_50: gpd.GeoDataFrame,
    logger: Optional[Any] = None
) -> pd.DataFrame:
    """
    Compare home range estimates across methods
    
    Args:
        mcp_95: 95% MCP polygons
        mcp_50: 50% MCP polygons
        kde_95: 95% KDE polygons
        kde_50: 50% KDE polygons
        logger: Logger instance
        
    Returns:
        DataFrame with comparison
    """
    comparison = []
    
    all_ids = set()
    for df in [mcp_95, mcp_50, kde_95, kde_50]:
        if df is not None and len(df) > 0:
            all_ids.update(df['id'].unique())
    
    for elephant_id in all_ids:
        row = {'id': elephant_id}
        
        for method, df, pct in [
            ('mcp_95', mcp_95, 95),
            ('mcp_50', mcp_50, 50),
            ('kde_95', kde_95, 95),
            ('kde_50', kde_50, 50)
        ]:
            if df is not None and len(df) > 0:
                subset = df[df['id'] == elephant_id]
                if len(subset) > 0:
                    row[method] = subset['area_km2'].values[0]
                else:
                    row[method] = np.nan
            else:
                row[method] = np.nan
        
        comparison.append(row)
    
    return pd.DataFrame(comparison)


# ============================================================================
# Visualization
# ============================================================================

def plot_home_ranges(
    gdf: gpd.GeoDataFrame,
    mcp_polygons: gpd.GeoDataFrame,
    kde_polygons: gpd.GeoDataFrame,
    output_path: Path,
    logger: Optional[Any] = None
):
    """
    Plot home range polygons over movement track

    Args:
        gdf: GeoDataFrame with GPS locations
        mcp_polygons: MCP polygons
        kde_polygons: KDE polygons
        output_path: Output file path
        logger: Logger instance
    """
    from matplotlib.patches import Patch

    set_pub_style()

    fig, ax = plt.subplots(figsize=JOURNAL_SIZES["1.5col"])
    target_crs = gdf.crs if gdf.crs is not None else "EPSG:5266"
    context_layers = load_spatial_context_layers(target_crs=target_crs)
    add_spatial_context(
        ax,
        study_area=context_layers.get("study_area"),
        rivers=context_layers.get("rivers"),
        roads=context_layers.get("roads"),
        basemap=context_layers.get("basemap"),
    )

    # Plot GPS locations
    ax.scatter(
        gdf.geometry.x,
        gdf.geometry.y,
        c=CB_PALETTE[7],
        s=2,
        alpha=0.35,
        linewidths=0,
        rasterized=True,
        label='GPS fixes',
        zorder=1,
    )

    # Plot MCP polygons
    if mcp_polygons is not None and len(mcp_polygons) > 0:
        for idx, row in mcp_polygons.iterrows():
            if row['geometry'] and not row['geometry'].is_empty:
                x, y = row['geometry'].exterior.xy
                ax.plot(x, y, color=CB_PALETTE[4], linewidth=1.0,
                        label='95% MCP' if idx == 0 else "", zorder=3)
                ax.fill(x, y, alpha=0.18, color=CB_PALETTE[4], zorder=2)

    # Plot KDE polygons
    if kde_polygons is not None and len(kde_polygons) > 0:
        for idx, row in kde_polygons.iterrows():
            if row['geometry'] and not row['geometry'].is_empty:
                x, y = row['geometry'].exterior.xy
                ax.plot(x, y, color=CB_PALETTE[5], linewidth=1.0,
                        label='95% KDE' if idx == 0 else "", zorder=3)
                ax.fill(x, y, alpha=0.18, color=CB_PALETTE[5], zorder=2)

    legend_elements = [
        Patch(facecolor=CB_PALETTE[4], alpha=0.35, edgecolor=CB_PALETTE[4],
              linewidth=0.75, label='95% MCP'),
        Patch(facecolor=CB_PALETTE[5], alpha=0.35, edgecolor=CB_PALETTE[5],
              linewidth=0.75, label='95% KDE'),
        plt.Line2D([0], [0], marker='o', color='w', markerfacecolor=CB_PALETTE[7],
                   markersize=5, label='GPS fixes'),
    ]

    ax.legend(handles=legend_elements, loc='upper right', fontsize=7,
              framealpha=0.9, edgecolor='0.8')
    is_projected = bool(getattr(gdf.crs, "is_projected", False))
    ax.set_xlabel('Easting (m)' if is_projected else 'Longitude', fontsize=8)
    ax.set_ylabel('Northing (m)' if is_projected else 'Latitude', fontsize=8)
    ax.set_title('Home Range Estimates (MCP and KDE)', fontsize=9, fontweight='bold')
    set_spatial_extent(
        ax,
        tuple(gdf.total_bounds),
        min_pad=1000 if is_projected else 0,
    )
    ax.tick_params(labelsize=7)
    format_axes(ax)
    label_panel(ax, 'A')
    add_map_elements(ax, show_scalebar=is_projected)

    save_figure(fig, output_path.with_suffix(''), dpi=300)

    if logger:
        logger.info(f"Saved home range plot to {output_path}")


# ============================================================================
# Summary Statistics
# ============================================================================

def calculate_home_range_summary(
    mcp_95: gpd.GeoDataFrame,
    kde_95: gpd.GeoDataFrame,
    logger: Optional[Any] = None
) -> Dict[str, Any]:
    """
    Calculate home range summary statistics
    
    Args:
        mcp_95: 95% MCP polygons
        kde_95: 95% KDE polygons
        logger: Logger instance
        
    Returns:
        Dictionary of summary statistics
    """
    summary = {
        'n_individuals': 0,
        'mcp_95_mean_km2': None,
        'mcp_95_sd_km2': None,
        'kde_95_mean_km2': None,
        'kde_95_sd_km2': None,
        'individual_estimates': []
    }
    
    estimates = []
    
    for df, method in [(mcp_95, 'MCP 95%'), (kde_95, 'KDE 95%')]:
        if df is not None and len(df) > 0:
            summary['n_individuals'] = df['id'].nunique()
            
            for idx, row in df.iterrows():
                estimates.append({
                    'id': row['id'],
                    'method': method,
                    'area_km2': row['area_km2']
                })
    
    summary['individual_estimates'] = estimates
    
    # Calculate means and SDs
    if mcp_95 is not None and len(mcp_95) > 0:
        summary['mcp_95_mean_km2'] = float(mcp_95['area_km2'].mean())
        summary['mcp_95_sd_km2'] = float(mcp_95['area_km2'].std())
    
    if kde_95 is not None and len(kde_95) > 0:
        summary['kde_95_mean_km2'] = float(kde_95['area_km2'].mean())
        summary['kde_95_sd_km2'] = float(kde_95['area_km2'].std())
    
    return summary


# ============================================================================
# Main Function
# ============================================================================

def main():
    """Main analysis function"""
    
    # Create directories
    create_directories()
    
    # Initialize run context
    with RunContext(
        script_id="04_home_range_analysis",
        project_root=PROJECT_ROOT,
        seed=params.seed,
        timezone=TIMEZONE_STR
    ) as ctx:
        
        logger = ctx.logger
        logger.info("=" * 60)
        logger.info("Home Range Analysis Pipeline")
        logger.info("=" * 60)
        
        # Load movement data
        logger.info("\nLoading movement data...")
        
        movement_file = PROCESSED_DATA_DIR / "movement_metrics.parquet"
        if not movement_file.exists():
            movement_file = PROCESSED_DATA_DIR / "clean_gps_data.parquet"
        
        if not movement_file.exists():
            logger.error("Movement data not found. Run previous scripts first.")
            raise FileNotFoundError("Movement data not found")
        
        # Load data
        movement_df = pd.read_parquet(movement_file)
        gdf = gpd.GeoDataFrame(
            movement_df,
            geometry=gpd.points_from_xy(movement_df.longitude, movement_df.latitude),
            crs="EPSG:4326"
        )
        gdf = gdf.to_crs("EPSG:5266")
        
        logger.info(f"Loaded {len(gdf)} GPS locations")
        
        # Calculate MCP
        logger.info("\nCalculating Minimum Convex Polygons...")
        mcp_95 = calculate_mcp(gdf, percentile=95, logger=logger)
        mcp_50 = calculate_mcp(gdf, percentile=50, logger=logger)
        
        logger.info(f"  MCP 95%: {len(mcp_95)} individuals")
        logger.info(f"  MCP 50%: {len(mcp_50)} individuals")
        
        # Calculate KDE
        logger.info("\nCalculating Kernel Density Estimates...")
        kde_95 = calculate_kde(gdf, percentile=95, logger=logger)
        kde_50 = calculate_kde(gdf, percentile=50, logger=logger)
        
        logger.info(f"  KDE 95%: {len(kde_95)} individuals")
        logger.info(f"  KDE 50%: {len(kde_50)} individuals")
        
        # Compare home ranges
        logger.info("\nComparing home range estimates...")
        comparison = compare_home_ranges(mcp_95, mcp_50, kde_95, kde_50, logger)
        
        # Summary statistics
        logger.info("\nCalculating summary statistics...")
        summary_stats = calculate_home_range_summary(mcp_95, kde_95, logger)
        
        if summary_stats['mcp_95_mean_km2'] is not None:
            logger.info(f"  Mean MCP 95%: {summary_stats['mcp_95_mean_km2']:.2f} km²")
        if summary_stats['kde_95_mean_km2'] is not None:
            logger.info(f"  Mean KDE 95%: {summary_stats['kde_95_mean_km2']:.2f} km²")
        
        # Visualizations
        logger.info("\nCreating visualizations...")
        
        plot_home_ranges(
            gdf,
            mcp_95,
            kde_95,
            FIGURES_DIR / "04_home_range_comparison.png",
            logger
        )
        
        # Save outputs
        logger.info("\nSaving outputs...")
        
        # Save home range polygons
        if len(mcp_95) > 0:
            mcp_95.to_file(MODELS_DIR / "mcp_95.gpkg", driver="GPKG")
            save_pickle(mcp_95, MODELS_DIR / "mcp_95.pkl", logger)
        
        if len(mcp_50) > 0:
            mcp_50.to_file(MODELS_DIR / "mcp_50.gpkg", driver="GPKG")
        
        if len(kde_95) > 0:
            kde_95.to_file(MODELS_DIR / "kde_95.gpkg", driver="GPKG")
            save_pickle(kde_95, MODELS_DIR / "kde_95.pkl", logger)
        
        if len(kde_50) > 0:
            kde_50.to_file(MODELS_DIR / "kde_50.gpkg", driver="GPKG")
        
        # Save comparison table
        comparison.to_csv(REPORTS_DIR / "home_range_comparison.csv", index=False)
        save_pickle(
            {
                "summary": summary_stats,
                "comparison_df": comparison,
            },
            MODELS_DIR / "home_range_summary.pkl",
            logger,
        )
        
        # Save QA report
        qa_report = {
            "timestamp": str(ctx.start_time),
            "summary_stats": summary_stats,
            "n_mcp_95": len(mcp_95),
            "n_kde_95": len(kde_95),
            "output_files": [
                str(MODELS_DIR / "mcp_95.gpkg"),
                str(MODELS_DIR / "kde_95.gpkg"),
                str(REPORTS_DIR / "home_range_comparison.csv"),
                str(MODELS_DIR / "home_range_summary.pkl"),
            ]
        }
        
        save_pickle(
            qa_report,
            REPORTS_DIR / "home_range_analysis_qa_report.pkl",
            logger
        )
        
        # Update context results
        ctx.results["summary_stats"] = summary_stats
        ctx.results["home_ranges_calculated"] = len(mcp_95) + len(kde_95)
        
        logger.info("\n" + "=" * 60)
        logger.info("Home Range Analysis Complete!")
        logger.info("=" * 60)


if __name__ == "__main__":
    main()
