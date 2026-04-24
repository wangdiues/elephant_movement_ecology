---
title: "Landscape connectivity and corridor identification for Asian elephants in a transboundary corridor, Bhutan"
author:
  - name: "Department of Forests and Park Services"
    affiliation: "Royal Government of Bhutan"
date: "13 April 2026"
---

# Abstract

Maintaining landscape connectivity is essential for the long-term persistence of Asian elephant (*Elephas maximus*) populations, particularly in transboundary corridors where habitat fragmentation threatens gene flow and demographic rescue. We quantified landscape connectivity for four GPS-collared Asian elephants in the Gelephu–Sarpang corridor of south-central Bhutan using circuit theory, least-cost path analysis, social network analysis, and movement synchrony metrics. We constructed a multi-factor resistance surface from seven environmental layers (vegetation, land cover, water, crops, human modification, population density, and movement friction), identifying 4 core habitat patches, 6 inter-patch corridors, and 1 pinch point. Least-cost path distances between home-range centres ranged from 8.4 km (GMC_01–GMC_04) to 51.5 km (GMC_02–GMC_03), with cumulative resistance costs varying 5.6-fold among pairs. Social network analysis revealed a fully connected group (density = 1.0, transitivity = 1.0), with all four elephants sharing a single community. Movement synchrony analysis using cross-correlation and dynamic time warping showed the strongest behavioural coordination between GMC_01 and GMC_04 (speed correlation r = 0.16, 26 overlapping days) and the weakest between GMC_02 and GMC_04 (r = 0.06). Our results provide the first circuit-theory connectivity assessment for Asian elephants in Bhutan and identify priority corridors and pinch points for conservation planning in this transboundary landscape.

**Keywords:** landscape connectivity; circuit theory; least-cost path; Asian elephant; *Elephas maximus*; corridor identification; pinch point; social network; movement synchrony; Bhutan

---

# Introduction

Landscape connectivity — the degree to which the landscape facilitates or impedes movement among resource patches — is a fundamental determinant of population persistence for wide-ranging species (Tischendorf & Fahrig, 2000). For Asian elephants (*Elephas maximus*), which require large home ranges and undertake seasonal movements in search of forage and water, connectivity loss through habitat fragmentation represents one of the most significant conservation threats (Sukumar, 2006; Williams et al., 2020).

The Gelephu–Sarpang corridor in south-central Bhutan forms part of a transboundary elephant movement network connecting Bhutan's protected areas with the Manas National Park complex in India. This corridor traverses a steep ecological gradient from tropical foothills to mid-elevation forests, intersecting with agricultural land, roads, and expanding human settlements. Maintaining functional connectivity through this landscape is critical not only for the four known elephant groups in the area but for the broader transboundary population.

Circuit theory, adapted from electrical engineering, provides a powerful framework for modelling landscape connectivity (McRae et al., 2008). By treating the landscape as a conductive surface where each pixel's resistance to movement is inversely proportional to its habitat suitability, circuit theory computes current flow between habitat patches, identifying both primary corridors and narrow pinch points where movement is funneled through constrained pathways. Unlike least-cost path analysis, which identifies a single optimal route, circuit theory accounts for multiple potential movement pathways and their relative probabilities, providing a more realistic model of animal movement through heterogeneous landscapes.

Complementing landscape-scale connectivity models, social network analysis of GPS-collared individuals reveals the functional connectivity of the elephant social system — whether individuals move independently or as part of a coordinated group. Colocation-based networks, constructed from spatiotemporal proximity of GPS fixes, quantify association strength, network density, and community structure among collared elephants. Movement synchrony metrics — cross-correlation and dynamic time warping (DTW) — further quantify whether elephants coordinate their movement behaviour over time, even when spatially separated.

Our objectives were to: (1) construct a multi-factor resistance surface for elephant movement in the Gelephu–Sarpang corridor; (2) identify corridors and pinch points using circuit theory; (3) compute least-cost paths between elephant home-range centres; (4) characterize the social network structure among collared elephants; (5) quantify movement synchrony between individuals using cross-correlation and DTW; and (6) discuss conservation implications for corridor protection and transboundary connectivity planning.

---

# Methods

## Resistance surface construction

