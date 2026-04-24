#!/usr/bin/env python3
# ============================================================================
# SCRIPT: 18_phenology_analysis.py
# PURPOSE: Vegetation phenology and trend analysis using NDVI/EVI time series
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
import rasterio
import matplotlib.pyplot as plt
import seaborn as sns

sys.path.insert(0, str(Path(__file__).parent))

from config import (
    PROJECT_ROOT, PROCESSED_DATA_DIR, OUTPUTS_DIR,
    REPORTS_DIR, FIGURES_DIR, MODELS_DIR, NDVI_STACK_FILE
)
from utils import RunContext, setup_logging, save_pickle
from plotting_utils import (
    set_pub_style, save_figure, CB_PALETTE, get_cb_palette, CB_DIVERGING,
    format_axes, label_panel, JOURNAL_SIZES, add_colorbar, PLOT_SIZES
)

warnings.filterwarnings('ignore')
sns.set_theme(style="whitegrid", font_scale=1.1)


class PhenologyAnalyzer:
    """Analyze vegetation phenology from the available MODIS NDVI stack."""
    
    def __init__(self, seed: int = 42):
        self.seed = seed
        
    def load_ndvi_stack(self) -> Tuple[Optional[np.ndarray], Any]:
        """Load and scale the MODIS NDVI time-series stack."""
        if NDVI_STACK_FILE.exists():
            with rasterio.open(NDVI_STACK_FILE) as src:
                ndvi_stack = src.read().astype(np.float32)
                transform = src.transform
                crs = src.crs
            ndvi_stack[(ndvi_stack < -2000) | (ndvi_stack > 10000)] = np.nan
            ndvi_stack *= 0.0001
            return ndvi_stack, transform, crs
        return None, None, None
    
    def calculate_phenology_metrics(self, ndvi_stack: np.ndarray) -> Dict[str, np.ndarray]:
        """Calculate phenology metrics from NDVI time series."""
        n_steps, n_rows, n_cols = ndvi_stack.shape
        time_axis = np.linspace(2020.0, 2025.0, n_steps, endpoint=False)
        
        mean_ndvi = np.full((n_rows, n_cols), np.nan)
        std_ndvi = np.full((n_rows, n_cols), np.nan)
        amplitude = np.full((n_rows, n_cols), np.nan)
        peak_ndvi = np.full((n_rows, n_cols), np.nan)
        trend = np.full((n_rows, n_cols), np.nan)
        
        for i in range(0, n_rows, 10):  # Sample every 10 rows for speed
            for j in range(0, n_cols, 10):
                ndvi_series = ndvi_stack[:, i, j]
                valid = ~np.isnan(ndvi_series)
                if valid.sum() < 5:
                    continue
                
                valid_ndvi = ndvi_series[valid]
                valid_time = time_axis[valid]
                
                mean_ndvi[i, j] = valid_ndvi.mean()
                std_ndvi[i, j] = valid_ndvi.std()
                amplitude[i, j] = valid_ndvi.max() - valid_ndvi.min()
                peak_ndvi[i, j] = valid_ndvi.max()
                
                if len(valid_ndvi) >= 3:
                    trend[i, j] = self._theil_sen_slope(valid_time, valid_ndvi)
        
        return {
            'mean_ndvi': mean_ndvi, 'std_ndvi': std_ndvi,
            'amplitude': amplitude, 'peak_ndvi': peak_ndvi,
            'trend': trend, 'n_steps': n_steps
        }
    
    def _theil_sen_slope(self, x: np.ndarray, y: np.ndarray) -> float:
        """Calculate Theil-Sen trend slope."""
        slopes = []
        n = len(x)
        for i in range(n):
            for j in range(i + 1, min(i + 5, n)):  # Limit for speed
                if x[j] != x[i]:
                    slopes.append((y[j] - y[i]) / (x[j] - x[i]))
        return np.median(slopes) if slopes else 0.0
    
    def extract_at_locations(self, movement_data: pd.DataFrame,
                            ndvi_stack: np.ndarray,
                            transform: Any) -> pd.DataFrame:
        """Extract phenology at elephant GPS locations."""
        metrics = self.calculate_phenology_metrics(ndvi_stack)
        lons = movement_data['longitude'].values
        lats = movement_data['latitude'].values
        col, row = ~transform * (lons, lats)
        row, col = row.astype(int), col.astype(int)
        
        n_rows, n_cols = metrics['mean_ndvi'].shape
        valid = (row >= 0) & (row < n_rows) & (col >= 0) & (col < n_cols)
        
        movement_data = movement_data.copy()
        for name, arr in metrics.items():
            if not isinstance(arr, np.ndarray):
                continue
            vals = np.full(len(movement_data), np.nan)
            vals[valid] = arr[row[valid], col[valid]]
            movement_data[f'phen_{name}'] = vals
        
        return movement_data
    
    def plot_phenology_maps(self, metrics: Dict, save_path: Path = None) -> plt.Figure:
        """Plot phenology metric maps."""
        set_pub_style()
        fig, axes = plt.subplots(2, 3, figsize=JOURNAL_SIZES["2col_tall"])
        names = ['mean_ndvi', 'std_ndvi', 'amplitude', 'peak_ndvi', 'trend', 'trend']
        titles = ['Mean NDVI', 'Variability', 'Amplitude', 'Peak NDVI', 'Trend', 'Trend (zoom)']
        cmaps = ['YlGn', 'viridis', 'YlOrRd', 'YlGn', 'RdBu_r', 'RdBu_r']
        panel_letters = 'ABCDEF'

        for idx, (name, title, cmap) in enumerate(zip(names, titles, cmaps)):
            ax = axes[idx // 3, idx % 3]
            data = np.ma.masked_invalid(metrics[name])
            im = ax.imshow(data, cmap=cmap, aspect='auto')
            plt.colorbar(im, ax=ax, fraction=0.046)
            ax.set_title(title, fontsize=9, fontweight='bold')
            ax.axis('off')
            label_panel(ax, panel_letters[idx])

        plt.suptitle('Vegetation Phenology (MODIS NDVI, 2020-2024)', fontsize=9, fontweight='bold')
        if save_path:
            save_figure(fig, Path(save_path).with_suffix(''))
        return fig
    
    def plot_ndvi_time_series(self, ndvi_stack: np.ndarray, save_path: Path = None) -> plt.Figure:
        """Plot NDVI time series for sample locations."""
        set_pub_style()
        fig, axes = plt.subplots(1, 2, figsize=JOURNAL_SIZES["2col"])
        time_axis = np.linspace(2020.0, 2025.0, ndvi_stack.shape[0], endpoint=False)

        # Spatial mean over time
        spatial_mean = np.nanmean(ndvi_stack, axis=(1, 2))
        spatial_std = np.nanstd(ndvi_stack, axis=(1, 2))

        ax1 = axes[0]
        ax1.plot(time_axis, spatial_mean, color=CB_PALETTE[4], linewidth=1.0)
        ax1.fill_between(time_axis, spatial_mean - spatial_std, spatial_mean + spatial_std,
                        alpha=0.3, color=CB_PALETTE[4])
        ax1.set_xlabel('Year', fontsize=8)
        ax1.set_ylabel('Mean NDVI', fontsize=8)
        ax1.set_title('Study-Area NDVI Time Series (2020-2024)', fontsize=9)
        format_axes(ax1, grid=True, grid_axis='y')
        label_panel(ax1, 'A')

        # Trend distribution
        ax2 = axes[1]
        trend_vals = ndvi_stack[-1] - ndvi_stack[0]
        valid_trends = trend_vals[~np.isnan(trend_vals)]
        ax2.hist(valid_trends.ravel(), bins=50, color=CB_PALETTE[2], alpha=0.7, edgecolor='white')
        ax2.axvline(x=0, color=CB_PALETTE[5], linestyle='--')
        ax2.set_xlabel('NDVI Change (late 2024 - early 2020)', fontsize=8)
        ax2.set_ylabel('Frequency', fontsize=8)
        ax2.set_title('NDVI Change Distribution', fontsize=9)
        format_axes(ax2, grid=True, grid_axis='y')
        label_panel(ax2, 'B')

        if save_path:
            save_figure(fig, Path(save_path).with_suffix(''))
        return fig


def main():
    """Run phenology analysis."""
    with RunContext(script_id="18_phenology_analysis") as ctx:
        logger = setup_logging(
            REPORTS_DIR / f"18_phenology_{pd.Timestamp.now().strftime('%Y%m%d_%H%M%S')}.log"
        )
        logger.info("=" * 60)
        logger.info("Vegetation Phenology and Trend Analysis")
        logger.info("=" * 60)
        
        analyzer = PhenologyAnalyzer()
        
        # Load NDVI stack
        logger.info("\nLoading NDVI time series stack...")
        ndvi_stack, transform, crs = analyzer.load_ndvi_stack()
        
        if ndvi_stack is None:
            logger.error("NDVI stack not found. Skipping.")
            return
        
        logger.info(f"Loaded NDVI stack: {ndvi_stack.shape} (bands={ndvi_stack.shape[0]}, "
                   f"rows={ndvi_stack.shape[1]}, cols={ndvi_stack.shape[2]})")
        logger.info("Temporal coverage: 2020-2024 (%d composites)", ndvi_stack.shape[0])
        
        # Calculate phenology metrics
        logger.info("\nCalculating phenology metrics...")
        metrics = analyzer.calculate_phenology_metrics(ndvi_stack)
        
        logger.info(f"Mean NDVI: {np.nanmean(metrics['mean_ndvi']):.3f}")
        logger.info(f"Mean amplitude: {np.nanmean(metrics['amplitude']):.3f}")
        logger.info(f"Mean trend: {np.nanmean(metrics['trend']):.4f} per year")
        
        save_pickle(metrics, MODELS_DIR / "phenology_metrics.pkl", logger)
        
        # Extract at elephant locations
        movement_file = PROCESSED_DATA_DIR / "movement_metrics.parquet"
        if movement_file.exists():
            movement_data = pd.read_parquet(movement_file)
            logger.info("\nExtracting phenology at elephant locations...")
            movement_with_phen = analyzer.extract_at_locations(movement_data, ndvi_stack, transform)
            
            phen_cols = [c for c in movement_with_phen.columns if c.startswith('phen_')]
            logger.info(f"Extracted {len(phen_cols)} phenology variables")
            
            movement_with_phen[phen_cols].to_parquet(PROCESSED_DATA_DIR / "movement_with_phenology.parquet")
        
        # Plots
        logger.info("\nGenerating phenology plots...")
        analyzer.plot_phenology_maps(metrics, save_path=FIGURES_DIR / "18_phenology_maps.png")
        analyzer.plot_ndvi_time_series(ndvi_stack, save_path=FIGURES_DIR / "18_ndvi_time_series.png")
        
        logger.info("\nPhenology Analysis Complete!")
        ctx.results["analysis_type"] = "phenology"


if __name__ == "__main__":
    main()
