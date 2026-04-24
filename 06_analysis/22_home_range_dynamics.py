#!/usr/bin/env python3
# ============================================================================
# SCRIPT: 22_home_range_dynamics.py
# PURPOSE: Temporal home range dynamics and seasonal variation analysis
# AUTHOR: Elephant Movement Ecology Team
# DATE: 2026-04-03
# VERSION: 1.0
# ============================================================================

import sys
from pathlib import Path
from typing import Dict, List, Any, Optional, Tuple
import warnings

import numpy as np
import pandas as pd
import geopandas as gpd
from shapely.geometry import Polygon
from scipy.spatial import ConvexHull
import matplotlib.pyplot as plt
import seaborn as sns

sys.path.insert(0, str(Path(__file__).parent))

from config import (
    PROJECT_ROOT, PROCESSED_DATA_DIR, OUTPUTS_DIR,
    REPORTS_DIR, FIGURES_DIR, MODELS_DIR, params
)
from utils import RunContext, setup_logging, save_pickle, load_canonical_movement_gdf
from plotting_utils import (
    set_pub_style, save_figure, CB_PALETTE, format_axes, label_panel, JOURNAL_SIZES,
    add_map_elements, add_spatial_context, load_spatial_context_layers, set_spatial_extent,
)

warnings.filterwarnings('ignore')
sns.set_theme(style="whitegrid", font_scale=1.1)


