#!/usr/bin/env python3
# ============================================================================
# SCRIPT: 15_early_warning_system.py
# PURPOSE: Real-time conflict early warning system
# AUTHOR: Elephant Movement Ecology Team
# DATE: 2026-04-03
# VERSION: 1.0
# ============================================================================

import sys
from pathlib import Path
from typing import Dict, List, Any, Optional, Tuple
import warnings
from datetime import datetime, timedelta

import numpy as np
import pandas as pd
import geopandas as gpd
from scipy import stats
import matplotlib.pyplot as plt
import seaborn as sns

# Add python directory to path
sys.path.insert(0, str(Path(__file__).parent))

from config import (
    PROJECT_ROOT, PROCESSED_DATA_DIR, OUTPUTS_DIR,
    REPORTS_DIR, FIGURES_DIR, INTERACTIVE_MAPS_DIR, MODELS_DIR, CONFLICT_DATA_DIR,
    params, STUDY_AREA_BBOX
)
from utils import RunContext, setup_logging, save_pickle
from plotting_utils import (
    set_pub_style, save_figure, CB_PALETTE, get_cb_palette, CB_DIVERGING,
    format_axes, label_panel, JOURNAL_SIZES, add_colorbar, PLOT_SIZES,
    add_map_elements, add_spatial_context, load_spatial_context_layers, set_spatial_extent,
    save_interactive_map,
)

warnings.filterwarnings('ignore')
sns.set_theme(style="whitegrid", font_scale=1.1)


# ============================================================================
# EARLY WARNING SYSTEM
# ============================================================================

