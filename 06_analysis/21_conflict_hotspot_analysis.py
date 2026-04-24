#!/usr/bin/env python3
# ============================================================================
# SCRIPT: 21_conflict_hotspot_analysis.py
# PURPOSE: Spatiotemporal conflict hotspot detection and risk factor analysis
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
from scipy import stats
from scipy.spatial import KDTree
import matplotlib.pyplot as plt
import seaborn as sns

sys.path.insert(0, str(Path(__file__).parent))

from config import (
    PROJECT_ROOT, PROCESSED_DATA_DIR, OUTPUTS_DIR, CONFLICT_DATA_DIR,
    REPORTS_DIR, FIGURES_DIR, INTERACTIVE_MAPS_DIR, MODELS_DIR, ENVIRONMENTAL_DATA_DIR,
    params, STUDY_AREA_BBOX
)
from utils import (
    RunContext, setup_logging, save_pickle,
    load_conflict_geodata,
)
from plotting_utils import (
    set_pub_style, save_figure, CB_PALETTE, format_axes, label_panel, JOURNAL_SIZES,
    add_map_elements, add_spatial_context, load_spatial_context_layers, set_spatial_extent,
    save_interactive_map,
)

warnings.filterwarnings('ignore')
sns.set_theme(style="whitegrid", font_scale=1.1)