class HomeRangeDynamicsAnalyzer:
    """Analyze temporal dynamics in elephant home ranges."""
    
    def __init__(self, seed: int = 42):
        self.seed = seed
        
    def calculate_temporal_home_ranges(self, movement_data: pd.DataFrame,
                                       time_window: str = 'M',
                                       percentiles: List[int] = [50, 95]) -> pd.DataFrame:
        """
        Calculate home ranges for each time window.
        
        Args:
            movement_data: GPS data with datetime
            time_window: Pandas frequency ('M' = monthly, 'W' = weekly)
            percentiles: KDE percentiles to calculate
            
        Returns:
            DataFrame with home range areas over time
        """
        movement_data = movement_data.copy()
        movement_data['datetime'] = pd.to_datetime(movement_data['datetime_local'])
        movement_data['time_window'] = movement_data['datetime'].dt.to_period(time_window)

        results = []
        
        for ele_id in movement_data['id'].unique():
            ele_data = movement_data[movement_data['id'] == ele_id]
            
            for window, window_data in ele_data.groupby('time_window'):
                if len(window_data) < 10:
                    continue
                
                coords = window_data[['x', 'y']].dropna().values

                if len(coords) >= 3:
                    try:
                        hull = Polygon(coords[ConvexHull(coords).vertices])
                        mcp_area = hull.area / 1_000_000
                    except Exception:
                        mcp_area = np.nan
                else:
                    mcp_area = np.nan

                # Elliptical spread proxy in projected metres
                x_sd = window_data['x'].std()
                y_sd = window_data['y'].std()
                kde_area = np.pi * x_sd * y_sd / 1_000_000 if pd.notna(x_sd) and pd.notna(y_sd) else np.nan

                results.append({
                    'id': ele_id,
                    'time_window': str(window),
                    'n_fixes': len(window_data),
                    'mcp_area_km2': mcp_area,
                    'kde_approx_area_km2': kde_area,
                    'x_range_km': (window_data['x'].max() - window_data['x'].min()) / 1000,
                    'y_range_km': (window_data['y'].max() - window_data['y'].min()) / 1000,
                    'centroid_x': window_data['x'].mean(),
                    'centroid_y': window_data['y'].mean()
                })
        
        return pd.DataFrame(results)
    
    def calculate_seasonal_ranges(self, movement_data: pd.DataFrame) -> Dict[str, pd.DataFrame]:
        """Calculate home ranges by season."""
        movement_data = movement_data.copy()
        movement_data['datetime'] = pd.to_datetime(movement_data['datetime_local'])
        movement_data['month'] = movement_data['datetime'].dt.month
        
        # Define Bhutan seasons
        def get_season(month):
            if month in [3, 4, 5]:
                return 'Spring'
            elif month in [6, 7, 8]:
                return 'Monsoon'
            elif month in [9, 10, 11]:
                return 'Autumn'
            else:
                return 'Winter'
        
        movement_data['season'] = movement_data['month'].apply(get_season)
        
        seasonal_results = {}
        
        for ele_id in movement_data['id'].unique():
            ele_data = movement_data[movement_data['id'] == ele_id]
            seasonal_results[ele_id] = {}
            
            for season in ['Spring', 'Monsoon', 'Autumn', 'Winter']:
                season_data = ele_data[ele_data['season'] == season]
                
                if len(season_data) < 10:
                    continue
                
                seasonal_results[ele_id][season] = {
                    'n_fixes': len(season_data),
                    'x_mean': season_data['x'].mean(),
                    'y_mean': season_data['y'].mean(),
                    'x_sd': season_data['x'].std(),
                    'y_sd': season_data['y'].std(),
                    'area_approx': np.pi * season_data['x'].std() *
                                  season_data['y'].std() / 1_000_000
                }
        
        return seasonal_results
    
    def analyze_range_shifts(self, temporal_hr: pd.DataFrame) -> pd.DataFrame:
        """Analyze home range centroid shifts over time."""
        shifts = []
        
        for ele_id in temporal_hr['id'].unique():
            ele_data = temporal_hr[temporal_hr['id'] == ele_id].sort_values('time_window')
            
            if len(ele_data) < 2:
                continue
            
            # Calculate centroid shifts
            ele_data = ele_data.copy()
            ele_data['x_shift_km'] = ele_data['centroid_x'].diff() / 1000
            ele_data['y_shift_km'] = ele_data['centroid_y'].diff() / 1000
            ele_data['total_shift_km'] = np.sqrt(
                ele_data['x_shift_km']**2 + ele_data['y_shift_km']**2)
            
            shifts.append(ele_data)
        
        return pd.concat(shifts, ignore_index=True)
    
    def plot_home_range_dynamics(self, temporal_hr: pd.DataFrame,
                                save_path: Path = None) -> plt.Figure:
        """Plot home range area over time."""
        set_pub_style()
        fig, axes = plt.subplots(1, 2, figsize=JOURNAL_SIZES["2col"])

        elephants = temporal_hr['id'].unique()
        colors = ['#1F6F8B', '#D17A22', '#4CB391', '#7A3E9D']

        # Home range area over time
        ax1 = axes[0]
        for idx, ele_id in enumerate(elephants):
            ele_data = temporal_hr[temporal_hr['id'] == ele_id]
            ax1.plot(ele_data['time_window'], ele_data['mcp_area_km2'],
                    marker='o', color=colors[idx % len(colors)], label=ele_id,
                    linewidth=1.2, markersize=4)
            if 'kde_approx_area_km2' in ele_data.columns:
                ax1.plot(ele_data['time_window'], ele_data['kde_approx_area_km2'],
                         color=colors[idx % len(colors)], linewidth=0.8, alpha=0.4, linestyle='--')

        ax1.set_xlabel('Time Window', fontsize=8)
        ax1.set_ylabel('Area (km²)', fontsize=8)
        ax1.set_title('Monthly Home-Range Dynamics', fontsize=9, fontweight='bold')
        ax1.tick_params(axis='x', rotation=45, labelsize=7)
        ax1.legend(fontsize=7)
        format_axes(ax1, grid=True, grid_axis='y')
        label_panel(ax1, 'A')

        # Seasonal spread by elephant
        ax2 = axes[1]
        box_data = [
            temporal_hr.loc[temporal_hr['id'] == ele_id, 'mcp_area_km2'].dropna().values
            for ele_id in elephants
        ]
        bp = ax2.boxplot(
            box_data,
            patch_artist=True,
            widths=0.6,
            medianprops=dict(color='black', linewidth=1.0),
            boxprops=dict(linewidth=0.8),
            whiskerprops=dict(linewidth=0.8),
            capprops=dict(linewidth=0.8),
        )
        for patch, color in zip(bp['boxes'], colors):
            patch.set_facecolor(color)
            patch.set_alpha(0.75)
        ax2.set_xticklabels(elephants, fontsize=7)
        ax2.set_xlabel('Elephant ID', fontsize=8)
        ax2.set_ylabel('Monthly MCP area (km²)', fontsize=8)
        ax2.set_title('Distribution of Monthly Home-Range Area', fontsize=9, fontweight='bold')
        format_axes(ax2, grid=True, grid_axis='y')
        label_panel(ax2, 'B')

        if save_path:
            save_figure(fig, Path(save_path).with_suffix(''))
        return fig
    
    def plot_centroid_shifts(self, shifts_df: pd.DataFrame,
                            save_path: Path = None) -> plt.Figure:
        """Plot home range centroid movement over time."""
        set_pub_style()
        fig, ax = plt.subplots(figsize=JOURNAL_SIZES["2col"])

        elephants = shifts_df['id'].unique()
        colors = ['#1F6F8B', '#D17A22', '#4CB391', '#7A3E9D']
        context_layers = load_spatial_context_layers(target_crs="EPSG:5266")
        add_spatial_context(
            ax,
            study_area=context_layers.get("study_area"),
            rivers=context_layers.get("rivers"),
            roads=context_layers.get("roads"),
            basemap=context_layers.get("basemap"),
        )

        for idx, ele_id in enumerate(elephants):
            ele_data = shifts_df[shifts_df['id'] == ele_id].dropna(subset=['centroid_x', 'centroid_y'])

            ax.plot(ele_data['centroid_x'], ele_data['centroid_y'],
                   marker='o', color=colors[idx % len(colors)], label=ele_id,
                   linewidth=1.2, markersize=4)

            # Annotate first and last points
            if len(ele_data) > 0:
                ax.annotate('Start', (ele_data.iloc[0]['centroid_x'],
                                     ele_data.iloc[0]['centroid_y']),
                           fontsize=7, color=colors[idx % len(colors)])
                ax.annotate('End', (ele_data.iloc[-1]['centroid_x'],
                                   ele_data.iloc[-1]['centroid_y']),
                           fontsize=7, color=colors[idx % len(colors)])

        ax.set_xlabel('Easting (m)', fontsize=8)
        ax.set_ylabel('Northing (m)', fontsize=8)
        ax.set_title('Centroid Shifts of Monthly Home Ranges', fontsize=9, fontweight='bold')
        ax.legend(fontsize=7)
        valid_shifts = shifts_df.dropna(subset=['centroid_x', 'centroid_y'])
        if len(valid_shifts) > 0:
            bounds = (
                float(valid_shifts['centroid_x'].min()),
                float(valid_shifts['centroid_y'].min()),
                float(valid_shifts['centroid_x'].max()),
                float(valid_shifts['centroid_y'].max()),
            )
            set_spatial_extent(ax, bounds, min_pad=1000)
        format_axes(ax)
        add_map_elements(ax, scalebar_length=10000)
        label_panel(ax, 'A')

        if save_path:
            save_figure(fig, Path(save_path).with_suffix(''))
        return fig


