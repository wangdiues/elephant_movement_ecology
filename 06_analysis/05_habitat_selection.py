#!/usr/bin/env python3
# ============================================================================
# SCRIPT: 05_habitat_selection.py
# PURPOSE: Multi-scale habitat selection analysis (Johnson's orders)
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
from scipy import stats
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
import statsmodels.api as sm
import statsmodels.formula.api as smf

# Add python directory to path
sys.path.insert(0, str(Path(__file__).parent))

from config import (
    PROJECT_ROOT, PROCESSED_DATA_DIR, OUTPUTS_DIR, MODELS_DIR,
    REPORTS_DIR, FIGURES_DIR, params, TIMEZONE_STR, STUDY_AREA_BBOX,
    create_directories
)
from utils import (
    RunContext, setup_logging, save_parquet, save_pickle,
    progress_bar
)
from plotting_utils import (
    set_pub_style, save_figure, CB_PALETTE, CB_DIVERGING,
    add_map_elements, format_axes, label_panel,
    PLOT_SIZES, JOURNAL_SIZES,
)

warnings.filterwarnings('ignore')


def populate_used_available_covariates(
    rsf_data: pd.DataFrame,
    used_gdf: gpd.GeoDataFrame,
    variables: List[str],
    seed: int = 42,
) -> pd.DataFrame:
    """Populate used rows from observations and available rows by resampling."""
    result = rsf_data.copy()
    rng = np.random.default_rng(seed)
    used_mask = result["use"] == 1

    for var in variables:
        if var not in used_gdf.columns:
            continue

        used_values = used_gdf[var].reset_index(drop=True)
        result.loc[used_mask, var] = used_values.iloc[:used_mask.sum()].to_numpy()

        observed = used_gdf[var].dropna().to_numpy()
        if observed.size == 0:
            result[var] = result[var].fillna(0.0)
            continue

        result.loc[~used_mask, var] = rng.choice(observed, size=(~used_mask).sum(), replace=True)

    return result


# ============================================================================
# Generate Available Points
# ============================================================================

def generate_available_points(
    gdf: gpd.GeoDataFrame,
    n_available: int = 20,
    logger: Optional[Any] = None
) -> pd.DataFrame:
    """
    Generate available points for resource selection analysis
    
    Args:
        gdf: GeoDataFrame with used locations
        n_available: Number of available points per used point
        logger: Logger instance
        
    Returns:
        DataFrame with used and available points
    """
    available_list = []
    gdf = gdf.copy()
    if 'x_utm' not in gdf.columns or 'y_utm' not in gdf.columns:
        gdf['x_utm'] = gdf.geometry.x
        gdf['y_utm'] = gdf.geometry.y
    
    for elephant_id in progress_bar(gdf['id'].unique(), desc="Generating available points"):
        used_data = gdf[gdf['id'] == elephant_id]
        n_used = len(used_data)
        n_avail = n_used * n_available
        
        # Get bounding box for this individual with buffer
        minx, miny, maxx, maxy = used_data.total_bounds
        x_range = maxx - minx
        y_range = maxy - miny
        
        # Add 5km buffer
        buffer = 5000
        minx -= buffer
        maxx += buffer
        miny -= buffer
        maxy += buffer
        
        # Generate random available points within buffer
        np.random.seed(params.seed)
        avail_x = np.random.uniform(minx, maxx, n_avail)
        avail_y = np.random.uniform(miny, maxy, n_avail)
        
        avail_df = pd.DataFrame({
            'id': elephant_id,
            'x_utm': avail_x,
            'y_utm': avail_y,
            'use': 0,
            'point_type': 'available'
        })
        
        available_list.append(avail_df)
    
    # Combine available points
    available_combined = pd.concat(available_list, ignore_index=True)
    
    # Prepare used points
    used_df = gdf.copy()
    used_df['use'] = 1
    used_df['point_type'] = 'used'
    
    # Select common columns
    common_cols = ['id', 'x_utm', 'y_utm', 'use', 'point_type']
    
    rsf_data = pd.concat([
        used_df[common_cols],
        available_combined[common_cols]
    ], ignore_index=True)
    
    if logger:
        logger.info(f"Generated {len(available_combined)} available points")
        logger.info(f"Total points: {len(rsf_data)}")
    
    return rsf_data


# ============================================================================
# Resource Selection Function (RSF)
# ============================================================================

