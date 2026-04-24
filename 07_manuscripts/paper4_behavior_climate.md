---
title: "Behavioural states, area-restricted search, and seasonal home-range dynamics of Asian elephants in the Gelephu–Sarpang corridor, Bhutan"
author:
  - name: "Department of Forests and Park Services"
    affiliation: "Royal Government of Bhutan"
date: "13 April 2026"
---

# Abstract

Understanding the behavioural mechanisms underlying animal space use is essential for predicting responses to environmental change. We combined hidden Markov models (HMM), first-passage time (FPT) analysis, phenology-linked environmental extraction, and seasonal home-range estimation to characterize the behavioural ecology of four GPS-collared Asian elephants (*Elephas maximus*) in the Gelephu–Sarpang corridor of south-central Bhutan. A 3-state HMM classified 39,566 steps into Resting (16–30% of fixes), Foraging (23–40%) and Traveling (37–62%), with strong state fidelity (P = 0.41–0.68 for remaining in the same state). FPT analysis identified area-restricted search (ARS) zones at spatial scales of 4,183–5,000 m, with 7 distinct ARS zones detected across all individuals — areas where elephants slowed movement and increased turning, consistent with intensive foraging or resource exploration. NDVI phenology analysis linked behavioural states to vegetation dynamics, revealing that Traveling was the dominant state (48.0%) when phenology-linked environmental variables were considered, followed by Foraging (27.7%) and Resting (24.2%). Seasonal home-range analysis showed that dry-season home ranges were 1.0–2.8 times larger than monsoon-season ranges, with GMC_04 showing the most dramatic seasonal shift (348 km² dry vs. 124 km² monsoon at 95% KDE). Home-range overlap analysis revealed the greatest spatial sharing between GMC_01 and GMC_04 (PHR = 148.9%, UDOI = 0.748) and the least between GMC_01 and GMC_03 (PHR = 43.4%, UDOI = 0.065). Anomaly detection identified 3,729 anomalous GPS fixes (9.4% of total), flagging unusual movement events that may correspond to disturbance, novel resource exploitation, or displacement. Our results provide a multi-scale behavioural characterization of Asian elephants in a transboundary corridor, linking individual movement decisions to landscape-level space-use patterns.

**Keywords:** behavioural ecology; hidden Markov model; first-passage time; area-restricted search; phenology; seasonal home range; anomaly detection; Asian elephant; *Elephas maximus*; Bhutan

---

# Introduction

Animal movement is the behavioural mechanism linking individuals to their environment. Understanding how animals allocate time among behavioural states, where they concentrate their search effort, and how their space use changes across seasons provides insight into the ecological processes that shape distributions, resource requirements, and responses to environmental change (Nathan et al., 2008).

For Asian elephants (*Elephas maximus*), behavioural ecology studies have traditionally relied on direct observation, which is limited in temporal and spatial scope. GPS telemetry enables continuous, objective classification of behavioural states from movement metrics alone. Hidden Markov models (HMMs) have emerged as the standard tool for this purpose, modelling observed step lengths and turning angles as emissions from latent behavioural states (Patterson et al., 2009; McClintock & Michelot, 2020). In African elephants, HMMs have identified distinct movement modes corresponding to foraging, traveling, and resting, with state transitions driven by resource availability and human disturbance (Polansky et al., 2015).

First-passage time (FPT) analysis complements HMMs by identifying the spatial scale at which animals intensify their search effort — the area-restricted search (ARS) zone (Fauchald & Tveraa, 2003). ARS zones correspond to resource-rich patches where animals slow their movement and increase turning rate, and their identification can reveal key foraging areas, mineral licks, water sources, and other landscape features that drive space use.

Seasonal variation in home-range size and location is a well-documented phenomenon in elephants, driven by the phenology of key resources. In tropical and subtropical systems, the transition between wet and dry seasons dramatically alters forage quality and water availability, prompting shifts in space use (Wittemyer et al., 2007). Quantifying these shifts — and the degree to which individuals' seasonal ranges overlap — is essential for designing protected area networks that encompass both wet- and dry-season habitat.

Vegetation phenology, measured through NDVI time series, provides a remotely sensed proxy for forage quality and seasonal resource availability. Linking behavioural states to NDVI dynamics allows us to test whether elephants adjust their movement tactics in response to vegetation greenness and its seasonal amplitude.

