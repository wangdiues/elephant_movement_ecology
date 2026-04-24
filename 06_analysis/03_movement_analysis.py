#!/usr/bin/env python3
# ============================================================================
# SCRIPT: 03_movement_analysis.py
# PURPOSE: Advanced movement analysis with HMM and movement metrics
# AUTHOR: Generated for Elephant Movement Ecology Analysis (Python)
# DATE: 2026-02-20
# VERSION: 1.0
# ============================================================================

import sys
from pathlib import Path
from typing import Dict, List, Any, Optional, Tuple
import warnings

import numpy as np
import pandas as pd
import geopandas as gpd
import matplotlib.pyplot as plt
from pandas.api.types import is_numeric_dtype
from scipy.stats import vonmises
from sklearn.preprocessing import StandardScaler
from shapely.geometry import LineString

# Add python directory to path
sys.path.insert(0, str(Path(__file__).parent))

from config import (
    PROJECT_ROOT, PROCESSED_DATA_DIR, OUTPUTS_DIR, MODELS_DIR,
    REPORTS_DIR, FIGURES_DIR, INTERACTIVE_MAPS_DIR, params, TIMEZONE_STR, create_directories
)
from utils import (
    RunContext, setup_logging, save_parquet, save_pickle,
    save_geojson, progress_bar
)
from plotting_utils import (
    set_pub_style, save_figure, CB_PALETTE, get_cb_palette,
    add_map_elements, add_colorbar, format_axes, label_panel,
    add_spatial_context, load_spatial_context_layers, set_spatial_extent,
    PLOT_SIZES, JOURNAL_SIZES, save_interactive_map,
)

warnings.filterwarnings('ignore')


# ============================================================================
# Movement Metrics Calculation
# ============================================================================

def calculate_movement_metrics(
    gdf: gpd.GeoDataFrame,
    logger: Optional[Any] = None
) -> gpd.GeoDataFrame:
    """
    Calculate movement metrics from GPS tracks
    
    Args:
        gdf: GeoDataFrame with GPS locations (projected CRS)
        logger: Logger instance
        
    Returns:
        GeoDataFrame with movement metrics
    """
    gdf = gdf.copy()
    gdf = gdf.sort_values(['id', 'datetime_local']).reset_index(drop=True)
    
    metrics_list = []
    
    for elephant_id in progress_bar(gdf['id'].unique(), desc="Calculating metrics"):
        elephant_mask = gdf['id'] == elephant_id
        elephant_data = gdf[elephant_mask].copy()
        
        if len(elephant_data) < 2:
            continue
        
        elephant_data = elephant_data.copy()

        # Extract coordinates
        coords = np.array(list(zip(
            elephant_data.geometry.x.values,
            elephant_data.geometry.y.values
        )))
        
        # Calculate step lengths
        dx = np.diff(coords[:, 0])
        dy = np.diff(coords[:, 1])
        step_lengths = np.sqrt(dx**2 + dy**2)
        step_lengths = np.insert(step_lengths, 0, np.nan)
        
        # Calculate time differences (hours)
        time_diffs = elephant_data['datetime_local'].diff().dt.total_seconds().to_numpy() / 3600
        
        # Calculate speed (km/h)
        speed_kmh = np.divide(
            step_lengths / 1000,
            time_diffs,
            out=np.zeros_like(step_lengths),
            where=time_diffs != 0
        )
        
        # Calculate turning angles
        turn_angles = np.zeros(len(coords))
        for i in range(2, len(coords)):
            dx1, dy1 = coords[i-1, 0] - coords[i-2, 0], coords[i-1, 1] - coords[i-2, 1]
            dx2, dy2 = coords[i, 0] - coords[i-1, 0], coords[i, 1] - coords[i-1, 1]
            
            dot = dx1 * dx2 + dy1 * dy2
            norm1 = np.sqrt(dx1**2 + dy1**2)
            norm2 = np.sqrt(dx2**2 + dy2**2)
            
            if norm1 > 0 and norm2 > 0:
                cos_angle = dot / (norm1 * norm2)
                cos_angle = np.clip(cos_angle, -1, 1)
                turn_angles[i] = np.arccos(cos_angle)
        
        # Net squared displacement
        start_x, start_y = coords[0, 0], coords[0, 1]
        nsd = (coords[:, 0] - start_x)**2 + (coords[:, 1] - start_y)**2
        
        elephant_data['step_length_m'] = step_lengths
        elephant_data['time_diff_h'] = time_diffs
        elephant_data['speed_kmh'] = speed_kmh
        elephant_data['turn_angle_rad'] = turn_angles
        elephant_data['nsd_m2'] = nsd
        metrics_list.append(elephant_data)
    
    if metrics_list:
        return pd.concat(metrics_list, ignore_index=True)

    return gdf


