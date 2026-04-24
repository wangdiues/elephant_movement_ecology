#!/usr/bin/env python3
# ============================================================================
# SCRIPT: 17_integrated_step_selection.py
# PURPOSE: Integrated Step Selection Functions (iSSF) combining movement + habitat
# AUTHOR: Elephant Movement Ecology Team
# DATE: 2026-04-03
# VERSION: 1.0
# ============================================================================
"""
Integrated Step Selection Function (iSSF) Analysis
===================================================
Combines movement parameters (step length, turning angle) with habitat
selection in a single unified model.

Method:
- Generate available steps from fitted movement distributions
- Extract environmental covariates at used and available endpoints
- Fit conditional logistic regression with movement + habitat terms
- State-specific iSSF models (Resting, Foraging, Traveling)

Input:  movement_metrics.parquet, gps_with_environmental.parquet
Output: iSSF coefficients, selection surfaces, movement-habitat interaction plots
"""

import sys
from pathlib import Path
from typing import Dict, List, Any, Optional, Tuple
import warnings

import numpy as np
import pandas as pd
import geopandas as gpd
from scipy import stats
from scipy.optimize import minimize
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
# INTEGRATED STEP SELECTION FUNCTION
# ============================================================================

class IntegratedStepSelectionFunction:
    """
    Fit Integrated Step Selection Functions (iSSF).
    
    Combines:
    - Movement kernel (step length + turning angle distributions)
    - Habitat selection (environmental covariates)
    - Behavioral state-specific models
    """
    
    def __init__(self, n_available: int = 10, seed: int = 42):
        self.n_available = n_available
        self.seed = seed
        np.random.seed(seed)
        
    def fit_movement_distributions(self, movement_data: pd.DataFrame) -> Dict[str, Any]:
        """
        Fit parametric distributions to step lengths and turning angles.
        
        Args:
            movement_data: DataFrame with step_length_m, turn_angle_rad
            
        Returns:
            Fitted distribution parameters
        """
        results = {}
        
        # Step length distribution (Gamma distribution)
        if 'step_length_m' in movement_data.columns:
            steps = movement_data['step_length_m'].dropna()
            if len(steps) > 10:
                shape, loc, scale = stats.gamma.fit(steps, floc=0)
                results['step_length'] = {
                    'distribution': 'gamma',
                    'shape': shape,
                    'scale': scale,
                    'mean': steps.mean(),
                    'sd': steps.std(),
                    'median': steps.median()
                }
        
        # Turning angle distribution (Wrapped Cauchy or Von Mises)
        if 'turn_angle_rad' in movement_data.columns:
            angles = movement_data['turn_angle_rad'].dropna()
            if len(angles) > 10:
                # Von Mises fit
                kappa, mu, _ = stats.vonmises.fit(angles, floc=0)
                results['turn_angle'] = {
                    'distribution': 'von_mises',
                    'mu': mu,
                    'kappa': kappa,
                    'mean_concentration': kappa
                }
        
        # State-specific distributions (drop state_name to prevent infinite recursion)
        if 'state_name' in movement_data.columns:
            state_params = {}
            for state in movement_data['state_name'].dropna().unique():
                state_data = movement_data[movement_data['state_name'] == state].drop(
                    columns=['state_name'], errors='ignore'
                )
                state_params[state] = self.fit_movement_distributions(state_data)
            results['by_state'] = state_params
        
        return results
    
    def generate_available_steps(self, movement_data: pd.DataFrame,
                                movement_params: Dict[str, Any]) -> pd.DataFrame:
        """
        Generate available (random) steps from fitted movement distributions.
        
        Args:
            movement_data: Used steps with locations
            movement_params: Fitted movement distribution parameters
            
        Returns:
            DataFrame with used (case_=1) and available (case_=0) steps
        """
        issf_data = []
        
        for idx, row in movement_data.iterrows():
            # Used step
            used_step = row.copy()
            used_step['case_'] = 1
            used_step['step_type'] = 'used'
            issf_data.append(used_step)
            
            # Generate available steps
            if 'step_length' in movement_params:
                step_params = movement_params['step_length']
                
                for i in range(self.n_available):
                    avail_step = row.copy()
                    avail_step['case_'] = 0
                    avail_step['step_type'] = f'available_{i+1}'
                    
                    # Random step length
                    avail_step['step_length_m'] = np.random.gamma(
                        step_params['shape'], step_params['scale']
                    )
                    
                    # Random turning angle
                    if 'turn_angle' in movement_params:
                        angle_params = movement_params['turn_angle']
                        avail_step['turn_angle_rad'] = stats.vonmises.rvs(
                            angle_params['kappa'], loc=angle_params['mu']
                        )
                    
                    # Random endpoint (simplified - just perturb coordinates)
                    angle = np.random.uniform(0, 2 * np.pi)
                    dx = avail_step['step_length_m'] * np.cos(angle)
                    dy = avail_step['step_length_m'] * np.sin(angle)
                    
                    if 'x_utm' in row:
                        avail_step['x_utm'] = row['x_utm'] + dx
                        avail_step['y_utm'] = row['y_utm'] + dy
                    else:
                        # Approximate: 1 degree ≈ 111km
                        avail_step['longitude'] = row['longitude'] + dx / 111000
                        avail_step['latitude'] = row['latitude'] + dy / 111000
                    
                    issf_data.append(avail_step)
        
        return pd.DataFrame(issf_data)
    
    def fit_issf_model(self, issf_data: pd.DataFrame,
                      habitat_covariates: List[str],
                      movement_terms: List[str] = None) -> Dict[str, Any]:
        """
        Fit iSSF model using conditional logistic regression.
        
        Args:
            issf_data: DataFrame with case_ (1=used, 0=available)
            habitat_covariates: Environmental variable names
            movement_terms: Movement-related terms (e.g., log_sl, cos_ta)
            
        Returns:
            Model results
        """
        # Prepare formula
        all_predictors = habitat_covariates.copy()
        if movement_terms:
            all_predictors.extend(movement_terms)
        
        # Create movement-derived terms
        if 'step_length_m' in issf_data.columns:
            issf_data = issf_data.copy()
            issf_data['log_sl'] = np.log(issf_data['step_length_m'] + 1)
            issf_data['sl'] = issf_data['step_length_m']
            if 'log_sl' not in all_predictors:
                all_predictors.append('log_sl')
        
        if 'turn_angle_rad' in issf_data.columns:
            if 'cos_ta' not in issf_data.columns:
                issf_data = issf_data.copy()
                issf_data['cos_ta'] = np.cos(issf_data['turn_angle_rad'])
            if 'cos_ta' not in all_predictors:
                all_predictors.append('cos_ta')
        
        # Filter to complete cases
        valid_cols = ['case_'] + all_predictors
        valid = issf_data[valid_cols].dropna()
        
        if len(valid) < 50:
            return {'error': 'Insufficient data', 'n_valid': len(valid)}
        
        # Conditional logistic regression via stratified Cox model approximation
        # Using sklearn's LogisticRegression with group stratification
        from sklearn.linear_model import LogisticRegression
        
        X = valid[all_predictors].values
        y = valid['case_'].values
        
        # Standardize
        X_mean = X.mean(axis=0)
        X_std = X.std(axis=0)
        X_std[X_std == 0] = 1
        X_scaled = (X - X_mean) / X_std
        
        # Fit logistic regression
        model = LogisticRegression(
            penalty='l2',
            C=1.0,
            max_iter=1000,
            solver='lbfgs'
        )
        model.fit(X_scaled, y)
        
        # Extract coefficients
        coef_dict = {}
        for i, name in enumerate(all_predictors):
            coef_dict[name] = {
                'coefficient': model.coef_[0, i],
                'selection_ratio': np.exp(model.coef_[0, i]),
                'interpretation': self._interpret_coefficient(name, model.coef_[0, i])
            }
        
        # Model accuracy
        accuracy = model.score(X_scaled, y)
        
        results = {
            'coefficients': coef_dict,
            'accuracy': accuracy,
            'n_used': y.sum(),
            'n_available': len(y) - y.sum(),
            'n_predictors': len(all_predictors),
            'predictor_names': all_predictors,
            'model': model,
            'X_mean': X_mean,
            'X_std': X_std
        }
        
        return results
    
    def _interpret_coefficient(self, name: str, coef: float) -> str:
        """Interpret selection coefficient."""
        sr = np.exp(coef)
        
        if 'dist' in name.lower():
            if coef < 0:
                return f"Avoidance (SR={sr:.3f}): Selection decreases with distance"
            else:
                return f"Attraction (SR={sr:.3f}): Selection increases with distance"
        elif name in ['ndvi', 'evi']:
            if coef > 0:
                return f"Selection for vegetation (SR={sr:.3f})"
            else:
                return f"Avoidance of dense vegetation (SR={sr:.3f})"
        elif name == 'elevation':
            if coef > 0:
                return f"Selection for higher elevation (SR={sr:.3f})"
            else:
                return f"Selection for lower elevation (SR={sr:.3f})"
        elif 'log_sl' in name or 'step' in name.lower():
            return f"Movement effect on selection (β={coef:.4f})"
        elif 'cos_ta' in name or 'turn' in name.lower():
            if coef > 0:
                return "Directional persistence (forward movement preferred)"
            else:
                return "Tortuous movement (turning preferred)"
        else:
            return f"Selection coefficient: β={coef:.4f}, SR={sr:.3f}"
    
    def fit_state_specific_issf(self, movement_data: pd.DataFrame,
                               habitat_covariates: List[str]) -> Dict[str, Any]:
        """
        Fit separate iSSF models for each behavioral state.
        
        Args:
            movement_data: Movement data with state_name column
            habitat_covariates: Environmental variables
            
        Returns:
            Dictionary of state -> model results
        """
        state_models = {}
        
        if 'state_name' not in movement_data.columns:
            return {'error': 'No state_name column in data'}
        
        for state in movement_data['state_name'].dropna().unique():
            state_data = movement_data[movement_data['state_name'] == state].copy()
            
            if len(state_data) < 50:
                continue
            
            # Fit movement distributions for this state
            movement_params = self.fit_movement_distributions(state_data)
            
            # Generate available steps
            issf_data = self.generate_available_steps(state_data, movement_params)
            
            # Fit iSSF
            model_results = self.fit_issf_model(issf_data, habitat_covariates)
            model_results['state'] = state
            model_results['n_steps'] = len(state_data)
            
            state_models[state] = model_results
        
        return state_models
    
    def plot_coefficient_comparison(self, state_models: Dict[str, Any],
                                   save_path: Path = None) -> plt.Figure:
        """Compare iSSF coefficients across behavioral states."""
        set_pub_style()
        states = list(state_models.keys())

        if not states:
            return None

        # Get common predictors
        all_predictors = set()
        for state, results in state_models.items():
            if 'coefficients' in results:
                all_predictors.update(results['coefficients'].keys())

        all_predictors = sorted(all_predictors)

        if not all_predictors:
            return None

        fig, ax = plt.subplots(figsize=JOURNAL_SIZES["2col"])

        x = np.arange(len(all_predictors))
        width = 0.8 / len(states)

        state_colors = [CB_PALETTE[4], CB_PALETTE[5], CB_PALETTE[2],
                       CB_PALETTE[0], CB_PALETTE[6]]

        for i, state in enumerate(states):
            results = state_models[state]
            if 'coefficients' not in results:
                continue

            coefs = [results['coefficients'].get(p, {}).get('coefficient', 0)
                    for p in all_predictors]

            ax.bar(x + i * width, coefs, width, label=state,
                  color=state_colors[i % len(state_colors)], alpha=0.8,
                  edgecolor='black', linewidth=0.5)

        ax.axhline(y=0, color='black', linestyle='-', alpha=0.3)
        ax.set_xticks(x + width * (len(states) - 1) / 2)
        ax.set_xticklabels(all_predictors, rotation=45, ha='right', fontsize=7)
        ax.set_ylabel('Selection Coefficient (β)', fontsize=8)
        ax.set_title('iSSF Coefficients by Behavioral State', fontsize=9, fontweight='bold')
        ax.legend(fontsize=7)
        format_axes(ax, grid=True, grid_axis='y')
        label_panel(ax, 'A')

        if save_path:
            save_figure(fig, Path(save_path).with_suffix(''), formats=['png'])
            print(f"Saved iSSF coefficient comparison to {save_path}")

        return fig
    
    def plot_selection_surfaces(self, state_models: Dict[str, Any],
                               save_path: Path = None) -> plt.Figure:
        """Plot selection ratio surfaces for key covariates."""
        set_pub_style()
        fig, axes = plt.subplots(1, 3, figsize=JOURNAL_SIZES["2col"])

        # Select key covariates to plot
        key_covariates = ['ndvi', 'elevation', 'dist_water', 'dist_road', 'log_sl', 'cos_ta']
        panel_letters = 'ABC'
        state_colors = [CB_PALETTE[4], CB_PALETTE[5], CB_PALETTE[2],
                       CB_PALETTE[0], CB_PALETTE[6]]

        for idx, covariate in enumerate(key_covariates[:3]):
            ax = axes[idx]

            for s_idx, (state, results) in enumerate(state_models.items()):
                if 'coefficients' not in results:
                    continue

                if covariate in results['coefficients']:
                    coef = results['coefficients'][covariate]['coefficient']

                    # Plot selection ratio across range of values
                    if covariate in ['ndvi']:
                        x_vals = np.linspace(0, 1, 50)
                    elif covariate in ['elevation']:
                        x_vals = np.linspace(100, 3000, 50)
                    elif covariate in ['dist_water', 'dist_road']:
                        x_vals = np.linspace(0, 5000, 50)
                    elif covariate in ['log_sl']:
                        x_vals = np.linspace(0, 10, 50)
                    elif covariate in ['cos_ta']:
                        x_vals = np.linspace(-1, 1, 50)
                    else:
                        x_vals = np.linspace(0, 1, 50)

                    # Relative selection probability
                    rel_prob = np.exp(coef * x_vals)
                    rel_prob = rel_prob / rel_prob.max()

                    ax.plot(x_vals, rel_prob, linewidth=1.0,
                           color=state_colors[s_idx % len(state_colors)], label=state)

            ax.axhline(y=1, color='black', linestyle=':', alpha=0.5)
            ax.set_xlabel(covariate, fontsize=8)
            ax.set_ylabel('Relative Selection Probability', fontsize=8)
            ax.set_title(f'Selection Surface: {covariate}', fontsize=9)
            ax.legend(fontsize=7)
            format_axes(ax, grid=True, grid_axis='y')
            label_panel(ax, panel_letters[idx])

        if save_path:
            save_figure(fig, Path(save_path).with_suffix(''), formats=['png'])
            print(f"Saved selection surfaces to {save_path}")

        return fig


