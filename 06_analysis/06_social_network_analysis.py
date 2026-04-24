#!/usr/bin/env python3
# ============================================================================
# SCRIPT: 06_social_network_analysis.py
# PURPOSE: Social network analysis for matriarchal elephant groups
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
import networkx as nx
from scipy.spatial.distance import pdist, squareform

# Add python directory to path
sys.path.insert(0, str(Path(__file__).parent))

from config import (
    PROJECT_ROOT, PROCESSED_DATA_DIR, OUTPUTS_DIR, MODELS_DIR,
    REPORTS_DIR, FIGURES_DIR, params, TIMEZONE_STR, create_directories
)
from utils import (
    RunContext, setup_logging, save_parquet, save_pickle,
    progress_bar
)
from plotting_utils import (
    set_pub_style, save_figure, CB_PALETTE, get_cb_palette,
    add_map_elements, format_axes, label_panel,
    PLOT_SIZES, JOURNAL_SIZES,
)

warnings.filterwarnings('ignore')


# ============================================================================
# Co-location Analysis
# ============================================================================

def identify_co_locations(
    gdf: gpd.GeoDataFrame,
    spatial_threshold: float = 100.0,
    temporal_threshold: float = 15.0,
    logger: Optional[Any] = None
) -> pd.DataFrame:
    """
    Identify co-location events between elephants
    
    Args:
        gdf: GeoDataFrame with GPS locations
        spatial_threshold: Maximum distance for co-location (meters)
        temporal_threshold: Maximum time difference (minutes)
        logger: Logger instance
        
    Returns:
        DataFrame with co-location events
    """
    import geopandas as gpd
    
    co_locations = []
    
    # Get unique individuals
    individuals = gdf['id'].unique()
    
    if logger:
        logger.info(f"Identifying co-locations among {len(individuals)} individuals...")
    
    # For each pair of individuals
    for i, ind1 in enumerate(individuals):
        for ind2 in individuals[i+1:]:
            data1 = gdf[gdf['id'] == ind1].copy()
            data2 = gdf[gdf['id'] == ind2].copy()
            
            if len(data1) == 0 or len(data2) == 0:
                continue
            
            # Find temporally close points
            for idx1, row1 in data1.iterrows():
                time1 = row1['datetime_local']
                
                # Find points from ind2 within temporal window
                time_diff = (data2['datetime_local'] - time1).abs()
                temporal_mask = time_diff <= pd.Timedelta(minutes=temporal_threshold)
                
                if not temporal_mask.any():
                    continue
                
                close_points = data2[temporal_mask]
                
                # Check spatial distance
                for idx2, row2 in close_points.iterrows():
                    dist = row1.geometry.distance(row2.geometry)
                    
                    if dist <= spatial_threshold:
                        co_locations.append({
                            'individual_1': ind1,
                            'individual_2': ind2,
                            'datetime': time1,
                            'distance_m': dist,
                            'location_1': (row1.geometry.x, row1.geometry.y),
                            'location_2': (row2.geometry.x, row2.geometry.y)
                        })
    
    co_loc_df = pd.DataFrame(co_locations)
    
    if logger:
        logger.info(f"Found {len(co_loc_df)} co-location events")
    
    return co_loc_df


# ============================================================================
# Association Indices
# ============================================================================