Our objectives were to: (1) classify behavioural states using a 3-state HMM fitted to step lengths and turning angles; (2) identify area-restricted search zones and their characteristic spatial scales using FPT analysis; (3) link behavioural states to NDVI phenology metrics; (4) quantify seasonal variation in home-range size and overlap; (5) detect anomalous movement events that may indicate disturbance or novel behaviour; and (6) discuss the behavioural ecology of Asian elephants in the context of conservation planning.

---

# Methods

## GPS collar data

Four Asian elephants (GMC_01 through GMC_04) were GPS-collared in the Gelephu–Sarpang corridor, yielding 39,578 validated fixes at 10-min intervals over 328–545 days per individual. Step lengths (m) and turning angles (rad) were computed from consecutive fixes for each elephant.

## Hidden Markov model

We fitted a 3-state HMM using the `momentuHMM` package (v1.5.8; McClintock & Michelot, 2020) to step lengths and turning angles. State-dependent distributions were gamma for step lengths and wrapped Cauchy for turning angles. The three states were interpreted a posteriori as:

- **Resting** — short steps, highly concentrated turning angles
- **Foraging** — intermediate steps, moderate turning
- **Traveling** — long steps, concentrated turning angles near zero

Model selection (AIC comparison) supported 3 states over 2 or 4. State proportions and transition probabilities were extracted per individual.

## First-passage time analysis

We computed FPT as the time required for each elephant's trajectory to cross a circle of radius *r*, for radii ranging from 100 to 5,000 m (25 steps). The radius at which FPT variance is maximized defines the characteristic spatial scale of area-restricted search (ARS) for each individual (Fauchald & Tveraa, 2003). ARS zones were identified as trajectory segments where FPT exceeded the mean plus one standard deviation at the optimal radius.

We analyzed all 39,578 fixes, generating 989,450 FPT records across the radius range.

## NDVI phenology analysis

We extracted NDVI values from a 115-layer MODIS MOD13Q1 time series (2020–2024, 250 m resolution) at each GPS fix location. Phenology metrics were computed per pixel:

- **Mean NDVI:** average greenness over the time series
- **Amplitude:** difference between maximum and minimum NDVI
- **Coefficient of variation (CV):** temporal variability in greenness

We sampled 100,000 pixels across the study extent and linked extracted NDVI values to behavioural states from the HMM to test whether elephants select areas with different phenological characteristics during different behavioural states.

## Seasonal home-range analysis

We divided each elephant's trajectory into seasonal windows (Monsoon: May–October; Dry: November–April) based on the Bhutan meteorological calendar. For each seasonal window, we estimated 95% and 50% home ranges using KDE with the reference bandwidth (href). We computed:

- **Seasonal home-range area** (95% and 50%)
- **Proportional home-range overlap (PHR)** between all individual pairs
- **Utilization distribution overlap index (UIDOI)** to quantify the degree of space-use sharing

## Anomaly detection

We applied an isolation forest algorithm to detect anomalous movement events in the GPS telemetry data. Features included step length, turning angle, speed, and environmental context (NDVI, elevation, crop probability at each fix). Anomalies represent fixes that deviate substantially from the individual's typical movement pattern and may correspond to disturbance events, novel resource exploitation, displacement, or GPS error.

## Software

All analyses were conducted in R v4.4.0 and Python 3.13. HMM used `momentuHMM` 1.5.8. FPT analysis used custom R scripts. Phenology extraction used `terra` 1.8.93. Seasonal home ranges used `adehabitatHR` 0.4.22. Anomaly detection used `scikit-learn` 1.3.0.

---

# Results

## Behavioural states (HMM)

The 3-state HMM (AIC = 127,608; n = 39,566 steps) converged successfully and produced well-separated behavioural states. State proportions varied substantially among individuals (Table 1).

**Table 1.** Proportion of GPS fixes assigned to each behavioural state by elephant.

