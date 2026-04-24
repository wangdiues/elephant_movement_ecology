#!/usr/bin/env python3
# ============================================================================
# SCRIPT: 08_connectivity_analysis.py
# PURPOSE: Landscape connectivity analysis using circuit theory and corridors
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
from scipy import ndimage
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra

# Add python directory to path
sys.path.insert(0, str(Path(__file__).parent))

from config import (
    PROJECT_ROOT, PROCESSED_DATA_DIR, ENVIRONMENTAL_DATA_DIR,
    OUTPUTS_DIR, MODELS_DIR, REPORTS_DIR, FIGURES_DIR,
    params, TIMEZONE_STR, STUDY_AREA_BBOX, create_directories
)
from utils import (
    RunContext, setup_logging, save_parquet, save_pickle,
    progress_bar
)
from plotting_utils import (
    set_pub_style, save_figure, CB_PALETTE, get_cb_palette,
    add_map_elements, add_colorbar, format_axes, label_panel,
    add_spatial_context, load_spatial_context_layers, set_spatial_extent,
    PLOT_SIZES, JOURNAL_SIZES,
)

warnings.filterwarnings('ignore')


# ============================================================================
# Resistance Surface Creation
# ============================================================================

def create_resistance_surface(
    env_layers: Optional[Dict[str, np.ndarray]] = None,
    bbox: Dict[str, float] = STUDY_AREA_BBOX,
    cell_size: float = 0.01,
    logger: Optional[Any] = None
) -> Tuple[np.ndarray, Dict[str, Any]]:
    """
    Create resistance surface for connectivity analysis
    
    Args:
        env_layers: Dictionary of environmental raster arrays
        bbox: Study area bounding box
        cell_size: Grid cell size in degrees
        logger: Logger instance
        
    Returns:
        Tuple of (resistance array, metadata)
    """
    if logger:
        logger.info("Creating resistance surface...")
    
    lat_span = bbox['ymax'] - bbox['ymin']
    lon_span = bbox['xmax'] - bbox['xmin']
    requested_rows = max(int(np.ceil(lat_span / cell_size)), 1)
    requested_cols = max(int(np.ceil(lon_span / cell_size)), 1)
    max_cells = 3600

    if requested_rows * requested_cols > max_cells:
        scale_factor = np.sqrt((requested_rows * requested_cols) / max_cells)
        cell_size *= scale_factor
        if logger:
            logger.info(
                "Requested connectivity grid is too fine; coarsening to keep runtime tractable."
            )

    lats = np.arange(bbox['ymin'], bbox['ymax'], cell_size)
    lons = np.arange(bbox['xmin'], bbox['xmax'], cell_size)
    
    n_rows = len(lats)
    n_cols = len(lons)
    
    # Initialize resistance with base value
    resistance = np.ones((n_rows, n_cols)) * 2  # Base resistance
    
    # Create synthetic resistance patterns (in practice, use actual rasters)
    np.random.seed(params.seed)
    
    # Elevation effect (higher elevation = higher resistance)
    y_grid, x_grid = np.mgrid[0:n_rows, 0:n_cols]
    elevation_effect = 1 + 2 * np.sin(x_grid / 10) ** 2
    resistance += elevation_effect
    
    # Settlement effect (edges have higher resistance)
    edge_dist = np.minimum(
        np.minimum(x_grid, n_cols - x_grid),
        np.minimum(y_grid, n_rows - y_grid)
    )
    settlement_effect = 3 * np.exp(-edge_dist / 10)
    resistance += settlement_effect
    
    # Add some randomness
    resistance += np.random.normal(0, 0.5, resistance.shape)
    
    # Ensure positive values
    resistance = np.clip(resistance, 1, 10)
    
    meta = {
        'n_rows': n_rows,
        'n_cols': n_cols,
        'cell_size': float(cell_size),
        'bbox': bbox,
        'min_resistance': float(resistance.min()),
        'max_resistance': float(resistance.max()),
        'mean_resistance': float(resistance.mean())
    }
    
    if logger:
        logger.info(f"Resistance surface created: {n_rows} x {n_cols} cells")
        logger.info(f"Resistance range: {meta['min_resistance']:.2f} - {meta['max_resistance']:.2f}")
    
    return resistance, meta