def calculate_simple_ratio_index(
    co_locations: pd.DataFrame,
    gps_data: gpd.GeoDataFrame,
    logger: Optional[Any] = None
) -> pd.DataFrame:
    """
    Calculate Simple Ratio Index (SRI) for all pairs
    
    SRI = X / (X + YAB)
    where X = number of times together, YAB = times apart
    
    Args:
        co_locations: DataFrame with co-location events
        gps_data: GPS telemetry data
        logger: Logger instance
        
    Returns:
        DataFrame with association matrix
    """
    individuals = gps_data['id'].unique()
    n_inds = len(individuals)
    
    # Count observations per individual
    obs_counts = gps_data.groupby('id').size().to_dict()
    
    # Count co-locations per pair
    pair_counts = {}
    if len(co_locations) > 0:
        pair_counts = co_locations.groupby(['individual_1', 'individual_2']).size().to_dict()
    
    # Calculate SRI for each pair
    associations = []
    
    for i, ind1 in enumerate(individuals):
        for ind2 in individuals[i+1:]:
            # Times together
            together = pair_counts.get((ind1, ind2), 0)
            
            # Times apart (total observations - together)
            apart = obs_counts.get(ind1, 0) + obs_counts.get(ind2, 0) - 2 * together
            
            # SRI
            sri = together / (together + apart) if (together + apart) > 0 else 0
            
            associations.append({
                'individual_1': ind1,
                'individual_2': ind2,
                'together': together,
                'apart': apart,
                'sri': sri
            })
    
    assoc_df = pd.DataFrame(associations)
    
    if logger:
        logger.info(f"Calculated SRI for {len(assoc_df)} pairs")
        logger.info(f"Mean SRI: {assoc_df['sri'].mean():.3f}")
    
    return assoc_df


def create_association_matrix(
    associations: pd.DataFrame,
    individuals: List[str]
) -> pd.DataFrame:
    """
    Create association matrix from pairwise data
    
    Args:
        associations: DataFrame with pairwise associations
        individuals: List of individual IDs
        
    Returns:
        Association matrix as DataFrame
    """
    n = len(individuals)
    matrix = np.zeros((n, n))
    
    for _, row in associations.iterrows():
        i = individuals.index(row['individual_1'])
        j = individuals.index(row['individual_2'])
        matrix[i, j] = row['sri']
        matrix[j, i] = row['sri']
    
    return pd.DataFrame(matrix, index=individuals, columns=individuals)


# ============================================================================
# Network Construction and Analysis
# ============================================================================

def create_social_network(
    associations: pd.DataFrame,
    threshold: float = 0.0,
    logger: Optional[Any] = None
) -> nx.Graph:
    """
    Create social network from association data
    
    Args:
        associations: DataFrame with pairwise associations
        threshold: Minimum SRI for edge inclusion
        logger: Logger instance
        
    Returns:
        NetworkX graph
    """
    G = nx.Graph()
    
    # Add nodes
    individuals = set(associations['individual_1']) | set(associations['individual_2'])
    G.add_nodes_from(individuals)
    
    # Add edges
    for _, row in associations.iterrows():
        if row['sri'] >= threshold:
            G.add_edge(
                row['individual_1'],
                row['individual_2'],
                weight=row['sri'],
                together=row['together']
            )
    
    if logger:
        logger.info(f"Created network with {G.number_of_nodes()} nodes and {G.number_of_edges()} edges")
    
    return G


def calculate_network_metrics(
    G: nx.Graph,
    logger: Optional[Any] = None
) -> pd.DataFrame:
    """
    Calculate node-level network metrics
    
    Args:
        G: NetworkX graph
        logger: Logger instance
        
    Returns:
        DataFrame with metrics per individual
    """
    metrics = []
    betweenness = nx.betweenness_centrality(G) if G.number_of_nodes() > 0 else {}
    closeness = nx.closeness_centrality(G) if G.number_of_nodes() > 0 else {}
    eigenvector = {}
    if G.number_of_edges() > 0:
        try:
            eigenvector = nx.eigenvector_centrality(G, max_iter=1000)
        except Exception:
            eigenvector = {node: 0.0 for node in G.nodes()}
    
    for node in G.nodes():
        node_metrics = {
            'id': node,
            'degree': G.degree[node],
            'strength': sum(G[node][neighbor]['weight'] for neighbor in G.neighbors(node)),
            'betweenness': betweenness.get(node, 0.0),
            'closeness': closeness.get(node, 0.0),
            'eigenvector': eigenvector.get(node, 0.0),
        }
        metrics.append(node_metrics)
    
    metrics_df = pd.DataFrame(metrics)
    
    if logger:
        logger.info("Network metrics calculated:")
        logger.info(f"  Mean degree: {metrics_df['degree'].mean():.2f}")
        logger.info(f"  Mean betweenness: {metrics_df['betweenness'].mean():.4f}")
    
    return metrics_df


