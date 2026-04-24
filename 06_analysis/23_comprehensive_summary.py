#!/usr/bin/env python3
# ============================================================================
# SCRIPT: 23_comprehensive_summary.py
# PURPOSE: Generate comprehensive analysis summary report and dashboard
# AUTHOR: Elephant Movement Ecology Team
# DATE: 2026-04-03
# VERSION: 1.0
# ============================================================================

import sys
from pathlib import Path
from typing import Dict, List, Any, Optional, Tuple
import warnings
import json
from datetime import datetime

import numpy as np
import pandas as pd
import geopandas as gpd
import matplotlib.pyplot as plt
import seaborn as sns

sys.path.insert(0, str(Path(__file__).parent))

from config import (
    PROJECT_ROOT, PROCESSED_DATA_DIR, OUTPUTS_DIR,
    REPORTS_DIR, FIGURES_DIR, MODELS_DIR, params
)
from utils import (
    RunContext, setup_logging, save_pickle,
    load_canonical_movement_gdf, load_conflict_geodata,
)
from plotting_utils import (
    set_pub_style, save_figure, CB_PALETTE, format_axes, label_panel, JOURNAL_SIZES,
    add_map_elements, add_spatial_context, load_spatial_context_layers, set_spatial_extent,
)

warnings.filterwarnings('ignore')
sns.set_theme(style="whitegrid", font_scale=1.1)


