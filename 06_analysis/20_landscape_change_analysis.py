#!/usr/bin/env python3
# ============================================================================
# SCRIPT: 20_landscape_change_analysis.py
# PURPOSE: Land-cover comparison using DynamicWorld and ESA WorldCover rasters
# AUTHOR: Elephant Movement Ecology Team
# DATE: 2026-04-09
# VERSION: 2.0
# ============================================================================

import sys
from pathlib import Path
from typing import Dict, Any, Optional, Tuple
import warnings

import numpy as np
import pandas as pd
import rasterio
import matplotlib.pyplot as plt
import seaborn as sns

sys.path.insert(0, str(Path(__file__).parent))

from config import (
    PROJECT_ROOT, REPORTS_DIR, FIGURES_DIR, MODELS_DIR,
    LULC_FILE, LULC_DW_FILE, ESA_WORLDCOVER_CLASSES,
)
from utils import RunContext, setup_logging, save_pickle
from plotting_utils import (
    set_pub_style, save_figure, CB_PALETTE, format_axes, label_panel, JOURNAL_SIZES
)

warnings.filterwarnings('ignore')
sns.set_theme(style="whitegrid", font_scale=1.1)


DW_CLASSES = {
    0: 'Water',
    1: 'Trees',
    2: 'Grass',
    3: 'Flooded Vegetation',
    4: 'Crops',
    5: 'Shrub and Scrub',
    6: 'Built Area',
    7: 'Bare Ground',
    8: 'Snow and Ice',
}

DW_HARMONIZED = {
    0: 'Water',
    1: 'Woody vegetation',
    2: 'Herbaceous vegetation',
    3: 'Herbaceous vegetation',
    4: 'Cropland',
    5: 'Woody vegetation',
    6: 'Built-up',
    7: 'Bare / snow',
    8: 'Bare / snow',
}

ESA_HARMONIZED = {
    10: 'Woody vegetation',
    20: 'Woody vegetation',
    30: 'Herbaceous vegetation',
    40: 'Cropland',
    50: 'Built-up',
    60: 'Bare / snow',
    70: 'Bare / snow',
    80: 'Water',
    90: 'Herbaceous vegetation',
    95: 'Woody vegetation',
    100: 'Herbaceous vegetation',
}