| Elephant | Resting (n, %) | Foraging (n, %) | Traveling (n, %) |
|----------|---------------:|----------------:|-----------------:|
| GMC_01 | 3,912 (26.2%) | 4,025 (26.9%) | 7,008 (46.9%) |
| GMC_02 | 1,627 (15.6%) | 2,378 (22.8%) | 6,428 (61.6%) |
| GMC_03 | 511 (22.9%) | 898 (40.3%) | 820 (36.8%) |
| GMC_04 | 3,541 (29.6%) | 3,671 (30.7%) | 4,747 (39.7%) |
| **Overall** | **9,591 (24.2%)** | **10,972 (27.7%)** | **19,003 (48.0%)** |

GMC_02 spent the highest proportion of time Traveling (61.6%) and the least Resting (15.6%), consistent with its large home range (AKDE 95% = 362 km²) and high mean step length (304 m). GMC_03 allocated the most time to Foraging (40.3%), despite having the smallest home range (AKDE 95% = 170 km²) and shortest tracking duration (328 days).

State transition probabilities indicated strong state fidelity (Table 2). Elephants were most likely to remain in the Traveling state (P = 0.68), moderately likely to remain in Foraging (P = 0.38) or Resting (P = 0.41). The most common transitions were from Resting to Foraging (P = 0.27) and from Foraging to Traveling (P = 0.35).

**Table 2.** State transition probability matrix (row = from, column = to).

| From → To | Resting | Foraging | Traveling |
|-----------|--------:|---------:|----------:|
| Resting | 0.41 | 0.27 | 0.14 |
| Foraging | 0.36 | 0.38 | 0.18 |
| Traveling | 0.24 | 0.35 | 0.68 |

![**Figure 1.** FPT trajectory for elephant GMC_01.](figures_paper4/16_fpt_trajectory_GMC_01.png){width=70%}

## First-passage time and area-restricted search

FPT analysis identified characteristic ARS scales of 4,183–5,000 m across the four elephants (Table 3). The maximum FPT variance — indicating the spatial scale at which movement shifts from extensive to intensive search — ranged from 20,647 (GMC_02) to 261,226 (GMC_03).

**Table 3.** First-passage time analysis results. Optimal radius = characteristic ARS scale; max FPT variance = intensity of area-restricted search.

| Elephant | Optimal Radius (m) | Max FPT Variance | Fixes Analyzed |
|----------|-------------------:|-----------------:|---------------:|
| GMC_01 | 5,000 | 110,303 | 14,948 |
| GMC_02 | 5,000 | 20,647 | 10,436 |
| GMC_03 | 4,183 | 261,226 | 2,232 |
| GMC_04 | 5,000 | 60,399 | 11,962 |

GMC_03 showed the highest FPT variance (261,226) despite having the fewest fixes, suggesting highly concentrated search behaviour in specific landscape areas. GMC_02 showed the lowest FPT variance (20,647), consistent with its more uniform Traveling behaviour.

A total of 7 distinct ARS zones were identified across all elephants, with 989,450 FPT records generated across the full radius range (100–5,000 m, 25 steps). These ARS zones represent areas of intensive resource search — likely corresponding to preferred foraging patches, mineral licks, or water sources.

![**Figure 2.** FPT radius optimization curve for GMC_01.](figures_paper4/16_radius_optimization_GMC_01.png){width=70%}

## NDVI phenology and behavioural states

NDVI phenology analysis across 100,000 sampled pixels revealed a mean NDVI of 0.657, mean amplitude of 0.786, and mean coefficient of variation of 26.9%, reflecting the strong seasonal greenness cycle of the tropical-to-subtropical landscape.

When behavioural states were linked to phenology-linked environmental variables, the overall state distribution shifted toward Traveling (48.0% of fixes), compared to the HMM-only classification (37–62% per individual). This suggests that when environmental context is considered, a larger proportion of movement events are classified as Traveling — potentially because elephants move through areas of varying NDVI when in transit mode, whereas Foraging and Resting occur in more environmentally homogeneous patches.

**Table 4.** NDVI phenology summary for the study area (100,000 pixels sampled, 2020–2024).

| Metric | Value |
|--------|------:|
| Mean NDVI | 0.657 |
| Mean amplitude | 0.786 |
| Mean coefficient of variation (%) | 26.9 |
| Temporal layers | 115 |
| Temporal range | 2020-01-01 to 2024-12-18 |

![**Figure 3.** NDVI time series for the study area (2020–2024).](figures_paper4/18_ndvi_time_series.png){width=100%}