# ============================================================================
# Hidden Markov Model for Behavioral States
# ============================================================================

class MovementHMM:
    """Hidden Markov Model for animal movement"""
    
    def __init__(self, n_states: int = 3, seed: int = 42):
        self.n_states = n_states
        self.seed = seed
        self.model = None
        self.state_names = params.state_names[:n_states]
        
    def prepare_data(self, gdf: gpd.GeoDataFrame) -> Tuple[np.ndarray, StandardScaler, pd.Index]:
        """Prepare data for HMM fitting"""
        # Use step length and turning angle as observations
        features = ['step_length_m', 'turn_angle_rad']
        
        data = gdf[features].copy()
        data = data.dropna()
        
        # Normalize step length (log-transform for gamma distribution)
        data['step_length_m'] = np.log1p(data['step_length_m'])
        
        # Scale features
        scaler = StandardScaler()
        scaled = scaler.fit_transform(data)
        
        return scaled, scaler, data.index
    
    def fit(self, gdf: gpd.GeoDataFrame, logger: Optional[Any] = None):
        """Fit HMM to movement data"""
        try:
            from hmmlearn import hmm
        except ImportError:
            if logger:
                logger.warning(
                    "hmmlearn is not installed; skipping HMM fitting and continuing with movement metrics only."
                )
            self.model = None
            return None

        if logger:
            logger.info("Fitting Hidden Markov Model...")
        
        # Prepare data
        X, scaler, _ = self.prepare_data(gdf)
        
        if len(X) < params.min_fixes_for_hmm:
            if logger:
                logger.warning(f"Insufficient data for HMM (need {params.min_fixes_for_hmm} fixes)")
            return None
        
        # Fit HMM with gamma distribution for step lengths
        self.model = hmm.GaussianHMM(
            n_components=self.n_states,
            covariance_type='diag',
            n_iter=100,
            random_state=self.seed,
            verbose=logger is not None
        )
        
        self.model.fit(X)
        self.scaler = scaler
        
        if logger:
            logger.info(f"HMM fitted with {self.n_states} states")
            logger.info(f"Transition matrix:\n{self.model.transmat_}")
        
        return self.model
    
    def predict_states(self, gdf: gpd.GeoDataFrame) -> pd.DataFrame:
        """Predict behavioral states"""
        if self.model is None:
            raise ValueError("Model not fitted. Call fit() first.")
        
        X, _, valid_index = self.prepare_data(gdf)
        states = self.model.predict(X)

        state_df = pd.DataFrame(index=gdf.index)
        state_df['behavioral_state'] = np.nan
        state_df['state_name'] = None
        state_df.loc[valid_index, 'behavioral_state'] = states
        state_df.loc[valid_index, 'state_name'] = [self.state_names[s] for s in states]

        return state_df
    
    def get_state_parameters(self) -> Dict[str, Any]:
        """Get fitted model parameters"""
        if self.model is None:
            return {}
        
        params_dict = {
            'n_states': self.n_states,
            'state_names': self.state_names,
            'transition_matrix': self.model.transmat_.tolist(),
            'means': self.model.means_.tolist(),
            'covariances': self.model.covars_.tolist()
        }
        
        return params_dict


# ============================================================================
# Movement Summary Statistics
# ============================================================================

def calculate_summary_statistics(
    gdf: gpd.GeoDataFrame,
    logger: Optional[Any] = None
) -> Dict[str, Any]:
    """
    Calculate summary statistics for movement data
    
    Args:
        gdf: GeoDataFrame with movement metrics
        logger: Logger instance
        
    Returns:
        Dictionary of summary statistics
    """
    summary = {}
    
    # Overall statistics
    summary['total_locations'] = len(gdf)
    summary['n_individuals'] = gdf['id'].nunique()
    
    # Per-individual statistics
    individual_stats = []
    
    for elephant_id in gdf['id'].unique():
        elephant_data = gdf[gdf['id'] == elephant_id]
        
        stats = {
            'id': elephant_id,
            'n_locations': len(elephant_data),
            'date_range': {
                'start': str(elephant_data['datetime_local'].min()),
                'end': str(elephant_data['datetime_local'].max())
            },
            'tracking_duration_days': (
                elephant_data['datetime_local'].max() - 
                elephant_data['datetime_local'].min()
            ).total_seconds() / 86400,
            'mean_step_length_m': float(elephant_data['step_length_m'].mean()),
            'sd_step_length_m': float(elephant_data['step_length_m'].std()),
            'max_step_length_m': float(elephant_data['step_length_m'].max()),
            'mean_speed_kmh': float(elephant_data['speed_kmh'].mean()),
            'max_speed_kmh': float(elephant_data['speed_kmh'].max()),
            'mean_turn_angle_rad': float(elephant_data['turn_angle_rad'].mean())
        }
        
        individual_stats.append(stats)
    
    summary['individual_statistics'] = individual_stats
    
    # Behavioral state summary (if available)
    if 'behavioral_state' in gdf.columns:
        state_counts = gdf.groupby('state_name').size().to_dict()
        state_proportions = gdf.groupby('state_name').size() / len(gdf)
        
        summary['behavioral_states'] = {
            'counts': state_counts,
            'proportions': state_proportions.to_dict()
        }
    
    return summary