class ResourceSelectionFunction:
    """Resource Selection Function modeling"""
    
    def __init__(self, logger: Optional[Any] = None):
        self.logger = logger
        self.model = None
        self.scaler = StandardScaler()
        self.coefficients = None
        
    def fit(
        self,
        data: pd.DataFrame,
        environmental_vars: List[str],
        logger: Optional[Any] = None
    ):
        """
        Fit RSF using logistic regression
        
        Args:
            data: DataFrame with used/available points and environmental covariates
            environmental_vars: List of environmental variable names
            logger: Logger instance
        """
        if logger:
            logger.info("Fitting Resource Selection Function...")
        
        # Prepare data
        df = data.dropna(subset=environmental_vars + ['use'])
        
        if len(df) == 0:
            if logger:
                logger.warning("No valid data for RSF fitting")
            return None
        
        X = df[environmental_vars].copy()
        y = df['use'].copy()
        
        # Scale predictors
        X_scaled = pd.DataFrame(
            self.scaler.fit_transform(X),
            columns=environmental_vars
        )
        
        # Fit logistic regression
        self.model = LogisticRegression(
            max_iter=1000,
            random_state=params.seed,
            solver='lbfgs'
        )
        self.model.fit(X_scaled, y)
        
        # Store coefficients
        self.coefficients = {
            var: coef for var, coef in zip(environmental_vars, self.model.coef_[0])
        }
        
        if logger:
            logger.info("RSF Coefficients:")
            for var, coef in self.coefficients.items():
                logger.info(f"  {var}: {coef:.4f}")
        
        return self.model
    
    def predict(self, data: pd.DataFrame, environmental_vars: List[str]) -> np.ndarray:
        """Predict resource selection probability"""
        if self.model is None:
            raise ValueError("Model not fitted")
        
        X = data[environmental_vars].copy()
        X_scaled = self.scaler.transform(X)
        
        return self.model.predict_proba(X_scaled)[:, 1]
    
    def get_summary(self) -> Dict[str, Any]:
        """Get model summary"""
        if self.model is None:
            return {}
        
        return {
            'coefficients': self.coefficients,
            'classes': self.model.classes_.tolist(),
            'n_iterations': self.model.n_iter_[0]
        }


# ============================================================================
# Step Selection Function (SSF)
# ============================================================================

def calculate_step_selection(
    gdf: gpd.GeoDataFrame,
    environmental_vars: List[str],
    logger: Optional[Any] = None
) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    """
    Calculate step selection function
    
    Args:
        gdf: GeoDataFrame with GPS locations and environmental data
        environmental_vars: Environmental variables
        logger: Logger instance
        
    Returns:
        Tuple of (SSF results, model summary)
    """
    if logger:
        logger.info("Calculating Step Selection Function...")

    gdf = gdf.copy()
    if 'x_utm' not in gdf.columns or 'y_utm' not in gdf.columns:
        gdf['x_utm'] = gdf.geometry.x
        gdf['y_utm'] = gdf.geometry.y
    
    # Calculate steps
    steps_list = []
    
    for elephant_id in gdf['id'].unique():
        elephant_data = gdf[gdf['id'] == elephant_id].sort_values('datetime_local')
        
        if len(elephant_data) < 2:
            continue
        
        # Calculate step lengths and turn angles
        coords = np.array(list(zip(
            elephant_data['x_utm'].values,
            elephant_data['y_utm'].values
        )))
        
        step_lengths = np.sqrt(np.sum(np.diff(coords, axis=0)**2, axis=1))
        step_lengths = np.insert(step_lengths, 0, np.nan)
        
        elephant_data = elephant_data.copy()
        elephant_data['step_length'] = step_lengths
        
        # Create used steps
        used_steps = elephant_data.dropna(subset=['step_length']).copy()
        used_steps['case'] = 1
        
        steps_list.append(used_steps)
    
    if len(steps_list) == 0:
        return pd.DataFrame(), {}
    
    used_steps = pd.concat(steps_list, ignore_index=True)
    
    environmental_vars = [v for v in environmental_vars if v in used_steps.columns]
    if len(environmental_vars) == 0 or len(used_steps) < 10:
        return pd.DataFrame(), {
            'status': 'skipped',
            'reason': 'insufficient step data or covariates',
        }

    summary = {
        'status': 'summary_only',
        'n_steps': int(len(used_steps)),
        'mean_step_length': float(np.nanmean(used_steps['step_length'])),
        'environmental_variables': environmental_vars,
    }
    return used_steps, summary


# ============================================================================
# Multi-Scale Analysis
# ============================================================================