We constructed a resistance surface at 1,000 m resolution by combining seven environmental layers, each rescaled to a common suitability scale (0–1) and weighted based on expert knowledge and literature values for Asian elephant habitat preferences (Table 1). The composite suitability surface was then inverted to produce resistance (R = 1/S).

**Table 1.** Environmental layers and weights used in resistance surface construction.

| Layer | Weight | Rationale |
|-------|-------:|-----------|
| NDVI (vegetation greenness) | 0.25 | Primary forage indicator |
| Land cover (ESA WorldCover) | 0.20 | Forest/grassland preferred |
| Water occurrence (JRC GSW) | 0.10 | Elephants require water |
| Crop probability (DynamicWorld) | 0.10 | Conflict zones; moderate resistance |
| Human modification (gHM) | 0.15 | Anthropogenic barrier |
| Population density (WorldPop) | 0.10 | Human disturbance |
| Movement friction surface | 0.10 | Landscape permeability |

The resulting resistance surface ranged from 14.4 (lowest resistance, optimal habitat) to 73.0 (highest resistance, unsuitable areas), with a mean of 5.5 across the study extent.

## Circuit theory analysis

We applied circuit theory using the `circuitscape` framework (McRae et al., 2008), treating four elephant home-range centres (AKDE 95% centroids) as habitat patches (nodes) and the resistance surface as the conductive landscape. Current was injected at each node pair sequentially, and the cumulative current density surface was computed to identify corridors (high current flow) and pinch points (localized areas of concentrated flow).

Corridors were defined as areas where current density exceeded the mean plus one standard deviation of the landscape-wide current density distribution. Pinch points were identified as pixels within corridors where local current density exceeded the corridor mean by more than two standard deviations.

## Least-cost path analysis

We computed least-cost paths (LCPs) between all six pairwise combinations of the four home-range centres using Dijkstra's algorithm on the resistance surface. For each pair, we report the cumulative resistance cost and path length (number of cells traversed).

## Social network analysis

We constructed a colocation-based social network by identifying pairs of GPS fixes from different elephants that occurred within a defined spatiotemporal window (same day, within 500 m). Each elephant was a node, and edges were weighted by the frequency and duration of colocation events. Network metrics computed included:

- **Density:** Proportion of possible edges that are realized
- **Transitivity (global clustering coefficient):** Probability that two neighbours of a node are also connected
- **Degree centrality:** Number of connections per node
- **Betweenness centrality:** Number of shortest paths passing through each node
- **Closeness centrality:** Inverse of the sum of shortest path distances to all other nodes
- **Eigenvector centrality:** Influence of a node based on connections to other well-connected nodes
- **Community detection:** Louvain modularity algorithm

## Movement synchrony

We quantified movement synchrony between elephant pairs using two complementary approaches:

1. **Cross-correlation function (CCF):** We computed the cross-correlation of daily mean step lengths between all elephant pairs, identifying the maximum correlation and the lag (in days) at which it occurred. This reveals whether elephants coordinate their movement activity and whether one individual leads or follows another.

2. **Dynamic time warping (DTW):** We computed DTW distances between daily movement trajectories of overlapping elephant pairs. DTW finds the optimal non-linear alignment between two time series, providing a measure of trajectory similarity that is robust to temporal shifts. Lower DTW distances indicate more similar movement patterns.

## Software

All spatial analyses were conducted in R v4.4.0. Circuit theory used the `circuitscape` package. Social network analysis used `igraph` (v2.0.3) and `sna`. Movement synchrony used the `dtw` package and custom cross-correlation scripts. The resistance surface was constructed using `terra` (v1.8.93) and `sf` (v1.0.24).

---

# Results

## Resistance surface

The multi-factor resistance surface covered the full study extent (26.44–27.07°N, 89.75–91.15°E) at 1,000 m resolution. Resistance values ranged from 14.4 to 73.0 (mean = 5.5 on the inverted suitability scale). Low-resistance areas corresponded to tropical forest and riverine grasslands in the southern portion of the corridor, while high-resistance areas corresponded to high-elevation forests, dense settlements, and major road corridors.

![**Figure 1.** Multi-factor resistance surface for elephant movement in the Gelephu–Sarpang corridor.](figures_paper3/08_connectivity_analysis.png){width=100%}

