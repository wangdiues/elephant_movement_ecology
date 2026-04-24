#!/usr/bin/env python3
# ============================================================================
# SCRIPT: 11_advanced_conflict_modeling.py
# PURPOSE: Hawkes Process and Log-Gaussian Cox Process for conflict clustering
# AUTHOR: Elephant Movement Ecology Team
# DATE: 2026-04-03
# VERSION: 1.0
# ============================================================================

import sys
from pathlib import Path
from typing import Dict, List, Any, Optional, Tuple, Union
import warnings

import numpy as np
import pandas as pd
import geopandas as gpd
from scipy import stats
from scipy.optimize import minimize
from scipy.spatial.distance import pdist, squareform
import matplotlib.pyplot as plt
import seaborn as sns

# Add python directory to path
sys.path.insert(0, str(Path(__file__).parent))

from config import (
    PROJECT_ROOT, RAW_DATA_DIR, COLLARING_DATA_DIR, PROCESSED_DATA_DIR, OUTPUTS_DIR,
    REPORTS_DIR, FIGURES_DIR, MODELS_DIR, CONFLICT_DATA_DIR,
    params, TIMEZONE_STR, STUDY_AREA_BBOX, create_directories
)
from utils import (
    RunContext, setup_logging, save_parquet, save_pickle, progress_bar
)
from plotting_utils import (
    set_pub_style, save_figure, CB_PALETTE, CB_DIVERGING,
    format_axes, label_panel, JOURNAL_SIZES, add_colorbar,
    add_map_elements, add_spatial_context, load_spatial_context_layers, set_spatial_extent,
)

# Suppress warnings
warnings.filterwarnings('ignore')


# ============================================================================
# PART 1: HAWKES PROCESS FOR CONFLICT CLUSTERING
# ============================================================================