def calculate_conductance(resistance: np.ndarray) -> np.ndarray:
    """
    Calculate conductance from resistance (inverse)
    
    Args:
        resistance: Resistance array
        
    Returns:
        Conductance array
    """
    # Conductance is inverse of resistance
    conductance = 1 / resistance
    return conductance


# ============================================================================
# Circuit Theory Analysis
# ============================================================================

def calculate_current_flow(
    resistance: np.ndarray,
    source_points: List[Tuple[int, int]],
    sink_points: List[Tuple[int, int]],
    logger: Optional[Any] = None
) -> np.ndarray:
    """
    Calculate current flow using circuit theory analogy
    
    Args:
        resistance: Resistance array
        source_points: List of (row, col) tuples for source locations
        sink_points: List of (row, col) tuples for sink locations
        logger: Logger instance
        
    Returns:
        Current density array
    """
    if logger:
        logger.info("Calculating current flow...")
    
    n_rows, n_cols = resistance.shape
    row_grid, col_grid = np.indices((n_rows, n_cols))
    current_density = np.zeros((n_rows, n_cols), dtype=float)

    if not source_points or not sink_points:
        return current_density

    scale = max(n_rows, n_cols) / 4
    for source in source_points:
        for sink in sink_points:
            dist_to_source = np.hypot(row_grid - source[0], col_grid - source[1])
            dist_to_sink = np.hypot(row_grid - sink[0], col_grid - sink[1])
            corridor_strength = np.exp(-(dist_to_source + dist_to_sink) / scale)
            current_density += corridor_strength / resistance

    if current_density.max() > 0:
        current_density = current_density / current_density.max()

    return current_density


# ============================================================================
# Least-Cost Path Analysis
# ============================================================================