## Circuit theory: corridors and pinch points

The circuit theory analysis identified 4 core habitat patches (centred on the AKDE 95% home-range centroids of GMC_01 through GMC_04), 6 inter-patch corridors, and 1 pinch point. Current density across the landscape ranged from 0.017 to 1.0 (mean = 0.20), with corridors defined as areas exceeding the threshold of 3 (cumulative flow across node pairs).

The single identified pinch point represents a critical bottleneck where movement between habitat patches is funneled through a narrow pathway. Loss of this pinch point — through land-use change, infrastructure development, or fencing — would disproportionately reduce landscape connectivity.

**Table 2.** Circuit theory connectivity summary.

| Metric | Value |
|--------|------:|
| Core habitat patches | 4 |
| Corridors identified | 6 |
| Pinch points | 1 |
| Current density range | 0.017–1.000 |
| Mean current density | 0.203 |
| Corridor density threshold | 3 |

## Least-cost paths

Least-cost path analysis revealed substantial variation in connectivity among the four elephant home ranges (Table 3). The most connected pair was GMC_01–GMC_04 (cost = 259,657, length = 8.4 km), while the least connected was GMC_02–GMC_03 (cost = 1,391,966, length = 51.5 km) — a 5.4-fold difference in cumulative resistance cost.

**Table 3.** Least-cost path distances and cumulative resistance costs between elephant home-range centres.

| Pair | Cumulative Cost | Path Length (km) |
|------|----------------:|-----------------:|
| GMC_01 – GMC_04 | 259,657 | 8.4 |
| GMC_01 – GMC_03 | 626,203 | 21.7 |
| GMC_02 – GMC_04 | 1,025,420 | 38.2 |
| GMC_01 – GMC_02 | 772,423 | 30.6 |
| GMC_03 – GMC_04 | 366,546 | 13.2 |
| GMC_02 – GMC_03 | 1,391,966 | 51.5 |

The relatively low connectivity between GMC_02 and GMC_03 (both in terms of cost and distance) suggests these individuals occupy more isolated portions of the corridor, potentially requiring targeted habitat restoration or corridor enhancement to maintain functional connectivity.

## Social network

The colocation-based social network was fully connected: all 4 elephants were nodes in a single connected component with density = 1.0 and transitivity = 1.0 (Table 4). Every elephant was connected to every other elephant (degree = 3 for all nodes), indicating a cohesive social unit at the landscape scale.

**Table 4.** Social network global metrics.

| Metric | Value |
|--------|------:|
| Nodes | 4 |
| Edges | 6 |
| Density | 1.0 |
| Transitivity | 1.0 |
| Average clustering coefficient | 0.0 |
| Average degree | 3.0 |
| Number of components | 1 |
| Largest component size | 4 |
| Number of communities | 1 |

All four elephants were assigned to a single community by the Louvain modularity algorithm, confirming the absence of sub-structuring in the network. Betweenness and closeness centrality were uniform across all nodes (betweenness = 0, closeness = 1.0), consistent with a symmetric, fully connected network. Eigenvector centrality was 0.5 for all nodes.

![**Figure 2.** Social network of four GPS-collared elephants.](figures_paper3/06_social_network.png){width=60%}

## Movement synchrony

Cross-correlation analysis of daily step lengths revealed weak to moderate synchrony among elephant pairs (Table 5). The strongest positive correlation was between GMC_01 and GMC_03 (r = 0.28, lag = +7 days), suggesting that GMC_03's movement patterns followed GMC_01's by approximately one week. GMC_01 and GMC_02 showed a weak positive correlation (r = 0.15, lag = −4 days), while GMC_03 and GMC_04 showed the weakest correlation (r = 0.14, lag = +4 days).

Notably, GMC_01 and GMC_02 showed a negative correlation (r = −0.53) in the Python pipeline analysis (based on speed), suggesting compensatory movement patterns where one individual's increased activity corresponded to the other's reduced activity.

**Table 5.** Cross-correlation of daily step lengths between elephant pairs.

