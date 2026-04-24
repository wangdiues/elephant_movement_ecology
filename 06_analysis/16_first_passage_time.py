#!/usr/bin/env python3
# ============================================================================
# SCRIPT: 16_first_passage_time.py
# PURPOSE: First Passage Time analysis to identify Area-Restricted Search (foraging zones)
# AUTHOR: Elephant Movement Ecology Team
# DATE: 2026-04-03
# VERSION: 1.0
# ============================================================================
"""
First Passage Time (FPT) Analysis
==================================
Identifies Area-Restricted Search (ARS) behavior where elephants spend
disproportionate time in specific areas, indicating foraging zones.

Method:
- For each location, calculate time to cross a circle of radius r
- Peak FPT values indicate intensive search/foraging behavior
- Multi-scale analysis identifies optimal search radius

Input:  movement_metrics.parquet or clean_gps_data.parquet
Output: ARS zones (GPKG), FPT plots, optimal radius analysis
"""

import sys
from pathlib import Path
from typing import Dict, List, Any, Optional, Tuple
import warnings

import numpy as np
import pandas as pd
import geopandas as gpd
from shapely.geometry import Point, Polygon
from scipy.optimize import minimize_scalar
import matplotlib.pyplot as plt
import seaborn as sns

sys.path.insert(0, str(Path(__file__).parent))

from config import (
    PROJECT_ROOT, PROCESSED_DATA_DIR, OUTPUTS_DIR,
    REPORTS_DIR, FIGURES_DIR, MODELS_DIR, params
)
from utils import RunContext, setup_logging, save_pickle
from plotting_utils import (
    set_pub_style, save_figure, CB_PALETTE, get_cb_palette, CB_DIVERGING,
    format_axes, label_panel, JOURNAL_SIZES, add_colorbar, PLOT_SIZES
)

warnings.filterwarnings('ignore')
sns.set_theme(style="whitegrid", font_scale=1.1)


# ============================================================================
# FIRST PASSAGE TIME ANALYSIS
# ============================================================================