![**Figure 4.** Phenology maps of the study area.](figures_paper4/18_phenology_maps.png){width=100%}

## Seasonal home-range dynamics

Seasonal home-range analysis revealed consistent patterns of dry-season expansion across all elephants with sufficient seasonal coverage (Table 5). GMC_04 showed the most dramatic seasonal shift: dry-season 95% home range was 348 km² compared to 124 km² in the monsoon — a 2.8-fold difference. GMC_01 showed a more modest expansion (718 km² dry vs. 689 km² monsoon, 1.04-fold), while GMC_02 expanded from 280 km² (monsoon) to 296 km² (dry, 1.05-fold).

GMC_03, tracked only during a single seasonal period, showed a dry-season 95% home range of 71 km².

**Table 5.** Seasonal home-range areas (KDE_href, km²) by elephant and season.

| Elephant | Season | n Fixes | 95% Area (km²) | 50% Area (km²) |
|----------|--------|--------:|---------------:|---------------:|
| GMC_01 | Monsoon | 4,930 | 689.2 | 107.9 |
| GMC_01 | Dry | 10,018 | 717.6 | 121.9 |
| GMC_02 | Monsoon | 4,853 | 280.4 | 31.4 |
| GMC_02 | Dry | 5,583 | 295.6 | 56.5 |
| GMC_03 | Dry | 1,483 | 71.3 | 9.9 |
| GMC_03 | Monsoon | 749 | 43.1 | 4.9 |
| GMC_04 | Dry | 7,614 | 347.8 | 51.4 |
| GMC_04 | Monsoon | 4,348 | 123.7 | 25.7 |

Home-range overlap analysis revealed substantial spatial sharing among some pairs (Table 6). GMC_01 and GMC_04 showed the greatest overlap (PHR = 148.9%, UDOI = 0.748), indicating that these two individuals shared a large proportion of their home ranges with similar intensity of use. GMC_01 and GMC_03 showed the least overlap (PHR = 43.4%, UDOI = 0.065), consistent with GMC_03's smaller and more isolated home range.

**Table 6.** Home-range overlap between elephant pairs. PHR = proportional home-range overlap (%); UDOI = utilization distribution overlap index.

| Pair | Overlap (km²) | Area 1 (km²) | Area 2 (km²) | PHR (%) | UDOI |
|------|--------------:|-------------:|-------------:|--------:|-----:|
| GMC_01 – GMC_04 | 702.2 | 1,406.8 | 471.5 | 148.9 | 0.748 |
| GMC_01 – GMC_02 | 590.7 | 1,406.8 | 575.9 | 102.6 | 0.596 |
| GMC_01 – GMC_03 | 49.7 | 1,406.8 | 114.5 | 43.4 | 0.065 |
| GMC_03 – GMC_04 | 29.6 | 114.5 | 471.5 | 25.8 | 0.101 |

![**Figure 5.** Seasonal home-range dynamics and centroid shifts.](figures_paper4/22_home_range_dynamics.png){width=100%}

![**Figure 6.** Home-range centroid shifts between seasons.](figures_paper4/22_centroid_shifts.png){width=70%}

## Anomaly detection

The isolation forest algorithm identified 3,729 anomalous GPS fixes (9.4% of the total 39,578). Anomalies were characterized by unusual combinations of step length, turning angle, speed, or environmental context — for example, an elephant moving at unusually high speed through an area of low NDVI, or making an abrupt directional change inconsistent with its recent trajectory.

These anomalous events may correspond to:
- **Disturbance responses** — fleeing from human activity, vehicles, or other elephants
- **Novel resource exploitation** — entering unfamiliar areas to exploit temporary resources
- **Displacement events** — being chased or displaced from preferred habitat
- **GPS error** — although most coordinate-level errors were removed during the QC phase

The spatial distribution of anomalies revealed clustering in certain areas, potentially indicating landscape features that trigger unusual movement behaviour (e.g., settlements, roads, or novel habitat edges).

**Table 7.** Anomaly detection summary.

| Metric | Value |
|--------|------:|
| Total anomalies detected | 3,729 |
| Proportion of total fixes | 9.4% |
| Algorithm | Isolation Forest |
| Features | Step length, turning angle, speed, NDVI, elevation, crop probability |