class LandscapeChangeAnalyzer:
    """Compare the land-cover rasters already present in the project."""

    def __init__(self, seed: int = 42):
        self.seed = seed

    def _load_raster(self, path: Path) -> Tuple[Optional[np.ndarray], Any, Any]:
        if not path.exists():
            return None, None, None
        with rasterio.open(path) as src:
            data = src.read(1)
            transform = src.transform
            crs = src.crs
        return data, transform, crs

    def load_dynamic_world(self) -> Tuple[Optional[np.ndarray], Any, Any]:
        """Load DynamicWorld label mode raster for 2023."""
        return self._load_raster(LULC_DW_FILE)

    def load_worldcover(self) -> Tuple[Optional[np.ndarray], Any, Any]:
        """Load ESA WorldCover raster for 2021."""
        return self._load_raster(LULC_FILE)

    def _pixel_area_km2(self, transform: Any, latitude_ref: float) -> float:
        """Approximate pixel area in km^2 for rasters stored in geographic CRS."""
        lat_res_deg = abs(transform.e)
        lon_res_deg = abs(transform.a)
        lat_m = lat_res_deg * 111320.0
        lon_m = lon_res_deg * 111320.0 * np.cos(np.deg2rad(latitude_ref))
        return (lat_m * lon_m) / 1e6

    def calculate_class_areas(
        self,
        land_cover: np.ndarray,
        class_names: Dict[int, str],
        transform: Any,
        latitude_ref: float,
    ) -> pd.DataFrame:
        """Calculate area share for each class."""
        valid = land_cover[land_cover > 0]
        unique, counts = np.unique(valid, return_counts=True)
        pixel_area_km2 = self._pixel_area_km2(transform, latitude_ref)

        rows = []
        total_valid = max(len(valid), 1)
        for cls, count in zip(unique, counts):
            if int(cls) not in class_names:
                continue
            rows.append(
                {
                    'class_id': int(cls),
                    'class_name': class_names[int(cls)],
                    'n_pixels': int(count),
                    'area_km2': float(count * pixel_area_km2),
                    'percentage': float(count / total_valid * 100),
                }
            )
        return pd.DataFrame(rows).sort_values('percentage', ascending=False).reset_index(drop=True)

    def compare_harmonized_classes(
        self,
        dynamic_world: np.ndarray,
        worldcover: np.ndarray,
    ) -> pd.DataFrame:
        """Compare the two products using harmonized class groups."""
        worldcover_series = (
            pd.Series(worldcover[worldcover > 0].ravel())
            .map(ESA_HARMONIZED)
            .dropna()
        )
        dynamic_world_series = (
            pd.Series(dynamic_world[dynamic_world >= 0].ravel())
            .map(DW_HARMONIZED)
            .dropna()
        )

        comparison = pd.concat(
            [
                (worldcover_series.value_counts(normalize=True) * 100).rename('WorldCover_2021_pct'),
                (dynamic_world_series.value_counts(normalize=True) * 100).rename('DynamicWorld_2023_pct'),
            ],
            axis=1,
        ).fillna(0)

        return (
            comparison
            .sort_index()
            .reset_index()
            .rename(columns={'index': 'class_name'})
        )

    def calculate_landscape_metrics(
        self,
        land_cover: np.ndarray,
        transform: Any,
        latitude_ref: float,
    ) -> Dict[str, float]:
        """Calculate composition metrics for a raster."""
        valid = land_cover[land_cover > 0]
        unique, counts = np.unique(valid, return_counts=True)
        total_pixels = max(len(valid), 1)
        proportions = counts / total_pixels

        shannon = float(-np.sum(proportions * np.log(proportions)))
        shannon_max = float(np.log(len(unique))) if len(unique) > 1 else 1.0
        pixel_area_km2 = self._pixel_area_km2(transform, latitude_ref)

        return {
            'n_classes': int(len(unique)),
            'total_area_km2': float(total_pixels * pixel_area_km2),
            'shannon_diversity': shannon,
            'shannon_evenness': float(shannon / shannon_max if shannon_max > 0 else 0),
            'dominance_percentage': float(counts.max() / total_pixels * 100),
        }

    def plot_land_cover_map(
        self,
        land_cover: np.ndarray,
        class_names: Dict[int, str],
        title: str,
        save_path: Path,
    ) -> plt.Figure:
        """Plot a categorical land-cover raster with a compact legend."""
        set_pub_style()
        fig, ax = plt.subplots(figsize=JOURNAL_SIZES["1.5col_tall"])

        n_classes = int(max(class_names.keys()) + 1)
        colors = plt.cm.tab20(np.linspace(0, 1, n_classes))
        cmap = plt.cm.colors.ListedColormap(colors)
        bounds = np.arange(n_classes + 1) - 0.5
        norm = plt.cm.colors.BoundaryNorm(bounds, cmap.N)

        stride = max(1, max(land_cover.shape[0], land_cover.shape[1]) // 1800)
        display = land_cover[::stride, ::stride]
        ax.imshow(display, cmap=cmap, norm=norm, aspect='auto')

        legend_elements = [
            plt.Rectangle((0, 0), 1, 1, facecolor=colors[i], label=class_names.get(i, f'Class {i}'))
            for i in sorted(class_names.keys())
        ]
        ax.legend(
            handles=legend_elements,
            bbox_to_anchor=(1.02, 1),
            loc='upper left',
            fontsize=7,
            ncol=1,
            framealpha=0.95,
        )
        ax.set_title(title, fontsize=9, fontweight='bold')
        ax.axis('off')
        label_panel(ax, 'A')

        save_figure(fig, Path(save_path).with_suffix(''))
        return fig

    def plot_class_comparison(self, comparison_df: pd.DataFrame, save_path: Path) -> plt.Figure:
        """Plot harmonized class percentages between the two products."""
        set_pub_style()
        fig, ax = plt.subplots(figsize=JOURNAL_SIZES["2col"])

        plot_df = comparison_df.set_index('class_name')
        plot_df.plot(kind='bar', ax=ax, color=[CB_PALETTE[4], CB_PALETTE[2]])
        ax.set_ylabel('Mapped area (%)', fontsize=8)
        ax.set_xlabel('Harmonized land-cover class', fontsize=8)
        ax.set_title('ESA WorldCover 2021 vs DynamicWorld 2023', fontsize=9, fontweight='bold')
        ax.tick_params(axis='x', rotation=45, labelsize=7)
        ax.legend(fontsize=7)
        format_axes(ax, grid=True, grid_axis='y')
        label_panel(ax, 'A')

        save_figure(fig, Path(save_path).with_suffix(''))
        return fig


def main():
    """Run land-cover comparison."""
    with RunContext(script_id="20_landscape_change") as ctx:
        logger = setup_logging(
            REPORTS_DIR / f"20_landscape_change_{pd.Timestamp.now().strftime('%Y%m%d_%H%M%S')}.log"
        )
        logger.info("=" * 60)
        logger.info("Landscape Change Analysis (DynamicWorld + WorldCover)")
        logger.info("=" * 60)

        analyzer = LandscapeChangeAnalyzer()
        latitude_ref = 26.75

        logger.info("\nLoading DynamicWorld 2023...")
        dynamic_world, dw_transform, dw_crs = analyzer.load_dynamic_world()
        if dynamic_world is not None:
            dw_areas = analyzer.calculate_class_areas(dynamic_world, DW_CLASSES, dw_transform, latitude_ref)
            dw_metrics = analyzer.calculate_landscape_metrics(dynamic_world, dw_transform, latitude_ref)
            logger.info("DynamicWorld 2023 class areas:\n%s", dw_areas.to_string(index=False))
            logger.info("DynamicWorld 2023 metrics: %s", dw_metrics)
            save_pickle(dw_areas, MODELS_DIR / "dynamicworld_areas.pkl", logger)
            save_pickle(dw_metrics, MODELS_DIR / "landscape_metrics.pkl", logger)
            analyzer.plot_land_cover_map(
                dynamic_world,
                DW_CLASSES,
                "DynamicWorld 2023 Land Cover",
                FIGURES_DIR / "20_dynamicworld_map.png",
            )
        else:
            logger.warning("DynamicWorld raster not found at %s", LULC_DW_FILE)

        logger.info("\nLoading ESA WorldCover 2021...")
        worldcover, wc_transform, wc_crs = analyzer.load_worldcover()
        if worldcover is not None:
            wc_areas = analyzer.calculate_class_areas(worldcover, ESA_WORLDCOVER_CLASSES, wc_transform, latitude_ref)
            wc_metrics = analyzer.calculate_landscape_metrics(worldcover, wc_transform, latitude_ref)
            logger.info("ESA WorldCover 2021 class areas:\n%s", wc_areas.to_string(index=False))
            logger.info("ESA WorldCover 2021 metrics: %s", wc_metrics)
            save_pickle(wc_areas, MODELS_DIR / "worldcover_2021_areas.pkl", logger)
            save_pickle(wc_metrics, MODELS_DIR / "worldcover_2021_metrics.pkl", logger)
            analyzer.plot_land_cover_map(
                worldcover,
                ESA_WORLDCOVER_CLASSES,
                "ESA WorldCover 2021 Land Cover",
                FIGURES_DIR / "20_worldcover_map.png",
            )
        else:
            logger.warning("WorldCover raster not found at %s", LULC_FILE)

        if dynamic_world is not None and worldcover is not None:
            comparison = analyzer.compare_harmonized_classes(dynamic_world, worldcover)
            logger.info("Harmonized class comparison:\n%s", comparison.to_string(index=False))
            save_pickle(comparison, MODELS_DIR / "land_cover_harmonized_comparison.pkl", logger)
            analyzer.plot_class_comparison(comparison, FIGURES_DIR / "20_lulc_comparison.png")

        logger.info("\nLandscape Change Analysis Complete")
        ctx.results["analysis_type"] = "land_cover_comparison"


if __name__ == "__main__":
    main()