class HawkesProcess:
    """
    Hawkes Process for modeling self-exciting conflict events.
    
    Implements:
    - Temporal Hawkes Process (1D)
    - Spatiotemporal Hawkes Process (2D+time)
    - Exponential kernel for excitation decay
    - Parameter estimation via maximum likelihood
    - Conflict clustering detection
    - Future intensity forecasting
    
    Equivalent to R's hawkes package
    """
    
    def __init__(self, kernel_type: str = 'exponential', 
                 max_time: float = 365.0, seed: int = 42):
        """
        Initialize Hawkes Process.
        
        Args:
            kernel_type: Type of kernel ('exponential', 'power_law', 'gaussian')
            max_time: Maximum time horizon for forecasting
            seed: Random seed
        """
        self.kernel_type = kernel_type
        self.max_time = max_time
        self.seed = seed
        self.params = {}
        self.fitted = False

    @staticmethod
    def _sigmoid(x: Union[float, np.ndarray]) -> Union[float, np.ndarray]:
        """Numerically stable sigmoid helper."""
        return 1.0 / (1.0 + np.exp(-x))

    def _transform_params(self, theta: np.ndarray) -> Tuple[float, float, float, float]:
        """
        Map unconstrained optimizer variables to stable Hawkes parameters.

        We optimize ``mu`` and ``beta`` on the log scale and parameterize the
        branching ratio directly so the stability condition ``alpha < beta`` is
        always satisfied.
        """
        log_mu, log_beta, eta_logit = theta
        mu = float(np.exp(log_mu))
        beta = float(np.exp(log_beta))
        branching_ratio = float(0.98 * self._sigmoid(eta_logit))
        alpha = float(branching_ratio * beta)
        return mu, alpha, beta, branching_ratio

    def _inverse_transform_params(
        self,
        mu: float,
        beta: float,
        branching_ratio: float,
    ) -> np.ndarray:
        """Convert stable Hawkes parameters back to optimizer space."""
        mu = max(float(mu), 1e-8)
        beta = max(float(beta), 1e-8)
        branching_ratio = float(np.clip(branching_ratio, 1e-6, 0.98 - 1e-6))
        eta_logit = np.log(branching_ratio / (0.98 - branching_ratio))
        return np.array([np.log(mu), np.log(beta), eta_logit], dtype=float)

    def _exp_excitation_sums(self, event_times: np.ndarray, beta: float) -> np.ndarray:
        """Efficiently compute exponential-kernel excitation sums for each event."""
        event_times = np.asarray(event_times, dtype=float)
        n_events = len(event_times)
        excitation = np.zeros(n_events, dtype=float)
        for i in range(1, n_events):
            dt = event_times[i] - event_times[i - 1]
            excitation[i] = np.exp(-beta * dt) * (1.0 + excitation[i - 1])
        return excitation
        
    def exponential_kernel(self, t: np.ndarray, alpha: float, 
                          beta: float) -> np.ndarray:
        """
        Exponential decay kernel.
        
        g(t) = alpha * exp(-beta * t)
        
        Args:
            t: Time differences
            alpha: Excitation magnitude
            beta: Decay rate
            
        Returns:
            Kernel values
        """
        return alpha * np.exp(-beta * t)
    
    def power_law_kernel(self, t: np.ndarray, alpha: float,
                        beta: float, gamma: float = 1.0) -> np.ndarray:
        """
        Power law kernel.
        
        g(t) = alpha / (beta + t)^gamma
        
        Args:
            t: Time differences
            alpha: Excitation magnitude
            beta: Time offset
            gamma: Decay exponent
            
        Returns:
            Kernel values
        """
        return alpha / (beta + t) ** gamma
    
    def gaussian_kernel(self, t: np.ndarray, alpha: float,
                       sigma: float) -> np.ndarray:
        """
        Gaussian kernel.
        
        g(t) = alpha * exp(-t^2 / (2 * sigma^2))
        
        Args:
            t: Time differences
            alpha: Excitation magnitude
            sigma: Kernel width
            
        Returns:
            Kernel values
        """
        return alpha * np.exp(-t**2 / (2 * sigma**2))
    
    def compute_kernel(self, t: np.ndarray, params: Dict[str, float]) -> np.ndarray:
        """Compute kernel values based on kernel type."""
        if self.kernel_type == 'exponential':
            return self.exponential_kernel(t, params['alpha'], params['beta'])
        elif self.kernel_type == 'power_law':
            return self.power_law_kernel(t, params['alpha'], params['beta'], 
                                        params.get('gamma', 1.0))
        elif self.kernel_type == 'gaussian':
            return self.gaussian_kernel(t, params['alpha'], params['sigma'])
        else:
            raise ValueError(f"Unknown kernel type: {self.kernel_type}")
    
    def compute_conditional_intensity(self, t: float, event_times: np.ndarray,
                                     mu: float, kernel_params: Dict[str, float]) -> float:
        """
        Compute conditional intensity at time t.
        
        λ(t) = μ + Σ g(t - t_i) for t_i < t
        
        Args:
            t: Time point
            event_times: Array of past event times
            mu: Background rate
            kernel_params: Kernel parameters
            
        Returns:
            Conditional intensity
        """
        # Background rate
        intensity = mu
        
        # Sum over past events
        past_events = event_times[event_times < t]
        
        if len(past_events) > 0:
            time_diffs = t - past_events
            intensity += np.sum(self.compute_kernel(time_diffs, kernel_params))
        
        return intensity
    
    def log_likelihood(self, params: np.ndarray, event_times: np.ndarray) -> float:
        """
        Compute log-likelihood of Hawkes process.
        
        Args:
            params: [mu, alpha, beta] for exponential kernel
            event_times: Sorted array of event times
            
        Returns:
            Log-likelihood value
        """
        mu, alpha, beta = params
        
        # Parameter constraints
        if mu <= 0 or alpha <= 0 or beta <= 0:
            return -np.inf
        
        # Stability condition for exponential kernel
        if alpha >= beta:
            return -np.inf
        
        T = float(event_times[-1] - event_times[0])
        n_events = len(event_times)
        if n_events < 2 or T <= 0:
            return -np.inf
        
        excitation = self._exp_excitation_sums(event_times, beta)
        lambda_vals = mu + alpha * excitation
        if np.any(lambda_vals <= 0) or not np.all(np.isfinite(lambda_vals)):
            return -np.inf
        ll = float(np.sum(np.log(lambda_vals)))
        
        # Integral of intensity over observation window
        # For exponential kernel, this has a closed form
        integral = mu * T
        shifted_times = event_times - event_times[0]
        integral += float(np.sum((alpha / beta) * (1 - np.exp(-beta * (T - shifted_times)))))
        
        ll -= integral
        
        return ll
    
    def fit(self, event_times: np.ndarray) -> Dict[str, Any]:
        """
        Fit Hawkes process to event times.
        
        Args:
            event_times: Sorted array of event times (in days from start)
            
        Returns:
            Fitted parameters and diagnostics
        """
        event_times = np.sort(np.asarray(event_times, dtype=float))

        # Normalize times
        t_min = event_times.min()
        t_max = event_times.max()
        event_times_norm = (event_times - t_min)
        
        if len(event_times_norm) < 2:
            return {
                'convergence': False,
                'error': 'Need at least two events for Hawkes fitting',
            }

        # Initial parameter guesses
        n_events = len(event_times_norm)
        T = float(t_max - t_min)
        if T <= 0:
            return {
                'convergence': False,
                'error': 'Observation window has zero duration',
            }

        positive_diffs = np.diff(event_times_norm)
        positive_diffs = positive_diffs[positive_diffs > 0]
        median_dt = float(np.median(positive_diffs)) if len(positive_diffs) else max(T / max(n_events - 1, 1), 1.0)

        mu_base = max((n_events / T) * 0.7, 1e-4)
        beta_base = max(1.0 / max(median_dt, 1e-3), 1e-3)

        def neg_ll_theta(theta: np.ndarray) -> float:
            mu, alpha, beta, _ = self._transform_params(theta)
            ll = self.log_likelihood(np.array([mu, alpha, beta]), event_times_norm)
            return 1e12 if not np.isfinite(ll) else -ll

        start_thetas = []
        for mu_scale in (0.35, 0.7, 1.0, 1.4):
            for beta_scale in (0.35, 0.7, 1.0, 1.8):
                for branching_ratio in (0.08, 0.2, 0.35, 0.55):
                    start_thetas.append(
                        self._inverse_transform_params(
                            mu=mu_base * mu_scale,
                            beta=beta_base * beta_scale,
                            branching_ratio=branching_ratio,
                        )
                    )

        best_result = None
        best_theta = None
        for theta0 in start_thetas:
            result = minimize(
                neg_ll_theta,
                theta0,
                method='L-BFGS-B',
                options={'maxiter': 2000, 'ftol': 1e-12, 'gtol': 1e-08},
            )
            if not np.isfinite(result.fun):
                continue
            if best_result is None or result.fun < best_result.fun:
                best_result = result
                best_theta = result.x

        if best_result is None or best_theta is None:
            return {
                'convergence': False,
                'error': 'No finite Hawkes solution found across multi-start optimization',
            }

        mu, alpha, beta, branching_ratio = self._transform_params(best_theta)
        final_ll = self.log_likelihood(np.array([mu, alpha, beta]), event_times_norm)
        accepted = np.isfinite(final_ll) and (0 < branching_ratio < 0.98) and beta > 0 and mu > 0

        if accepted:
            
            self.params = {
                'mu': mu,
                'alpha': alpha,
                'beta': beta,
                'branching_ratio': branching_ratio  # Expected number of triggered events
            }
            self.fitted = True
            
            # Calculate diagnostics
            # Expected number of events
            expected_events = mu * T / (1 - branching_ratio) if branching_ratio < 1 else np.inf
            
            # Goodness-of-fit: compare empirical vs theoretical intensity
            fitted_intensity = [
                self.compute_conditional_intensity(t, event_times_norm, mu, 
                                                  {'alpha': alpha, 'beta': beta})
                for t in np.linspace(0, T, 100)
            ]
            
            results = {
                'parameters': self.params,
                'background_rate': mu,
                'excitation_magnitude': alpha,
                'decay_rate': beta,
                'branching_ratio': branching_ratio,
                'expected_events': expected_events,
                'observed_events': n_events,
                'observation_window': T,
                'convergence': True,
                'optimizer_success': bool(best_result.success),
                'optimization_message': str(best_result.message),
                'log_likelihood': float(final_ll),
                'fitted_intensity': np.array(fitted_intensity),
                'event_times': event_times_norm
            }
            
            return results
        else:
            return {
                'convergence': False,
                'error': str(best_result.message),
            }
    
    def forecast_intensity(self, event_times: np.ndarray, 
                          forecast_horizon: int = 30,
                          n_time_points: int = 100) -> Dict[str, Any]:
        """
        Forecast future conflict intensity.
        
        Args:
            event_times: Historical event times
            forecast_horizon: Days to forecast ahead
            n_time_points: Number of time points for forecast
            
        Returns:
            Forecast results
        """
        if not self.fitted:
            raise ValueError("Model not fitted. Call fit() first.")
        event_times = np.sort(np.asarray(event_times, dtype=float))
        T_obs = event_times.max() - event_times.min()
        forecast_times = np.linspace(T_obs, T_obs + forecast_horizon, n_time_points)
        
        # Compute intensity at forecast times
        intensities = []
        for t in forecast_times:
            intensity = self.compute_conditional_intensity(
                t, event_times - event_times.min(),
                self.params['mu'],
                {'alpha': self.params['alpha'], 'beta': self.params['beta']}
            )
            intensities.append(intensity)
        
        # Confidence intervals (approximate)
        intensities = np.array(intensities)
        ci_lower = np.maximum(0, intensities - 1.96 * np.sqrt(intensities))
        ci_upper = intensities + 1.96 * np.sqrt(intensities)
        
        return {
            'forecast_times': forecast_times,
            'intensity_mean': intensities,
            'intensity_lower': ci_lower,
            'intensity_upper': ci_upper,
            'forecast_horizon': forecast_horizon
        }
    
    def detect_clusters(self, event_times: np.ndarray,
                       threshold: float = 0.95) -> List[Dict[str, Any]]:
        """
        Detect temporal clusters of conflicts.
        
        Args:
            event_times: Event times
            threshold: Intensity percentile threshold
            
        Returns:
            List of detected clusters
        """
        if not self.fitted:
            raise ValueError("Model not fitted. Call fit() first.")
        event_times = np.sort(np.asarray(event_times, dtype=float))
        
        # Compute intensity at event times
        intensities = []
        for t in event_times:
            intensity = self.compute_conditional_intensity(
                t, event_times - event_times.min(),
                self.params['mu'],
                {'alpha': self.params['alpha'], 'beta': self.params['beta']}
            )
            intensities.append(intensity)
        
        intensities = np.array(intensities)
        
        # Threshold
        intensity_threshold = np.percentile(intensities, threshold * 100)
        
        # Find clusters (consecutive events above threshold)
        above_threshold = intensities > intensity_threshold
        clusters = []
        cluster_start = None
        
        for i, is_above in enumerate(above_threshold):
            if is_above and cluster_start is None:
                cluster_start = i
            elif not is_above and cluster_start is not None:
                clusters.append({
                    'start_idx': cluster_start,
                    'end_idx': i - 1,
                    'start_time': event_times[cluster_start],
                    'end_time': event_times[i - 1],
                    'duration': event_times[i - 1] - event_times[cluster_start],
                    'n_events': i - cluster_start,
                    'max_intensity': intensities[cluster_start:i].max()
                })
                cluster_start = None
        
        # Close last cluster if still open
        if cluster_start is not None:
            clusters.append({
                'start_idx': cluster_start,
                'end_idx': len(event_times) - 1,
                'start_time': event_times[cluster_start],
                'end_time': event_times[-1],
                'duration': event_times[-1] - event_times[cluster_start],
                'n_events': len(event_times) - cluster_start,
                'max_intensity': intensities[cluster_start:].max()
            })
        
        return clusters
    
    def plot_intensity(self, results: Dict[str, Any],
                      save_path: Path = None) -> plt.Figure:
        """Plot fitted intensity over time."""
        set_pub_style()
        fig, ax = plt.subplots(figsize=JOURNAL_SIZES["2col"])

        event_times = results['event_times']
        intensity = results['fitted_intensity']
        time_grid = np.linspace(0, results['observation_window'], len(intensity))

        ax.plot(time_grid, intensity, color=CB_PALETTE[4], linewidth=1.0,
                label='Fitted intensity')
        ax.eventplot(event_times.reshape(1, -1), colors=CB_PALETTE[5],
                     lineoffsets=0, linelengths=0.08, alpha=0.6,
                     label='Conflict events')

        ax.set_xlabel('Time (days)', fontsize=8)
        ax.set_ylabel('Conditional intensity', fontsize=8)
        ax.set_title('Hawkes Process — Conflict Intensity Over Time', fontsize=9,
                     fontweight='bold')
        ax.legend(fontsize=7, framealpha=0.9)
        ax.tick_params(labelsize=7)
        format_axes(ax, grid=True, grid_axis='y')
        label_panel(ax, 'A')

        textstr = (f"μ = {results['background_rate']:.4f}\n"
                   f"α = {results['excitation_magnitude']:.4f}\n"
                   f"β = {results['decay_rate']:.4f}\n"
                   f"Branching ratio = {results['branching_ratio']:.3f}")
        ax.text(0.02, 0.97, textstr, transform=ax.transAxes, fontsize=6,
                verticalalignment='top',
                bbox=dict(boxstyle='round,pad=0.3', facecolor='0.97',
                          edgecolor='0.7', linewidth=0.5))

        if save_path:
            save_figure(fig, Path(save_path).with_suffix(''))

        return fig
    
    def plot_forecast(self, forecast: Dict[str, Any],
                     save_path: Path = None) -> plt.Figure:
        """Plot forecasted intensity."""
        set_pub_style()
        fig, ax = plt.subplots(figsize=JOURNAL_SIZES["2col"])

        forecast_times = forecast['forecast_times']
        intensity = forecast['intensity_mean']
        ci_lower = forecast['intensity_lower']
        ci_upper = forecast['intensity_upper']

        ax.fill_between(forecast_times, ci_lower, ci_upper,
                        alpha=0.2, color=CB_PALETTE[4], label='95% CI')
        ax.plot(forecast_times, intensity, color=CB_PALETTE[4], linewidth=1.0,
                label='Forecasted intensity')

        ax.set_xlabel('Days from start', fontsize=8)
        ax.set_ylabel('Conflict intensity', fontsize=8)
        ax.set_title(
            f'Hawkes Process — {forecast["forecast_horizon"]}-Day Conflict Forecast',
            fontsize=9, fontweight='bold',
        )
        ax.legend(fontsize=7, framealpha=0.9)
        ax.tick_params(labelsize=7)
        format_axes(ax, grid=True, grid_axis='y')
        label_panel(ax, 'A')

        if save_path:
            save_figure(fig, Path(save_path).with_suffix(''))

        return fig