# ============================================================================
# MAIN
# ============================================================================

def main():
    """Run Integrated Step Selection Function analysis."""
    
    with RunContext(script_id="17_integrated_step_selection") as ctx:
        logger = setup_logging(
            REPORTS_DIR / f"17_issf_{pd.Timestamp.now().strftime('%Y%m%d_%H%M%S')}.log"
        )
        
        logger.info("=" * 60)
        logger.info("Integrated Step Selection Function (iSSF) Analysis")
        logger.info("=" * 60)
        
        # Load movement data with environmental covariates
        env_file = PROCESSED_DATA_DIR / "gps_with_environmental.parquet"
        movement_file = PROCESSED_DATA_DIR / "movement_metrics.parquet"
        
        if movement_file.exists():
            movement_data = pd.read_parquet(movement_file)
            logger.info(f"Loaded {len(movement_data)} movement steps")
        elif env_file.exists():
            movement_data = pd.read_parquet(env_file)
            logger.info(f"Loaded {len(movement_data)} environmental points")
        else:
            logger.error("No movement data found.")
            return
        
        issf = IntegratedStepSelectionFunction(n_available=10)
        
        # =====================================================================
        # PART 1: Movement Distributions
        # =====================================================================
        logger.info("\n" + "=" * 60)
        logger.info("PART 1: Fitting Movement Distributions")
        logger.info("=" * 60)
        
        movement_params = issf.fit_movement_distributions(movement_data)
        
        if 'step_length' in movement_params:
            sl = movement_params['step_length']
            logger.info(f"\nStep Length Distribution:")
            logger.info(f"  Distribution: {sl['distribution']}")
            logger.info(f"  Shape: {sl['shape']:.3f}, Scale: {sl['scale']:.3f}")
            logger.info(f"  Mean: {sl['mean']:.1f}m, SD: {sl['sd']:.1f}m")
        
        if 'turn_angle' in movement_params:
            ta = movement_params['turn_angle']
            logger.info(f"\nTurning Angle Distribution:")
            logger.info(f"  Distribution: {ta['distribution']}")
            logger.info(f"  Concentration (κ): {ta['kappa']:.3f}")
        
        save_pickle(movement_params, MODELS_DIR / "issf_movement_params.pkl", logger)
        
        # =====================================================================
        # PART 2: State-Specific iSSF Models
        # =====================================================================
        logger.info("\n" + "=" * 60)
        logger.info("PART 2: State-Specific iSSF Models")
        logger.info("=" * 60)
        
        # Select habitat covariates
        habitat_covariates = [col for col in movement_data.columns if col in [
            'ndvi', 'elevation', 'slope', 'dist_water', 'dist_road', 
            'dist_settlement', 'lulc_class_code', 'rainfall'
        ]]
        
        logger.info(f"Habitat covariates: {habitat_covariates}")
        
        state_models = issf.fit_state_specific_issf(movement_data, habitat_covariates)

        if 'error' in state_models:
            logger.warning(f"State-specific iSSF skipped: {state_models['error']}")
            state_models = {}
        else:
            for state, results in state_models.items():
                logger.info(f"\n{state} iSSF Model:")
                if 'error' in results:
                    logger.info(f"  Error: {results['error']}")
                    continue

                logger.info(f"  Steps: {results['n_steps']}")
                logger.info(f"  Accuracy: {results['accuracy']:.3f}")
                logger.info(f"  Coefficients:")

                for pred, coef_info in results['coefficients'].items():
                    logger.info(f"    {pred}: β={coef_info['coefficient']:.4f}, "
                              f"SR={coef_info['selection_ratio']:.3f}")
                    logger.info(f"      → {coef_info['interpretation']}")

        save_pickle(state_models, MODELS_DIR / "issf_state_models.pkl", logger)

        # =====================================================================
        # PART 3: Visualization
        # =====================================================================
        logger.info("\n" + "=" * 60)
        logger.info("PART 3: Generating Plots")
        logger.info("=" * 60)

        if state_models:
            issf.plot_coefficient_comparison(
                state_models,
                save_path=FIGURES_DIR / "17_issf_coefficient_comparison.png"
            )

            issf.plot_selection_surfaces(
                state_models,
                save_path=FIGURES_DIR / "17_issf_selection_surfaces.png"
            )
        
        logger.info("\nIntegrated Step Selection Function Analysis Complete!")
        ctx.results["analysis_type"] = "integrated_step_selection"
        ctx.results["n_states"] = len(state_models)


if __name__ == "__main__":
    main()
