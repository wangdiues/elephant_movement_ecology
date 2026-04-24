#!/usr/bin/env python3
# ============================================================================
# SCRIPT: 12_movement_synchrony.py
# PURPOSE: Movement synchrony analysis between elephant pairs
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
from scipy.signal import correlate
import matplotlib.pyplot as plt
import seaborn as sns

# Add python directory to path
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
# MOVEMENT SYNCHRONY ANALYSIS
# ============================================================================

class MovementSynchronyAnalyzer:
    """
    Analyze movement synchrony between elephant pairs.
    
    Implements:
    - Cross-correlation of movement metrics
    - Dynamic time warping for trajectory similarity
    - Synchrony index calculation
    - Temporal patterns in synchrony
    """
    
    def __init__(self, seed: int = 42):
        self.seed = seed
        
    def resample_to_common_times(self, data_dict: Dict[str, pd.DataFrame],
                                 time_interval: str = '1H') -> pd.DataFrame:
        """
        Resample multiple elephant trajectories to common time points.
        
        Args:
            data_dict: Dictionary of elephant_id -> DataFrame
            time_interval: Resampling interval
            
        Returns:
            Resampled DataFrame with all elephants
        """
        resampled_data = []
        
        for ele_id, df in data_dict.items():
            df_copy = df.copy()
            df_copy['datetime'] = pd.to_datetime(df_copy.get('datetime_local', df_copy.get('datetime')))
            df_copy = df_copy.set_index('datetime')
            
            # Resample numeric columns
            numeric_cols = df_copy.select_dtypes(include=[np.number]).columns
            resampled = df_copy[numeric_cols].resample(time_interval).mean()
            resampled['id'] = ele_id
            resampled_data.append(resampled.reset_index())
        
        return pd.concat(resampled_data, ignore_index=True)
    
    def calculate_cross_correlation(self, series1: np.ndarray, 
                                   series2: np.ndarray,
                                   max_lag: int = 24) -> Tuple[np.ndarray, int, float]:
        """
        Calculate cross-correlation between two movement series.
        
        Args:
            series1, series2: Time series to correlate
            max_lag: Maximum lag to consider
            
        Returns:
            correlation_array, optimal_lag, max_correlation
        """
        # Remove NaN
        valid = ~(np.isnan(series1) | np.isnan(series2))
        s1 = series1[valid]
        s2 = series2[valid]
        
        if len(s1) < 10 or len(s2) < 10:
            return np.zeros(max_lag * 2 + 1), 0, 0.0
        
        # Standardize
        s1 = (s1 - s1.mean()) / (s1.std() + 1e-10)
        s2 = (s2 - s2.mean()) / (s2.std() + 1e-10)
        
        # Cross-correlation
        correlation = correlate(s1, s2, mode='full')
        correlation = correlation / len(s1)
        
        # Extract lags
        lags = np.arange(-max_lag, max_lag + 1)
        mid = len(correlation) // 2
        correlation = correlation[mid - max_lag:mid + max_lag + 1]
        
        # Find optimal lag
        optimal_lag_idx = np.argmax(np.abs(correlation))
        optimal_lag = lags[optimal_lag_idx]
        max_corr = correlation[optimal_lag_idx]
        
        return correlation, optimal_lag, max_corr
    
    def calculate_synchrony_index(self, movement_data: pd.DataFrame,
                                  metric: str = 'step_length_m') -> pd.DataFrame:
        """
        Calculate pairwise synchrony index for all elephant pairs.
        
        Synchrony index = mean cross-correlation at lag 0
        
        Args:
            movement_data: DataFrame with movement metrics
            metric: Movement metric to use
            
        Returns:
            Pairwise synchrony matrix
        """
        elephants = movement_data['id'].unique()
        n_elephants = len(elephants)
        
        synchrony_matrix = np.zeros((n_elephants, n_elephants))
        
        for i, ele1 in enumerate(elephants):
            for j, ele2 in enumerate(elephants):
                if i == j:
                    synchrony_matrix[i, j] = 1.0
                    continue
                
                # Get common time points
                data1 = movement_data[movement_data['id'] == ele1]
                data2 = movement_data[movement_data['id'] == ele2]
                
                if metric not in data1.columns or metric not in data2.columns:
                    synchrony_matrix[i, j] = np.nan
                    continue
                
                # Match by datetime
                common_times = pd.merge(
                    data1[['datetime_local', metric]].rename(columns={metric: 'm1'}),
                    data2[['datetime_local', metric]].rename(columns={metric: 'm2'}),
                    on='datetime_local',
                    how='inner'
                )
                
                if len(common_times) < 10:
                    synchrony_matrix[i, j] = np.nan
                    continue
                
                # Correlation at lag 0
                corr, _ = stats.pearsonr(common_times['m1'], common_times['m2'])
                synchrony_matrix[i, j] = corr
        
        # Convert to DataFrame
        synchrony_df = pd.DataFrame(
            synchrony_matrix,
            index=elephants,
            columns=elephants
        )
        
        return synchrony_df
    
    def calculate_dynamic_synchrony(self, movement_data: pd.DataFrame,
                                   metric: str = 'step_length_m',
                                   window_size: int = 168) -> pd.DataFrame:
        """
        Calculate synchrony over time using rolling windows.
        
        Args:
            movement_data: Movement metrics DataFrame
            metric: Movement metric
            window_size: Window size in hours (default: 1 week)
            
        Returns:
            Time series of synchrony values
        """
        elephants = movement_data['id'].unique()
        
        if len(elephants) < 2:
            return pd.DataFrame()
        
        # Get time range
        movement_data['datetime'] = pd.to_datetime(movement_data.get('datetime_local', movement_data.get('datetime')))
        time_range = pd.date_range(
            movement_data['datetime'].min(),
            movement_data['datetime'].max(),
            freq='1h'
        )
        
        dynamic_synchrony = []
        
        for t in time_range[window_size:]:
            window_start = t - pd.Timedelta(hours=window_size)
            
            window_data = movement_data[
                (movement_data['datetime'] >= window_start) &
                (movement_data['datetime'] <= t)
            ]
            
            if len(window_data) < 20:
                continue
            
            # Calculate pairwise synchrony
            sync_values = []
            for i, ele1 in enumerate(elephants):
                for j, ele2 in enumerate(elephants):
                    if i < j:
                        data1 = window_data[window_data['id'] == ele1]
                        data2 = window_data[window_data['id'] == ele2]
                        
                        if metric in data1.columns and metric in data2.columns:
                            common = pd.merge(
                                data1[['datetime', metric]].rename(columns={metric: 'm1'}),
                                data2[['datetime', metric]].rename(columns={metric: 'm2'}),
                                on='datetime',
                                how='inner'
                            )
                            
                            if len(common) >= 5:
                                corr, _ = stats.pearsonr(common['m1'], common['m2'])
                                sync_values.append(corr)
            
            if sync_values:
                dynamic_synchrony.append({
                    'datetime': t,
                    'mean_synchrony': np.mean(sync_values),
                    'std_synchrony': np.std(sync_values),
                    'n_pairs': len(sync_values)
                })
        
        return pd.DataFrame(dynamic_synchrony)
    
    def plot_synchrony_matrix(self, synchrony_df: pd.DataFrame,
                             save_path: Path = None) -> plt.Figure:
        """Plot pairwise synchrony heatmap."""
        set_pub_style()
        fig, ax = plt.subplots(figsize=JOURNAL_SIZES["1.5col"])

        sns.heatmap(
            synchrony_df,
            annot=True,
            fmt='.2f',
            cmap='RdYlGn',
            center=0,
            vmin=-1,
            vmax=1,
            ax=ax,
            square=True,
            annot_kws={'fontsize': 7}
        )

        ax.set_title('Pairwise Movement Synchrony', fontsize=9, fontweight='bold')
        ax.set_xlabel('Elephant ID', fontsize=8)
        ax.set_ylabel('Elephant ID', fontsize=8)
        label_panel(ax, 'A')

        if save_path:
            save_figure(fig, Path(save_path).with_suffix(''), formats=['png'])
            print(f"Saved synchrony matrix to {save_path}")

        return fig
    
    def plot_dynamic_synchrony(self, dynamic_sync_df: pd.DataFrame,
                              save_path: Path = None) -> plt.Figure:
        """Plot synchrony over time."""
        set_pub_style()
        fig, ax = plt.subplots(figsize=JOURNAL_SIZES["2col"])

        ax.plot(dynamic_sync_df['datetime'], dynamic_sync_df['mean_synchrony'],
               color=CB_PALETTE[4], linewidth=1.0, label='Mean Synchrony')

        # Confidence interval
        ax.fill_between(
            dynamic_sync_df['datetime'],
            dynamic_sync_df['mean_synchrony'] - dynamic_sync_df['std_synchrony'],
            dynamic_sync_df['mean_synchrony'] + dynamic_sync_df['std_synchrony'],
            alpha=0.3,
            color=CB_PALETTE[4],
            label='±1 SD'
        )

        ax.axhline(y=0, color='black', linestyle='-', alpha=0.3)
        ax.set_xlabel('Date', fontsize=8)
        ax.set_ylabel('Synchrony Index (Correlation)', fontsize=8)
        ax.set_title('Dynamic Movement Synchrony Over Time', fontsize=9)
        ax.legend(fontsize=7)
        format_axes(ax, grid=True, grid_axis='y')
        label_panel(ax, 'A')

        if save_path:
            save_figure(fig, Path(save_path).with_suffix(''), formats=['png'])
            print(f"Saved dynamic synchrony plot to {save_path}")

        return fig