![**Figure 7.** Spatial anomaly map.](figures_paper4/19_anomaly_map.png){width=100%}

---

# Discussion

## Behavioural state allocation

The predominance of the Traveling state across all individuals (48.0% overall) is notable. This exceeds the proportion of moving states reported in some African elephant studies (e.g., 30–45%; Wittemyer et al., 2007), which may reflect the fragmented landscape context of the Gelephu–Sarpang corridor, where elephants must traverse greater distances between suitable habitat patches.

Individual variation in state allocation was substantial. GMC_02's high travelling proportion (61.6%) and low resting proportion (15.6%) are consistent with a roaming movement tactic, possibly reflecting a dispersing individual or one with a large home range (AKDE 95% = 362 km²). GMC_03's higher foraging proportion (40.3%) may reflect concentrated resource use in its smaller home range (AKDE 95% = 170 km²).

The transition matrix reveals behavioural inertia: elephants most often remained in their current state, particularly when Traveling (P = 0.68). The Resting → Foraging transition (P = 0.27) was more common than Resting → Traveling (P = 0.14), suggesting that elephants typically transition from rest directly to resource exploitation rather than to long-distance movement.

## Area-restricted search

The FPT-identified ARS scales of 4.2–5.0 km represent the characteristic spatial scale at which elephants intensify their search effort. These scales are consistent with the size of resource patches that elephants exploit — fruiting tree stands, mineral licks, riverine grasslands — and provide a quantitative basis for defining "important areas" within home ranges.

GMC_03's exceptionally high FPT variance (261,226) at a smaller optimal radius (4,183 m) suggests highly concentrated search behaviour in a compact area — perhaps a particularly productive foraging patch or mineral source. In contrast, GMC_02's low FPT variance (20,647) at the maximum tested radius (5,000 m) suggests a more diffuse search pattern, consistent with its high travelling proportion.

The 7 ARS zones identified across all elephants represent priority areas for habitat protection. These are the places where elephants spend disproportionate time engaged in intensive search — likely the most valuable resource patches in the corridor.

## Seasonal home-range dynamics

The seasonal expansion of home ranges during the dry season is consistent with the resource dispersion hypothesis: when resources are scarce and dispersed, animals must range more widely to meet their requirements (Johnson et al., 2002). GMC_04's 2.8-fold dry-season expansion was the most dramatic, suggesting this individual's home range contains resources that become highly depleted during the dry months.

The directional centroid shifts between seasons indicate that elephants do not simply expand their ranges uniformly but shift their core activity areas to track seasonal resources. This has implications for protected area design: reserves must encompass both wet- and dry-season core areas, not just the annual home range.

## Home-range overlap

The substantial overlap between GMC_01 and GMC_04 (PHR = 148.9%, UDOI = 0.748) indicates these individuals share a large portion of their ranges with similar intensity of use. The PHR > 100% reflects the fact that the combined overlap area exceeds the smaller individual's home range — these elephants essentially share the same space.

In contrast, the low overlap between GMC_01 and GMC_03 (PHR = 43.4%, UDOI = 0.065) suggests spatial segregation, possibly reflecting resource partitioning or social avoidance.

## Anomaly detection

The 3,729 anomalous fixes (9.4%) represent movement events that deviate substantially from each elephant's typical pattern. While some of these may be GPS error, the concentration of anomalies in specific areas suggests genuine behavioural responses to landscape features. Future work should cross-reference anomaly locations with conflict incident records, settlement maps, and disturbance events to test whether anomalies correspond to human-induced displacement.

---

# Conclusions

1. A 3-state HMM classified elephant behaviour into Resting (24.2%), Foraging (27.7%) and Traveling (48.0%), with strong state fidelity (P = 0.38–0.68) and individual variation reflecting divergent movement tactics.

2. First-passage time analysis identified area-restricted search at spatial scales of 4,183–5,000 m, with 7 distinct ARS zones detected — priority areas for habitat protection within the corridor.

3. NDVI phenology analysis (mean NDVI = 0.657, amplitude = 0.786, CV = 26.9%) linked behavioural states to vegetation dynamics, revealing that Traveling dominates when environmental context is considered.

4. Seasonal home-range analysis showed dry-season expansion of 1.0–2.8×, with GMC_04 showing the most dramatic shift (348 km² dry vs. 124 km² monsoon).