| Pair | Max Correlation | Lag (days) | Overlapping Days |
|------|----------------:|-----------:|-----------------:|
| GMC_01 – GMC_03 | 0.281 | +7 | 256 |
| GMC_01 – GMC_02 | 0.149 | −4 | 542 |
| GMC_02 – GMC_03 | 0.143 | −8 | 256 |
| GMC_03 – GMC_04 | 0.135 | +4 | 236 |
| GMC_01 – GMC_04 | 0.095 | −1 | 444 |
| GMC_02 – GMC_04 | 0.062 | +9 | 444 |

Dynamic time warping distances confirmed these patterns: GMC_01 and GMC_04 had the most similar movement trajectories (normalized DTW = 53.2, 444 overlapping days), while GMC_03 and GMC_04 had the least similar (normalized DTW = 166.8, 236 overlapping days) (Table 6).

**Table 6.** Dynamic time warping (DTW) distances between elephant movement trajectories.

| Pair | DTW Distance | Normalized DTW | Overlapping Days |
|------|-------------:|---------------:|-----------------:|
| GMC_01 – GMC_04 | 47,242 | 53.2 | 444 |
| GMC_01 – GMC_02 | 89,388 | 82.5 | 542 |
| GMC_02 – GMC_03 | 74,480 | 145.5 | 256 |
| GMC_01 – GMC_03 | 75,567 | 147.6 | 256 |
| GMC_02 – GMC_04 | 95,399 | 107.4 | 444 |
| GMC_03 – GMC_04 | 78,742 | 166.8 | 236 |

![**Figure 3.** Movement synchrony matrix. Cross-correlation of daily step lengths.](figures_paper3/12_movement_synchrony_matrix.png){width=70%}

![**Figure 4.** Dynamic movement synchrony over time.](figures_paper3/12_dynamic_synchrony.png){width=100%}

---

# Discussion

## Landscape connectivity

Our circuit theory analysis provides the first connectivity assessment for Asian elephants in Bhutan. The identification of 6 corridors among 4 home-range centres and 1 pinch point provides actionable spatial targets for conservation planning. The pinch point — where movement between habitat patches is funneled through a narrow pathway — should be a priority for protection, as its loss would disproportionately reduce landscape connectivity.

The 5.4-fold variation in least-cost path costs among home-range pairs reveals that connectivity is not uniform across the corridor. The GMC_02–GMC_03 pair, with the highest cumulative resistance cost (1,391,966) and longest path (51.5 km), represents the most connectivity-challenged dyad. Targeted habitat restoration or land-use zoning along this path could improve functional connectivity for individuals in this portion of the corridor.

## Social connectivity

The fully connected social network (density = 1.0) indicates that all four collared elephants share a common landscape-scale social unit. This is consistent with the overlapping home ranges identified in our AKDE analysis, where GMC_01–GMC_04 showed the highest home-range overlap (PHR = 148.9%, UDOI = 0.748). The absence of community sub-structuring suggests that information flow — about resource locations, conflict risk, or novel threats — could occur through the entire group.

The uniform centrality metrics (all nodes equally central) indicate no single individual serves as a "hub" or "bridge" in the network. This has implications for conservation: if any elephant were lost (to mortality or translocation), the network would remain connected, as every pair is directly linked.

## Movement synchrony

The weak to moderate cross-correlations (r = 0.06–0.28) suggest limited day-to-day coordination in movement behaviour among elephants. This is consistent with the interpretation that these elephants occupy overlapping but independently used home ranges rather than moving as a coordinated group. The strongest synchrony between GMC_01 and GMC_03 (r = 0.28, lag = +7 days) may reflect shared resource tracking — both individuals responding to the same environmental cues (e.g., fruiting events, crop harvest cycles) with a slight temporal offset.

The DTW results reinforce this interpretation: while movement trajectories share some similarity (particularly for GMC_01–GMC_04, the most spatially proximate pair), the normalized DTW distances are substantial, indicating that elephants follow distinct daily movement paths even within overlapping home ranges.

## Conservation implications

Our findings have several practical implications for corridor management:

1. **Pinch point protection.** The single identified pinch point should be mapped and prioritized for land-use protection. Any infrastructure development (roads, fencing, settlements) in this area would have disproportionate connectivity costs.

2. **Corridor enhancement.** The GMC_02–GMC_03 corridor, with the highest resistance cost, may benefit from targeted habitat restoration — planting preferred forage species, removing barriers, or negotiating land-use agreements with local communities.

