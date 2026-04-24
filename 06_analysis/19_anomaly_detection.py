#!/usr/bin/env python3
# ============================================================================
# SCRIPT: 19_anomaly_detection.py
# PURPOSE: Detect unusual movement patterns (illness, poaching risk, stress)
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
from scipy import stats
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler
import matplotlib.pyplot as plt
import seaborn as sns

sys.path.insert(0, str(Path(__file__).parent))

from config import (
    PROJECT_ROOT, PROCESSED_DATA_DIR, OUTPUTS_DIR,
    REPORTS_DIR, FIGURES_DIR, MODELS_DIR, params
)
from utils import RunContext, setup_logging, save_pickle
from plotting_utils import (
    set_pub_style, save_figure, CB_PALETTE, format_axes, label_panel, JOURNAL_SIZES
)

warnings.filterwarnings('ignore')
sns.set_theme(style="whitegrid", font_scale=1.1)


def prepare_movement_data(movement_data: pd.DataFrame) -> pd.DataFrame:
    """Normalize movement-metric schemas before anomaly detection."""
    df = movement_data.copy().rename(
        columns={
            'elephant_id': 'id',
            'timestamp': 'datetime_local',
            'step_length_': 'step_length_m',
            'turning_angle_': 'turn_angle_rad',
        }
    )

    if 'speed_kmh' not in df.columns and 'displacement_rate_m_min' in df.columns:
        df['speed_kmh'] = df['displacement_rate_m_min'] * 0.06

    if 'datetime_local' in df.columns:
        df['datetime_local'] = pd.to_datetime(df['datetime_local'], errors='coerce')

    return df