class FirstPassageTimeAnalyzer:
    """
    Calculate First Passage Time for movement trajectory analysis.
    
    FPT = time taken to cross a circle of radius r centered on each point
    High FPT = Area-Restricted Search (foraging, resting)
    Low FPT = Transit movement
    """
    
    def __init__(self, seed: int = 42):
        self.seed = seed
        
    def calculate_fpt(self, trajectory: pd.DataFrame, 
                     radius: float = 500.0) -> pd.DataFrame:
        """
        Calculate First Passage Time for a single trajectory.
        
        Args:
            trajectory: DataFrame with x_utm, y_utm, datetime, sorted by time
            radius: Search radius in meters
            
        Returns:
            DataFrame with FPT values added
        """
        if len(trajectory) < 10:
            trajectory['fpt'] = np.nan
            return trajectory
        
        # Ensure sorted by time
        trajectory = trajectory.sort_values('datetime_local').reset_index(drop=True)
        
        # Extract coordinates and times
        x = trajectory['x_utm'].values if 'x_utm' in trajectory.columns else trajectory['longitude'].values * 111000
        y = trajectory['y_utm'].values if 'y_utm' in trajectory.columns else trajectory['latitude'].values * 111000
        times = pd.to_datetime(trajectory['datetime_local']).values.astype(np.int64) / 1e9  # Convert to seconds
        
        n_points = len(trajectory)
        fpt = np.zeros(n_points)
        
        for i in range(n_points):
            # Calculate distances from point i to all other points
            distances = np.sqrt((x - x[i])**2 + (y - y[i])**2)
            
            # Find first exit from circle (going forward)
            forward_exit = None
            for j in range(i + 1, n_points):
                if distances[j] > radius:
                    forward_exit = j
                    break
            
            # Find first exit from circle (going backward)
            backward_exit = None
            for j in range(i - 1, -1, -1):
                if distances[j] > radius:
                    backward_exit = j
                    break
            
            # Calculate FPT
            if forward_exit is not None and backward_exit is not None:
                fpt[i] = times[forward_exit] - times[backward_exit]
            elif forward_exit is not None:
                fpt[i] = times[forward_exit] - times[i]
            elif backward_exit is not None:
                fpt[i] = times[i] - times[backward_exit]
            else:
                fpt[i] = times[-1] - times[0]
        
        # Convert to hours
        fpt_hours = fpt / 3600.0
        
        trajectory = trajectory.copy()
        trajectory[f'fpt_r{int(radius)}m'] = fpt_hours
        
        return trajectory
    
    def calculate_multi_scale_fpt(self, trajectory: pd.DataFrame,
                                 radii: List[float] = None) -> pd.DataFrame:
        """
        Calculate FPT at multiple spatial scales.
        
        Args:
            trajectory: Movement trajectory
            radii: List of radii to test
            
        Returns:
            DataFrame with FPT for each radius
        """
        if radii is None:
            radii = [100, 200, 300, 400, 500, 750, 1000, 1500, 2000]
        
        trajectory = trajectory.sort_values('datetime_local').reset_index(drop=True)
        
        for radius in radii:
            trajectory = self.calculate_fpt(trajectory, radius)
        
        return trajectory
    
    def find_optimal_radius(self, trajectory: pd.DataFrame,
                           radii: List[float] = None) -> Tuple[float, pd.DataFrame]:
        """
        Find optimal search radius using variance maximization.
        
        The optimal radius maximizes the variance of log(FPT),
        indicating the scale at which ARS is most pronounced.
        
        Args:
            trajectory: Movement trajectory
            radii: Radii to test
            
        Returns:
            (optimal_radius, results_df)
        """
        if radii is None:
            radii = np.arange(100, 3000, 100)
        
        results = []
        
        for radius in radii:
            fpt_traj = self.calculate_fpt(trajectory, radius)
            fpt_col = f'fpt_r{int(radius)}m'
            
            if fpt_col in fpt_traj.columns:
                fpt_values = fpt_traj[fpt_col].dropna()
                
                if len(fpt_values) > 5:
                    log_fpt = np.log(fpt_values + 1)
                    variance = log_fpt.var()
                    
                    results.append({
                        'radius': radius,
                        'variance': variance,
                        'mean_fpt': fpt_values.mean(),
                        'median_fpt': fpt_values.median(),
                        'n_valid': len(fpt_values)
                    })
        
        results_df = pd.DataFrame(results)
        
        if len(results_df) > 0:
            optimal_idx = results_df['variance'].idxmax()
            optimal_radius = results_df.loc[optimal_idx, 'radius']
        else:
            optimal_radius = 500.0
        
        return optimal_radius, results_df
    
    def detect_ars_zones(self, trajectory: pd.DataFrame,
                        radius: float = None,
                        threshold_percentile: float = 75.0) -> gpd.GeoDataFrame:
        """
        Detect Area-Restricted Search zones.
        
        Args:
            trajectory: Movement trajectory with FPT calculated
            radius: Search radius (auto-detected if None)
            threshold_percentile: FPT percentile threshold for ARS
            
        Returns:
            GeoDataFrame with ARS zones
        """
        if radius is None:
            radius, _ = self.find_optimal_radius(trajectory)
        
        fpt_col = f'fpt_r{int(radius)}m'
        
        if fpt_col not in trajectory.columns:
            trajectory = self.calculate_fpt(trajectory, radius)
        
        # Identify ARS points (high FPT)
        threshold = trajectory[fpt_col].quantile(threshold_percentile / 100.0)
        ars_points = trajectory[trajectory[fpt_col] >= threshold].copy()
        
        # Ensure ars_points is a proper GeoDataFrame before buffering
        if isinstance(ars_points, gpd.GeoDataFrame) and ars_points.geometry.name:
            pass  # already a valid GeoDataFrame
        elif 'geometry' in ars_points.columns:
            geom_series = gpd.GeoSeries.from_wkb(ars_points['geometry']) \
                if ars_points['geometry'].dtype == object else ars_points['geometry']
            ars_points = gpd.GeoDataFrame(ars_points, geometry=geom_series, crs="EPSG:4326")
        elif 'x_utm' in ars_points.columns and 'y_utm' in ars_points.columns:
            ars_points = gpd.GeoDataFrame(
                ars_points,
                geometry=gpd.points_from_xy(ars_points['x_utm'], ars_points['y_utm']),
                crs="EPSG:5266"
            )
        else:
            ars_points = gpd.GeoDataFrame(
                ars_points,
                geometry=gpd.points_from_xy(ars_points['longitude'], ars_points['latitude']),
                crs="EPSG:4326"
            )

        # Dissolve nearby ARS points into zones
        ars_points['ars_buffer'] = ars_points.geometry.buffer(radius)
        
        # Merge overlapping buffers
        merged = ars_points['ars_buffer'].unary_union
        
        if hasattr(merged, 'geoms'):
            ars_zones = gpd.GeoDataFrame(
                {'geometry': list(merged.geoms)},
                crs="EPSG:5266"
            )
        else:
            ars_zones = gpd.GeoDataFrame(
                {'geometry': [merged]},
                crs="EPSG:5266"
            )
        
        # Calculate zone attributes
        ars_zones['area_km2'] = ars_zones.geometry.area / 1e6
        ars_zones['n_ars_points'] = [
            len(ars_points[ars_points.geometry.within(row.geometry)])
            for _, row in ars_zones.iterrows()
        ]
        ars_zones['mean_fpt'] = [
            ars_points[ars_points.geometry.within(row.geometry)][fpt_col].mean()
            for _, row in ars_zones.iterrows()
        ]
        
        return ars_zones
    
    def plot_fpt_trajectory(self, trajectory: pd.DataFrame,
                           radius: float = 500.0,
                           save_path: Path = None) -> plt.Figure:
        """Plot trajectory colored by FPT."""
        set_pub_style()
        fpt_col = f'fpt_r{int(radius)}m'

        if fpt_col not in trajectory.columns:
            trajectory = self.calculate_fpt(trajectory, radius)

        fig, axes = plt.subplots(1, 2, figsize=JOURNAL_SIZES["2col"])

        # Map view
        ax1 = axes[0]
        sc = ax1.scatter(
            trajectory['x_utm'] if 'x_utm' in trajectory.columns else trajectory['longitude'] * 111000,
            trajectory['y_utm'] if 'y_utm' in trajectory.columns else trajectory['latitude'] * 111000,
            c=trajectory[fpt_col],
            cmap='YlOrRd',
            s=4,
            alpha=0.7
        )
        plt.colorbar(sc, ax=ax1, label='First Passage Time (hours)')
        ax1.set_xlabel('X (UTM)', fontsize=8)
        ax1.set_ylabel('Y (UTM)', fontsize=8)
        ax1.set_title(f'FPT Trajectory (r={radius}m)', fontsize=9)
        ax1.set_aspect('equal')
        format_axes(ax1)
        label_panel(ax1, 'A')

        # FPT distribution
        ax2 = axes[1]
        ax2.hist(trajectory[fpt_col].dropna(), bins=50, color=CB_PALETTE[4],
                edgecolor='white', alpha=0.7)
        ax2.axvline(trajectory[fpt_col].quantile(0.75), color=CB_PALETTE[5], linestyle='--',
                   label=f'75th percentile: {trajectory[fpt_col].quantile(0.75):.1f}h')
        ax2.set_xlabel('First Passage Time (hours)', fontsize=8)
        ax2.set_ylabel('Frequency', fontsize=8)
        ax2.set_title('FPT Distribution', fontsize=9)
        ax2.legend(fontsize=7)
        format_axes(ax2, grid=True, grid_axis='y')
        label_panel(ax2, 'B')

        if save_path:
            save_figure(fig, Path(save_path).with_suffix(''), formats=['png'])
            print(f"Saved FPT trajectory plot to {save_path}")

        return fig
    
    def plot_radius_optimization(self, radius_results: pd.DataFrame,
                                save_path: Path = None) -> plt.Figure:
        """Plot variance vs radius to show optimal scale."""
        set_pub_style()
        fig, axes = plt.subplots(1, 2, figsize=JOURNAL_SIZES["2col"])

        # Variance vs radius
        ax1 = axes[0]
        ax1.plot(radius_results['radius'], radius_results['variance'],
                color=CB_PALETTE[4], marker='o', linewidth=1.0, markersize=4)
        optimal_idx = radius_results['variance'].idxmax()
        optimal_r = radius_results.loc[optimal_idx, 'radius']
        ax1.axvline(optimal_r, color=CB_PALETTE[5], linestyle='--',
                   label=f'Optimal radius: {optimal_r:.0f}m')
        ax1.set_xlabel('Search Radius (m)', fontsize=8)
        ax1.set_ylabel('Variance of log(FPT)', fontsize=8)
        ax1.set_title('Optimal Search Radius Detection', fontsize=9)
        ax1.legend(fontsize=7)
        format_axes(ax1, grid=True, grid_axis='y')
        label_panel(ax1, 'A')

        # Mean FPT vs radius
        ax2 = axes[1]
        ax2.plot(radius_results['radius'], radius_results['mean_fpt'],
                color=CB_PALETTE[2], marker='o', linewidth=1.0, markersize=4)
        ax2.set_xlabel('Search Radius (m)', fontsize=8)
        ax2.set_ylabel('Mean FPT (hours)', fontsize=8)
        ax2.set_title('Mean FPT by Radius', fontsize=9)
        format_axes(ax2, grid=True, grid_axis='y')
        label_panel(ax2, 'B')

        if save_path:
            save_figure(fig, Path(save_path).with_suffix(''), formats=['png'])
            print(f"Saved radius optimization plot to {save_path}")

        return fig