def analyze_habitat_selection_multi_scale(
    gdf: gpd.GeoDataFrame,
    buffer_sizes: List[int],
    logger: Optional[Any] = None
) -> Dict[str, Dict[str, float]]:
    """
    Analyze habitat selection at multiple spatial scales
    
    Args:
        gdf: GeoDataFrame with GPS locations
        buffer_sizes: List of buffer sizes to analyze
        logger: Logger instance
        
    Returns:
        Dictionary of selection coefficients at each scale
    """
    results = {}
    
    environmental_vars = ['ndvi', 'elevation', 'slope', 'dist_water', 
                         'dist_road', 'dist_settlement', 'lulc_class_code']
    available_vars = [v for v in environmental_vars if v in gdf.columns]
    
    for buffer_size in progress_bar(buffer_sizes, desc="Multi-scale analysis"):
        scale_name = f"{buffer_size}m"
        
        # Get variables at this scale
        scale_vars = [f"{v}_{buffer_size}m_mean" for v in ['ndvi'] 
                     if f"{v}_{buffer_size}m_mean" in gdf.columns]
        
        if len(scale_vars) == 0:
            continue
        
        # Generate used-available dataset
        rsf_data = generate_available_points(gdf, n_available=10, logger=None)
        rsf_data = populate_used_available_covariates(
            rsf_data,
            gdf,
            scale_vars,
            seed=params.seed + buffer_size,
        )
        
        # Fit RSF
        valid_vars = [v for v in scale_vars if v in rsf_data.columns]
        
        if len(valid_vars) > 0:
            rsf = ResourceSelectionFunction(logger)
            rsf.fit(rsf_data, valid_vars, logger=None)
            
            results[scale_name] = rsf.coefficients if rsf.coefficients else {}
    
    return results


# ============================================================================
# Johnson's Orders of Selection
# ============================================================================

def analyze_johnsons_orders(
    gdf: gpd.GeoDataFrame,
    logger: Optional[Any] = None
) -> Dict[str, Any]:
    """
    Analyze Johnson's orders of habitat selection
    
    Args:
        gdf: GeoDataFrame with GPS locations
        logger: Logger instance
        
    Returns:
        Dictionary of results for each order
    """
    results = {
        '1st_order': {'description': 'Geographic range selection', 'status': 'Not implemented'},
        '2nd_order': {'description': 'Home range placement', 'status': 'Not implemented'},
        '3rd_order': {'description': 'Habitat use within home range', 'results': {}},
        '4th_order': {'description': 'Resource acquisition', 'status': 'Not implemented'}
    }
    
    environmental_vars = ['ndvi', 'elevation', 'slope', 'dist_water', 
                         'dist_road', 'dist_settlement', 'lulc_class_code']
    available_vars = [v for v in environmental_vars if v in gdf.columns]
    
    if len(available_vars) > 0:
        # 3rd order: Used vs Available within home range
        rsf_data = generate_available_points(gdf, n_available=20, logger=logger)
        rsf_data = populate_used_available_covariates(
            rsf_data,
            gdf,
            available_vars,
            seed=params.seed,
        )
        
        # Fit RSF
        rsf = ResourceSelectionFunction(logger)
        rsf.fit(rsf_data, available_vars, logger)
        
        results['3rd_order']['results'] = rsf.get_summary()
        results['3rd_order']['status'] = 'Completed'
    
    return results


# ============================================================================
# Visualization
# ============================================================================

def plot_selection_coefficients(
    coefficients: Dict[str, float],
    output_path: Path,
    logger: Optional[Any] = None
):
    """
    Plot habitat selection coefficients

    Args:
        coefficients: Dictionary of selection coefficients
        output_path: Output file path
        logger: Logger instance
    """
    set_pub_style()

    if not coefficients:
        return

    fig, ax = plt.subplots(figsize=JOURNAL_SIZES["1.5col"])

    vars = list(coefficients.keys())
    coefs = list(coefficients.values())
    colors = [CB_DIVERGING['positive'] if c > 0 else CB_DIVERGING['negative'] for c in coefs]

    y_pos = np.arange(len(vars))

    ax.barh(y_pos, coefs, color=colors, alpha=0.88,
            linewidth=0.4, edgecolor='white', height=0.65)
    ax.set_yticks(y_pos)
    ax.set_yticklabels([v.replace('_', ' ').title() for v in vars], fontsize=7)
    ax.axvline(x=0, color='0.3', linestyle='--', linewidth=0.6)
    ax.set_xlabel('Selection Coefficient (β)', fontsize=8)
    ax.set_title('Habitat Selection Coefficients', fontsize=9, fontweight='bold')
    ax.tick_params(labelsize=7)
    format_axes(ax, grid=True, grid_axis='x')
    label_panel(ax, 'A')

    save_figure(fig, output_path.with_suffix(''), dpi=300)

    if logger:
        logger.info(f"Saved selection coefficients plot to {output_path}")


# ============================================================================
# Main Function
# ============================================================================