def get_plot_coordinates(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    """Return projected plotting coordinates with safe fallbacks."""
    if 'x_utm' in df.columns and 'y_utm' in df.columns:
        return df['x_utm'], df['y_utm']
    if 'x' in df.columns and 'y' in df.columns:
        return df['x'], df['y']
    if 'longitude' in df.columns and 'latitude' in df.columns:
        return df['longitude'] * 111000, df['latitude'] * 111000
    raise KeyError("Movement data is missing plotting coordinates")


class MovementAnomalyDetector:
    """Detect anomalous movement patterns using multiple methods."""
    
    def __init__(self, contamination: float = 0.05, seed: int = 42):
        self.contamination = contamination
        self.seed = seed
        
    def detect_statistical_outliers(self, movement_data: pd.DataFrame) -> pd.DataFrame:
        """Detect outliers using z-score and IQR methods."""
        df = movement_data.copy()
        df['is_outlier'] = False
        df['outlier_score'] = 0.0
        df['outlier_reason'] = ''
        
        numeric_cols = ['step_length_m', 'speed_kmh', 'turn_angle_rad']
        numeric_cols = [c for c in numeric_cols if c in df.columns]
        
        for col in numeric_cols:
            values = df[col].dropna()
            if len(values) < 10:
                continue
            
            # Z-score method
            z_scores = np.abs(stats.zscore(values))
            outliers_z = z_scores > 3
            
            # IQR method
            Q1, Q3 = values.quantile(0.25), values.quantile(0.75)
            IQR = Q3 - Q1
            outliers_iqr = (values < Q1 - 1.5 * IQR) | (values > Q3 + 1.5 * IQR)
            
            # Combined
            is_outlier = outliers_z | outliers_iqr
            df.loc[values.index[is_outlier], 'is_outlier'] = True
            df.loc[values.index, 'outlier_score'] += z_scores
            df.loc[values.index[is_outlier], 'outlier_reason'] += f'{col}_outlier; '
        
        return df
    
    def detect_isolation_forest(self, movement_data: pd.DataFrame) -> pd.DataFrame:
        """Detect anomalies using Isolation Forest."""
        features = ['step_length_m', 'speed_kmh', 'turn_angle_rad', 'hdop', 'temperature']
        features = [f for f in features if f in movement_data.columns]
        
        if len(features) < 2:
            return movement_data
        
        df = movement_data.copy()
        X = df[features].dropna()
        
        if len(X) < 50:
            return movement_data
        
        scaler = StandardScaler()
        X_scaled = scaler.fit_transform(X)
        
        iso_forest = IsolationForest(
            contamination=self.contamination,
            random_state=self.seed,
            n_estimators=200
        )
        
        predictions = iso_forest.fit_predict(X_scaled)
        scores = iso_forest.decision_function(X_scaled)
        
        df.loc[X.index, 'isolation_forest_anomaly'] = (predictions == -1)
        df.loc[X.index, 'anomaly_score'] = -scores  # Higher = more anomalous
        
        return df
    
    def detect_behavioral_shifts(self, movement_data: pd.DataFrame,
                                window_size: int = 24) -> pd.DataFrame:
        """Detect sudden behavioral shifts using rolling statistics."""
        df = movement_data.copy()
        
        if 'step_length_m' not in df.columns:
            return df
        
        for ele_id in df['id'].unique():
            mask = df['id'] == ele_id
            ele_data = df.loc[mask].copy()
            
            # Rolling statistics
            ele_data['rolling_mean_step'] = ele_data['step_length_m'].rolling(
                window=window_size, min_periods=5).mean()
            ele_data['rolling_std_step'] = ele_data['step_length_m'].rolling(
                window=window_size, min_periods=5).std()
            
            # Deviation from rolling mean
            ele_data['deviation_from_rolling'] = (
                ele_data['step_length_m'] - ele_data['rolling_mean_step']
            ) / (ele_data['rolling_std_step'] + 1e-10)
            
            # Detect shifts (large deviations)
            ele_data['behavioral_shift'] = ele_data['deviation_from_rolling'].abs() > 3
            
            df.loc[mask, 'rolling_mean_step'] = ele_data['rolling_mean_step']
            df.loc[mask, 'rolling_std_step'] = ele_data['rolling_std_step']
            df.loc[mask, 'deviation_from_rolling'] = ele_data['deviation_from_rolling']
            df.loc[mask, 'behavioral_shift'] = ele_data['behavioral_shift']
        
        return df
    
    def detect_immobility_periods(self, movement_data: pd.DataFrame,
                                 threshold_m: float = 50.0,
                                 min_duration_h: float = 12.0) -> pd.DataFrame:
        """Detect extended immobility (potential illness, injury, or death)."""
        df = movement_data.copy()
        df['is_immobile'] = False
        
        for ele_id in df['id'].unique():
            mask = df['id'] == ele_id
            ele_data = df.loc[mask].sort_values('datetime_local')
            
            if 'step_length_m' in ele_data.columns:
                immobile = ele_data['step_length_m'] < threshold_m
                df.loc[ele_data.index, 'is_immobile'] = immobile.values
        
        return df
    
    def generate_anomaly_report(self, anomaly_data: pd.DataFrame) -> Dict[str, Any]:
        """Generate comprehensive anomaly report."""
        report = {
            'total_records': len(anomaly_data),
            'n_anomalies': anomaly_data.get('is_outlier', pd.Series(False)).sum(),
            'anomaly_rate': anomaly_data.get('is_outlier', pd.Series(False)).mean(),
            'by_elephant': {},
            'anomaly_types': {}
        }
        
        for ele_id in anomaly_data['id'].unique():
            ele_data = anomaly_data[anomaly_data['id'] == ele_id]
            report['by_elephant'][ele_id] = {
                'n_records': len(ele_data),
                'n_anomalies': ele_data.get('is_outlier', pd.Series(False)).sum(),
                'anomaly_rate': ele_data.get('is_outlier', pd.Series(False)).mean()
            }
        
        if 'isolation_forest_anomaly' in anomaly_data.columns:
            report['anomaly_types']['isolation_forest'] = int(
                anomaly_data['isolation_forest_anomaly'].sum())
        
        if 'behavioral_shift' in anomaly_data.columns:
            report['anomaly_types']['behavioral_shifts'] = int(
                anomaly_data['behavioral_shift'].sum())
        
        if 'is_immobile' in anomaly_data.columns:
            report['anomaly_types']['immobility_events'] = int(
                anomaly_data['is_immobile'].sum())
        
        return report
    
    def plot_anomaly_map(self, anomaly_data: pd.DataFrame,
                        save_path: Path = None) -> plt.Figure:
        """Plot anomaly locations."""
        set_pub_style()
        fig, axes = plt.subplots(1, 2, figsize=JOURNAL_SIZES["2col"])

        # Map of anomalies
        ax1 = axes[0]
        normal = anomaly_data[~anomaly_data.get('is_outlier', pd.Series(False))]
        anomalies = anomaly_data[anomaly_data.get('is_outlier', pd.Series(False))]

        normal_x, normal_y = get_plot_coordinates(normal)
        anomaly_x, anomaly_y = get_plot_coordinates(anomalies)

        ax1.scatter(normal_x,
                   normal_y,
                   c=CB_PALETTE[4], s=4, alpha=0.3, label='Normal', rasterized=True)
        ax1.scatter(anomaly_x,
                   anomaly_y,
                   c=CB_PALETTE[5], s=8, alpha=0.7, label='Anomaly', edgecolors='black',
                   linewidth=0.5, rasterized=True)
        ax1.set_xlabel('X (UTM)', fontsize=8)
        ax1.set_ylabel('Y (UTM)', fontsize=8)
        ax1.set_title('Anomaly Locations', fontsize=9)
        ax1.legend(fontsize=7)
        ax1.set_aspect('equal')
        format_axes(ax1)
        label_panel(ax1, 'A')

        # Anomaly score distribution
        ax2 = axes[1]
        if 'anomaly_score' in anomaly_data.columns:
            ax2.hist(anomaly_data['anomaly_score'].dropna(), bins=50,
                    color=CB_PALETTE[0], alpha=0.7, edgecolor='white')
            ax2.axvline(anomaly_data['anomaly_score'].quantile(0.95),
                       color=CB_PALETTE[5], linestyle='--', label='95th percentile')
            ax2.set_xlabel('Anomaly Score', fontsize=8)
            ax2.set_ylabel('Frequency', fontsize=8)
            ax2.set_title('Anomaly Score Distribution', fontsize=9)
            ax2.legend(fontsize=7)
            format_axes(ax2, grid=True, grid_axis='y')
        label_panel(ax2, 'B')

        if save_path:
            save_figure(fig, Path(save_path).with_suffix(''), formats=['png'])
        return fig
    
    def plot_time_series_anomalies(self, anomaly_data: pd.DataFrame,
                                  save_path: Path = None) -> plt.Figure:
        """Plot movement time series with anomalies highlighted."""
        set_pub_style()
        fig, axes = plt.subplots(2, 2, figsize=(7.20, 7.20))

        elephants = anomaly_data['id'].unique()[:4]
        panel_letters = 'ABCD'

        for idx, ele_id in enumerate(elephants):
            ax = axes[idx // 2, idx % 2]
            ele_data = anomaly_data[anomaly_data['id'] == ele_id].sort_values('datetime_local')

            if 'step_length_m' in ele_data.columns:
                ax.plot(ele_data['datetime_local'], ele_data['step_length_m'],
                       color=CB_PALETTE[4], alpha=0.5, linewidth=0.5)

                if 'is_outlier' in ele_data.columns:
                    outliers = ele_data[ele_data['is_outlier']]
                    ax.scatter(outliers['datetime_local'], outliers['step_length_m'],
                             c=CB_PALETTE[5], s=8, zorder=5, label='Anomaly', rasterized=True)

                ax.set_title(f'{ele_id}', fontsize=9)
                ax.set_ylabel('Step Length (m)', fontsize=8)
                ax.tick_params(axis='x', rotation=30, labelsize=7)
                ax.legend(fontsize=7)
                format_axes(ax, grid=True, grid_axis='y')
            label_panel(ax, panel_letters[idx])

        if save_path:
            save_figure(fig, Path(save_path).with_suffix(''), formats=['png'])
        return fig


def main():
    """Run anomaly detection analysis."""
    with RunContext(script_id="19_anomaly_detection") as ctx:
        logger = setup_logging(
            REPORTS_DIR / f"19_anomaly_{pd.Timestamp.now().strftime('%Y%m%d_%H%M%S')}.log"
        )
        logger.info("=" * 60)
        logger.info("Movement Anomaly Detection")
        logger.info("=" * 60)
        
        movement_file = PROCESSED_DATA_DIR / "movement_metrics.parquet"
        if not movement_file.exists():
            movement_file = PROCESSED_DATA_DIR / "clean_gps_data.parquet"
        
        if not movement_file.exists():
            logger.error("No movement data found.")
            return
        
        movement_data = prepare_movement_data(pd.read_parquet(movement_file))
        if 'id' not in movement_data.columns:
            raise KeyError("Movement data is missing an elephant identifier column")
        logger.info(f"Loaded {len(movement_data)} records")
        
        detector = MovementAnomalyDetector(contamination=0.05)
        
        # Statistical outliers
        logger.info("\nDetecting statistical outliers...")
        anomaly_data = detector.detect_statistical_outliers(movement_data)
        n_outliers = anomaly_data['is_outlier'].sum()
        logger.info(f"Detected {n_outliers} statistical outliers ({n_outliers/len(anomaly_data)*100:.1f}%)")
        
        # Isolation Forest
        logger.info("\nRunning Isolation Forest...")
        anomaly_data = detector.detect_isolation_forest(anomaly_data)
        if 'isolation_forest_anomaly' in anomaly_data.columns:
            n_iso = anomaly_data['isolation_forest_anomaly'].sum()
            logger.info(f"Isolation Forest detected {n_iso} anomalies")
        
        # Behavioral shifts
        logger.info("\nDetecting behavioral shifts...")
        anomaly_data = detector.detect_behavioral_shifts(anomaly_data)
        if 'behavioral_shift' in anomaly_data.columns:
            n_shifts = anomaly_data['behavioral_shift'].sum()
            logger.info(f"Detected {n_shifts} behavioral shifts")
        
        # Immobility
        logger.info("\nDetecting immobility periods...")
        anomaly_data = detector.detect_immobility_periods(anomaly_data)
        if 'is_immobile' in anomaly_data.columns:
            n_immobile = anomaly_data['is_immobile'].sum()
            logger.info(f"Detected {n_immobile} immobile fixes")
        
        # Generate report
        report = detector.generate_anomaly_report(anomaly_data)
        logger.info(f"\nAnomaly Report:")
        logger.info(f"Total anomalies: {report['n_anomalies']}")
        logger.info(f"Anomaly rate: {report['anomaly_rate']*100:.2f}%")
        
        save_pickle(anomaly_data, MODELS_DIR / "anomaly_detection_results.pkl", logger)
        save_pickle(report, MODELS_DIR / "anomaly_report.pkl", logger)
        
        # Plots
        detector.plot_anomaly_map(anomaly_data, save_path=FIGURES_DIR / "19_anomaly_map.png")
        detector.plot_time_series_anomalies(anomaly_data, save_path=FIGURES_DIR / "19_anomaly_timeseries.png")
        
        logger.info("\nAnomaly Detection Complete!")
        ctx.results["analysis_type"] = "anomaly_detection"
        ctx.results["n_anomalies"] = int(report['n_anomalies'])


if __name__ == "__main__":
    main()