class ConflictHotspotAnalyzer:
    """Detect and analyze conflict hotspots using multiple methods."""
    
    def __init__(self, seed: int = 42):
        self.seed = seed
        
    def load_conflict_data(self) -> Optional[gpd.GeoDataFrame]:
        """Load conflict incident data."""
        try:
            return load_conflict_geodata(target_crs="EPSG:5266")
        except Exception:
            return None
    
    def getis_ord_gi_star(self, conflict_gdf: gpd.GeoDataFrame,
                         distance_band: float = 5000.0) -> gpd.GeoDataFrame:
        """
        Getis-Ord Gi* hotspot analysis.
        
        Identifies statistically significant spatial clusters of high/low values.
        """
        # Create grid
        bounds = conflict_gdf.total_bounds
        cell_size = 1000  # 1km grid
        
        x_grid = np.arange(bounds[0], bounds[2], cell_size)
        y_grid = np.arange(bounds[1], bounds[3], cell_size)
        
        # Count conflicts per grid cell
        grid_counts = np.zeros((len(y_grid), len(x_grid)))
        
        for geom in conflict_gdf.geometry:
            i = int((geom.y - bounds[1]) / cell_size)
            j = int((geom.x - bounds[0]) / cell_size)
            if 0 <= i < len(y_grid) and 0 <= j < len(x_grid):
                grid_counts[i, j] += 1
        
        # Calculate Gi* statistic
        gi_star = np.zeros_like(grid_counts, dtype=float)
        p_values = np.ones_like(grid_counts, dtype=float)
        
        for i in range(len(y_grid)):
            for j in range(len(x_grid)):
                # Get neighbors within distance_band
                y_center = y_grid[i] + cell_size / 2
                x_center = x_grid[j] + cell_size / 2
                
                distances = np.sqrt(
                    (y_grid[:, np.newaxis] - y_center) ** 2 +
                    (x_grid[np.newaxis, :] - x_center) ** 2
                )
                
                weights = (distances <= distance_band).astype(float)
                weights[i, j] = 0  # Exclude self
                
                n_neighbors = weights.sum()
                if n_neighbors == 0:
                    continue
                
                # Local sum vs global mean
                local_sum = (weights * grid_counts).sum()
                global_mean = grid_counts.mean()
                global_std = grid_counts.std()
                
                if global_std == 0:
                    continue
                
                # Gi* statistic
                gi_star[i, j] = (local_sum - global_mean * n_neighbors) / (
                    global_std * np.sqrt(n_neighbors)
                )
                
                # Approximate p-value
                p_values[i, j] = 2 * (1 - stats.norm.cdf(abs(gi_star[i, j])))
        
        # Create GeoDataFrame
        hotspots = []
        for i in range(len(y_grid)):
            for j in range(len(x_grid)):
                if grid_counts[i, j] > 0:
                    hotspots.append({
                        'geometry': gpd.points_from_xy(
                            [x_grid[j] + cell_size/2], [y_grid[i] + cell_size/2]
                        )[0],
                        'conflict_count': int(grid_counts[i, j]),
                        'gi_star': gi_star[i, j],
                        'p_value': p_values[i, j],
                        'is_hotspot': (gi_star[i, j] > 1.65) & (p_values[i, j] < 0.1),
                        'is_coldspot': (gi_star[i, j] < -1.65) & (p_values[i, j] < 0.1)
                    })
        
        return gpd.GeoDataFrame(hotspots, crs="EPSG:32646")
    
    def kernel_density_estimation(self, conflict_gdf: gpd.GeoDataFrame,
                                  bandwidth: float = 3000.0,
                                  resolution: int = 200) -> Tuple[np.ndarray, Any]:
        """
        Kernel density estimation for conflict intensity.
        """
        from scipy.stats import gaussian_kde
        
        coords = np.array([[g.x, g.y] for g in conflict_gdf.geometry]).T
        
        if len(coords[0]) < 2:
            return None, None
        
        kde = gaussian_kde(coords, bw_method=bandwidth / 1000)
        
        bounds = conflict_gdf.total_bounds
        x = np.linspace(bounds[0], bounds[2], resolution)
        y = np.linspace(bounds[1], bounds[3], resolution)
        X, Y = np.meshgrid(x, y)
        positions = np.vstack([X.ravel(), Y.ravel()])
        
        density = kde(positions).reshape(X.shape)
        
        return density, (x, y)
    
    def temporal_analysis(self, conflict_gdf: gpd.GeoDataFrame) -> pd.DataFrame:
        """Analyze temporal patterns in conflicts."""
        if 'datetime' not in conflict_gdf.columns:
            return pd.DataFrame()
        
        df = conflict_gdf.copy()
        df['datetime'] = pd.to_datetime(df['datetime'], errors='coerce')
        df = df.dropna(subset=['datetime'])
        
        df['hour'] = df['datetime'].dt.hour
        df['day_of_week'] = df['datetime'].dt.dayofweek
        df['month'] = df['datetime'].dt.month
        df['year'] = df['datetime'].dt.year
        
        temporal_patterns = {
            'by_hour': df.groupby('hour').size(),
            'by_day': df.groupby('day_of_week').size(),
            'by_month': df.groupby('month').size(),
            'by_year': df.groupby('year').size()
        }
        
        return pd.DataFrame({k: v for k, v in temporal_patterns.items()}).fillna(0)
    
    def risk_factor_analysis(self, conflict_gdf: gpd.GeoDataFrame,
                            movement_data: pd.DataFrame = None) -> Dict[str, Any]:
        """Analyze environmental risk factors for conflicts."""
        results = {}
        
        # Distance-based analysis
        if movement_data is not None and 'dist_road' in movement_data.columns:
            conflict_data = conflict_gdf.copy()
            
            # Compare conflict vs random locations
            if 'dist_road' in conflict_data.columns:
                results['dist_road'] = {
                    'conflict_mean': conflict_data['dist_road'].mean(),
                    'conflict_median': conflict_data['dist_road'].median()
                }
        
        # Damage type analysis
        if 'damage_type' in conflict_gdf.columns:
            damage_types = conflict_gdf['damage_type'].value_counts()
            results['damage_types'] = damage_types.to_dict()
        
        # Location analysis
        if 'dzongkhag' in conflict_gdf.columns:
            by_location = conflict_gdf['dzongkhag'].value_counts()
            results['by_dzongkhag'] = by_location.to_dict()
        
        # Crop type
        if 'crop_type' in conflict_gdf.columns:
            crop_types = conflict_gdf['crop_type'].value_counts()
            results['crop_types'] = crop_types.to_dict()
        
        return results
    
    def plot_hotspot_map(self, hotspots: gpd.GeoDataFrame,
                        save_path: Path = None) -> plt.Figure:
        """Plot conflict hotspot map."""
        set_pub_style()
        fig, ax = plt.subplots(figsize=JOURNAL_SIZES["2col"])
        context_layers = load_spatial_context_layers(target_crs=hotspots.crs)
        add_spatial_context(
            ax,
            study_area=context_layers.get("study_area"),
            rivers=context_layers.get("rivers"),
            roads=context_layers.get("roads"),
            basemap=context_layers.get("basemap"),
        )

        # Plot all cells
        non_significant = hotspots[~hotspots['is_hotspot'] & ~hotspots['is_coldspot']]
        hot = hotspots[hotspots['is_hotspot']]
        cold = hotspots[hotspots['is_coldspot']]

        ax.scatter(non_significant.geometry.x, non_significant.geometry.y,
                  c='#B8B8B8', s=18 + non_significant['conflict_count'].fillna(0) * 6,
                  alpha=0.35, label='Not Significant', rasterized=True, linewidths=0)
        ax.scatter(hot.geometry.x, hot.geometry.y,
                  c='#C65A1E', s=24 + hot['conflict_count'].fillna(0) * 7, alpha=0.9, edgecolors='black',
                  linewidth=0.45, label='Hotspot (p<0.1)', rasterized=True)
        ax.scatter(cold.geometry.x, cold.geometry.y,
                  c='#2F7FB8', s=24 + cold['conflict_count'].fillna(0) * 7, alpha=0.9, edgecolors='black',
                  linewidth=0.45, label='Coldspot (p<0.1)', rasterized=True)

        ax.set_xlabel('Easting (m)', fontsize=8)
        ax.set_ylabel('Northing (m)', fontsize=8)
        ax.set_title('Conflict Hotspots (Getis-Ord Gi*)', fontsize=9, fontweight='bold')
        ax.legend(fontsize=7, framealpha=0.92, loc='upper left', ncol=3)
        is_projected = bool(getattr(hotspots.crs, "is_projected", False))
        set_spatial_extent(
            ax,
            tuple(hotspots.total_bounds),
            pad_fraction=0.10,
            min_pad=4000 if is_projected else 0,
            equal_aspect=is_projected,
        )
        format_axes(ax)
        add_map_elements(ax, scalebar_length=10000, show_scalebar=is_projected)
        label_panel(ax, 'A')

        if save_path:
            save_figure(fig, Path(save_path).with_suffix(''))
        return fig
    
    def plot_temporal_patterns(self, temporal_df: pd.DataFrame,
                              save_path: Path = None) -> plt.Figure:
        """Plot temporal conflict patterns."""
        set_pub_style()
        fig, axes = plt.subplots(2, 2, figsize=JOURNAL_SIZES["2col_square"])
        panel_letters = 'ABCD'

        if 'by_hour' in temporal_df.columns:
            hour_vals = [temporal_df['by_hour'].get(h, 0) for h in range(24)]
            axes[0, 0].bar(range(24), hour_vals, color='#1F6F8B', edgecolor='white')
            axes[0, 0].set_xlabel('Hour of Day', fontsize=8)
            axes[0, 0].set_ylabel('Number of Conflicts', fontsize=8)
            axes[0, 0].set_title('Conflicts by Hour', fontsize=9)
            format_axes(axes[0, 0], grid=True, grid_axis='y')
        label_panel(axes[0, 0], panel_letters[0])

        if 'by_month' in temporal_df.columns:
            months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
                     'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
            month_vals = [temporal_df['by_month'].get(m, 0) for m in range(1, 13)]
            axes[0, 1].bar(range(1, 13), month_vals, color='#4CB391', edgecolor='white')
            axes[0, 1].set_xticks(range(1, 13))
            axes[0, 1].set_xticklabels(months, rotation=45, fontsize=7)
            axes[0, 1].set_xlabel('Month', fontsize=8)
            axes[0, 1].set_ylabel('Number of Conflicts', fontsize=8)
            axes[0, 1].set_title('Conflicts by Month', fontsize=9)
            format_axes(axes[0, 1], grid=True, grid_axis='y')
        label_panel(axes[0, 1], panel_letters[1])

        if 'by_day' in temporal_df.columns:
            days = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
            day_vals = [temporal_df['by_day'].get(d, 0) for d in range(7)]
            axes[1, 0].bar(range(7), day_vals, color='#D17A22', edgecolor='white')
            axes[1, 0].set_xticks(range(7))
            axes[1, 0].set_xticklabels(days, fontsize=7)
            axes[1, 0].set_xlabel('Day of Week', fontsize=8)
            axes[1, 0].set_ylabel('Number of Conflicts', fontsize=8)
            axes[1, 0].set_title('Conflicts by Day of Week', fontsize=9)
            format_axes(axes[1, 0], grid=True, grid_axis='y')
        label_panel(axes[1, 0], panel_letters[2])

        if 'by_year' in temporal_df.columns:
            year_idx = sorted(temporal_df['by_year'].dropna().index.tolist())
            year_vals = [temporal_df['by_year'].get(y, 0) for y in year_idx]
            axes[1, 1].plot(year_idx, year_vals, color='#7A3E9D', linewidth=1.4, marker='o')
            axes[1, 1].fill_between(year_idx, year_vals, color='#7A3E9D', alpha=0.15)
            axes[1, 1].set_xlabel('Year', fontsize=8)
            axes[1, 1].set_ylabel('Number of Conflicts', fontsize=8)
            axes[1, 1].set_title('Conflicts by Year', fontsize=9)
            format_axes(axes[1, 1], grid=True, grid_axis='y')
        label_panel(axes[1, 1], panel_letters[3])

        if save_path:
            save_figure(fig, Path(save_path).with_suffix(''))
        return fig