def main():
    """Main analysis function"""
    
    # Create directories
    create_directories()
    
    # Initialize run context
    with RunContext(
        script_id="05_habitat_selection",
        project_root=PROJECT_ROOT,
        seed=params.seed,
        timezone=TIMEZONE_STR
    ) as ctx:
        
        logger = ctx.logger
        logger.info("=" * 60)
        logger.info("Habitat Selection Analysis Pipeline")
        logger.info("=" * 60)
        
        # Load GPS data with environmental covariates
        logger.info("\nLoading GPS data with environmental covariates...")
        
        env_file = PROCESSED_DATA_DIR / "gps_with_environmental.parquet"
        if not env_file.exists():
            env_file = PROCESSED_DATA_DIR / "clean_gps_data.parquet"
        
        if not env_file.exists():
            logger.error("GPS data not found. Run previous scripts first.")
            raise FileNotFoundError("GPS data not found")
        
        # Load data
        gps_df = pd.read_parquet(env_file)
        gdf = gpd.GeoDataFrame(
            gps_df,
            geometry=gpd.points_from_xy(gps_df.longitude, gps_df.latitude),
            crs="EPSG:4326"
        )
        gdf = gdf.to_crs("EPSG:5266")
        
        logger.info(f"Loaded {len(gdf)} GPS locations")
        
        # Define environmental variables
        environmental_vars = ['ndvi', 'elevation', 'slope', 'dist_water', 
                             'dist_road', 'dist_settlement', 'lulc_class_code']
        available_vars = [v for v in environmental_vars if v in gdf.columns]
        
        logger.info(f"Available environmental variables: {available_vars}")
        
        # Generate used-available dataset
        logger.info("\nGenerating used-available dataset...")
        rsf_data = generate_available_points(gdf, n_available=params.n_available_per_used, logger=logger)
        rsf_data = populate_used_available_covariates(
            rsf_data,
            gdf,
            available_vars,
            seed=params.seed,
        )
        
        # Fit Resource Selection Function
        logger.info("\nFitting Resource Selection Function...")
        rsf = ResourceSelectionFunction(logger)
        if available_vars:
            rsf.fit(rsf_data, available_vars, logger)
        else:
            logger.warning("No environmental covariates available for RSF fitting")
        
        # Multi-scale analysis
        logger.info("\nConducting multi-scale analysis...")
        multi_scale_results = analyze_habitat_selection_multi_scale(
            gdf, params.buffer_sizes_m, logger
        )
        
        # Johnson's orders analysis
        logger.info("\nAnalyzing Johnson's orders of selection...")
        johnsons_results = analyze_johnsons_orders(gdf, logger)
        
        # Step selection function
        logger.info("\nCalculating Step Selection Function...")
        ssf_results, ssf_summary = calculate_step_selection(gdf, available_vars, logger)
        
        # Visualizations
        logger.info("\nCreating visualizations...")
        
        plot_selection_coefficients(
            rsf.coefficients if rsf.coefficients else {},
            FIGURES_DIR / "05_selection_coefficients.png",
            logger
        )
        
        # Summary statistics
        summary = {
            'n_used_points': len(gdf),
            'n_available_points': len(rsf_data[rsf_data['use'] == 0]),
            'environmental_variables': available_vars,
            'rsf_coefficients': rsf.coefficients,
            'multi_scale_results': multi_scale_results,
            'johnsons_orders': johnsons_results
        }
        
        logger.info(f"\nHabitat Selection Summary:")
        logger.info(f"  Used points: {summary['n_used_points']}")
        logger.info(f"  Available points: {summary['n_available_points']}")
        
        # Save outputs
        logger.info("\nSaving outputs...")
        
        # Save RSF data
        save_parquet(
            rsf_data,
            PROCESSED_DATA_DIR / "rsf_data.parquet",
            logger
        )
        
        # Save model — store as a plain dict so any script can unpickle it
        rsf_serializable = {
            "rsf_coefficients": rsf.coefficients or {},
            "rsf_confidence_intervals": {},  # bootstrap CIs not yet computed
            "model_summary": rsf.get_summary(),
        }
        save_pickle(
            rsf_serializable,
            MODELS_DIR / "habitat_selection_rsf.pkl",
            logger
        )
        
        # Save QA report
        qa_report = {
            "timestamp": str(ctx.start_time),
            "summary": summary,
            "output_files": [
                str(PROCESSED_DATA_DIR / "rsf_data.parquet"),
                str(MODELS_DIR / "habitat_selection_rsf.pkl")
            ]
        }
        
        save_pickle(
            qa_report,
            REPORTS_DIR / "habitat_selection_qa_report.pkl",
            logger
        )
        
        # Update context results
        ctx.results["summary"] = summary
        ctx.results["rsf_fitted"] = rsf.model is not None
        
        logger.info("\n" + "=" * 60)
        logger.info("Habitat Selection Analysis Complete!")
        logger.info("=" * 60)


if __name__ == "__main__":
    main()