# ============================================================================
# MAIN
# ============================================================================

def main():
    """Run First Passage Time analysis."""
    
    with RunContext(script_id="16_first_passage_time") as ctx:
        logger = setup_logging(
            REPORTS_DIR / f"16_fpt_{pd.Timestamp.now().strftime('%Y%m%d_%H%M%S')}.log"
        )
        
        logger.info("=" * 60)
        logger.info("First Passage Time Analysis - Area-Restricted Search Detection")
        logger.info("=" * 60)
        
        # Load movement data
        movement_file = PROCESSED_DATA_DIR / "movement_metrics.parquet"
        
        if not movement_file.exists():
            movement_file = PROCESSED_DATA_DIR / "clean_gps_data.parquet"
        
        if movement_file.exists():
            movement_data = pd.read_parquet(movement_file)
            logger.info(f"Loaded {len(movement_data)} records")
        else:
            logger.error("No movement data found.")
            return
        
        analyzer = FirstPassageTimeAnalyzer()
        
        all_ars_zones = []
        all_radius_results = []
        
        # Analyze each elephant
        for ele_id in movement_data['id'].unique():
            logger.info(f"\n{'='*60}")
            logger.info(f"Analyzing {ele_id}")
            logger.info(f"{'='*60}")
            
            ele_data = movement_data[movement_data['id'] == ele_id].copy()
            ele_data = ele_data.sort_values('datetime_local').reset_index(drop=True)
            
            logger.info(f"Records: {len(ele_data)}")
            logger.info(f"Date range: {ele_data['datetime_local'].min()} to {ele_data['datetime_local'].max()}")
            
            # Find optimal radius
            logger.info("\nFinding optimal search radius...")
            optimal_radius, radius_results = analyzer.find_optimal_radius(ele_data)
            
            logger.info(f"Optimal radius: {optimal_radius:.0f}m")
            logger.info(f"Max variance: {radius_results['variance'].max():.3f}")
            
            radius_results['id'] = ele_id
            all_radius_results.append(radius_results)
            
            # Calculate FPT at optimal radius
            logger.info(f"\nCalculating FPT at r={optimal_radius:.0f}m...")
            ele_data = analyzer.calculate_fpt(ele_data, optimal_radius)
            
            fpt_col = f'fpt_r{int(optimal_radius)}m'
            logger.info(f"Mean FPT: {ele_data[fpt_col].mean():.2f} hours")
            logger.info(f"Median FPT: {ele_data[fpt_col].median():.2f} hours")
            logger.info(f"Max FPT: {ele_data[fpt_col].max():.2f} hours")
            
            # Detect ARS zones
            logger.info("\nDetecting ARS zones...")
            ars_zones = analyzer.detect_ars_zones(ele_data, radius=optimal_radius)
            
            logger.info(f"Detected {len(ars_zones)} ARS zones")
            
            if len(ars_zones) > 0:
                logger.info(f"Total ARS area: {ars_zones['area_km2'].sum():.2f} km²")
                logger.info(f"Mean zone area: {ars_zones['area_km2'].mean():.2f} km²")
                logger.info(f"Mean ARS points per zone: {ars_zones['n_ars_points'].mean():.1f}")
            
            ars_zones['id'] = ele_id
            all_ars_zones.append(ars_zones)
            
            # Plot FPT trajectory
            analyzer.plot_fpt_trajectory(
                ele_data,
                radius=optimal_radius,
                save_path=FIGURES_DIR / f"16_fpt_trajectory_{ele_id}.png"
            )
            
            # Plot radius optimization
            analyzer.plot_radius_optimization(
                radius_results,
                save_path=FIGURES_DIR / f"16_radius_optimization_{ele_id}.png"
            )
        
        # Combine results
        if all_ars_zones:
            combined_ars = pd.concat(all_ars_zones, ignore_index=True)
            combined_ars = gpd.GeoDataFrame(combined_ars, crs="EPSG:5266")
            combined_ars.to_file(PROCESSED_DATA_DIR / "ars_zones.gpkg", driver="GPKG")
            logger.info(f"\nSaved {len(combined_ars)} ARS zones to ars_zones.gpkg")
            
            save_pickle(combined_ars, MODELS_DIR / "ars_zones.pkl", logger)
        
        if all_radius_results:
            combined_radius = pd.concat(all_radius_results, ignore_index=True)
            save_pickle(combined_radius, MODELS_DIR / "fpt_radius_optimization.pkl", logger)
        
        logger.info("\nFirst Passage Time Analysis Complete!")
        ctx.results["analysis_type"] = "first_passage_time"
        ctx.results["n_ars_zones"] = len(combined_ars) if all_ars_zones else 0


if __name__ == "__main__":
    main()