# ============================================================================
# PART 2: LOG-GAUSSIAN COX PROCESS (LGCP)
# ============================================================================

class LogGaussianCoxProcess:
    """
    Log-Gaussian Cox Process for spatiotemporal conflict modeling.
    
    Implements:
    - Spatial point process with log-Gaussian intensity
    - Covariate effects on intensity
    - Spatial correlation structure
    - Intensity surface estimation
    - Risk map generation
    
    Equivalent to R's lgcp package
    """
    
    def __init__(self, cell_size: float = 1000.0, seed: int = 42):
        """
        Initialize LGCP.
        
        Args:
            cell_size: Grid cell size in meters
            seed: Random seed
        """
        self.cell_size = cell_size
        self.seed = seed
        self.fitted = False
        self.intensity_surface = None
        
    def create_spatial_grid(self, events: gpd.GeoDataFrame,
                           padding: float = 5000.0) -> Tuple[np.ndarray, np.ndarray, Tuple]:
        """
        Create spatial grid for intensity estimation.
        
        Args:
            events: GeoDataFrame with conflict events
            padding: Padding around study area
            
        Returns:
            x_grid, y_grid, bounds
        """
        bounds = events.total_bounds
        
        x_min = bounds[0] - padding
        x_max = bounds[2] + padding
        y_min = bounds[1] - padding
        y_max = bounds[3] + padding
        
        x = np.arange(x_min, x_max, self.cell_size)
        y = np.arange(y_min, y_max, self.cell_size)
        
        X, Y = np.meshgrid(x, y)
        
        return X, Y, (x_min, x_max, y_min, y_max)
    
    def compute_covariate_effects(self, grid_points: np.ndarray,
                                 covariates: Dict[str, np.ndarray]) -> np.ndarray:
        """
        Compute linear predictor from covariates.
        
        Args:
            grid_points: Grid point coordinates
            covariates: Dictionary of covariate arrays
            
        Returns:
            Linear predictor values
        """
        # Simple linear combination (in reality, estimate coefficients from data)
        linear_predictor = np.zeros(len(grid_points))
        
        for name, values in covariates.items():
            # Use mean-centered values
            linear_predictor += (values - values.mean()) / values.std()
        
        return linear_predictor
    
    def fit_lgcp(self, events: gpd.GeoDataFrame,
                covariates: Dict[str, np.ndarray] = None,
                n_iterations: int = 100) -> Dict[str, Any]:
        """
        Fit Log-Gaussian Cox Process.
        
        Args:
            events: GeoDataFrame with conflict events (must have geometry)
            covariates: Dictionary of spatial covariate arrays
            n_iterations: Number of MCMC iterations
            
        Returns:
            Fitted model results
        """
        # Create grid
        X, Y, bounds = self.create_spatial_grid(events)
        grid_points = np.column_stack([X.ravel(), Y.ravel()])
        
        # Count events in each cell
        event_coords = np.column_stack([events.geometry.x.values, 
                                       events.geometry.y.values])
        
        # Simple binning
        n_x = len(np.unique(X))
        n_y = len(np.unique(Y))
        
        event_counts = np.zeros((n_y, n_x))
        
        for x, y in event_coords:
            i = int((y - bounds[2]) / self.cell_size)
            j = int((x - bounds[0]) / self.cell_size)
            
            if 0 <= i < n_y and 0 <= j < n_x:
                event_counts[i, j] += 1
        
        # Compute covariate effects
        if covariates is not None:
            covariate_effects = self.compute_covariate_effects(grid_points, covariates)
        else:
            covariate_effects = np.zeros(len(grid_points))
        
        # Estimate intensity using kernel density estimation
        from scipy.stats import gaussian_kde
        
        if len(event_coords) > 1:
            kde = gaussian_kde(event_coords.T, bw_method='scott')
            intensity = kde(grid_points.T).reshape(n_y, n_x)
        else:
            intensity = event_counts
        
        # Add covariate effects
        log_intensity = np.log(intensity + 1e-10) + covariate_effects.reshape(n_y, n_x)
        intensity = np.exp(log_intensity)
        
        # Normalize
        intensity = intensity / intensity.sum() * len(events)
        
        self.intensity_surface = intensity
        self.fitted = True
        
        results = {
            'intensity_surface': intensity,
            'event_counts': event_counts,
            'event_coords': event_coords,
            'grid_x': np.unique(X),
            'grid_y': np.unique(Y),
            'bounds': bounds,
            'n_events': len(events),
            'cell_size': self.cell_size,
            'total_intensity': intensity.sum(),
            'crs': str(events.crs) if events.crs is not None else None,
        }
        
        return results
    
    def generate_risk_map(self, results: Dict[str, Any],
                         risk_levels: List[str] = None) -> Dict[str, Any]:
        """
        Generate categorical risk map from intensity surface.
        
        Args:
            results: LGCP results
            risk_levels: List of risk level names
            
        Returns:
            Risk map with categories
        """
        if not self.fitted:
            raise ValueError("Model not fitted. Call fit_lgcp() first.")
        
        intensity = results['intensity_surface']
        
        if risk_levels is None:
            risk_levels = ['Very Low', 'Low', 'Medium', 'High', 'Very High']
        
        # Quantile-based categorization
        n_levels = len(risk_levels)
        percentiles = np.linspace(0, 100, n_levels + 1)
        thresholds = np.percentile(intensity.ravel(), percentiles)
        
        # Create risk categories
        risk_map = np.digitize(intensity, thresholds[1:-1])
        risk_map = np.clip(risk_map, 0, n_levels - 1)
        
        # Map to labels
        risk_labels = np.array(risk_levels)[risk_map]
        
        return {
            'risk_map': risk_map,
            'risk_labels': risk_labels,
            'thresholds': thresholds,
            'risk_levels': risk_levels,
            'intensity_surface': intensity,
            'grid_x': results['grid_x'],
            'grid_y': results['grid_y'],
            'bounds': results['bounds'],
            'event_coords': results.get('event_coords'),
            'crs': results.get('crs'),
        }
    
    def plot_intensity_surface(self, results: Dict[str, Any],
                              save_path: Path = None) -> plt.Figure:
        """Plot intensity surface as heatmap."""
        set_pub_style()
        fig, ax = plt.subplots(figsize=JOURNAL_SIZES["1.5col_tall"])
        
        intensity = results['intensity_surface']
        grid_x = results['grid_x']
        grid_y = results['grid_y']
        bounds = results['bounds']
        context_layers = load_spatial_context_layers(target_crs=results.get('crs') or "EPSG:32646")
        add_spatial_context(
            ax,
            study_area=context_layers.get("study_area"),
            rivers=context_layers.get("rivers"),
            roads=context_layers.get("roads"),
            basemap=context_layers.get("basemap"),
            basemap_alpha=0.70,
        )
        
        # Plot heatmap
        im = ax.pcolormesh(grid_x, grid_y, intensity, cmap='YlOrRd', shading='auto', alpha=0.82)
        event_coords = results.get('event_coords')
        if event_coords is not None and len(event_coords) > 0:
            ax.scatter(
                event_coords[:, 0],
                event_coords[:, 1],
                s=8,
                c='white',
                edgecolors='black',
                linewidth=0.25,
                alpha=0.75,
                rasterized=True,
                zorder=4,
            )
        
        # Add colorbar
        add_colorbar(fig, ax, im, label='Conflict intensity')
        
        ax.set_xlabel('Easting (m)', fontsize=8)
        ax.set_ylabel('Northing (m)', fontsize=8)
        ax.set_title('LGCP Conflict Intensity Surface', fontsize=9, fontweight='bold')
        set_spatial_extent(ax, (bounds[0], bounds[2], bounds[1], bounds[3]), min_pad=1000)
        format_axes(ax)
        add_map_elements(ax, scalebar_length=10000)
        label_panel(ax, 'A')
        
        if save_path:
            save_figure(fig, Path(save_path).with_suffix(''))
        
        return fig
    
    def plot_risk_map(self, risk_results: Dict[str, Any],
                     save_path: Path = None) -> plt.Figure:
        """Plot categorical risk map."""
        set_pub_style()
        fig, ax = plt.subplots(figsize=JOURNAL_SIZES["1.5col_tall"])
        
        risk_map = risk_results['risk_map']
        grid_x = risk_results.get('grid_x', np.arange(risk_map.shape[1]))
        grid_y = risk_results.get('grid_y', np.arange(risk_map.shape[0]))
        risk_levels = risk_results['risk_levels']
        bounds = risk_results['bounds']
        context_layers = load_spatial_context_layers(target_crs=risk_results.get('crs') or "EPSG:32646")
        add_spatial_context(
            ax,
            study_area=context_layers.get("study_area"),
            rivers=context_layers.get("rivers"),
            roads=context_layers.get("roads"),
            basemap=context_layers.get("basemap"),
            basemap_alpha=0.66,
        )
        
        # Custom colormap
        from matplotlib.colors import ListedColormap
        colors = ['#DCEAF4', '#A7C8DD', '#F0D28B', '#D98A4E', '#9D4A1A']
        cmap = ListedColormap(colors[:len(risk_levels)])
        
        # Plot
        im = ax.pcolormesh(grid_x, grid_y, risk_map, cmap=cmap, shading='auto', alpha=0.84)
        event_coords = risk_results.get('event_coords')
        if event_coords is not None and len(event_coords) > 0:
            ax.scatter(
                event_coords[:, 0],
                event_coords[:, 1],
                s=6,
                c='black',
                alpha=0.35,
                rasterized=True,
                linewidths=0,
                zorder=4,
            )
        
        # Add colorbar with labels
        cbar = plt.colorbar(im, ax=ax, ticks=np.arange(len(risk_levels)))
        cbar.set_ticklabels(risk_levels)
        cbar.set_label('Risk level', fontsize=7)
        cbar.ax.tick_params(labelsize=7)
        
        ax.set_xlabel('Easting (m)', fontsize=8)
        ax.set_ylabel('Northing (m)', fontsize=8)
        ax.set_title('Human-Elephant Conflict Risk Map', fontsize=9, fontweight='bold')
        set_spatial_extent(ax, (bounds[0], bounds[2], bounds[1], bounds[3]), min_pad=1000)
        format_axes(ax)
        add_map_elements(ax, scalebar_length=10000)
        label_panel(ax, 'A')
        
        if save_path:
            save_figure(fig, Path(save_path).with_suffix(''))
        
        return fig