def main():
    """Run conflict hotspot analysis."""
    with RunContext(script_id="21_conflict_hotspots") as ctx:
        logger = setup_logging(
            REPORTS_DIR / f"21_conflict_hotspots_{pd.Timestamp.now().strftime('%Y%m%d_%H%M%S')}.log"
        )
        logger.info("=" * 60)
        logger.info("Conflict Hotspot and Risk Factor Analysis")
        logger.info("=" * 60)
        
        analyzer = ConflictHotspotAnalyzer()
        
        # Load conflict data
        logger.info("\nLoading conflict data...")
        conflict_gdf = analyzer.load_conflict_data()
        
        if conflict_gdf is None:
            logger.error("No conflict data found.")
            return
        
        logger.info(f"Loaded {len(conflict_gdf)} conflict incidents")
        
        # Hotspot analysis
        logger.info("\nRunning Getis-Ord Gi* hotspot analysis...")
        hotspots = analyzer.getis_ord_gi_star(conflict_gdf, distance_band=5000)
        
        n_hot = hotspots['is_hotspot'].sum()
        n_cold = hotspots['is_coldspot'].sum()
        logger.info(f"Detected {n_hot} hotspots and {n_cold} coldspots")
        
        save_pickle(hotspots, MODELS_DIR / "conflict_hotspots.pkl", logger)
        hotspots.to_file(PROCESSED_DATA_DIR / "conflict_hotspots.gpkg", driver="GPKG")
        
        # Kernel density
        logger.info("\nCalculating conflict density surface...")
        density, (x, y) = analyzer.kernel_density_estimation(conflict_gdf)
        
        if density is not None:
            save_pickle({'density': density, 'x': x, 'y': y},
                       MODELS_DIR / "conflict_density.pkl", logger)
        
        # Temporal analysis
        logger.info("\nAnalyzing temporal patterns...")
        temporal_df = analyzer.temporal_analysis(conflict_gdf)
        
        if len(temporal_df) > 0:
            logger.info(f"\nTemporal Patterns:")
            if 'by_hour' in temporal_df.columns:
                peak_hour = temporal_df['by_hour'].idxmax()
                logger.info(f"Peak hour: {peak_hour}:00")
            if 'by_month' in temporal_df.columns:
                peak_month = temporal_df['by_month'].idxmax()
                logger.info(f"Peak month: {peak_month}")
        
        # Risk factor analysis
        logger.info("\nAnalyzing risk factors...")
        risk_factors = analyzer.risk_factor_analysis(conflict_gdf)
        
        if 'damage_types' in risk_factors:
            logger.info(f"\nDamage Types:")
            for k, v in risk_factors['damage_types'].items():
                logger.info(f"  {k}: {v}")
        
        if 'by_dzongkhag' in risk_factors:
            logger.info(f"\nConflicts by Dzongkhag:")
            for k, v in list(risk_factors['by_dzongkhag'].items())[:5]:
                logger.info(f"  {k}: {v}")
        
        save_pickle(risk_factors, MODELS_DIR / "conflict_risk_factors.pkl", logger)
        
        # Plots
        analyzer.plot_hotspot_map(hotspots, save_path=FIGURES_DIR / "21_conflict_hotspots.png")
        analyzer.plot_temporal_patterns(temporal_df, save_path=FIGURES_DIR / "21_conflict_temporal.png")
        hotspot_map_gdf = hotspots.copy()
        hotspot_map_gdf["cluster_class"] = np.select(
            [hotspot_map_gdf["is_hotspot"], hotspot_map_gdf["is_coldspot"]],
            ["Hotspot", "Coldspot"],
            default="Not Significant",
        )
        save_interactive_map(
            hotspot_map_gdf,
            INTERACTIVE_MAPS_DIR / "21_conflict_hotspots_interactive.html",
            popup_fields=["cluster_class", "conflict_count", "z_score", "p_value"],
            tooltip_fields=["cluster_class", "conflict_count"],
            color_field="cluster_class",
            color_map={
                "Hotspot": "#C65A1E",
                "Coldspot": "#2F7FB8",
                "Not Significant": "#B8B8B8",
            },
            point_radius=5.5,
        )
        
        logger.info("\nConflict Hotspot Analysis Complete!")
        ctx.results["analysis_type"] = "conflict_hotspots"
        ctx.results["n_hotspots"] = int(n_hot)


if __name__ == "__main__":
    main()