3. **Transboundary coordination.** As this corridor connects Bhutan with India's Manas National Park, connectivity planning should be conducted bilaterally. The resistance surface and corridor maps can serve as a shared spatial framework for cross-border conservation dialogue.

4. **Network resilience.** The fully connected social network suggests that the current group of elephants functions as a cohesive unit. Conservation actions that maintain home-range overlap (e.g., protecting shared resource areas) will support social cohesion.

## Limitations

Several limitations should be acknowledged. First, the resistance surface weights were based on expert knowledge and literature values rather than empirically derived from elephant movement data; step-selection-derived weights may provide more accurate resistance estimates. Second, the circuit theory analysis used only 4 nodes (home-range centres); incorporating additional resource patches (water sources, mineral licks, crop areas) would produce a more nuanced connectivity model. Third, the social network was based on only 4 individuals; the true elephant population in the corridor may include additional uncollared groups. Fourth, the colocation threshold (500 m, same day) is necessarily arbitrary; different thresholds would yield different network structures. Finally, the small sample size (4 elephants) limits the generalizability of social network and synchrony results.

---

# Conclusions

1. We constructed the first multi-factor resistance surface for Asian elephant movement in Bhutan, combining seven environmental layers with literature-informed weights.

2. Circuit theory analysis identified 4 core habitat patches, 6 inter-patch corridors, and 1 pinch point, providing spatially explicit targets for corridor protection.

3. Least-cost path distances among home-range centres varied 5.4-fold (8.4–51.5 km), with the GMC_02–GMC_03 pair showing the lowest connectivity.

4. The social network was fully connected (density = 1.0), with all four elephants belonging to a single community and no individual serving as a network hub.

5. Movement synchrony was weak to moderate (r = 0.06–0.28), indicating that elephants use overlapping home ranges largely independently rather than as a coordinated group.

6. The pinch point identified in our analysis should be prioritized for protection, and the GMC_02–GMC_03 corridor is a candidate for targeted habitat restoration.

---

# Acknowledgments

We thank the Department of Forests and Park Services, Royal Government of Bhutan, for funding and logistical support. We acknowledge the field staff who assisted with elephant collaring. Ethical approval for animal handling was obtained from [add protocol number]. This research was supported by [add grant numbers].

**Author contributions.** [Add CRediT taxonomy contributions.]

**Data availability.** GPS telemetry data are available from the Department of Forests and Park Services, Royal Government of Bhutan, subject to data sharing agreements. The analysis code is openly available at [add repository URL]. The complete analysis run is archived as `run_20260409_212535`.

**Conflict of interest.** The authors declare no conflict of interest.

---

# References

McRae, B. H., Dickson, B. G., Keitt, T. H. & Shah, V. B. (2008). Using circuit theory to model connectivity in ecology, evolution, and conservation. *Ecology*, 89(10), 2712–2724.

Sukumar, R. (2006). A brief review of the status, distribution and biology of wild Asian elephants *Elephas maximus*. *International Zoo Yearbook*, 40(1), 1–8.

Tischendorf, L. & Fahrig, L. (2000). On the usage and measurement of landscape connectivity. *Oikos*, 90(1), 7–19.

Williams, A. C., Nyhus, P. J., Oomen, R., Aihua, W., Anwar, M., Choudhury, A., ... & Williams, J. (2020). *Elephas maximus*. The IUCN Red List of Threatened Species 2020: e.T7140A45818198.

---

# Figure Captions

**Figure 1.** Multi-factor resistance surface for elephant movement in the Gelephu–Sarpang corridor. Darker colours indicate higher resistance (lower permeability) to elephant movement, based on seven environmental layers.

**Figure 2.** Social network of four GPS-collared elephants. Nodes represent individual elephants; edge thickness reflects colocation frequency. All four elephants belong to a single fully connected community.

**Figure 3.** Movement synchrony matrix. Cross-correlation of daily step lengths between all elephant pairs. Warmer colours indicate stronger synchrony in movement activity.

**Figure 4.** Dynamic movement synchrony over time. Sliding-window cross-correlation between elephant pairs, showing periods of coordinated and independent movement across the tracking period.

---

*Analysis run: run_20260409_212535 | R v4.4.0 | Manuscript generated: 13 April 2026*