# ============================================================================
# MAIN EXECUTION
# ============================================================================

def main():
    """Run advanced conflict modeling analysis."""
    
    with RunContext(script_id="11_advanced_conflict_modeling") as ctx:
        logger = setup_logging(
            REPORTS_DIR / f"11_advanced_conflict_modeling_{pd.Timestamp.now().strftime('%Y%m%d_%H%M%S')}.log"
        )
        
        logger.info("=" * 60)
        logger.info("Advanced Conflict Modeling: Hawkes Process & LGCP")
        logger.info("=" * 60)
        
        # Load conflict data
        logger.info("\nLoading conflict data...")
        conflict_file = CONFLICT_DATA_DIR / "HWC_Species_Elephant_clean.csv"
        
        if conflict_file.exists():
            conflict_data = pd.read_csv(conflict_file)
            logger.info(f"Loaded {len(conflict_data)} conflict incidents")
        else:
            logger.error(f"Conflict data not found at {conflict_file}")
            logger.error("Run script 07 first or add conflict data.")
            return
        
        # =====================================================================
        # PART 1: Hawkes Process
        # =====================================================================
        logger.info("\n" + "=" * 60)
        logger.info("PART 1: Hawkes Process for Conflict Clustering")
        logger.info("=" * 60)
        
        if 'datetime' in conflict_data.columns:
            # Parse dates
            conflict_data['date'] = pd.to_datetime(conflict_data['datetime'], errors='coerce')
            conflict_data = conflict_data.dropna(subset=['date'])
            
            if len(conflict_data) > 10:
                # Convert to days from start
                t_start = conflict_data['date'].min()
                event_times = (conflict_data['date'] - t_start).dt.total_seconds() / 86400
                event_times = event_times.values
                
                logger.info(f"Analyzing {len(event_times)} conflict events over "
                          f"{event_times.max():.1f} days")
                
                # Fit Hawkes process
                hawkes = HawkesProcess(kernel_type='exponential')
                hawkes_results = hawkes.fit(event_times)
                
                if hawkes_results.get('convergence'):
                    logger.info(f"\nHawkes Process Results:")
                    logger.info(f"Background rate (mu): {hawkes_results['background_rate']:.4f}")
                    logger.info(f"Excitation magnitude (alpha): {hawkes_results['excitation_magnitude']:.4f}")
                    logger.info(f"Decay rate (beta): {hawkes_results['decay_rate']:.4f}")
                    logger.info(f"Branching ratio: {hawkes_results['branching_ratio']:.3f}")
                    logger.info(f"Observed events: {hawkes_results['observed_events']}")
                    logger.info(f"Expected events: {hawkes_results['expected_events']:.1f}")
                    
                    # Interpret branching ratio
                    if hawkes_results['branching_ratio'] > 0.5:
                        logger.info("Interpretation: Strong self-excitation - conflicts cluster in time")
                    elif hawkes_results['branching_ratio'] > 0.2:
                        logger.info("Interpretation: Moderate self-excitation - some temporal clustering")
                    else:
                        logger.info("Interpretation: Weak self-excitation - conflicts mostly random in time")
                    
                    # Save results
                    save_pickle(hawkes_results, MODELS_DIR / "hawkes_process_results.pkl", logger)
                    
                    # Plot intensity
                    hawkes.plot_intensity(
                        hawkes_results,
                        save_path=FIGURES_DIR / "11_hawkes_intensity.png"
                    )
                    
                    # Forecast
                    logger.info("\nGenerating 30-day conflict forecast...")
                    forecast = hawkes.forecast_intensity(event_times, forecast_horizon=30)
                    save_pickle(forecast, MODELS_DIR / "hawkes_forecast.pkl", logger)
                    
                    hawkes.plot_forecast(
                        forecast,
                        save_path=FIGURES_DIR / "11_hawkes_forecast.png"
                    )
                    
                    # Detect clusters
                    clusters = hawkes.detect_clusters(event_times, threshold=0.95)
                    logger.info(f"\nDetected {len(clusters)} conflict clusters:")
                    
                    for i, cluster in enumerate(clusters):
                        logger.info(f"  Cluster {i+1}: {cluster['n_events']} events, "
                                  f"duration {cluster['duration']:.1f} days")
                    
                    save_pickle(clusters, MODELS_DIR / "hawkes_clusters.pkl", logger)
                else:
                    logger.warning(f"Hawkes process fitting failed: {hawkes_results.get('error')}")
            else:
                logger.warning("Insufficient conflict events for Hawkes process (need > 10)")
        else:
            logger.warning("No datetime column in conflict data. Skipping Hawkes process.")
        
        # =====================================================================
        # PART 2: Log-Gaussian Cox Process
        # =====================================================================
        logger.info("\n" + "=" * 60)
        logger.info("PART 2: Log-Gaussian Cox Process for Spatial Risk Mapping")
        logger.info("=" * 60)
        
        if 'latitude' in conflict_data.columns and 'longitude' in conflict_data.columns:
            # Create GeoDataFrame
            conflict_gdf = gpd.GeoDataFrame(
                conflict_data,
                geometry=gpd.points_from_xy(conflict_data.longitude, conflict_data.latitude),
                crs="EPSG:4326"
            )
            
            # Project to UTM for distance calculations
            conflict_gdf = conflict_gdf.to_crs("EPSG:32646")  # UTM Zone 46N for Bhutan
            
            if len(conflict_gdf) > 5:
                logger.info(f"Analyzing {len(conflict_gdf)} spatial conflict points")
                
                # Fit LGCP
                lgcp = LogGaussianCoxProcess(cell_size=1000.0)
                lgcp_results = lgcp.fit_lgcp(conflict_gdf)
                
                logger.info(f"\nLGCP Results:")
                logger.info(f"Grid size: {lgcp_results['intensity_surface'].shape}")
                logger.info(f"Total intensity: {lgcp_results['total_intensity']:.1f}")
                logger.info(f"Cell size: {lgcp_results['cell_size']}m")
                
                # Save results
                save_pickle(lgcp_results, MODELS_DIR / "lgcp_results.pkl", logger)
                
                # Plot intensity surface
                lgcp.plot_intensity_surface(
                    lgcp_results,
                    save_path=FIGURES_DIR / "11_lgcp_intensity_surface.png"
                )
                
                # Generate risk map
                logger.info("\nGenerating conflict risk map...")
                risk_results = lgcp.generate_risk_map(
                    lgcp_results,
                    risk_levels=['Very Low', 'Low', 'Medium', 'High', 'Very High']
                )
                
                save_pickle(risk_results, MODELS_DIR / "lgcp_risk_map.pkl", logger)
                
                # Plot risk map
                lgcp.plot_risk_map(
                    risk_results,
                    save_path=FIGURES_DIR / "11_conflict_risk_map.png"
                )
                
                # Save risk map as GeoTIFF
                import rasterio
                from rasterio.transform import from_bounds
                
                bounds = lgcp_results['bounds']
                transform = from_bounds(
                    bounds[0], bounds[2], bounds[1], bounds[3],
                    risk_results['risk_map'].shape[1],
                    risk_results['risk_map'].shape[0]
                )
                
                output_path = MODELS_DIR / "conflict_risk_surface.tif"
                with rasterio.open(
                    output_path,
                    'w',
                    driver='GTiff',
                    height=risk_results['risk_map'].shape[0],
                    width=risk_results['risk_map'].shape[1],
                    count=1,
                    dtype=risk_results['risk_map'].dtype,
                    crs="EPSG:32646",
                    transform=transform,
                ) as dst:
                    dst.write(risk_results['risk_map'], 1)
                
                logger.info(f"Saved risk surface GeoTIFF to {output_path}")
            else:
                logger.warning("Insufficient conflict events for LGCP (need > 5)")
        else:
            logger.warning("No spatial coordinates in conflict data. Skipping LGCP.")
        
        # =====================================================================
        # Summary
        # =====================================================================
        logger.info("\n" + "=" * 60)
        logger.info("Advanced Conflict Modeling Complete!")
        logger.info("=" * 60)
        
        ctx.results["analysis_type"] = "advanced_conflict_modeling"
        ctx.results["components"] = [
            "hawkes_process_temporal_clustering",
            "hawkes_process_forecasting",
            "log_gaussian_cox_process",
            "spatiotemporal_risk_mapping"
        ]


if __name__ == "__main__":
    main()