class EarlyWarningSystem:
    """
    Real-time conflict early warning system for human-elephant conflict.
    
    Implements:
    - Risk score calculation from multiple indicators
    - Alert generation based on thresholds
    - Risk map generation
    - Management recommendations
    - Warning product generation
    """
    
    def __init__(self, alert_threshold: float = 0.7, seed: int = 42):
        self.alert_threshold = alert_threshold
        self.seed = seed

    def prepare_current_data(self, current_data: pd.DataFrame) -> pd.DataFrame:
        """Harmonize movement schemas used by different pipeline stages."""
        prepared = current_data.copy()
        rename_map = {}
        if 'latitude' not in prepared.columns and 'lat' in prepared.columns:
            rename_map['lat'] = 'latitude'
        if 'longitude' not in prepared.columns and 'lon' in prepared.columns:
            rename_map['lon'] = 'longitude'
        if 'id' not in prepared.columns and 'elephant_id' in prepared.columns:
            rename_map['elephant_id'] = 'id'
        if rename_map:
            prepared = prepared.rename(columns=rename_map)
        return prepared
        
    def calculate_risk_score(self, current_data: pd.DataFrame,
                            model_weights: Dict[str, float] = None) -> pd.DataFrame:
        """
        Calculate comprehensive risk score from multiple indicators.
        
        Args:
            current_data: Current elephant locations and environmental data
            model_weights: Weights for different risk components
            
        Returns:
            DataFrame with risk scores
        """
        current_data = self.prepare_current_data(current_data)

        if model_weights is None:
            model_weights = {
                'elephant_proximity': 0.25,
                'environmental': 0.20,
                'temporal': 0.15,
                'historical': 0.25,
                'landscape': 0.15
            }
        
        risk_scores = []
        
        # Create grid cells for risk assessment
        grid_resolution = 0.01  # ~1km
        lat_range = np.arange(STUDY_AREA_BBOX['ymin'], STUDY_AREA_BBOX['ymax'], grid_resolution)
        lon_range = np.arange(STUDY_AREA_BBOX['xmin'], STUDY_AREA_BBOX['xmax'], grid_resolution)
        
        LAT, LON = np.meshgrid(lat_range, lon_range)
        
        for lat, lon in zip(LAT.ravel(), LON.ravel()):
            # 1. Elephant proximity risk
            if len(current_data) > 0:
                distances = np.sqrt(
                    (current_data['latitude'] - lat)**2 +
                    (current_data['longitude'] - lon)**2
                ) * 111  # Convert to km
                
                min_dist = distances.min()
                elephant_risk = np.exp(-min_dist / 5)  # Exponential decay with 5km scale
            else:
                elephant_risk = 0.0
            
            # 2. Environmental risk
            env_risk = self._calculate_environmental_risk(lat, lon, current_data)
            
            # 3. Temporal risk (time of day, season)
            temporal_risk = self._calculate_temporal_risk()
            
            # 4. Historical risk (past conflicts)
            historical_risk = self._calculate_historical_risk(lat, lon)
            
            # 5. Landscape risk (land use, infrastructure)
            landscape_risk = self._calculate_landscape_risk(lat, lon)
            
            # Weighted combination
            total_risk = (
                model_weights['elephant_proximity'] * elephant_risk +
                model_weights['environmental'] * env_risk +
                model_weights['temporal'] * temporal_risk +
                model_weights['historical'] * historical_risk +
                model_weights['landscape'] * landscape_risk
            )
            
            risk_scores.append({
                'latitude': lat,
                'longitude': lon,
                'elephant_proximity_risk': elephant_risk,
                'environmental_risk': env_risk,
                'temporal_risk': temporal_risk,
                'historical_risk': historical_risk,
                'landscape_risk': landscape_risk,
                'total_risk': min(1.0, total_risk),
                'risk_level': self._classify_risk(total_risk)
            })
        
        return pd.DataFrame(risk_scores)
    
    def _calculate_environmental_risk(self, lat: float, lon: float,
                                     data: pd.DataFrame) -> float:
        """Calculate environmental risk component."""
        # Simplified: higher risk near water and vegetation
        if 'dist_water' in data.columns:
            avg_water_dist = data['dist_water'].mean()
            water_risk = np.exp(-avg_water_dist / 1000)  # Higher risk near water
        else:
            water_risk = 0.5
        
        if 'ndvi' in data.columns:
            avg_ndvi = data['ndvi'].mean()
            ndvi_risk = avg_ndvi  # Higher risk in vegetated areas
        else:
            ndvi_risk = 0.5
        
        return 0.6 * water_risk + 0.4 * ndvi_risk
    
    def _calculate_temporal_risk(self) -> float:
        """Calculate temporal risk component."""
        now = datetime.now()
        hour = now.hour
        
        # Higher risk at night and during crop season
        if 18 <= hour <= 6:  # Night time
            temporal_risk = 0.8
        elif 6 <= hour <= 9 or 16 <= hour <= 18:  # Dawn/dusk
            temporal_risk = 0.6
        else:  # Day time
            temporal_risk = 0.3
        
        # Seasonal adjustment (higher during harvest season)
        month = now.month
        if month in [9, 10, 11]:  # Harvest season in Bhutan
            temporal_risk = min(1.0, temporal_risk * 1.3)
        
        return temporal_risk
    
    def _calculate_historical_risk(self, lat: float, lon: float) -> float:
        """Calculate historical conflict risk."""
        # Load historical conflict data
        conflict_file = CONFLICT_DATA_DIR / "HWC_Species_Elephant_clean.csv"
        
        if conflict_file.exists():
            conflict_data = pd.read_csv(conflict_file)
            
            if 'latitude' in conflict_data.columns and 'longitude' in conflict_data.columns:
                # Calculate distance to nearest historical conflict
                distances = np.sqrt(
                    (conflict_data['latitude'] - lat)**2 +
                    (conflict_data['longitude'] - lon)**2
                ) * 111  # km
                
                min_dist = distances.min()
                
                # Risk decays with distance
                historical_risk = np.exp(-min_dist / 3)  # 3km scale
            else:
                historical_risk = 0.5
        else:
            historical_risk = 0.5
        
        return historical_risk
    
    def _calculate_landscape_risk(self, lat: float, lon: float) -> float:
        """Calculate landscape risk component."""
        # Simplified: higher risk near settlements and agriculture
        # In reality, this would use actual land use data
        
        # Distance to settlements (simulated)
        dist_settlement = np.random.uniform(1, 10)  # km
        settlement_risk = np.exp(-dist_settlement / 3)
        
        # Distance to agriculture (simulated)
        dist_agri = np.random.uniform(0.5, 8)  # km
        agri_risk = np.exp(-dist_agri / 2)
        
        return 0.5 * settlement_risk + 0.5 * agri_risk
    
    def _classify_risk(self, risk_score: float) -> str:
        """Classify risk level."""
        if risk_score < 0.2:
            return 'Very Low'
        elif risk_score < 0.4:
            return 'Low'
        elif risk_score < 0.6:
            return 'Medium'
        elif risk_score < 0.8:
            return 'High'
        else:
            return 'Very High'
    
    def generate_alerts(self, risk_df: pd.DataFrame) -> pd.DataFrame:
        """
        Generate alerts for high-risk areas.
        
        Args:
            risk_df: Risk score DataFrame
            
        Returns:
            DataFrame with alerts
        """
        high_risk = risk_df[risk_df['total_risk'] >= self.alert_threshold].copy()
        
        alerts = []
        
        for _, row in high_risk.iterrows():
            alerts.append({
                'alert_id': f"ALERT_{len(alerts)+1:04d}",
                'latitude': row['latitude'],
                'longitude': row['longitude'],
                'risk_score': row['total_risk'],
                'risk_level': row['risk_level'],
                'timestamp': datetime.now(),
                'primary_driver': self._identify_primary_driver(row),
                'recommended_action': self._get_recommendation(row['risk_level'])
            })
        
        return pd.DataFrame(alerts)
    
    def _identify_primary_driver(self, row: pd.Series) -> str:
        """Identify primary risk driver."""
        drivers = {
            'elephant_proximity': row['elephant_proximity_risk'],
            'environmental': row['environmental_risk'],
            'temporal': row['temporal_risk'],
            'historical': row['historical_risk'],
            'landscape': row['landscape_risk']
        }
        
        return max(drivers, key=drivers.get)
    
    def _get_recommendation(self, risk_level: str) -> str:
        """Get management recommendation based on risk level."""
        recommendations = {
            'Very Low': 'Continue routine monitoring',
            'Low': 'Increase patrol frequency in area',
            'Medium': 'Deploy early warning systems and alert local communities',
            'High': 'Immediate deployment of rapid response team and community alert',
            'Very High': 'EMERGENCY: Deploy all available resources, evacuate if necessary'
        }
        
        return recommendations.get(risk_level, 'Monitor situation')
    
    def generate_warning_products(self, risk_df: pd.DataFrame,
                                 alerts_df: pd.DataFrame) -> Dict[str, Any]:
        """
        Generate comprehensive warning products.
        
        Args:
            risk_df: Risk scores
            alerts_df: Generated alerts
            
        Returns:
            Dictionary of warning products
        """
        products = {
            'timestamp': datetime.now(),
            'summary': {
                'total_area_assessed': len(risk_df),
                'high_risk_cells': len(alerts_df),
                'max_risk_score': risk_df['total_risk'].max() if len(risk_df) > 0 else 0,
                'mean_risk_score': risk_df['total_risk'].mean() if len(risk_df) > 0 else 0
            },
            'risk_distribution': risk_df['risk_level'].value_counts().to_dict(),
            'alerts': alerts_df.to_dict('records') if len(alerts_df) > 0 else [],
            'management_recommendations': self._generate_management_summary(alerts_df)
        }
        
        return products
    
    def _generate_management_summary(self, alerts_df: pd.DataFrame) -> List[str]:
        """Generate management summary recommendations."""
        recommendations = []
        
        if len(alerts_df) == 0:
            recommendations.append("No immediate action required. Continue routine monitoring.")
            return recommendations
        
        # Count alerts by level
        alert_counts = alerts_df['risk_level'].value_counts()
        
        if 'Very High' in alert_counts:
            recommendations.append(f"URGENT: {alert_counts['Very High']} very high-risk areas require immediate attention")
        
        if 'High' in alert_counts:
            recommendations.append(f"Deploy rapid response teams to {alert_counts['High']} high-risk areas")
        
        # Identify primary drivers
        primary_drivers = alerts_df['primary_driver'].value_counts()
        top_driver = primary_drivers.index[0]
        
        driver_actions = {
            'elephant_proximity': 'Track elephant movements and predict trajectory',
            'environmental': 'Monitor water sources and vegetation conditions',
            'temporal': 'Increase patrols during high-risk times (night, harvest season)',
            'historical': 'Focus on known conflict hotspots',
            'landscape': 'Address settlement and agriculture proximity issues'
        }
        
        recommendations.append(f"Primary risk driver: {top_driver}. Action: {driver_actions.get(top_driver, '')}")
        
        return recommendations
    
    def plot_risk_map(self, risk_df: pd.DataFrame,
                     save_path: Path = None) -> plt.Figure:
        """Plot spatial risk map."""
        set_pub_style()
        fig, ax = plt.subplots(figsize=JOURNAL_SIZES["1.5col"])
        context_layers = load_spatial_context_layers(target_crs="EPSG:4326")
        add_spatial_context(
            ax,
            study_area=context_layers.get("study_area"),
            rivers=context_layers.get("rivers"),
            roads=context_layers.get("roads"),
            basemap=context_layers.get("basemap"),
            basemap_alpha=0.70,
        )

        # Create risk map
        risk_grid = (
            risk_df.pivot(index='latitude', columns='longitude', values='total_risk')
            .sort_index()
            .sort_index(axis=1)
        )
        lon_values = risk_grid.columns.astype(float).to_numpy()
        lat_values = risk_grid.index.astype(float).to_numpy()

        # Plot
        im = ax.pcolormesh(
            lon_values,
            lat_values,
            risk_grid.values,
            cmap='YlOrRd',
            shading='auto',
            alpha=0.78,
        )

        # Add colorbar
        add_colorbar(fig, ax, im, label='Conflict risk score')

        ax.set_xlabel('Longitude', fontsize=8)
        ax.set_ylabel('Latitude', fontsize=8)
        ax.set_title('Human-Elephant Conflict Risk Map', fontsize=9, fontweight='bold')
        set_spatial_extent(
            ax,
            (
                float(risk_df['longitude'].min()),
                float(risk_df['latitude'].min()),
                float(risk_df['longitude'].max()),
                float(risk_df['latitude'].max()),
            ),
            pad_fraction=0.02,
            equal_aspect=False,
        )
        format_axes(ax)
        add_map_elements(ax, show_scalebar=False)
        label_panel(ax, 'A')

        if save_path:
            save_figure(fig, Path(save_path).with_suffix(''))

        return fig
    
    def plot_alert_locations(self, risk_df: pd.DataFrame,
                            alerts_df: pd.DataFrame,
                            save_path: Path = None) -> plt.Figure:
        """Plot alert locations on map."""
        set_pub_style()
        fig, ax = plt.subplots(figsize=JOURNAL_SIZES["1.5col"])
        context_layers = load_spatial_context_layers(target_crs="EPSG:4326")
        add_spatial_context(
            ax,
            study_area=context_layers.get("study_area"),
            rivers=context_layers.get("rivers"),
            roads=context_layers.get("roads"),
            basemap=context_layers.get("basemap"),
            basemap_alpha=0.70,
        )

        # Plot background risk
        risk_grid = (
            risk_df.pivot(index='latitude', columns='longitude', values='total_risk')
            .sort_index()
            .sort_index(axis=1)
        )
        lon_values = risk_grid.columns.astype(float).to_numpy()
        lat_values = risk_grid.index.astype(float).to_numpy()
        ax.pcolormesh(
            lon_values,
            lat_values,
            risk_grid.values,
            cmap='YlOrRd',
            shading='auto',
            alpha=0.55,
        )

        # Plot alerts
        if len(alerts_df) > 0:
            colors = {'Very High': CB_PALETTE[5], 'High': CB_PALETTE[0],
                     'Medium': CB_PALETTE[3], 'Low': CB_PALETTE[2],
                     'Very Low': CB_PALETTE[4]}

            for risk_level in alerts_df['risk_level'].unique():
                level_alerts = alerts_df[alerts_df['risk_level'] == risk_level]
                ax.scatter(
                    level_alerts['longitude'],
                    level_alerts['latitude'],
                    c=colors.get(risk_level, CB_PALETTE[7]),
                    s=8,
                    edgecolors='black',
                    linewidth=0.5,
                    label=risk_level,
                    alpha=0.7
                )

        ax.set_xlabel('Longitude', fontsize=8)
        ax.set_ylabel('Latitude', fontsize=8)
        ax.set_title('Conflict Alert Locations', fontsize=9, fontweight='bold')
        ax.legend(fontsize=7)
        set_spatial_extent(
            ax,
            (
                float(risk_df['longitude'].min()),
                float(risk_df['latitude'].min()),
                float(risk_df['longitude'].max()),
                float(risk_df['latitude'].max()),
            ),
            pad_fraction=0.02,
            equal_aspect=False,
        )
        format_axes(ax)
        add_map_elements(ax, show_scalebar=False)
        label_panel(ax, 'A')

        if save_path:
            save_figure(fig, Path(save_path).with_suffix(''))

        return fig