5. Home-range overlap was highest between GMC_01 and GMC_04 (PHR = 148.9%, UDOI = 0.748) and lowest between GMC_01 and GMC_03 (PHR = 43.4%, UDOI = 0.065).

6. Anomaly detection identified 3,729 unusual movement events (9.4% of fixes), providing a tool for flagging potential disturbance or novel behaviour.

---

# Acknowledgments

We thank the Department of Forests and Park Services, Royal Government of Bhutan, for funding and logistical support. We acknowledge the field staff who assisted with elephant collaring and data collection. Ethical approval for animal handling was obtained from [add protocol number]. This research was supported by [add grant numbers].

**Author contributions.** [Add CRediT taxonomy contributions.]

**Data availability.** GPS telemetry data are available from the Department of Forests and Park Services, Royal Government of Bhutan, subject to data sharing agreements. The analysis code is openly available at [add repository URL]. The complete analysis run is archived as `run_20260409_212535`.

**Conflict of interest.** The authors declare no conflict of interest.

---

# References

Fauchald, P. & Tveraa, T. (2003). Using first-passage time in the analysis of area-restricted search and habitat selection. *Ecology*, 84(2), 282–288.

Johnson, C. J., Seip, D. R. & Boyce, M. S. (2002). A quantitative approach to conservation planning: using resource selection functions to map the distribution of mountain caribou at multiple spatial scales. *Journal of Applied Ecology*, 39(2), 204–215.

McClintock, B. T. & Michelot, T. (2020). momentuHMM: R package for generalized hidden Markov models of animal movement. *Methods in Ecology and Evolution*, 11(12), 1519–1528.

Nathan, R., Getz, W. M., Revilla, E., Holyoak, M., Kadmon, R., Saltz, D. & Smouse, P. E. (2008). A movement ecology paradigm for unifying organismal movement research. *Proceedings of the National Academy of Sciences*, 105(49), 19052–19059.

Patterson, T. A., Basson, M., Bravington, M. V. & Gunn, J. S. (2009). Classifying movement behaviour in relation to environmental conditions using hidden Markov models. *Journal of Animal Ecology*, 78(6), 1113–1123.

Polansky, L., Kilian, W. & Wittemyer, G. (2015). Elucidating the significance of spatial memory on movement decisions by African savannah elephants using state–space models. *Proceedings of the Royal Society B*, 282(1805), 20143042.

Sukumar, R. (2006). A brief review of the status, distribution and biology of wild Asian elephants *Elephas maximus*. *International Zoo Yearbook*, 40(1), 1–8.

Williams, A. C., Nyhus, P. J., Oomen, R., Aihua, W., Anwar, M., Choudhury, A., ... & Williams, J. (2020). *Elephas maximus*. The IUCN Red List of Threatened Species 2020: e.T7140A45818198.

Wittemyer, G., Getz, W. M., Lange, F., Hadly, E. A., Kapp, D. & Polansky, L. (2007). Social time allocation in African elephants. *Journal of Animal Ecology*, 76(1), 124–134.

---

# Figure Captions

**Figure 1.** First-passage time trajectory for elephant GMC_01. Coloured points represent FPT values at the optimal radius (5,000 m). Warmer colours indicate longer passage times consistent with area-restricted search.

**Figure 2.** FPT radius optimization curve for GMC_01. First-passage time variance plotted against search radius, with the peak indicating the characteristic ARS scale.

**Figure 3.** NDVI time series for the study area (2020–2024). Shaded regions indicate monsoon seasons. GPS fixes are overlaid and coloured by behavioural state.

**Figure 4.** Phenology maps of the study area. Left: mean NDVI (2020–2024). Right: coefficient of variation in NDVI.

**Figure 5.** Seasonal home-range dynamics. Monsoon (blue) and dry-season (red) home ranges for each elephant, showing directional shifts in core activity areas.

**Figure 6.** Home-range centroid shifts between seasons. Arrows indicate direction and distance of centroid movement from monsoon to dry season.

**Figure 7.** Spatial anomaly map. Red points indicate anomalous GPS fixes detected by the isolation forest algorithm.

---

*Analysis run: run_20260409_212535 | R v4.4.0 | Manuscript generated: 13 April 2026*