# ============================================================================
# Visualization Functions
# ============================================================================

def plot_movement_track(
    gdf: gpd.GeoDataFrame,
    output_path: Path,
    color_by: str = 'behavioral_state',
    logger: Optional[Any] = None
):
    """
    Plot movement track colored by behavioral state or other variable

    Args:
        gdf: GeoDataFrame with movement data
        output_path: Output file path
        color_by: Column to color by
        logger: Logger instance
    """
    import matplotlib.patches as mpatches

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

    # Plot track
    if color_by in gdf.columns and not is_numeric_dtype(gdf[color_by]):
        # Categorical coloring
        plot_data = gdf.copy()
        plot_data[color_by] = plot_data[color_by].fillna("Unknown")
        categories = plot_data[color_by].unique()
        colors = get_cb_palette(len(categories))

        for i, cat in enumerate(categories):
            cat_data = plot_data[plot_data[color_by] == cat]
            ax.scatter(
                cat_data.geometry.x,
                cat_data.geometry.y,
                c=[colors[i]],
                label=cat,
                s=3,
                alpha=0.65,
                linewidths=0,
                rasterized=True,
            )

        ax.legend(loc='upper right', fontsize=7, framealpha=0.9, edgecolor='0.8')
    else:
        # Continuous coloring
        scatter = ax.scatter(
            gdf.geometry.x,
            gdf.geometry.y,
            c=gdf[color_by] if color_by in gdf.columns else CB_PALETTE[4],
            cmap='viridis',
            s=4,
            alpha=0.6,
            rasterized=True,
        )
        cbar = add_colorbar(fig, ax, scatter,
                            label=color_by.replace('_', ' ').title())

    is_projected = bool(getattr(gdf.crs, "is_projected", False))
    ax.set_xlabel('Easting (m)' if is_projected else 'Longitude', fontsize=8)
    ax.set_ylabel('Northing (m)' if is_projected else 'Latitude', fontsize=8)
    ax.set_title(
        f'Movement Track — Colored by {color_by.replace("_", " ").title()}',
        fontsize=9, fontweight='bold',
    )
    set_spatial_extent(
        ax,
        tuple(gdf.total_bounds),
        min_pad=1000 if is_projected else 0,
    )
    ax.tick_params(labelsize=7)
    format_axes(ax)
    label_panel(ax, 'A')
    add_map_elements(
        ax,
        scalebar_location=(0.05, 0.05),
        north_arrow_location=(0.94, 0.92),
        show_scalebar=is_projected,
    )

    save_figure(fig, output_path.with_suffix(''), dpi=300)

    if logger:
        logger.info(f"Saved movement track plot to {output_path}")


def export_interactive_tracks(
    gdf: gpd.GeoDataFrame,
    output_path: Path,
    logger: Optional[Any] = None,
) -> Optional[Path]:
    """Export per-individual movement tracks as an interactive HTML map."""
    if gdf is None or len(gdf) == 0:
        return None

    records: List[Dict[str, Any]] = []
    for elephant_id, sub in gdf.sort_values(["id", "datetime_local"]).groupby("id"):
        if len(sub) < 2:
            continue

        dominant_state = "Unknown"
        if "state_name" in sub.columns:
            state_mode = sub["state_name"].dropna().mode()
            if len(state_mode) > 0:
                dominant_state = str(state_mode.iloc[0])

        records.append(
            {
                "id": elephant_id,
                "n_fixes": int(len(sub)),
                "start_time": str(pd.to_datetime(sub["datetime_local"]).min()),
                "end_time": str(pd.to_datetime(sub["datetime_local"]).max()),
                "dominant_state": dominant_state,
                "geometry": LineString(sub.geometry.tolist()),
            }
        )

    if not records:
        return None

    track_gdf = gpd.GeoDataFrame(records, geometry="geometry", crs=gdf.crs)
    colors = get_cb_palette(track_gdf["id"].nunique())
    color_map = dict(zip(track_gdf["id"], colors))
    saved_path = save_interactive_map(
        track_gdf,
        output_path,
        popup_fields=["id", "n_fixes", "start_time", "end_time", "dominant_state"],
        tooltip_fields=["id", "dominant_state"],
        color_field="id",
        color_map=color_map,
        weight=3.0,
    )

    if logger and saved_path is not None:
        logger.info("Saved interactive movement map to %s", saved_path)
    return saved_path