def calculate_global_metrics(
    G: nx.Graph,
    logger: Optional[Any] = None
) -> Dict[str, float]:
    """
    Calculate global network metrics
    
    Args:
        G: NetworkX graph
        logger: Logger instance
        
    Returns:
        Dictionary of global metrics
    """
    metrics = {
        'n_nodes': G.number_of_nodes(),
        'n_edges': G.number_of_edges(),
        'density': nx.density(G),
        'transitivity': nx.transitivity(G),
        'avg_clustering': nx.average_clustering(G, weight='weight') if G.number_of_edges() > 0 else 0,
        'avg_degree': np.mean([d for _, d in G.degree()]) if G.number_of_nodes() > 0 else 0
    }
    
    # Connected components
    if G.number_of_nodes() > 0:
        components = list(nx.connected_components(G))
        metrics['n_components'] = len(components)
        metrics['largest_component_size'] = max(len(c) for c in components)
    
    if logger:
        logger.info(f"Global network metrics:")
        logger.info(f"  Density: {metrics['density']:.3f}")
        logger.info(f"  Transitivity: {metrics['transitivity']:.3f}")
    
    return metrics


# ============================================================================
# Community Detection
# ============================================================================

def detect_communities(
    G: nx.Graph,
    method: str = 'louvain',
    logger: Optional[Any] = None
) -> Dict[str, Any]:
    """
    Detect communities in social network
    
    Args:
        G: NetworkX graph
        method: Community detection method ('louvain' or 'walktrap')
        logger: Logger instance
        
    Returns:
        Dictionary with community assignments
    """
    # Note: python-louvain needs to be installed
    try:
        if method == 'louvain':
            import community.community_louvain as community_louvain
            partition = community_louvain.best_partition(G, weight='weight')
        elif method == 'walktrap':
            # Walktrap not directly available, use label propagation as alternative
            partition = nx.algorithms.community.label_propagation_communities(G)
            partition = {node: i for i, comm in enumerate(partition) for node in comm}
        else:
            # Default to greedy modularity
            communities = nx.algorithms.community.greedy_modularity_communities(G, weight='weight')
            partition = {node: i for i, comm in enumerate(communities) for node in comm}
    except ImportError:
        if logger:
            logger.warning("Community detection libraries not available, using greedy modularity")
        communities = nx.algorithms.community.greedy_modularity_communities(G, weight='weight')
        partition = {node: i for i, comm in enumerate(communities) for node in comm}
    
    if logger:
        n_communities = len(set(partition.values()))
        logger.info(f"Detected {n_communities} communities")
    
    return partition


# ============================================================================
# Movement Synchrony
# ============================================================================

def calculate_movement_synchrony(
    gdf: gpd.GeoDataFrame,
    logger: Optional[Any] = None
) -> pd.DataFrame:
    """
    Calculate pairwise movement synchrony
    
    Args:
        gdf: GeoDataFrame with GPS locations and movement metrics
        logger: Logger instance
        
    Returns:
        DataFrame with pairwise synchrony metrics
    """
    individuals = gdf['id'].unique()
    synchrony_results = []
    
    for i, ind1 in enumerate(individuals):
        for ind2 in individuals[i+1:]:
            data1 = gdf[gdf['id'] == ind1].sort_values('datetime_local')
            data2 = gdf[gdf['id'] == ind2].sort_values('datetime_local')
            
            if len(data1) < 10 or len(data2) < 10:
                continue
            
            # Calculate correlation in movement metrics
            if 'speed_kmh' in data1.columns and 'speed_kmh' in data2.columns:
                # Find overlapping time periods
                common_times = pd.merge(
                    data1[['datetime_local', 'speed_kmh']],
                    data2[['datetime_local', 'speed_kmh']],
                    on='datetime_local',
                    suffixes=('_1', '_2')
                )
                
                if len(common_times) > 5:
                    corr = common_times['speed_kmh_1'].corr(common_times['speed_kmh_2'])
                    
                    synchrony_results.append({
                        'individual_1': ind1,
                        'individual_2': ind2,
                        'speed_correlation': corr,
                        'n_overlapping_points': len(common_times)
                    })
    
    sync_df = pd.DataFrame(synchrony_results)
    
    if logger:
        logger.info(f"Calculated movement synchrony for {len(sync_df)} pairs")
        if len(sync_df) > 0:
            logger.info(f"  Mean speed correlation: {sync_df['speed_correlation'].mean():.3f}")
    
    return sync_df