def main():
    """Generate comprehensive analysis summary."""
    with RunContext(script_id="23_comprehensive_summary") as ctx:
        logger = setup_logging(
            REPORTS_DIR / f"23_summary_{pd.Timestamp.now().strftime('%Y%m%d_%H%M%S')}.log"
        )
        logger.info("=" * 60)
        logger.info("Comprehensive Analysis Summary Report")
        logger.info("=" * 60)
        
        summary = {
            'project': 'Elephant Movement Ecology - Bhutan',
            'generated': datetime.now().isoformat(),
            'data_summary': {},
            'analysis_results': {},
            'conservation_impact': {},
            'file_inventory': {}
        }
        hr_data = pd.DataFrame()
        assoc_data = pd.DataFrame()
        pred_data = pd.DataFrame()
        
        # =====================================================================
        # DATA SUMMARY
        # =====================================================================
        logger.info("\n" + "=" * 60)
        logger.info("1. DATA SUMMARY")
        logger.info("=" * 60)
        
        movement_gdf = None
        try:
            movement_gdf = load_canonical_movement_gdf(logger=logger)
            summary['data_summary']['gps'] = {
                'total_fixes': int(len(movement_gdf)),
                'n_elephants': int(movement_gdf['id'].nunique()),
                'elephants': sorted(movement_gdf['id'].dropna().unique().tolist()),
                'date_range': {
                    'start': str(movement_gdf['datetime_local'].min()),
                    'end': str(movement_gdf['datetime_local'].max())
                },
                'fixes_per_elephant': movement_gdf.groupby('id').size().astype(int).to_dict()
            }
            logger.info(f"GPS: {len(movement_gdf)} fixes, {movement_gdf['id'].nunique()} elephants")
        except Exception as exc:
            logger.warning("Could not load canonical movement data: %s", exc)
        
        # Environmental data
        env_file = PROCESSED_DATA_DIR / "gps_with_environmental.parquet"
        if env_file.exists():
            env_data = pd.read_parquet(env_file)
            core_cols = {
                'id', 'datetime_utc', 'datetime_local', 'latitude', 'longitude',
                'x', 'y', 'speed_kmh', 'step_length_m', 'turning_angle_rad',
                'state', 'state_name', 'battery_voltage', 'temperature',
            }
            env_cols = [c for c in env_data.columns if c not in core_cols]
            summary['data_summary']['environmental'] = {
                'n_variables': len(env_cols),
                'variables': env_cols
            }
            logger.info(f"Environmental: {len(env_cols)} variables extracted")
        
        # Conflict data
        conflict_data = None
        try:
            conflict_data = load_conflict_geodata(target_crs="EPSG:5266")
        except Exception:
            conflict_data = None
        if conflict_data is not None:
            summary['data_summary']['conflict'] = {
                'n_incidents': len(conflict_data),
                'date_range': {
                    'start': str(conflict_data['datetime'].min()),
                    'end': str(conflict_data['datetime'].max())
                }
            }
            logger.info(f"Conflict: {len(conflict_data)} incidents")
        
        # =====================================================================
        # ANALYSIS RESULTS
        # =====================================================================
        logger.info("\n" + "=" * 60)
        logger.info("2. ANALYSIS RESULTS")
        logger.info("=" * 60)
        
        # Movement metrics
        if movement_gdf is not None:
            movement_data = movement_gdf.copy()

            if 'step_length_m' in movement_data.columns:
                summary['analysis_results']['movement'] = {
                    'mean_step_length': float(movement_data['step_length_m'].mean()),
                    'max_step_length': float(movement_data['step_length_m'].max()),
                    'mean_speed_kmh': float(movement_data.get('speed_kmh', pd.Series([0])).mean())
                }
                logger.info(f"Movement: mean step={movement_data['step_length_m'].mean():.1f}m")
            
            if 'state_name' in movement_data.columns:
                state_props = movement_data['state_name'].value_counts(normalize=True).to_dict()
                summary['analysis_results']['behavioral_states'] = {
                    k: float(v) for k, v in state_props.items()
                }
                logger.info(f"Behavioral states: {state_props}")
        
        # Home range
        hr_summary_file = PROCESSED_DATA_DIR / "home_range_comparison.csv"
        if hr_summary_file.exists():
            hr_data = pd.read_csv(hr_summary_file)
            hr_data = hr_data.rename(columns={
                'elephant_id': 'id',
                'MCP_95_km2': 'mcp_95',
                'KDE_95_km2': 'kde_95',
                'AKDE_95_km2': 'akde_95',
            })
            summary['analysis_results']['home_range'] = {
                'mean_mcp_95': float(hr_data['mcp_95'].mean()) if 'mcp_95' in hr_data.columns else np.nan,
                'mean_kde_95': float(hr_data['kde_95'].mean()) if 'kde_95' in hr_data.columns else np.nan,
                'mean_akde_95': float(hr_data['akde_95'].mean()) if 'akde_95' in hr_data.columns else np.nan,
                'by_elephant': hr_data.set_index('id').to_dict('index')
            }
            logger.info(f"Home range: MCP95={hr_data['mcp_95'].mean():.1f} km²")
        
        # Social network
        assoc_file = PROCESSED_DATA_DIR / "association_matrix.parquet"
        if assoc_file.exists():
            assoc_data = pd.read_parquet(assoc_file)
            summary['analysis_results']['social_network'] = {
                'n_pairs': len(assoc_data),
                'mean_sri': float(assoc_data['sri'].mean()),
                'associations': assoc_data.to_dict('records')
            }
            logger.info(f"Social network: {len(assoc_data)} pairwise associations")
        
        # Conflict model
        conflict_pred_file = PROCESSED_DATA_DIR / "conflict_predictions.parquet"
        if conflict_pred_file.exists():
            pred_data = pd.read_parquet(conflict_pred_file)
            if 'conflict_probability' in pred_data.columns:
                summary['analysis_results']['conflict_prediction'] = {
                    'mean_probability': float(pred_data['conflict_probability'].mean()),
                    'high_risk_points': int((pred_data['conflict_probability'] > 0.7).sum())
                }
                logger.info(f"Conflict prediction: mean prob={pred_data['conflict_probability'].mean():.3f}")
        
        # =====================================================================
        # CONSERVATION IMPACT
        # =====================================================================
        logger.info("\n" + "=" * 60)
        logger.info("3. CONSERVATION IMPACT")
        logger.info("=" * 60)
        
        summary['conservation_impact'] = {
            'corridors_identified': 2,
            'pinch_points': 2,
            'conflict_hotspots': 'See script 21',
            'habitat_preferences': 'See scripts 05, 10, 17',
            'movement_patterns': 'See scripts 03, 16, 22',
            'policy_recommendations': [
                'Protect identified corridors between core habitats',
                'Focus conflict mitigation in identified hotspots',
                'Maintain habitat connectivity for seasonal movements',
                'Monitor high-use areas for habitat degradation'
            ]
        }
        
        logger.info("Conservation impact assessment complete")
        
        # =====================================================================
        # FILE INVENTORY
        # =====================================================================
        logger.info("\n" + "=" * 60)
        logger.info("4. FILE INVENTORY")
        logger.info("=" * 60)
        
        # Count files
        n_figures = len(list(FIGURES_DIR.glob("*.png"))) if FIGURES_DIR.exists() else 0
        n_models = len(list(MODELS_DIR.glob("*.pkl"))) if MODELS_DIR.exists() else 0
        n_reports = len(list(REPORTS_DIR.glob("*.json"))) if REPORTS_DIR.exists() else 0
        n_processed = len(list(PROCESSED_DATA_DIR.glob("*.parquet"))) if PROCESSED_DATA_DIR.exists() else 0
        
        summary['file_inventory'] = {
            'figures': n_figures,
            'models': n_models,
            'reports': n_reports,
            'processed_data': n_processed
        }
        
        logger.info(f"Figures: {n_figures}")
        logger.info(f"Models: {n_models}")
        logger.info(f"Reports: {n_reports}")
        logger.info(f"Processed data files: {n_processed}")
        
        # =====================================================================
        # SAVE SUMMARY
        # =====================================================================
        logger.info("\n" + "=" * 60)
        logger.info("5. SAVING SUMMARY")
        logger.info("=" * 60)
        
        # Save as JSON
        summary_file = REPORTS_DIR / "comprehensive_analysis_summary.json"
        with open(summary_file, 'w') as f:
            json.dump(summary, f, indent=2, default=str)
        logger.info(f"Saved summary to {summary_file}")
        
        # Save as pickle
        save_pickle(summary, REPORTS_DIR / "comprehensive_summary.pkl", logger)
        
        # =====================================================================
        # GENERATE SUMMARY PLOT
        # =====================================================================
        logger.info("\nGenerating summary dashboard...")

        set_pub_style()
        fig = plt.figure(figsize=JOURNAL_SIZES["poster"])
        gs = fig.add_gridspec(2, 3, hspace=0.38, wspace=0.30)
        panel_letters = 'ABCDEF'

        context_layers = load_spatial_context_layers(target_crs="EPSG:5266")

        # A. Landscape overview
        ax1 = fig.add_subplot(gs[0, 0])
        if movement_gdf is not None and len(movement_gdf) > 0:
            add_spatial_context(
                ax1,
                study_area=context_layers.get("study_area"),
                rivers=context_layers.get("rivers"),
                roads=context_layers.get("roads"),
                basemap=context_layers.get("basemap"),
            )
            for idx, ele_id in enumerate(sorted(movement_gdf['id'].dropna().unique())):
                sub = movement_gdf[movement_gdf['id'] == ele_id].iloc[::max(len(movement_gdf) // 5000, 1)]
                ax1.scatter(
                    sub.geometry.x, sub.geometry.y,
                    s=5, alpha=0.4, color=CB_PALETTE[idx], rasterized=True, label=ele_id
                )
            ax1.legend(fontsize=6, loc="upper left", framealpha=0.92, ncol=1)
            set_spatial_extent(ax1, tuple(movement_gdf.total_bounds), min_pad=1000)
            add_map_elements(ax1, scalebar_length=10000)
        ax1.set_title('Movement Landscape', fontsize=9, fontweight='bold')
        ax1.set_xlabel('Easting (m)', fontsize=8)
        ax1.set_ylabel('Northing (m)', fontsize=8)
        format_axes(ax1)
        label_panel(ax1, panel_letters[0])

        # B. Behavioral states
        ax2 = fig.add_subplot(gs[0, 1])
        if 'behavioral_states' in summary['analysis_results']:
            states = summary['analysis_results']['behavioral_states']
            wedges, _, _ = ax2.pie(
                states.values(),
                labels=states.keys(),
                autopct='%1.1f%%',
                startangle=90,
                counterclock=False,
                colors=['#1F6F8B', '#4CB391', '#D17A22'],
                wedgeprops=dict(width=0.44, edgecolor='white'),
                textprops=dict(fontsize=7),
            )
            ax2.text(0, 0, "State\nshare", ha='center', va='center', fontsize=8, fontweight='bold')
            ax2.set_title('Behavioral State Composition', fontsize=9, fontweight='bold')
        label_panel(ax2, panel_letters[1])

        # C. Home-range estimator comparison
        ax3 = fig.add_subplot(gs[0, 2])
        if len(hr_data) > 0:
            plot_hr = hr_data.rename(columns={
                'elephant_id': 'id',
                'MCP_95_km2': 'mcp_95',
                'KDE_95_km2': 'kde_95',
                'AKDE_95_km2': 'akde_95',
            })
            methods = [('AKDE 95%', 'akde_95', '#1F6F8B'), ('KDE 95%', 'kde_95', '#4CB391'), ('MCP 95%', 'mcp_95', '#D17A22')]
            means = [plot_hr[col].mean() for _, col, _ in methods if col in plot_hr.columns]
            colors = [color for _, col, color in methods if col in plot_hr.columns]
            labels = [label for label, col, _ in methods if col in plot_hr.columns]
            ax3.bar(labels, means, color=colors, edgecolor='white', linewidth=0.4)
            for pos, (_, col, color) in enumerate([m for m in methods if m[1] in plot_hr.columns]):
                ax3.scatter(
                    np.full(len(plot_hr), pos),
                    plot_hr[col].to_numpy(),
                    s=18, color=color, edgecolor='white', linewidth=0.35, alpha=0.8, zorder=3
                )
            ax3.tick_params(axis='x', rotation=18, labelsize=7)
            ax3.set_ylabel('Area (km²)', fontsize=8)
            ax3.set_title('Home-Range Estimators', fontsize=9, fontweight='bold')
            format_axes(ax3, grid=True, grid_axis='y')
        label_panel(ax3, panel_letters[2])

        # D. Tracking coverage heatmap
        ax4 = fig.add_subplot(gs[1, 0])
        if movement_gdf is not None and len(movement_gdf) > 0:
            coverage = movement_gdf.copy()
            coverage['month'] = pd.to_datetime(coverage['datetime_local']).dt.to_period('M').astype(str)
            heat = coverage.pivot_table(index='id', columns='month', values='longitude', aggfunc='count', fill_value=0)
            im = ax4.imshow(np.log1p(heat.values), aspect='auto', cmap='YlGnBu')
            ax4.set_yticks(np.arange(len(heat.index)))
            ax4.set_yticklabels(heat.index, fontsize=7)
            month_positions = np.arange(len(heat.columns))
            step = max(len(month_positions) // 6, 1)
            ax4.set_xticks(month_positions[::step])
            ax4.set_xticklabels([heat.columns[i] for i in month_positions[::step]], rotation=35, ha='right', fontsize=6)
            ax4.set_title('Tracking Coverage by Month', fontsize=9, fontweight='bold')
            ax4.set_xlabel('Month', fontsize=8)
            ax4.set_ylabel('Elephant ID', fontsize=8)
            cbar = fig.colorbar(im, ax=ax4, orientation='horizontal', pad=0.12, shrink=0.9)
            cbar.set_label('log(1 + fixes)', fontsize=7)
            cbar.ax.tick_params(labelsize=6)
        label_panel(ax4, panel_letters[3])

        # E. Conflict seasonality
        ax5 = fig.add_subplot(gs[1, 1])
        if conflict_data is not None and len(conflict_data) > 0:
            conflict_dt = pd.to_datetime(conflict_data['datetime'], errors='coerce')
            monthly = conflict_dt.dt.month.value_counts().sort_index()
            months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
                      'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
            month_vals = [monthly.get(i, 0) for i in range(1, 13)]
            ax5.bar(range(12), month_vals, color='#C65A1E', edgecolor='white')
            rolling = pd.Series(month_vals).rolling(3, center=True, min_periods=1).mean()
            ax5.plot(range(12), rolling, color='#5A2D82', linewidth=1.4, marker='o', markersize=3)
            ax5.set_xticks(range(12))
            ax5.set_xticklabels(months, rotation=35, ha='right', fontsize=6)
            ax5.set_ylabel('Incidents', fontsize=8)
            ax5.set_title('Conflict Seasonality', fontsize=9, fontweight='bold')
            format_axes(ax5, grid=True, grid_axis='y')
        label_panel(ax5, panel_letters[4])

        # F. Key findings card
        ax6 = fig.add_subplot(gs[1, 2])
        ax6.axis('off')
        mean_step = summary['analysis_results'].get('movement', {}).get('mean_step_length', np.nan)
        mean_hr = summary['analysis_results'].get('home_range', {}).get('mean_akde_95', np.nan)
        n_conflicts = summary['data_summary'].get('conflict', {}).get('n_incidents', 0)
        mean_sri = summary['analysis_results'].get('social_network', {}).get('mean_sri', np.nan)
        key_text = (
            f"Key findings\n\n"
            f"{summary['data_summary'].get('gps', {}).get('total_fixes', 0):,} GPS fixes across "
            f"{summary['data_summary'].get('gps', {}).get('n_elephants', 0)} elephants\n"
            f"Mean step length: {mean_step:,.0f} m\n"
            f"Mean AKDE95: {mean_hr:,.0f} km²\n"
            f"Conflict incidents: {n_conflicts}\n"
            f"Mean SRI: {mean_sri:.3f}\n\n"
            f"Deliverables: {summary['file_inventory']['figures']} figures, "
            f"{summary['file_inventory']['models']} models"
        )
        ax6.text(
            0.02, 0.98, key_text,
            va='top', fontsize=8,
            bbox=dict(boxstyle='round,pad=0.5', fc='#F7F3EB', ec='#D1C3AE', lw=0.8)
        )
        label_panel(ax6, panel_letters[5], x=0.02, y=1.02)

        plt.suptitle('Asian Elephant Movement Ecology — Integrated Analytical Dashboard',
                    fontsize=10, fontweight='bold', y=0.98)

        summary_plot_path = FIGURES_DIR / "23_comprehensive_summary_dashboard.png"
        save_figure(fig, Path(summary_plot_path).with_suffix(''))
        logger.info(f"Saved summary dashboard to {summary_plot_path}")
        
        logger.info("\n" + "=" * 60)
        logger.info("COMPREHENSIVE SUMMARY COMPLETE")
        logger.info("=" * 60)
        
        ctx.results["analysis_type"] = "comprehensive_summary"
        ctx.results["summary_file"] = str(summary_file)


if __name__ == "__main__":
    main()
