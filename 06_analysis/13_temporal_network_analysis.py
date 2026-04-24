#!/usr/bin/env python3
# ============================================================================
# SCRIPT: 13_temporal_network_analysis.py
# PURPOSE: Temporal social network analysis for elephant groups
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
import networkx as nx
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
# TEMPORAL NETWORK ANALYSIS
# ============================================================================

class TemporalNetworkAnalyzer:
    """
    Analyze temporal dynamics in elephant social networks.
    
    Implements:
    - Time-windowed network construction
    - Temporal network metrics
    - Network stability analysis
    - Community detection over time
    """
    
    def __init__(self, spatial_threshold: float = 100.0,
                 temporal_threshold: float = 15.0, seed: int = 42):
        self.spatial_threshold = spatial_threshold
        self.temporal_threshold = temporal_threshold
        self.seed = seed
        
    def build_temporal_networks(self, movement_data: pd.DataFrame,
                               time_window: str = '1M') -> Dict[str, nx.Graph]:
        """
        Build networks for each time window.
        
        Args:
            movement_data: GPS data with elephant IDs
            time_window: Pandas time window ('1M' = monthly, '1W' = weekly)
            
        Returns:
            Dictionary of time_window -> network
        """
        movement_data['datetime'] = pd.to_datetime(
            movement_data.get('datetime_local', movement_data.get('datetime'))
        )
        
        # Group by time windows
        movement_data['time_window'] = movement_data['datetime'].dt.to_period(time_window)
        
        temporal_networks = {}
        
        for window, window_data in movement_data.groupby('time_window'):
            if len(window_data) < 10:
                continue
            
            # Build network for this window
            G = self._build_static_network(window_data)
            
            if G.number_of_nodes() > 1:
                temporal_networks[str(window)] = G
        
        return temporal_networks
    
    def _build_static_network(self, window_data: pd.DataFrame) -> nx.Graph:
        """Build static network from time-windowed data."""
        elephants = window_data['id'].unique()
        G = nx.Graph()
        
        # Add nodes
        for ele in elephants:
            G.add_node(ele)
        
        # Calculate pairwise associations
        for i, ele1 in enumerate(elephants):
            for j, ele2 in enumerate(elephants):
                if i < j:
                    data1 = window_data[window_data['id'] == ele1]
                    data2 = window_data[window_data['id'] == ele2]
                    
                    # Count co-locations
                    n_colocations = 0
                    for _, row1 in data1.iterrows():
                        time_diff = abs((data2['datetime'] - row1['datetime']).dt.total_seconds() / 60)
                        spatial_diff = np.sqrt(
                            (data2['latitude'] - row1['latitude'])**2 +
                            (data2['longitude'] - row1['longitude'])**2
                        ) * 111000  # Convert to meters
                        
                        co_located = ((time_diff < self.temporal_threshold) &
                                    (spatial_diff < self.spatial_threshold))
                        n_colocations += co_located.sum()
                    
                    if n_colocations > 0:
                        G.add_edge(ele1, ele2, weight=n_colocations)
        
        return G
    
    def calculate_temporal_metrics(self, temporal_networks: Dict[str, nx.Graph]) -> pd.DataFrame:
        """
        Calculate network metrics over time.
        
        Args:
            temporal_networks: Dictionary of time_window -> network
            
        Returns:
            DataFrame with temporal network metrics
        """
        metrics_over_time = []
        
        for time_window, G in temporal_networks.items():
            if G.number_of_nodes() < 2:
                continue
            
            metrics = {
                'time_window': time_window,
                'n_nodes': G.number_of_nodes(),
                'n_edges': G.number_of_edges(),
                'density': nx.density(G),
                'avg_clustering': nx.average_clustering(G),
                'avg_path_length': nx.average_shortest_path_length(G) if nx.is_connected(G) else np.nan,
                'modularity': self._calculate_modularity(G),
                'avg_degree': np.mean([d for n, d in G.degree()]),
                'avg_betweenness': np.mean(list(nx.betweenness_centrality(G).values()))
            }
            
            # Node-level metrics
            for node in G.nodes():
                metrics[f'{node}_degree'] = G.degree(node)
                metrics[f'{node}_betweenness'] = nx.betweenness_centrality(G).get(node, 0)
            
            metrics_over_time.append(metrics)
        
        return pd.DataFrame(metrics_over_time)
    
    def _calculate_modularity(self, G: nx.Graph) -> float:
        """Calculate modularity using greedy community detection."""
        try:
            from community import best_partition
            partition = best_partition(G)
            from community import modularity
            return modularity(partition, G)
        except:
            return np.nan
    
    def detect_community_changes(self, temporal_networks: Dict[str, nx.Graph]) -> pd.DataFrame:
        """Detect how community structure changes over time."""
        community_changes = []
        
        prev_partition = None
        
        for time_window, G in temporal_networks.items():
            if G.number_of_nodes() < 2:
                continue
            
            try:
                from community import best_partition
                partition = best_partition(G)
                
                community_info = {
                    'time_window': time_window,
                    'n_communities': len(set(partition.values())),
                    'partition': partition
                }
                
                # Calculate stability from previous window
                if prev_partition is not None:
                    # Jaccard similarity of partitions
                    common_nodes = set(partition.keys()) & set(prev_partition.keys())
                    if common_nodes:
                        same_community = sum(
                            1 for node in common_nodes
                            if partition[node] == prev_partition[node]
                        )
                        community_info['stability'] = same_community / len(common_nodes)
                    else:
                        community_info['stability'] = np.nan
                else:
                    community_info['stability'] = np.nan
                
                community_changes.append(community_info)
                prev_partition = partition
                
            except:
                continue
        
        return pd.DataFrame(community_changes)
    
    def plot_network_evolution(self, temporal_networks: Dict[str, nx.Graph],
                              save_path: Path = None) -> plt.Figure:
        """Plot network evolution over time."""
        set_pub_style()
        n_windows = len(temporal_networks)
        if n_windows == 0:
            return None

        n_cols = min(3, n_windows)
        n_rows = (n_windows + n_cols - 1) // n_cols

        fig, axes = plt.subplots(n_rows, n_cols, figsize=JOURNAL_SIZES["2col_tall"])
        axes = axes.flatten() if n_windows > 1 else [axes]

        panel_letters = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'
        for idx, (time_window, G) in enumerate(temporal_networks.items()):
            ax = axes[idx]

            pos = nx.spring_layout(G, seed=self.seed)

            # Node sizes by degree
            degrees = [G.degree(n) for n in G.nodes()]
            node_sizes = [max(50, d * 100) for d in degrees]

            # Edge widths by weight
            edge_widths = [G[u][v].get('weight', 1) for u, v in G.edges()]
            edge_widths = [max(0.5, min(w / 10, 1.5)) for w in edge_widths]

            nx.draw_networkx_nodes(G, pos, node_size=node_sizes,
                                  node_color=CB_PALETTE[4], alpha=0.7, ax=ax)
            nx.draw_networkx_edges(G, pos, width=edge_widths, alpha=0.5, ax=ax)
            nx.draw_networkx_labels(G, pos, font_size=7, ax=ax)

            ax.set_title(f'{time_window}\nNodes: {G.number_of_nodes()}, Edges: {G.number_of_edges()}',
                        fontsize=7)
            ax.axis('off')
            if idx < len(panel_letters):
                label_panel(ax, panel_letters[idx])

        # Hide empty subplots
        for j in range(idx + 1, len(axes)):
            axes[j].set_visible(False)

        plt.suptitle('Temporal Network Evolution', fontsize=9, fontweight='bold', y=1.01)

        if save_path:
            save_figure(fig, Path(save_path).with_suffix(''), formats=['png'])
            print(f"Saved network evolution to {save_path}")

        return fig
    
    def plot_temporal_metrics(self, metrics_df: pd.DataFrame,
                             save_path: Path = None) -> plt.Figure:
        """Plot network metrics over time."""
        set_pub_style()
        fig, axes = plt.subplots(2, 2, figsize=JOURNAL_SIZES["2col_tall"])

        metrics_to_plot = ['density', 'avg_clustering', 'avg_path_length', 'modularity']
        titles = ['Network Density', 'Average Clustering', 'Average Path Length', 'Modularity']
        panel_letters = 'ABCD'

        for idx, (metric, title) in enumerate(zip(metrics_to_plot, titles)):
            ax = axes[idx // 2, idx % 2]

            if metric in metrics_df.columns:
                ax.plot(metrics_df['time_window'], metrics_df[metric],
                       color=CB_PALETTE[4], marker='o', linewidth=1.0, markersize=4)
                ax.set_title(title, fontsize=9)
                ax.set_ylabel(metric, fontsize=8)
                ax.tick_params(axis='x', rotation=45, labelsize=7)
                format_axes(ax, grid=True, grid_axis='y')
                label_panel(ax, panel_letters[idx])

        if save_path:
            save_figure(fig, Path(save_path).with_suffix(''), formats=['png'])
            print(f"Saved temporal metrics plot to {save_path}")

        return fig


# ============================================================================
# MAIN
# ============================================================================

def main():
    """Run temporal network analysis."""
    
    with RunContext(script_id="13_temporal_network_analysis") as ctx:
        logger = setup_logging(
            REPORTS_DIR / f"13_temporal_network_{pd.Timestamp.now().strftime('%Y%m%d_%H%M%S')}.log"
        )
        
        logger.info("=" * 60)
        logger.info("Temporal Social Network Analysis")
        logger.info("=" * 60)
        
        # Load data
        movement_file = PROCESSED_DATA_DIR / "clean_gps_data.parquet"
        
        if movement_file.exists():
            movement_data = pd.read_parquet(movement_file)
            logger.info(f"Loaded {len(movement_data)} records")
        else:
            logger.error("No movement data found.")
            return
        
        analyzer = TemporalNetworkAnalyzer(
            spatial_threshold=params.spatial_threshold_m,
            temporal_threshold=params.temporal_threshold_min
        )
        
        # Build temporal networks
        logger.info("\nBuilding temporal networks (monthly windows)...")
        temporal_networks = analyzer.build_temporal_networks(movement_data, time_window='1M')
        
        logger.info(f"Built {len(temporal_networks)} temporal networks")
        
        if len(temporal_networks) > 0:
            # Calculate metrics
            logger.info("\nCalculating temporal network metrics...")
            metrics_df = analyzer.calculate_temporal_metrics(temporal_networks)
            
            logger.info(f"\nTemporal Network Metrics:")
            logger.info(metrics_df[['time_window', 'n_nodes', 'n_edges', 'density', 'avg_clustering']].to_string())
            
            save_pickle(metrics_df, MODELS_DIR / "temporal_network_metrics.pkl", logger)
            
            # Detect community changes
            logger.info("\nDetecting community changes...")
            community_df = analyzer.detect_community_changes(temporal_networks)
            
            if len(community_df) > 0:
                logger.info(f"Community stability over time:")
                logger.info(community_df[['time_window', 'n_communities', 'stability']].to_string())
                
                save_pickle(community_df, MODELS_DIR / "community_changes.pkl", logger)
            
            # Plot network evolution
            analyzer.plot_network_evolution(
                temporal_networks,
                save_path=FIGURES_DIR / "13_network_evolution.png"
            )
            
            # Plot temporal metrics
            analyzer.plot_temporal_metrics(
                metrics_df,
                save_path=FIGURES_DIR / "13_temporal_network_metrics.png"
            )
        
        logger.info("\nTemporal Network Analysis Complete!")
        ctx.results["analysis_type"] = "temporal_network_analysis"


if __name__ == "__main__":
    main()