# ============================================================================
# Main Function
# ============================================================================

def main():
    """Main analysis function"""
    
    # Create directories
    create_directories()
    
    # Initialize run context
    with RunContext(
        script_id="03_movement_analysis",
        project_root=PROJECT_ROOT,
        seed=params.seed,
        timezone=TIMEZONE_STR
    ) as ctx:
        
        logger = ctx.logger
        logger.info("=" * 60)
        logger.info("Movement Analysis Pipeline")
        logger.info("=" * 60)
        
        # Load GPS data with environmental covariates
        logger.info("\nLoading GPS data...")
        
        gps_file = PROCESSED_DATA_DIR / "gps_with_environmental.parquet"
        if not gps_file.exists():
            gps_file = PROCESSED_DATA_DIR / "clean_gps_data.parquet"
        
        if not gps_file.exists():
            logger.error("GPS data not found. Run previous scripts first.")
            raise FileNotFoundError("GPS data not found")
        
        # Load data
        gps_df = pd.read_parquet(gps_file)
        gdf = gpd.GeoDataFrame(
            gps_df,
            geometry=gpd.points_from_xy(gps_df.longitude, gps_df.latitude),
            crs="EPSG:4326"
        )
        gdf = gdf.to_crs("EPSG:5266")
        
        logger.info(f"Loaded {len(gdf)} GPS locations")
        
        # Calculate movement metrics
        logger.info("\nCalculating movement metrics...")
        gdf_with_metrics = calculate_movement_metrics(gdf, logger)
        
        # Fit HMM for behavioral states
        logger.info("\nFitting Hidden Markov Model...")
        hmm = MovementHMM(n_states=params.n_behavioral_states, seed=params.seed)
        hmm.fit(gdf_with_metrics, logger)
        
        # Predict behavioral states
        if hmm.model is not None:
            logger.info("Predicting behavioral states...")
            state_df = hmm.predict_states(gdf_with_metrics)
            gdf_with_states = gdf_with_metrics.copy()
            gdf_with_states['behavioral_state'] = state_df['behavioral_state'].values
            gdf_with_states['state_name'] = state_df['state_name'].values
        else:
            gdf_with_states = gdf_with_metrics
        
        # Calculate summary statistics
        logger.info("\nCalculating summary statistics...")
        summary_stats = calculate_summary_statistics(gdf_with_states, logger)
        
        # Visualizations
        logger.info("\nCreating visualizations...")
        
        plot_movement_track(
            gdf_with_states,
            FIGURES_DIR / "03_movement_track_by_state.png",
            color_by='state_name' if 'state_name' in gdf_with_states.columns else 'speed_kmh',
            logger=logger
        )
        export_interactive_tracks(
            gdf_with_states,
            INTERACTIVE_MAPS_DIR / "03_movement_tracks_interactive.html",
            logger=logger,
        )
        
        # Save outputs
        logger.info("\nSaving outputs...")
        
        # Save movement metrics
        save_parquet(
            gdf_with_states,
            PROCESSED_DATA_DIR / "movement_metrics.parquet",
            logger
        )
        
        # Save behavioral states
        if 'behavioral_state' in gdf_with_states.columns:
            behavioral_df = gdf_with_states[[
                'id', 'datetime_local', 'geometry', 
                'behavioral_state', 'state_name'
            ]].copy()
            save_parquet(
                behavioral_df,
                PROCESSED_DATA_DIR / "behavioral_states.parquet",
                logger
            )
        
        # Save HMM model
        if hmm.model is not None:
            save_pickle(
                hmm,
                MODELS_DIR / "hmm_behavioral_model.pkl",
                logger
            )
        
        # Save QA report
        qa_report = {
            "timestamp": str(ctx.start_time),
            "summary_stats": summary_stats,
            "hmm_parameters": hmm.get_state_parameters() if hmm.model else None,
            "output_files": [
                str(PROCESSED_DATA_DIR / "movement_metrics.parquet"),
                str(MODELS_DIR / "hmm_behavioral_model.pkl")
            ]
        }
        
        save_pickle(
            qa_report,
            REPORTS_DIR / "movement_analysis_qa_report.pkl",
            logger
        )
        
        # Update context results
        ctx.results["summary_stats"] = summary_stats
        ctx.results["hmm_fitted"] = hmm.model is not None
        
        logger.info("\n" + "=" * 60)
        logger.info("Movement Analysis Complete!")
        logger.info("=" * 60)


if __name__ == "__main__":
    main()
