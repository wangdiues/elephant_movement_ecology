#!/usr/bin/env python3
# ============================================================================
# SCRIPT: 14_climate_adaptation.py
# PURPOSE: Climate scenario modeling for elephant conservation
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
# CLIMATE ADAPTATION SCENARIOS
# ============================================================================

class ClimateScenarioModeler:
    """
    Model climate change impacts on elephant habitat and movement.
    
    Implements:
    - Climate scenario generation (RCP 4.5, RCP 8.5)
    - Habitat suitability under climate change
    - Corridor vulnerability assessment
    - Adaptation strategy recommendations
    """
    
    def __init__(self, baseline_period: Tuple[int, int] = (2020, 2030),
                 future_period: Tuple[int, int] = (2050, 2060), seed: int = 42):
        self.baseline_period = baseline_period
        self.future_period = future_period
        self.seed = seed
        
    def generate_climate_scenarios(self, baseline_climate: Dict[str, float]) -> Dict[str, Dict[str, float]]:
        """
        Generate future climate scenarios based on IPCC projections.
        
        Args:
            baseline_climate: Baseline climate variables
            
        Returns:
            Dictionary of scenario -> climate variables
        """
        # IPCC projections for South Asia (Bhutan region)
        scenarios = {
            'RCP_2.6': {  # Strong mitigation
                'temperature_change': 1.0,
                'rainfall_change': 0.05,
                'extreme_events_multiplier': 1.2
            },
            'RCP_4.5': {  # Moderate mitigation
                'temperature_change': 1.8,
                'rainfall_change': 0.08,
                'extreme_events_multiplier': 1.5
            },
            'RCP_6.0': {  # Intermediate
                'temperature_change': 2.5,
                'rainfall_change': 0.10,
                'extreme_events_multiplier': 1.8
            },
            'RCP_8.5': {  # High emissions
                'temperature_change': 4.0,
                'rainfall_change': 0.15,
                'extreme_events_multiplier': 2.5
            }
        }
        
        future_climates = {}
        
        for scenario, changes in scenarios.items():
            future = {}
            
            for var, value in baseline_climate.items():
                if 'temp' in var.lower():
                    future[var] = value + changes['temperature_change']
                elif 'rain' in var.lower() or 'precip' in var.lower():
                    future[var] = value * (1 + changes['rainfall_change'])
                else:
                    future[var] = value
            
            future['scenario'] = scenario
            future['extreme_events_multiplier'] = changes['extreme_events_multiplier']
            future['temperature_change'] = changes['temperature_change']
            future['rainfall_change'] = changes['rainfall_change']

            future_climates[scenario] = future
        
        return future_climates
    
    def assess_habitat_vulnerability(self, movement_data: pd.DataFrame,
                                    climate_scenarios: Dict[str, Dict[str, float]]) -> pd.DataFrame:
        """
        Assess habitat vulnerability under different climate scenarios.
        
        Args:
            movement_data: Movement data with environmental covariates
            climate_scenarios: Future climate scenarios
            
        Returns:
            Vulnerability assessment DataFrame
        """
        vulnerability_results = []
        
        for scenario, climate in climate_scenarios.items():
            # Calculate habitat suitability index (simplified)
            # In reality, this would use species distribution models
            
            temp_change = climate.get('temperature_change', 0)
            rainfall_change = climate.get('rainfall_change', 0)
            
            # Temperature stress index
            if 'temperature' in movement_data.columns:
                baseline_temp = movement_data['temperature'].mean()
                future_temp = baseline_temp + temp_change
                
                # Elephant thermal stress threshold (~35°C)
                temp_stress = max(0, (future_temp - 30) / 10)
            else:
                temp_stress = temp_change / 4  # Normalized
            
            # Water availability index
            if 'dist_water' in movement_data.columns:
                baseline_water_dist = movement_data['dist_water'].mean()
                # Reduced water availability under climate change
                future_water_dist = baseline_water_dist * (1 + rainfall_change * 0.5)
                water_stress = future_water_dist / 1000  # Normalized
            else:
                water_stress = rainfall_change
            
            # NDVI response to climate
            if 'ndvi' in movement_data.columns:
                baseline_ndvi = movement_data['ndvi'].mean()
                # NDVI typically decreases with temperature increase
                future_ndvi = baseline_ndvi * (1 - temp_change * 0.05 + rainfall_change * 0.3)
                ndvi_change = (future_ndvi - baseline_ndvi) / baseline_ndvi
            else:
                ndvi_change = -temp_change * 0.05
            
            # Overall vulnerability index (0-1)
            vulnerability = (
                0.4 * temp_stress +
                0.3 * water_stress +
                0.3 * max(0, -ndvi_change)
            )
            
            vulnerability_results.append({
                'scenario': scenario,
                'temperature_change': temp_change,
                'rainfall_change': rainfall_change,
                'temp_stress_index': temp_stress,
                'water_stress_index': water_stress,
                'ndvi_change': ndvi_change,
                'vulnerability_index': min(1.0, vulnerability),
                'risk_level': self._classify_risk(vulnerability)
            })
        
        return pd.DataFrame(vulnerability_results)
    
    def _classify_risk(self, vulnerability: float) -> str:
        """Classify risk level."""
        if vulnerability < 0.2:
            return 'Low'
        elif vulnerability < 0.4:
            return 'Moderate'
        elif vulnerability < 0.6:
            return 'High'
        elif vulnerability < 0.8:
            return 'Very High'
        else:
            return 'Critical'
    
    def assess_corridor_vulnerability(self, corridor_data: pd.DataFrame = None) -> pd.DataFrame:
        """
        Assess wildlife corridor vulnerability to climate change.
        
        Args:
            corridor_data: Corridor characteristics (optional)
            
        Returns:
            Corridor vulnerability assessment
        """
        # Simplified corridor vulnerability assessment
        # In reality, this would use circuit theory under future climate
        
        corridors = [
            {'corridor_id': 'C1', 'name': 'Sarpang-Gelephu', 'length_km': 45, 'width_km': 5},
            {'corridor_id': 'C2', 'name': 'RMNP-Phibsoo', 'length_km': 60, 'width_km': 3},
            {'corridor_id': 'C3', 'name': 'Jigme Singye-Phibsoo', 'length_km': 35, 'width_km': 4},
        ]
        
        corridor_vulnerability = []
        
        for corridor in corridors:
            # Vulnerability factors
            length_factor = min(1.0, corridor['length_km'] / 100)
            width_factor = 1.0 - min(1.0, corridor['width_km'] / 10)
            
            # Climate exposure (simplified)
            climate_exposure = 0.5  # Moderate exposure for Bhutan
            
            # Overall vulnerability
            vulnerability = (
                0.3 * length_factor +
                0.4 * (1 - width_factor) +
                0.3 * climate_exposure
            )
            
            corridor_vulnerability.append({
                **corridor,
                'vulnerability_index': vulnerability,
                'risk_level': self._classify_risk(vulnerability),
                'priority': 'High' if vulnerability > 0.5 else 'Medium' if vulnerability > 0.3 else 'Low'
            })
        
        return pd.DataFrame(corridor_vulnerability)
    
    def generate_adaptation_recommendations(self, vulnerability_df: pd.DataFrame,
                                           corridor_df: pd.DataFrame) -> List[Dict[str, str]]:
        """
        Generate climate adaptation recommendations.
        
        Args:
            vulnerability_df: Habitat vulnerability assessment
            corridor_df: Corridor vulnerability assessment
            
        Returns:
            List of recommendations
        """
        recommendations = []
        
        # Habitat-based recommendations
        for _, row in vulnerability_df.iterrows():
            scenario = row['scenario']
            
            if row['temp_stress_index'] > 0.5:
                recommendations.append({
                    'category': 'Thermal Stress',
                    'scenario': scenario,
                    'recommendation': 'Establish shade corridors and water points in high-temperature areas',
                    'priority': 'High'
                })
            
            if row['water_stress_index'] > 0.5:
                recommendations.append({
                    'category': 'Water Availability',
                    'scenario': scenario,
                    'recommendation': 'Create artificial water sources and protect natural waterholes',
                    'priority': 'High'
                })
            
            if row['ndvi_change'] < -0.1:
                recommendations.append({
                    'category': 'Habitat Quality',
                    'scenario': scenario,
                    'recommendation': 'Restore degraded habitats and plant climate-resilient forage species',
                    'priority': 'Medium'
                })
        
        # Corridor-based recommendations
        for _, row in corridor_df.iterrows():
            if row['priority'] == 'High':
                recommendations.append({
                    'category': 'Corridor Protection',
                    'scenario': 'All',
                    'recommendation': f"Prioritize protection of {row['name']} corridor (vulnerability: {row['vulnerability_index']:.2f})",
                    'priority': 'High'
                })
        
        return recommendations
    
    def plot_climate_scenarios(self, scenarios: Dict[str, Dict[str, float]],
                              save_path: Path = None) -> plt.Figure:
        """Plot climate scenario comparisons."""
        set_pub_style()
        fig, axes = plt.subplots(1, 3, figsize=JOURNAL_SIZES["2col"])

        scenarios_list = list(scenarios.values())
        scenario_names = list(scenarios.keys())
        bar_colors = [CB_PALETTE[2], CB_PALETTE[0], CB_PALETTE[5], CB_PALETTE[5]]

        # Temperature change
        ax1 = axes[0]
        temp_changes = [s['temperature_change'] for s in scenarios_list]
        ax1.bar(scenario_names, temp_changes, color=bar_colors)
        ax1.set_ylabel('Temperature Change (°C)', fontsize=8)
        ax1.set_title('Temperature Projections', fontsize=9)
        ax1.tick_params(axis='x', rotation=45, labelsize=7)
        format_axes(ax1, grid=True, grid_axis='y')
        label_panel(ax1, 'A')

        # Rainfall change
        ax2 = axes[1]
        rainfall_changes = [s['rainfall_change'] * 100 for s in scenarios_list]
        ax2.bar(scenario_names, rainfall_changes, color=bar_colors)
        ax2.set_ylabel('Rainfall Change (%)', fontsize=8)
        ax2.set_title('Rainfall Projections', fontsize=9)
        ax2.tick_params(axis='x', rotation=45, labelsize=7)
        format_axes(ax2, grid=True, grid_axis='y')
        label_panel(ax2, 'B')

        # Extreme events
        ax3 = axes[2]
        extreme_multipliers = [s['extreme_events_multiplier'] for s in scenarios_list]
        ax3.bar(scenario_names, extreme_multipliers, color=bar_colors)
        ax3.set_ylabel('Extreme Events Multiplier', fontsize=8)
        ax3.set_title('Extreme Climate Events', fontsize=9)
        ax3.tick_params(axis='x', rotation=45, labelsize=7)
        format_axes(ax3, grid=True, grid_axis='y')
        label_panel(ax3, 'C')

        plt.suptitle('IPCC Climate Scenarios for Bhutan (2050-2060)',
                    fontsize=9, fontweight='bold', y=1.02)

        if save_path:
            save_figure(fig, Path(save_path).with_suffix(''), formats=['png'])
            print(f"Saved climate scenarios plot to {save_path}")

        return fig
    
    def plot_vulnerability_assessment(self, vulnerability_df: pd.DataFrame,
                                     save_path: Path = None) -> plt.Figure:
        """Plot vulnerability assessment results."""
        set_pub_style()
        fig, axes = plt.subplots(1, 2, figsize=JOURNAL_SIZES["2col"])

        # Vulnerability index by scenario
        ax1 = axes[0]
        colors = {'Low': CB_PALETTE[2], 'Moderate': CB_PALETTE[0],
                 'High': CB_PALETTE[5], 'Very High': CB_PALETTE[5], 'Critical': CB_PALETTE[5]}

        bar_colors = [colors.get(risk, CB_PALETTE[7]) for risk in vulnerability_df['risk_level']]

        ax1.bar(vulnerability_df['scenario'], vulnerability_df['vulnerability_index'],
               color=bar_colors, edgecolor='black', linewidth=0.5)
        ax1.set_ylabel('Vulnerability Index', fontsize=8)
        ax1.set_title('Habitat Vulnerability by Climate Scenario', fontsize=9)
        ax1.set_ylim(0, 1)
        ax1.tick_params(axis='x', rotation=45, labelsize=7)
        format_axes(ax1, grid=True, grid_axis='y')
        label_panel(ax1, 'A')

        # Component stresses
        ax2 = axes[1]
        x = np.arange(len(vulnerability_df))
        width = 0.25

        ax2.bar(x - width, vulnerability_df['temp_stress_index'], width,
               label='Temperature Stress', color=CB_PALETTE[5])
        ax2.bar(x, vulnerability_df['water_stress_index'], width,
               label='Water Stress', color=CB_PALETTE[4])
        ax2.bar(x + width, vulnerability_df['ndvi_change'].abs(), width,
               label='NDVI Change', color=CB_PALETTE[2])

        ax2.set_xticks(x)
        ax2.set_xticklabels(vulnerability_df['scenario'], fontsize=7, rotation=45)
        ax2.set_ylabel('Stress Index', fontsize=8)
        ax2.set_title('Climate Stress Components', fontsize=9)
        ax2.legend(fontsize=7)
        format_axes(ax2, grid=True, grid_axis='y')
        label_panel(ax2, 'B')

        if save_path:
            save_figure(fig, Path(save_path).with_suffix(''), formats=['png'])
            print(f"Saved vulnerability assessment to {save_path}")

        return fig