# ============================================================================
# MAIN
# ============================================================================

def main():
    """Run movement synchrony analysis."""
    
    with RunContext(script_id="12_movement_synchrony") as ctx:
        logger = setup_logging(
            REPORTS_DIR / f"12_movement_synchrony_{pd.Timestamp.now().strftime('%Y%m%d_%H%M%S')}.log"
        )
        
        logger.info("=" * 60)
        logger.info("Movement Synchrony Analysis")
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
        
        analyzer = MovementSynchronyAnalyzer()
        
        # Pairwise synchrony
        logger.info("\nCalculating pairwise synchrony...")
        synchrony_df = analyzer.calculate_synchrony_index(movement_data, metric='step_length_m')
        
        logger.info(f"\nSynchrony Matrix:")
        logger.info(synchrony_df.to_string())
        
        save_pickle(synchrony_df, MODELS_DIR / "movement_synchrony_matrix.pkl", logger)
        
        analyzer.plot_synchrony_matrix(
            synchrony_df,
            save_path=FIGURES_DIR / "12_movement_synchrony_matrix.png"
        )
        
        # Dynamic synchrony
        logger.info("\nCalculating dynamic synchrony (rolling 1-week windows)...")
        dynamic_sync = analyzer.calculate_dynamic_synchrony(movement_data, window_size=168)
        
        if len(dynamic_sync) > 0:
            logger.info(f"Dynamic synchrony: {len(dynamic_sync)} time points")
            logger.info(f"Mean synchrony: {dynamic_sync['mean_synchrony'].mean():.3f}")
            logger.info(f"Max synchrony: {dynamic_sync['mean_synchrony'].max():.3f}")
            
            save_pickle(dynamic_sync, MODELS_DIR / "dynamic_synchrony.pkl", logger)
            
            analyzer.plot_dynamic_synchrony(
                dynamic_sync,
                save_path=FIGURES_DIR / "12_dynamic_synchrony.png"
            )
        
        logger.info("\nMovement Synchrony Analysis Complete!")
        ctx.results["analysis_type"] = "movement_synchrony"


if __name__ == "__main__":
    main()