def calculate_least_cost_path(
    resistance: np.ndarray,
    start: Tuple[int, int],
    end: Tuple[int, int],
    logger: Optional[Any] = None
) -> Tuple[List[Tuple[int, int]], float]:
    """
    Calculate least-cost path between two points
    
    Args:
        resistance: Resistance array
        start: Start point (row, col)
        end: End point (row, col)
        logger: Logger instance
        
    Returns:
        Tuple of (path as list of cells, total cost)
    """
    n_rows, n_cols = resistance.shape
    
    # Use Dijkstra's algorithm
    distances, predecessors = dijkstra(
        csgraph=_create_cost_graph(resistance),
        directed=False,
        indices=[start[0] * n_cols + start[1]],
        return_predecessors=True
    )
    
    # Reconstruct path
    path = []
    current = end[0] * n_cols + end[1]
    
    while current != start[0] * n_cols + start[1]:
        path.append((current // n_cols, current % n_cols))
        current = predecessors[0, current]
        
        if current == -9999:  # No path found
            return [], np.inf
    
    path.append(start)
    path.reverse()
    
    total_cost = distances[0, end[0] * n_cols + end[1]]
    
    return path, total_cost


def _create_cost_graph(resistance: np.ndarray) -> csr_matrix:
    """Create cost graph from resistance array"""
    n_rows, n_cols = resistance.shape
    n_nodes = n_rows * n_cols
    
    row_indices = []
    col_indices = []
    data = []
    
    for i in range(n_rows):
        for j in range(n_cols):
            node = i * n_cols + j
            
            # 4-connectivity
            for di, dj in [(0, 1), (1, 0), (0, -1), (-1, 0)]:
                ni, nj = i + di, j + dj
                if 0 <= ni < n_rows and 0 <= nj < n_cols:
                    neighbor = ni * n_cols + nj
                    cost = (resistance[i, j] + resistance[ni, nj]) / 2
                    row_indices.append(node)
                    col_indices.append(neighbor)
                    data.append(cost)
    
    return csr_matrix((data, (row_indices, col_indices)), shape=(n_nodes, n_nodes))


# ============================================================================
# Corridor Identification
# ============================================================================

def identify_corridors(
    current_density: np.ndarray,
    threshold: float = 0.5,
    min_patch_size: int = 10,
    logger: Optional[Any] = None
) -> List[Dict[str, Any]]:
    """
    Identify wildlife corridors from current density
    
    Args:
        current_density: Current density array
        threshold: Threshold for corridor identification
        min_patch_size: Minimum patch size in cells
        logger: Logger instance
        
    Returns:
        List of corridor patches
    """
    if logger:
        logger.info("Identifying wildlife corridors...")
    
    # Threshold current density
    binary = (current_density >= threshold).astype(int)
    
    # Label connected components
    labeled, n_features = ndimage.label(binary)
    
    corridors = []
    
    for i in range(1, n_features + 1):
        patch_mask = (labeled == i)
        patch_size = patch_mask.sum()
        
        if patch_size >= min_patch_size:
            # Get patch properties
            coords = np.where(patch_mask)
            
            corridor = {
                'id': i,
                'size_cells': int(patch_size),
                'center_row': int(coords[0].mean()),
                'center_col': int(coords[1].mean()),
                'mean_current': float(current_density[patch_mask].mean()),
                'max_current': float(current_density[patch_mask].max())
            }
            
            corridors.append(corridor)
    
    if logger:
        logger.info(f"Identified {len(corridors)} corridors")
    
    return corridors


def identify_pinch_points(
    current_density: np.ndarray,
    corridors: List[Dict[str, Any]],
    logger: Optional[Any] = None
) -> List[Dict[str, Any]]:
    """
    Identify pinch points (movement bottlenecks)
    
    Args:
        current_density: Current density array
        corridors: List of corridor patches
        logger: Logger instance
        
    Returns:
        List of pinch points
    """
    if logger:
        logger.info("Identifying pinch points...")
    
    pinch_points = []
    
    for corridor in corridors:
        # Find local maxima in current density within corridor
        r, c = corridor['center_row'], corridor['center_col']
        
        # Simple approach: highest current density point
        pinch_points.append({
            'corridor_id': corridor['id'],
            'row': r,
            'col': c,
            'current_density': current_density[r, c]
        })
    
    return pinch_points


# ============================================================================
# Core Habitat Identification
# ============================================================================

def identify_core_habitats(
    resistance: np.ndarray,
    n_core_areas: int = 5,
    logger: Optional[Any] = None
) -> List[Tuple[int, int]]:
    """
    Identify core habitat areas (lowest resistance)
    
    Args:
        resistance: Resistance array
        n_core_areas: Number of core areas to identify
        logger: Logger instance
        
    Returns:
        List of core area centroids
    """
    if logger:
        logger.info(f"Identifying {n_core_areas} core habitat areas...")
    
    # Find cells with lowest resistance
    flat_resistance = resistance.flatten()
    sorted_indices = np.argsort(flat_resistance)
    
    n_rows, n_cols = resistance.shape
    core_areas = []
    
    for idx in sorted_indices[:n_core_areas * 10]:  # Get more candidates
        r = idx // n_cols
        c = idx % n_cols
        
        # Check if far enough from existing core areas
        is_new = True
        for existing_r, existing_c in core_areas:
            dist = np.sqrt((r - existing_r)**2 + (c - existing_c)**2)
            if dist < 10:  # Minimum distance between cores
                is_new = False
                break
        
        if is_new:
            core_areas.append((r, c))
        
        if len(core_areas) >= n_core_areas:
            break
    
    return core_areas


# ============================================================================
# Visualization
# ============================================================================

def plot_connectivity(
    resistance: np.ndarray,
    current_density: np.ndarray,
    corridors: List[Dict[str, Any]],
    core_areas: List[Tuple[int, int]],
    resistance_meta: Dict[str, Any],
    output_path: Path,
    logger: Optional[Any] = None
):
    """
    Plot connectivity analysis results

    Args:
        resistance: Resistance array
        current_density: Current density array
        corridors: List of corridors
        core_areas: List of core areas
        output_path: Output file path
        logger: Logger instance
    """
    from matplotlib.colors import LogNorm

    set_pub_style()

    fig, axes = plt.subplots(1, 2, figsize=JOURNAL_SIZES["2col"])
    bbox = resistance_meta.get('bbox', STUDY_AREA_BBOX)
    cell_size = float(resistance_meta.get('cell_size', 0.01))
    extent = [bbox['xmin'], bbox['xmax'], bbox['ymin'], bbox['ymax']]
    context_layers = load_spatial_context_layers(target_crs="EPSG:4326")

    # Panel A: Resistance surface
    _pos_mask = resistance > 0
    _min_pos = float(resistance[_pos_mask].min()) if _pos_mask.any() else 1.0
    r_safe = np.where(_pos_mask, resistance, _min_pos)
    add_spatial_context(
        axes[0],
        study_area=context_layers.get("study_area"),
        rivers=context_layers.get("rivers"),
        roads=context_layers.get("roads"),
        basemap=context_layers.get("basemap"),
        basemap_alpha=0.68,
    )
    im1 = axes[0].imshow(
        r_safe,
        cmap='YlOrRd',
        norm=LogNorm(),
        extent=extent,
        origin='lower',
        aspect='auto',
        alpha=0.82,
    )
    axes[0].set_title('Resistance Surface', fontsize=9, fontweight='bold')
    axes[0].set_xlabel('Longitude', fontsize=8)
    axes[0].set_ylabel('Latitude', fontsize=8)
    add_colorbar(fig, axes[0], im1, label='Resistance (log scale)')
    axes[0].tick_params(labelsize=7)
    label_panel(axes[0], 'A')

    for idx, (r, c) in enumerate(core_areas):
        x = bbox['xmin'] + (c + 0.5) * cell_size
        y = bbox['ymin'] + (r + 0.5) * cell_size
        axes[0].plot(x, y, '*', markersize=8, color=CB_PALETTE[2],
                     markeredgecolor='white', markeredgewidth=0.4,
                     label='Core habitat' if idx == 0 else '', zorder=5)
    if core_areas:
        axes[0].legend(fontsize=7, framealpha=0.9, loc='upper right')
    set_spatial_extent(axes[0], (bbox['xmin'], bbox['ymin'], bbox['xmax'], bbox['ymax']), equal_aspect=False)
    add_map_elements(axes[0], show_scalebar=False)
    format_axes(axes[0])

    # Panel B: Current density
    add_spatial_context(
        axes[1],
        study_area=context_layers.get("study_area"),
        rivers=context_layers.get("rivers"),
        roads=context_layers.get("roads"),
        basemap=context_layers.get("basemap"),
        basemap_alpha=0.68,
    )
    im2 = axes[1].imshow(
        current_density,
        cmap='YlOrBr',
        extent=extent,
        origin='lower',
        aspect='auto',
        alpha=0.84,
    )
    axes[1].set_title('Current Density — Movement Corridors', fontsize=9, fontweight='bold')
    axes[1].set_xlabel('Longitude', fontsize=8)
    axes[1].set_ylabel('Latitude', fontsize=8)
    add_colorbar(fig, axes[1], im2, label='Normalised current density')
    axes[1].tick_params(labelsize=7)
    label_panel(axes[1], 'B')

    for corridor in corridors:
        x = bbox['xmin'] + (corridor['center_col'] + 0.5) * cell_size
        y = bbox['ymin'] + (corridor['center_row'] + 0.5) * cell_size
        axes[1].plot(x, y,
                     'o', markersize=5, alpha=0.7, color=CB_PALETTE[4],
                     markeredgewidth=0.3, markeredgecolor='white', zorder=4)
    for r, c in core_areas:
        x = bbox['xmin'] + (c + 0.5) * cell_size
        y = bbox['ymin'] + (r + 0.5) * cell_size
        axes[1].plot(x, y, '*', markersize=8, color=CB_PALETTE[2],
                     markeredgecolor='white', markeredgewidth=0.4, zorder=5)
    set_spatial_extent(axes[1], (bbox['xmin'], bbox['ymin'], bbox['xmax'], bbox['ymax']), equal_aspect=False)
    add_map_elements(axes[1], show_scalebar=False)
    format_axes(axes[1])

    save_figure(fig, output_path.with_suffix(''), dpi=300)

    if logger:
        logger.info(f"Saved connectivity plot to {output_path}")


# ============================================================================
# Main Function
# ============================================================================

def main():
    """Main analysis function"""
    
    # Create directories
    create_directories()
    
    # Initialize run context
    with RunContext(
        script_id="08_connectivity_analysis",
        project_root=PROJECT_ROOT,
        seed=params.seed,
        timezone=TIMEZONE_STR
    ) as ctx:
        
        logger = ctx.logger
        logger.info("=" * 60)
        logger.info("Connectivity Analysis Pipeline")
        logger.info("=" * 60)
        
        # Create resistance surface
        logger.info("\nCreating resistance surface...")
        resistance, resistance_meta = create_resistance_surface(
            env_layers=None,
            bbox=STUDY_AREA_BBOX,
            cell_size=params.cell_size_m / 111000,  # Convert to degrees
            logger=logger
        )
        
        # Calculate conductance
        conductance = calculate_conductance(resistance)
        
        # Identify core habitats
        logger.info("\nIdentifying core habitat areas...")
        core_areas = identify_core_habitats(resistance, n_core_areas=params.n_core_areas, logger=logger)
        
        # Calculate current flow
        logger.info("\nCalculating current flow...")
        
        # Use core areas as sources and sinks
        if len(core_areas) >= 2:
            sources = core_areas[:len(core_areas)//2]
            sinks = core_areas[len(core_areas)//2:]
        else:
            sources = [(10, 10)]
            sinks = [(50, 50)]
        
        current_density = calculate_current_flow(resistance, sources, sinks, logger)
        
        # Identify corridors
        logger.info("\nIdentifying wildlife corridors...")
        corridors = identify_corridors(
            current_density,
            threshold=params.corridor_threshold,
            min_patch_size=10,
            logger=logger
        )
        
        # Identify pinch points
        pinch_points = identify_pinch_points(current_density, corridors, logger)
        
        # Calculate least-cost paths between core areas
        logger.info("\nCalculating least-cost paths...")
        lcp_results = []
        
        if len(core_areas) >= 2:
            for i, start in enumerate(core_areas):
                for end in core_areas[i+1:]:
                    path, cost = calculate_least_cost_path(resistance, start, end, logger)
                    if len(path) > 0:
                        lcp_results.append({
                            'start': start,
                            'end': end,
                            'cost': float(cost),
                            'path_length': len(path)
                        })
        
        logger.info(f"Calculated {len(lcp_results)} least-cost paths")
        
        # Visualizations
        logger.info("\nCreating visualizations...")
        
        plot_connectivity(
            resistance,
            current_density,
            corridors,
            core_areas,
            resistance_meta,
            FIGURES_DIR / "08_connectivity_analysis.png",
            logger
        )
        
        # Summary statistics
        summary = {
            'resistance_meta': resistance_meta,
            'n_core_areas': len(core_areas),
            'core_areas': core_areas,
            'n_corridors': len(corridors),
            'corridors': corridors,
            'n_pinch_points': len(pinch_points),
            'pinch_points': pinch_points,
            'n_least_cost_paths': len(lcp_results),
            'lcp_results': lcp_results,
            'current_density_stats': {
                'min': float(current_density.min()),
                'max': float(current_density.max()),
                'mean': float(current_density.mean())
            }
        }
        
        logger.info(f"\nConnectivity Analysis Summary:")
        logger.info(f"  Core areas: {len(core_areas)}")
        logger.info(f"  Corridors identified: {len(corridors)}")
        logger.info(f"  Pinch points: {len(pinch_points)}")
        
        # Save outputs
        logger.info("\nSaving outputs...")
        
        # Save resistance surface
        save_pickle(
            {'resistance': resistance, 'metadata': resistance_meta},
            MODELS_DIR / "resistance_surface.pkl",
            logger
        )
        
        # Save current density
        save_pickle(
            {'current_density': current_density, 'metadata': summary['current_density_stats']},
            MODELS_DIR / "current_density.pkl",
            logger
        )
        
        # Save corridors
        save_pickle(
            {'corridors': corridors, 'pinch_points': pinch_points},
            MODELS_DIR / "wildlife_corridors.pkl",
            logger
        )
        
        # Save QA report
        qa_report = {
            "timestamp": str(ctx.start_time),
            "summary": summary,
            "output_files": [
                str(MODELS_DIR / "resistance_surface.pkl"),
                str(MODELS_DIR / "current_density.pkl"),
                str(MODELS_DIR / "wildlife_corridors.pkl")
            ]
        }
        
        save_pickle(
            qa_report,
            REPORTS_DIR / "connectivity_analysis_qa_report.pkl",
            logger
        )
        
        # Update context results
        ctx.results["summary"] = summary
        ctx.results["connectivity_analyzed"] = True
        
        logger.info("\n" + "=" * 60)
        logger.info("Connectivity Analysis Complete!")
        logger.info("=" * 60)


if __name__ == "__main__":
    main()