# ============================================================================
# MAIN
# ============================================================================

def main():
    """Run climate adaptation scenario analysis."""
    
    with RunContext(script_id="14_climate_adaptation") as ctx:
        logger = setup_logging(
            REPORTS_DIR / f"14_climate_adaptation_{pd.Timestamp.now().strftime('%Y%m%d_%H%M%S')}.log"
        )
        
        logger.info("=" * 60)
        logger.info("Climate Adaptation Scenario Analysis")
        logger.info("=" * 60)
        
        # Load movement data for baseline climate
        movement_file = PROCESSED_DATA_DIR / "movement_metrics.parquet"
        
        if not movement_file.exists():
            movement_file = PROCESSED_DATA_DIR / "clean_gps_data.parquet"
        
        if movement_file.exists():
            movement_data = pd.read_parquet(movement_file)
            logger.info(f"Loaded {len(movement_data)} records")
        else:
            logger.error("No movement data found.")
            return
        
        modeler = ClimateScenarioModeler()
        
        # Generate baseline climate
        baseline_climate = {
            'temperature': movement_data['temperature'].mean() if 'temperature' in movement_data.columns else 25.0,
            'rainfall': 1500.0,  # Annual rainfall in mm (Bhutan average)
            'ndvi': movement_data['ndvi'].mean() if 'ndvi' in movement_data.columns else 0.6
        }
        
        logger.info(f"\nBaseline Climate:")
        for var, value in baseline_climate.items():
            logger.info(f"  {var}: {value:.2f}")
        
        # Generate climate scenarios
        logger.info("\nGenerating IPCC climate scenarios...")
        scenarios = modeler.generate_climate_scenarios(baseline_climate)
        
        logger.info(f"\nClimate Scenarios:")
        for scenario, climate in scenarios.items():
            logger.info(f"  {scenario}: Temp +{climate['temperature_change']}°C, "
                       f"Rain +{climate['rainfall_change']*100:.1f}%")
        
        # Plot scenarios
        modeler.plot_climate_scenarios(
            scenarios,
            save_path=FIGURES_DIR / "14_climate_scenarios.png"
        )
        
        # Assess habitat vulnerability
        logger.info("\nAssessing habitat vulnerability...")
        vulnerability_df = modeler.assess_habitat_vulnerability(movement_data, scenarios)
        
        logger.info(f"\nVulnerability Assessment:")
        logger.info(vulnerability_df.to_string())
        
        save_pickle(vulnerability_df, MODELS_DIR / "climate_vulnerability.pkl", logger)
        
        # Plot vulnerability
        modeler.plot_vulnerability_assessment(
            vulnerability_df,
            save_path=FIGURES_DIR / "14_vulnerability_assessment.png"
        )
        
        # Assess corridor vulnerability
        logger.info("\nAssessing corridor vulnerability...")
        corridor_df = modeler.assess_corridor_vulnerability()
        
        logger.info(f"\nCorridor Vulnerability:")
        logger.info(corridor_df.to_string())
        
        save_pickle(corridor_df, MODELS_DIR / "corridor_vulnerability.pkl", logger)
        
        # Generate recommendations
        logger.info("\nGenerating adaptation recommendations...")
        recommendations = modeler.generate_adaptation_recommendations(vulnerability_df, corridor_df)
        
        logger.info(f"\nAdaptation Recommendations ({len(recommendations)} total):")
        for i, rec in enumerate(recommendations[:10], 1):  # Show first 10
            logger.info(f"  {i}. [{rec['priority']}] {rec['category']}: {rec['recommendation']}")
        
        save_pickle(recommendations, MODELS_DIR / "adaptation_recommendations.pkl", logger)
        
        logger.info("\nClimate Adaptation Analysis Complete!")
        ctx.results["analysis_type"] = "climate_adaptation"


if __name__ == "__main__":
    main()