# ============================================================================
# Visualization
# ============================================================================

def plot_social_network(
    G: nx.Graph,
    partition: Dict[str, int],
    output_path: Path,
    logger: Optional[Any] = None
):
    """
    Plot social network

    Args:
        G: NetworkX graph
        partition: Community assignments
        output_path: Output file path
        logger: Logger instance
    """
    set_pub_style()

    fig, ax = plt.subplots(figsize=JOURNAL_SIZES["1.5col_tall"])

    # Get node colors from communities
    n_communities = len(set(partition.values()))
    community_colors = get_cb_palette(n_communities)
    node_colors = [community_colors[partition[node]] for node in G.nodes()]

    # Get edge widths from weights
    edge_widths = [G[u][v]['weight'] * 5 for u, v in G.edges()]

    n_nodes = len(G.nodes())
    node_size = max(120, min(600, 2400 // max(n_nodes, 1)))

    # Layout — fixed seed for reproducibility
    pos = nx.spring_layout(G, k=2.5, iterations=80, seed=42)

    # Draw edges first (behind nodes)
    edge_widths = [max(0.4, G[u][v].get('weight', 0.1) * 4) for u, v in G.edges()]
    nx.draw_networkx_edges(
        G, pos,
        width=edge_widths,
        alpha=0.45,
        edge_color='0.5',
        ax=ax,
    )

    # Draw nodes
    nx.draw_networkx_nodes(
        G, pos,
        node_color=node_colors,
        node_size=node_size,
        alpha=0.92,
        linewidths=0.6,
        edgecolors='white',
        ax=ax,
    )

    # Draw labels
    nx.draw_networkx_labels(
        G, pos,
        font_size=7,
        font_weight='bold',
        font_color='white',
        ax=ax,
    )

    ax.set_title('Elephant Social Network', fontsize=9, fontweight='bold')
    ax.axis('off')

    # Community legend
    comm_ids = sorted(set(partition.values()))
    handles = [
        plt.Line2D([0], [0], marker='o', color='w',
                   markerfacecolor=community_colors[c], markersize=5,
                   label=f'Community {c + 1}')
        for c in comm_ids
    ]
    ax.legend(handles=handles, loc='lower right', fontsize=7,
              framealpha=0.9, edgecolor='0.8')
    label_panel(ax, 'A', x=0.0, y=1.0)

    save_figure(fig, output_path.with_suffix(''), dpi=300)

    if logger:
        logger.info(f"Saved network plot to {output_path}")


# ============================================================================
# Main Function
# ============================================================================

def main():
    """Main analysis function"""
    
    # Create directories
    create_directories()
    
    # Initialize run context
    with RunContext(
        script_id="06_social_network_analysis",
        project_root=PROJECT_ROOT,
        seed=params.seed,
        timezone=TIMEZONE_STR
    ) as ctx:
        
        logger = ctx.logger
        logger.info("=" * 60)
        logger.info("Social Network Analysis Pipeline")
        logger.info("=" * 60)
        
        # Load movement data
        logger.info("\nLoading movement data...")
        
        movement_file = PROCESSED_DATA_DIR / "movement_metrics.parquet"
        if not movement_file.exists():
            movement_file = PROCESSED_DATA_DIR / "clean_gps_data.parquet"
        
        if not movement_file.exists():
            logger.error("Movement data not found. Run previous scripts first.")
            raise FileNotFoundError("Movement data not found")
        
        # Load data
        import geopandas as gpd
        movement_df = pd.read_parquet(movement_file)
        gdf = gpd.GeoDataFrame(
            movement_df,
            geometry=gpd.points_from_xy(movement_df.longitude, movement_df.latitude),
            crs="EPSG:4326"
        )
        gdf = gdf.to_crs("EPSG:5266")
        
        logger.info(f"Loaded {len(gdf)} GPS locations for {gdf['id'].nunique()} individuals")
        
        # Identify co-locations
        logger.info("\nIdentifying co-location events...")
        co_locations = identify_co_locations(
            gdf,
            spatial_threshold=params.spatial_threshold_m,
            temporal_threshold=params.temporal_threshold_min,
            logger=logger
        )
        
        # Calculate association indices
        logger.info("\nCalculating association indices (SRI)...")
        associations = calculate_simple_ratio_index(co_locations, gdf, logger)
        
        # Create association matrix
        individuals = gdf['id'].unique().tolist()
        assoc_matrix = create_association_matrix(associations, individuals)
        
        # Create social network
        logger.info("\nBuilding social network...")
        network = create_social_network(associations, threshold=0.0, logger=logger)
        
        # Calculate network metrics
        logger.info("\nCalculating network metrics...")
        node_metrics = calculate_network_metrics(network, logger)
        global_metrics = calculate_global_metrics(network, logger)
        
        # Detect communities
        logger.info("\nDetecting communities...")
        partition = detect_communities(network, method='louvain', logger=logger)
        
        # Calculate movement synchrony
        logger.info("\nCalculating movement synchrony...")
        synchrony = calculate_movement_synchrony(gdf, logger)
        
        # Visualizations
        logger.info("\nCreating visualizations...")
        
        plot_social_network(
            network,
            partition,
            FIGURES_DIR / "06_social_network.png",
            logger
        )
        
        # Summary statistics
        summary = {
            'n_individuals': len(individuals),
            'n_co_locations': len(co_locations),
            'n_associations': len(associations),
            'global_metrics': global_metrics,
            'node_metrics': node_metrics.to_dict('records'),
            'n_communities': len(set(partition.values())),
            'communities': partition,
            'synchrony': synchrony.to_dict('records') if len(synchrony) > 0 else []
        }
        
        logger.info(f"\nSocial Network Summary:")
        logger.info(f"  Individuals: {summary['n_individuals']}")
        logger.info(f"  Co-location events: {summary['n_co_locations']}")
        logger.info(f"  Communities detected: {summary['n_communities']}")
        
        # Save outputs
        logger.info("\nSaving outputs...")
        
        # Save association data
        save_parquet(
            associations,
            PROCESSED_DATA_DIR / "association_matrix.parquet",
            logger
        )
        
        # Save co-locations
        if len(co_locations) > 0:
            save_parquet(
                co_locations,
                PROCESSED_DATA_DIR / "co_locations.parquet",
                logger
            )
        
        # Save network
        save_pickle(
            network,
            MODELS_DIR / "social_network.pkl",
            logger
        )
        save_pickle(
            summary,
            MODELS_DIR / "social_network_summary.pkl",
            logger,
        )
        
        # Save QA report
        qa_report = {
            "timestamp": str(ctx.start_time),
            "summary": summary,
            "output_files": [
                str(PROCESSED_DATA_DIR / "association_matrix.parquet"),
                str(MODELS_DIR / "social_network.pkl"),
                str(MODELS_DIR / "social_network_summary.pkl"),
            ]
        }
        
        save_pickle(
            qa_report,
            REPORTS_DIR / "social_network_qa_report.pkl",
            logger
        )
        
        # Update context results
        ctx.results["summary"] = summary
        ctx.results["network_created"] = network.number_of_nodes() > 0
        
        logger.info("\n" + "=" * 60)
        logger.info("Social Network Analysis Complete!")
        logger.info("=" * 60)


if __name__ == "__main__":
    main()