# ============================================================================
# MAIN
# ============================================================================

def main():
    """Run early warning system."""
    
    with RunContext(script_id="15_early_warning_system") as ctx:
        logger = setup_logging(
            REPORTS_DIR / f"15_early_warning_{pd.Timestamp.now().strftime('%Y%m%d_%H%M%S')}.log"
        )
        
        logger.info("=" * 60)
        logger.info("Early Warning System for Human-Elephant Conflict")
        logger.info("=" * 60)
        
        # Load current elephant data
        preferred_files = [
            PROCESSED_DATA_DIR / "movement_metrics.parquet",
            PROCESSED_DATA_DIR / "gps_with_environmental.parquet",
            PROCESSED_DATA_DIR / "clean_gps_data.parquet",
        ]
        movement_file = next((path for path in preferred_files if path.exists()), None)

        if movement_file is not None:
            current_data = pd.read_parquet(movement_file)
            logger.info(f"Loaded {len(current_data)} GPS locations")
        else:
            logger.error("No movement data found.")
            return
        
        ews = EarlyWarningSystem(alert_threshold=0.7)
        
        # Calculate risk scores
        logger.info("\nCalculating risk scores...")
        risk_df = ews.calculate_risk_score(current_data)
        
        logger.info(f"\nRisk Score Summary:")
        logger.info(f"Total cells assessed: {len(risk_df)}")
        logger.info(f"Mean risk score: {risk_df['total_risk'].mean():.3f}")
        logger.info(f"Max risk score: {risk_df['total_risk'].max():.3f}")
        logger.info(f"\nRisk Distribution:")
        logger.info(risk_df['risk_level'].value_counts().to_string())
        
        save_pickle(risk_df, MODELS_DIR / "risk_scores.pkl", logger)
        
        # Generate alerts
        logger.info("\nGenerating alerts...")
        alerts_df = ews.generate_alerts(risk_df)
        
        if len(alerts_df) > 0:
            logger.info(f"\nGenerated {len(alerts_df)} alerts:")
            logger.info(alerts_df[['alert_id', 'risk_level', 'primary_driver']].to_string())
        else:
            logger.info("No alerts generated (all areas below threshold)")
        
        save_pickle(alerts_df, MODELS_DIR / "conflict_alerts.pkl", logger)
        
        # Generate warning products
        logger.info("\nGenerating warning products...")
        warning_products = ews.generate_warning_products(risk_df, alerts_df)
        
        logger.info(f"\nWarning Products Summary:")
        for key, value in warning_products['summary'].items():
            logger.info(f"  {key}: {value}")
        
        logger.info(f"\nManagement Recommendations:")
        for i, rec in enumerate(warning_products['management_recommendations'], 1):
            logger.info(f"  {i}. {rec}")
        
        save_pickle(warning_products, MODELS_DIR / "warning_products.pkl", logger)
        
        # Plot risk map
        ews.plot_risk_map(
            risk_df,
            save_path=FIGURES_DIR / "15_conflict_risk_map.png"
        )
        
        # Plot alert locations
        if len(alerts_df) > 0:
            ews.plot_alert_locations(
                risk_df,
                alerts_df,
                save_path=FIGURES_DIR / "15_alert_locations.png"
            )
            alerts_gdf = gpd.GeoDataFrame(
                alerts_df.copy(),
                geometry=gpd.points_from_xy(alerts_df["longitude"], alerts_df["latitude"]),
                crs="EPSG:4326",
            )
            save_interactive_map(
                alerts_gdf,
                INTERACTIVE_MAPS_DIR / "15_alert_locations_interactive.html",
                popup_fields=["alert_id", "risk_level", "primary_driver"],
                tooltip_fields=["risk_level", "primary_driver"],
                color_field="risk_level",
                color_map={
                    "Very High": CB_PALETTE[5],
                    "High": CB_PALETTE[0],
                    "Medium": CB_PALETTE[3],
                    "Low": CB_PALETTE[2],
                    "Very Low": CB_PALETTE[4],
                },
                point_radius=5.5,
            )

        logger.info("\nEarly Warning System Complete!")
        ctx.results["analysis_type"] = "early_warning_system"
        ctx.results["n_alerts"] = len(alerts_df)
        ctx.results["max_risk_score"] = risk_df['total_risk'].max()


if __name__ == "__main__":
    main()