def main():
    """Run home range dynamics analysis."""
    with RunContext(script_id="22_home_range_dynamics") as ctx:
        logger = setup_logging(
            REPORTS_DIR / f"22_home_range_dynamics_{pd.Timestamp.now().strftime('%Y%m%d_%H%M%S')}.log"
        )
        logger.info("=" * 60)
        logger.info("Home Range Dynamics and Seasonal Variation")
        logger.info("=" * 60)
        
        try:
            movement_data = load_canonical_movement_gdf(logger=logger)
        except Exception as exc:
            logger.error("No movement data found: %s", exc)
            return
        
        analyzer = HomeRangeDynamicsAnalyzer()
        
        # Temporal home ranges
        logger.info("\nCalculating monthly home ranges...")
        temporal_hr = analyzer.calculate_temporal_home_ranges(movement_data, time_window='M')
        
        if len(temporal_hr) > 0:
            logger.info(f"\nMonthly Home Range Summary:")
            logger.info(f"Mean MCP area: {temporal_hr['mcp_area_km2'].mean():.2f} km²")
            logger.info(f"Max MCP area: {temporal_hr['mcp_area_km2'].max():.2f} km²")
            logger.info(f"Min MCP area: {temporal_hr['mcp_area_km2'].min():.2f} km²")
            
            save_pickle(temporal_hr, MODELS_DIR / "temporal_home_ranges.pkl", logger)
            
            # Plot
            analyzer.plot_home_range_dynamics(
                temporal_hr, save_path=FIGURES_DIR / "22_home_range_dynamics.png"
            )
        
        # Seasonal ranges
        logger.info("\nCalculating seasonal home ranges...")
        seasonal = analyzer.calculate_seasonal_ranges(movement_data)
        
        for ele_id, seasons in seasonal.items():
            logger.info(f"\n{ele_id} Seasonal Ranges:")
            for season, data in seasons.items():
                logger.info(f"  {season}: {data['area_approx']:.2f} km², "
                          f"n={data['n_fixes']}")
        
        save_pickle(seasonal, MODELS_DIR / "seasonal_home_ranges.pkl", logger)
        
        # Range shifts
        if len(temporal_hr) > 0:
            logger.info("\nAnalyzing home range shifts...")
            shifts = analyzer.analyze_range_shifts(temporal_hr)
            
            if len(shifts) > 0 and 'total_shift_km' in shifts.columns:
                logger.info(f"Mean monthly shift: {shifts['total_shift_km'].mean():.2f} km")
                logger.info(f"Max monthly shift: {shifts['total_shift_km'].max():.2f} km")
            
            analyzer.plot_centroid_shifts(
                shifts, save_path=FIGURES_DIR / "22_centroid_shifts.png"
            )
        
        logger.info("\nHome Range Dynamics Analysis Complete!")
        ctx.results["analysis_type"] = "home_range_dynamics"


if __name__ == "__main__":
    main()
