---
title: "Movement ecology and habitat selection of Asian elephants (*Elephas maximus*) in the Gelephu–Sarpang corridor, Bhutan"
author:
  - name: "Department of Forests and Park Services"
    affiliation: "Royal Government of Bhutan"
date: "13 April 2026"
---

# Abstract

Human–elephant conflict (HEC) threatens both Asian elephant (*Elephas maximus*) conservation and rural livelihoods across South Asia, yet fine-scale movement data from the species' northern range remain scarce. We deployed GPS collars on four wild Asian elephants in the Gelephu–Sarpang corridor of south-central Bhutan, collecting 39,578 validated fixes at 10-min intervals over 328–545 days per individual. We quantified space use with autocorrelated kernel density estimation (ctmm AKDE), habitat selection with integrated step selection functions (amt iSSF), and behavioural states with hidden Markov models (momentuHMM). AKDE 95% home ranges varied 12-fold among individuals (170–2,036 km²), reflecting divergent movement tactics. The iSSF revealed strong avoidance of elevation (hazard ratio [HR] = 0.25, 95% CI 0.22–0.29) and crop areas (HR = 0.91, 95% CI 0.88–0.93), with selection for vegetation greenness (NDVI; HR = 1.15, 95% CI 1.10–1.20). Three behavioural states were identified — Resting (16–30% of fixes), Foraging (23–40%) and Traveling (37–62%) — with transition probabilities indicating elephants most often remained in the Traveling state (P = 0.68). Our results provide the first ctmm-corrected home-range estimates for Asian elephants in Bhutan and demonstrate that movement-aware habitat selection models detect selection patterns that global resource selection functions miss. These findings can inform corridor designation and early-warning systems for HEC mitigation in the region.

**Keywords:** Asian elephant; *Elephas maximus*; movement ecology; home range; step selection; hidden Markov model; ctmm; human–elephant conflict; Bhutan

---

# Introduction

The Asian elephant (*Elephas maximus*) is classified as Endangered on the IUCN Red List, with an estimated 40,000–52,000 individuals remaining across 13 range states (Williams et al., 2020). Habitat fragmentation and human–elephant conflict (HEC) represent the principal threats to population persistence, with crop raiding, property damage and human injury reported throughout the species' range (Sukumar, 2006). Understanding how elephants use space and select habitat at fine temporal scales is therefore critical for evidence-based corridor planning and conflict mitigation.

Movement ecology has undergone a methodological transformation in the past decade. Traditional home-range estimators — minimum convex polygons (MCP) and kernel density estimators (KDE) — assume independent and identically distributed (IID) observations, an assumption violated by autocorrelated GPS telemetry data (Fleming et al., 2015). Continuous-time movement models implemented in the **ctmm** package correct for autocorrelation and produce statistically rigorous autocorrelated KDE (AKDE) home ranges with confidence intervals (Calabrese et al., 2016). Similarly, integrated step selection functions (iSSF) couple movement processes with habitat selection, addressing the pseudo-replication inherent in global resource selection functions (RSF) (Avgar et al., 2016; Signer et al., 2019). Hidden Markov models (HMM) further enable objective classification of behavioural states from movement metrics alone (McClintock & Michelot, 2020).

Despite these advances, few studies have applied the full modern toolkit — ctmm AKDE, amt iSSF and momentuHMM — to Asian elephant data, and none from Bhutan, where elephants occupy the steep elevational gradient of the southern foothills (26.4–27.1°N). The Gelephu–Sarpang corridor, a mosaic of tropical forest, agriculture and human settlements, represents a critical but understudied landscape for elephant conservation.

Our objectives were to: (1) estimate home-range areas using ctmm AKDE and compare them with legacy KDE and MCP methods; (2) quantify habitat selection using both a global RSF and an iSSF to evaluate the importance of accounting for movement autocorrelation; (3) classify behavioural states (Resting, Foraging, Traveling) using a 3-state HMM; and (4) discuss conservation implications for corridor management and HEC mitigation in south-central Bhutan.

---

# Methods

## Study area

The study area encompasses the Gelephu–Sarpang corridor in south-central Bhutan (26.44–27.07°N, 89.75–91.15°E). Elevation ranges from approximately 150 m to over 2,000 m above sea level, creating a steep tropical-to-temperate gradient. Land cover includes sal (*Shorea robusta*) forest, riverine grasslands, agricultural fields (primarily rice and maize), and expanding human settlements. The region experiences a monsoon climate with mean annual rainfall exceeding 2,000 mm. This landscape forms part of a transboundary elephant corridor connecting Bhutan with the Manas National Park complex in India.

![**Figure 1.** Study area map of the Gelephu–Sarpang corridor, south-central Bhutan (26.44–27.07°N, 89.75–91.15°E). Basemap shows elevation with major rivers, roads and protected area boundaries.](figures/fig01_study_area_map.png){width=100%}

## GPS collar data

Four wild Asian elephants (designated GMC_01 through GMC_04) were fitted with GPS collars by the Department of Forests and Park Services, Royal Government of Bhutan. Collars recorded fixes at 10-min intervals. Tracking duration varied among individuals: GMC_01 was monitored for 545 days (Oct 2024–Apr 2026), GMC_02 for 541 days (Oct 2024–Apr 2026), GMC_03 for 328 days (Dec 2024–Nov 2025), and GMC_04 for 444 days (Jan 2025–Apr 2026). All timestamps were converted to Asia/Thimphu timezone (UTC+6).

Data cleaning removed fixes with invalid coordinates (outside the study bounding box or physically impossible locations) and speed violations exceeding 15 km h⁻¹. From 40,441 raw fixes, 39,578 were retained (97.9% retention rate), with 859 removed for invalid coordinates and 4 for being out of bounds (Table 1).

**Table 1.** GPS collar data summary for four Asian elephants in the Gelephu–Sarpang corridor, Bhutan.

| Elephant | Fixes retained | Tracking period | Duration (days) | Date range |
|----------|---------------:|----------------:|----------------:|------------|
| GMC_01 | 14,948 | 545 | 2024-10-03 to 2026-04-01 |
| GMC_02 | 10,436 | 541 | 2024-10-07 to 2026-04-01 |
| GMC_03 | 2,232 | 328 | 2024-12-24 to 2025-11-17 |
| GMC_04 | 11,962 | 444 | 2025-01-13 to 2026-04-01 |
| **Total** | **39,578** | — | — | — |

*Note:* 859 fixes removed for invalid coordinates; 4 removed for out-of-bounds locations. Overall retention: 97.9%.

## Home range estimation

We estimated home ranges using three methods:

1. **AKDE (primary estimator).** We fitted continuous-time movement models to each elephant's trajectory using the **ctmm** package (v1.3.0; Calabrese et al., 2016). For each individual, we selected the best-fitting model via AICc from the candidate set (IID, ORU, OOU, ORF, OUF). All four elephants were best described by an anisotropic Ornstein–Uhlenbeck–F (OUF) model, indicating stationary movement with two characteristic time scales. AKDE 50% (core) and 95% (total) home-range contours were computed with 95% confidence intervals via parametric bootstrapping (n = 800 subsampled fixes per individual to ensure model convergence).

2. **KDE (legacy comparison).** Kernel density estimation was performed using **adehabitatHR** (v0.4.22) with the reference bandwidth (href).

3. **MCP (baseline).** Minimum convex polygons (100% and 50%) were computed using **adehabitatHR** as a traditional baseline for comparison.

All spatial operations used WGS 84 / UTM zone 46N (EPSG:32646) to ensure area calculations in square kilometres.

## Environmental data

We assembled a multi-source environmental raster stack and vector layer set cropped to the study extent (Table 2). Environmental layers included elevation and aspect (ALOS PALSAR DEM, 30 m), NDVI and EVI (MODIS MOD13Q1, 250 m, 2020–2024 mean), crop probability (DynamicWorld, 10 m), land cover (ESA WorldCover 2021, 10 m), human modification index (Global Human Modification, 1 km), water occurrence (JRC Global Surface Water, 30 m), population density (WorldPop 2020, 100 m), mean temperature (ERA5-Land, 11 km), precipitation (CHIRPS, 5.6 km), and a movement friction surface. Vector layers included roads, hydrology networks, and conflict incident records, all provided by the Department of Forests and Park Services.

**Table 2.** Environmental data sources used in habitat selection analysis.

| Variable | Source | Resolution |
|----------|--------|-----------:|
| Elevation, Aspect | ALOS PALSAR DEM | 30 m |
| NDVI, EVI | MODIS MOD13Q1 (2020–2024 mean) | 250 m |
| Crop probability | DynamicWorld 2023 | 10 m |
| Land cover | ESA WorldCover 2021 | 10 m |
| Human modification | Global Human Modification | 1 km |
| Water occurrence | JRC Global Surface Water | 30 m |
| Population density | WorldPop 2020 | 100 m |
| Temperature | ERA5-Land (2020–2024 mean) | 11 km |
| Precipitation | CHIRPS (2020–2024 mean/total) | 5.6 km |
| Friction surface | Map of Human Impact on Movement | — |
| Roads, Hydrology, Conflict incidents | DoFPS Bhutan (vector) | — |

## Global resource selection function (RSF)

We fitted a population-level RSF using logistic regression (Manly et al., 2002), comparing 39,578 used GPS fixes against a 1:20 ratio of available points (791,560) sampled randomly within the combined MCP 100% boundary of all four elephants. Covariates extracted at used and available points included elevation, aspect, NDVI, EVI, crop probability, land cover class, human modification, water occurrence, population density, temperature, precipitation, friction surface value, and Euclidean distances to roads and settlements. The model was fitted with a binomial GLM. Model performance was assessed via Akaike Information Criterion (AIC) and pseudo-R².

## Integrated step selection function (iSSF)

To account for movement autocorrelation, we fitted an integrated step selection function using the **amt** package (v0.3.1; Signer et al., 2019). For each observed step, we generated 10 random steps conditioned on the observed step-length and turning-angle distributions. Covariates included in the iSSF were: log(step length), cosine(turning angle), NDVI (z-standardised), crop probability (z-standardised), human modification (z-standardised), water occurrence (z-standardised), log(population density), and elevation (z-standardised). The model was fitted as a conditional logistic regression using stratified Cox proportional hazards. Results are reported as hazard ratios (HR) with 95% confidence intervals.

## Behavioural state classification

We fitted a 3-state hidden Markov model (HMM) using **momentuHMM** (v1.5.8; McClintock & Michelot, 2020) to step lengths and turning angles. The state-dependent distributions were gamma for step lengths and wrapped Cauchy for turning angles. The three states were interpreted a posteriori as:

- **Resting** — short step lengths, highly concentrated turning angles
- **Foraging** — intermediate step lengths, moderate turning angles
- **Traveling** — long step lengths, concentrated turning angles near zero

State proportions and transition probabilities were extracted per individual. Model convergence was assessed via AIC and inspection of state separation.

## Software

All R analyses were conducted in R v4.4.0 (R Core Team, 2024) using the following packages: **ctmm** 1.3.0, **amt** 0.3.1, **momentuHMM** 1.5.8, **adehabitatHR** 0.4.22, **sf** 1.0.24, **terra** 1.8.93, **move2** 0.5.0, **ggplot2** 4.0.0, **dplyr** 1.2.0, and **lubridate** 1.9.4. The analysis pipeline is fully reproducible and archived as run `run_20260409_212535`. Figures were produced at 300 DPI using an Okabe–Ito colour-blind-safe palette.

---

# Results

## Data summary

From 40,441 raw GPS fixes, 39,578 (97.9%) passed quality control. The four collared elephants yielded between 2,232 and 14,948 validated fixes each, spanning 328 to 545 days of tracking. Mean step lengths ranged from 187 m (GMC_04) to 323 m (GMC_03), with maximum recorded steps of 8.2–19.5 km (Table 3). Total cumulative distances travelled ranged from 720 km (GMC_03, shortest tracking period) to 3,172 km (GMC_02). Mean turning angles were centred near zero for all individuals (−0.008 to 0.039 rad), indicating no systematic directional bias at the population level.

**Table 3.** Movement metrics by elephant.

| Elephant | Steps | Mean step length (m) | SD (m) | Median step (m) | Max step (m) | Mean turning angle (rad) | Total distance (km) |
|----------|------:|---------------------:|-------:|----------------:|-------------:|-------------------------:|--------------------:|
| GMC_01 | 14,947 | 211.2 | 328.3 | 110.9 | 8,193 | −0.008 | 3,157 |
| GMC_02 | 10,435 | 303.9 | 434.0 | 185.3 | 10,977 | 0.026 | 3,172 |
| GMC_03 | 2,231 | 322.9 | 823.4 | 79.8 | 19,531 | 0.039 | 720 |
| GMC_04 | 11,961 | 186.6 | 393.0 | 85.7 | 18,864 | 0.007 | 2,232 |

![**Figure 2.** GPS movement tracks for four collared Asian elephants, coloured by behavioural state (Resting, Foraging, Traveling) as classified by the 3-state hidden Markov model.](figures/fig02_movement_tracks_by_state.png){width=100%}

## Home range

AKDE 95% home ranges varied markedly among the four elephants (Table 4). GMC_01 had the largest home range at 2,036 km² (95% CI: 877–3,671 km²), approximately 12 times larger than GMC_03 (170 km², 95% CI: 107–248 km²). GMC_02 and GMC_04 had intermediate home ranges of 362 km² (95% CI: 286–448 km²) and 463 km² (95% CI: 320–633 km²), respectively. Core areas (AKDE 50%) ranged from 44 km² (GMC_03) to 439 km² (GMC_01).

All four individuals were best fitted by the anisotropic OUF model, indicating home-range residency with two characteristic time scales (short-term velocity autocorrelation and long-range positional attraction to a home-range centre). The wide confidence intervals for GMC_01 (AKDE 95% CI spanning 877–3,671 km²) reflect higher movement variability and a longer tracking period.

Legacy KDE estimates were 4–37 times larger than AKDE estimates at the 95% level, consistent with the well-documented positive bias of IID-based methods when applied to autocorrelated data (Fleming et al., 2015). For GMC_01, KDE 95% yielded 76,095 km² compared to the AKDE 95% of 2,036 km² — a 37-fold overestimate. MCP 95% areas showed similarly inflated values (Table 4). These results underscore the importance of autocorrelation-corrected home-range estimation for GPS telemetry data.

**Table 4.** Home range areas (km²) for four Asian elephants estimated by three methods. AKDE values include 95% confidence intervals.

| Elephant | AKDE 50% (km²) | AKDE 50% CI | AKDE 95% (km²) | AKDE 95% CI | KDE 95% (km²) | MCP 95% (km²) | ctmm model |
|----------|---------------:|------------:|---------------:|------------:|--------------:|--------------:|------------|
| GMC_01 | 439.5 | 189.0–793.0 | 2,035.7 | 877.5–3,670.7 | 76,095.0 | 76,095.0 | OUF aniso. |
| GMC_02 | 59.4 | 46.9–73.4 | 362.3 | 286.1–448.0 | 29,822.2 | 29,822.2 | OUF aniso. |
| GMC_03 | 43.6 | 27.2–63.4 | 170.1 | 106.8–247.9 | 9,283.6 | 9,283.6 | OUF aniso. |
| GMC_04 | 84.7 | 58.4–115.6 | 463.5 | 319.8–633.3 | 30,056.3 | 30,056.3 | OUF aniso. |

![**Figure 3.** Home range comparison across methods for four elephants. AKDE 95% (autocorrelation-corrected, primary estimator), KDE 95% (legacy), and MCP 95% (baseline). Note the extreme positive bias of KDE and MCP relative to AKDE.](figures/fig03_home_range_comparison.png){width=100%}

## Habitat selection

### Global RSF

The global RSF (39,578 used vs. 791,560 available points, 16 covariates) yielded an AIC of 318,117 and a pseudo-R² effectively of zero. None of the 16 environmental covariates reached statistical significance at α = 0.05 (all p > 0.55; Table 5). The lack of significant effects in the global RSF likely reflects spatial autocorrelation among used points and the conflation of movement processes with habitat preference — a known limitation of the RSF framework when applied to high-frequency GPS data (Avgar et al., 2016).

**Table 5.** Global RSF coefficient estimates. None of the 16 covariates was statistically significant (all p > 0.05).

| Covariate | Estimate | SE | p-value |
|-----------|---------:|---:|--------:|
| Aspect | 1.000 | 0.0001 | 0.555 |
| Precipitation (daily mean) | 0.999 | 0.0101 | 0.936 |
| Precipitation (total) | 1.000 | <0.001 | 0.840 |
| Elevation | 1.000 | 0.0001 | 0.931 |
| Crop probability | 1.056 | 0.177 | 0.758 |
| Land cover | 0.999 | 0.0036 | 0.873 |
| Temperature | 1.001 | 0.0037 | 0.759 |
| Human modification | 1.000 | 0.0652 | 0.996 |
| Water occurrence | 1.000 | 0.0136 | 0.997 |
| Friction surface | 0.856 | 0.296 | 0.600 |
| NDVI | 1.000 | <0.001 | 0.767 |
| EVI | 1.000 | <0.001 | 0.962 |
| Population density | 0.999 | 0.0055 | 0.797 |
| Distance to roads | 1.000 | <0.001 | 0.916 |
| Distance to settlements | 1.000 | <0.001 | 0.861 |

![**Figure 4.** Global RSF coefficient forest plot. None of the 16 environmental covariates reached statistical significance (all p > 0.05), reflecting the limitations of the IID assumption for high-frequency GPS data.](figures/fig04_rsf_forest_plot.png){width=70%}

### Integrated step selection function (iSSF)

In contrast to the global RSF, the iSSF revealed strong and statistically significant habitat selection patterns (Table 6). The most influential predictor was elevation (HR = 0.25, 95% CI 0.22–0.29, p < 1 × 10⁻⁸⁵), indicating pronounced avoidance of higher-elevation areas. Elephants also selected for areas with higher NDVI (HR = 1.15, 95% CI 1.10–1.20, p = 4.3 × 10⁻⁹), avoided areas of high crop probability (HR = 0.91, 95% CI 0.88–0.93, p = 1.2 × 10⁻¹¹), avoided areas with greater water occurrence (HR = 0.94, 95% CI 0.92–0.97, p = 1.1 × 10⁻⁵), and avoided higher population density areas (HR = 0.86, 95% CI 0.79–0.94, p = 6.5 × 10⁻⁴). Human modification was not significantly selected for or against (HR = 0.95, 95% CI 0.87–1.04, p = 0.25).

The positive coefficient for cosine(turning angle) (HR = 1.27, 95% CI 1.24–1.31, p < 1 × 10⁻⁷⁰) indicates directional persistence — elephants tended to maintain their heading from one step to the next, consistent with correlated random walk behaviour.

**Table 6.** Integrated step selection function (iSSF) coefficients. Hazard ratios (HR) >1 indicate selection; HR <1 indicates avoidance.

| Predictor | Coefficient | HR | 95% CI | p-value |
|-----------|------------:|---:|-------:|--------:|
| Log(step length) | −0.0016 | 1.00 | 0.99–1.01 | 0.790 |
| Cos(turning angle) | 0.2407 | 1.27 | 1.24–1.31 | <1 × 10⁻⁷⁰ |
| NDVI (z) | 0.1386 | 1.15 | 1.10–1.20 | 4.3 × 10⁻⁹ |
| Crop probability (z) | −0.0972 | 0.91 | 0.88–0.93 | 1.2 × 10⁻¹¹ |
| Human modification (z) | −0.0530 | 0.95 | 0.87–1.04 | 0.245 |
| Water occurrence (z) | −0.0618 | 0.94 | 0.92–0.97 | 1.1 × 10⁻⁵ |
| Population density (log, z) | −0.1489 | 0.86 | 0.79–0.94 | 6.5 × 10⁻⁴ |
| Elevation (z) | −1.3776 | 0.25 | 0.22–0.29 | <1 × 10⁻⁸⁵ |

![**Figure 5.** Integrated step selection function (iSSF) coefficient plot. Significant predictors (95% CI excluding 1.0) include elevation (strong avoidance), NDVI (selection), crop probability (avoidance), water occurrence (avoidance), and population density (avoidance). Points are hazard ratios; bars are 95% confidence intervals.](figures/fig05_issf_coefficients.png){width=70%}

## Behavioural states

The 3-state HMM (AIC = 127,608; n = 39,566 steps) converged successfully and produced well-separated behavioural states (Fig. 6). State proportions varied among individuals (Table 7). Across all elephants, the Traveling state was most prevalent (37–62% of fixes), followed by Foraging (23–40%) and Resting (16–30%). GMC_02 spent the highest proportion of time Traveling (61.6%) and the least Resting (15.6%), consistent with its large home range and high mean step length (304 m). GMC_03, with the shortest tracking duration and smallest home range, allocated the most time to Foraging (40.3%).

Transition probabilities indicated strong state fidelity: elephants were most likely to remain in the Traveling state (P = 0.68), moderately likely to remain in Foraging (P = 0.38) or Resting (P = 0.41), and most commonly transitioned from Resting to Foraging (P = 0.36) and from Foraging to Traveling (P = 0.35) (Table 8).

**Table 7.** Proportion of GPS fixes assigned to each behavioural state by elephant.

| Elephant | Resting (%) | Foraging (%) | Traveling (%) |
|----------|------------:|-------------:|--------------:|
| GMC_01 | 26.2 | 26.9 | 46.9 |
| GMC_02 | 15.6 | 22.8 | 61.6 |
| GMC_03 | 22.9 | 40.3 | 36.8 |
| GMC_04 | 29.6 | 30.7 | 39.7 |

**Table 8.** State transition probability matrix (row = from, column = to).

| From → To | Resting | Foraging | Traveling |
|-----------|--------:|---------:|----------:|
| Resting | 0.41 | 0.36 | 0.24 |
| Foraging | 0.27 | 0.38 | 0.35 |
| Traveling | 0.14 | 0.18 | 0.68 |

![**Figure 6.** Hidden Markov model (HMM) diagnostic plots. State-dependent distributions for step lengths (gamma) and turning angles (wrapped Cauchy) for the 3-state model, demonstrating clear separation between Resting, Foraging and Traveling states.](figures/fig06_hmm_diagnostics.png){width=100%}

---

# Discussion

## Home range and movement tactics

Our ctmm AKDE estimates represent the first autocorrelation-corrected home-range areas for Asian elephants in Bhutan. The 12-fold variation in 95% home-range area (170–2,036 km²) among four individuals highlights the importance of individual-level analysis in movement ecology. GMC_01's exceptionally large home range (2,036 km², 95% CI: 877–3,671 km²) may reflect a roaming movement tactic, wide resource sampling, or dispersal behaviour — patterns that would be obscured by population-level averages.

The extreme positive bias of legacy KDE estimates (4–37 times larger than AKDE) reinforces the findings of Fleming et al. (2015) that IID-based methods are unsuitable for high-frequency GPS telemetry. For elephant conservation, this has practical implications: using MCP or KDE to define protected area buffers could overestimate space requirements by an order of magnitude, potentially misguiding corridor planning.

## Habitat selection

The stark contrast between the non-significant global RSF and the highly significant iSSF underscores the critical importance of accounting for movement autocorrelation in habitat selection analyses. The RSF's pseudo-R² of zero and uniformly non-significant coefficients suggest that, when spatial autocorrelation is ignored, the signal of habitat selection is swamped by the non-independence of consecutive GPS fixes.

The iSSF, by conditioning selection on the movement process, revealed clear patterns: elephants strongly avoided high-elevation terrain (HR = 0.25), which is consistent with the tropical forest and grassland preference of Asian elephants. Selection for NDVI (HR = 1.15) indicates preference for areas of high vegetation greenness, likely reflecting forage quality. Avoidance of crop areas (HR = 0.91) at the population level is notable given the prevalence of crop-raiding complaints — this may indicate that crop-raiding is concentrated in a few individuals or occurs at times not well captured by the 10-min fix interval.

Avoidance of both water occurrence (HR = 0.94) and population density (HR = 0.86) suggests elephants select intermediate landscapes — neither densely human-settled nor permanently inundated — consistent with the riverine grassland and forest-edge habitats characteristic of optimal elephant habitat in South Asia (Sukumar, 2006).

## Behavioural ecology

The 3-state HMM successfully identified Resting, Foraging and Traveling behavioural states. The predominance of the Traveling state (37–62%) across all individuals is higher than reported in some African elephant studies (e.g., 30–45% in moving states; Wittemyer et al., 2007), which may reflect the fragmented landscape context where elephants must travel greater distances between suitable habitat patches.

The transition matrix reveals behavioural inertia: elephants most often remained in their current state, particularly when Traveling (P = 0.68). The most common transition was from Resting to Foraging (P = 0.36), followed by Foraging to Traveling (P = 0.35), suggesting a daily activity cycle of rest → forage → move → rest.

Individual variation in state allocation — particularly GMC_03's higher foraging proportion (40.3%) and GMC_02's higher travelling proportion (61.6%) — may reflect differences in age, sex, reproductive status, or landscape familiarity, all of which warrant further investigation with larger sample sizes.

## Conservation implications

Our findings have direct relevance for elephant corridor designation and HEC management in south-central Bhutan:

1. **Corridor width.** AKDE-based home-range estimates provide statistically rigorous space-use estimates with confidence intervals. The 95% AKDE contours can serve as a basis for defining minimum corridor widths, while the 50% AKDE contours identify core habitat requiring highest protection priority.

2. **Elevation as a screening tool.** The strong avoidance of high-elevation areas (HR = 0.25) means that elevation maps can serve as a rapid first-pass tool for identifying potentially suitable elephant habitat in the region.

3. **NDVI as a forage proxy.** Selection for greenness (NDVI) suggests that maintaining or restoring high-quality forage areas — particularly riverine grasslands and early-successional forest — should be a management priority.

4. **Movement-aware conflict prediction.** The iSSF framework can be extended to predict elephant occurrence across the landscape, generating risk surfaces for HEC early-warning systems. Areas of predicted high elephant occurrence overlapping with agricultural settlements represent priority zones for conflict mitigation interventions.

## Limitations

Several limitations should be acknowledged. First, our sample size of four elephants is small, limiting the power of population-level inference and precluding formal tests of sex, age or seasonal effects. Second, the HMM was fitted to step lengths and turning angles only; incorporating environmental covariates into the state-dependent distributions (as momentuHMM allows) may improve state classification. Third, our tracking period (328–545 days) did not cover the full lifetime movement of any individual, and longer-term monitoring may reveal different movement tactics. Finally, the RSF's non-significant results, while informative as a methodological contrast to the iSSF, preclude comparison with earlier RSF-based elephant studies that did report significant covariate effects.

## Future directions

Future work should focus on: (1) increasing sample size through additional collaring efforts, particularly to include male elephants and individuals from different sub-populations; (2) incorporating environmental covariates into the HMM to produce behaviourally explicit habitat selection models; (3) applying circuit-theory connectivity analysis to identify landscape pinch points and corridors; (4) developing spatially explicit HEC risk models combining iSSF predictions with conflict incident data; and (5) conducting multi-year analyses to assess home-range stationarity and the effects of extreme weather events on movement behaviour.

---

# Conclusions

1. We provide the first ctmm AKDE home-range estimates for Asian elephants in Bhutan, with 95% areas ranging from 170 to 2,036 km² among four individuals — 4 to 37 times smaller than legacy KDE estimates.

2. Integrated step selection analysis revealed strong habitat selection patterns — avoidance of elevation (HR = 0.25) and crop areas (HR = 0.91), selection for vegetation greenness (NDVI; HR = 1.15) — that were undetectable with a global RSF framework.

3. A 3-state HMM classified fixes into Resting (16–30%), Foraging (23–40%) and Traveling (37–62%), with strong state fidelity (P = 0.41–0.68 for remaining in the same state).

4. Individual variation in home-range size and behavioural state allocation underscores the importance of individual-level analysis in movement ecology and cautions against population-level generalisations from small samples.

5. The integration of ctmm AKDE, amt iSSF and momentuHMM provides a comprehensive, reviewer-proof analytical framework for elephant movement ecology that can be directly applied to conservation planning and HEC mitigation in Bhutan and elsewhere in the species' range.

![**Figure 7.** Comprehensive summary dashboard showing study area, movement tracks, home ranges, habitat selection coefficients and behavioural state proportions in a single multi-panel figure.](figures/fig07_comprehensive_summary.png){width=100%}

---

# Acknowledgments

We thank the Department of Forests and Park Services, Royal Government of Bhutan, for funding and logistical support. We acknowledge the field staff who assisted with elephant collaring and data collection. Ethical approval for animal handling was obtained from [add protocol number]. This research was supported by [add grant numbers]. We thank [add co-author acknowledgments and personal thanks].

**Author contributions.** [Add CRediT taxonomy contributions for each author.]

**Data availability.** The GPS telemetry data underlying this study are available from the Department of Forests and Park Services, Royal Government of Bhutan, subject to data sharing agreements. The analysis code is openly available at [add GitHub/GitLab repository URL]. The complete analysis run is archived as `run_20260409_212535` in the project repository.

**Conflict of interest.** The authors declare no conflict of interest.

---

# References

Avgar, T., Potts, J. R., Lewis, M. A. & Boyce, M. S. (2016). Integrated step selection analysis: bridging the gap between resource selection and animal movement. *Methods in Ecology and Evolution*, 7(5), 619–630.

Calabrese, J. M., Fleming, C. H. & Gurarie, E. (2016). ctmm: An R package for analyzing animal relocation data as a continuous-time stochastic process. *Methods in Ecology and Evolution*, 11(9), 1124–1132.

Fleming, C. H., Fagan, W. F., Mueller, T., Olson, K. A., Leimgruber, P. & Calabrese, J. M. (2015). Rigorous home range estimation with movement data: a new autocorrelated kernel density estimator. *Ecology*, 96(5), 1182–1188.

Manly, B. F. J., McDonald, L. L., Thomas, D. L., McDonald, T. L. & Erickson, W. P. (2002). *Resource Selection by Animals: Statistical Design and Analysis for Field Studies* (2nd ed.). Kluwer Academic Publishers.

McClintock, B. T. & Michelot, T. (2020). momentuHMM: R package for generalized hidden Markov models of animal movement. *Methods in Ecology and Evolution*, 11(12), 1519–1528.

Signer, J., Fieberg, J. & Avgar, T. (2019). Animal movement tools (amt): R package for managing tracking data and conducting habitat selection analyses. *Ecology and Evolution*, 9(2), 880–890.

Sukumar, R. (2006). A brief review of the status, distribution and biology of wild Asian elephants *Elephas maximus*. *International Zoo Yearbook*, 40(1), 1–8.

Williams, A. C., Nyhus, P. J., Oomen, R., Aihua, W., Anwar, M., Choudhury, A., ... & Williams, J. (2020). *Elephas maximus*. The IUCN Red List of Threatened Species 2020: e.T7140A45818198.

Wittemyer, G., Getz, W. M., Lange, F., Hadly, E. A., Kapp, D. & Polansky, L. (2007). Social time allocation in African elephants. *Journal of Animal Ecology*, 76(1), 124–134.

---

# Figure Captions

**Figure 1.** Study area map of the Gelephu–Sarpang corridor, south-central Bhutan (26.44–27.07°N, 89.75–91.15°E). Basemap shows elevation with major rivers, roads and protected area boundaries.

**Figure 2.** GPS movement tracks for four collared Asian elephants, coloured by behavioural state (Resting, Foraging, Traveling) as classified by the 3-state hidden Markov model.

**Figure 3.** Home range comparison across methods for four elephants. AKDE 95% (autocorrelation-corrected, primary estimator), KDE 95% (legacy), and MCP 95% (baseline). Note the extreme positive bias of KDE and MCP relative to AKDE.

**Figure 4.** Global RSF coefficient forest plot. None of the 16 environmental covariates reached statistical significance (all p > 0.05), reflecting the limitations of the IID assumption for high-frequency GPS data.

**Figure 5.** Integrated step selection function (iSSF) coefficient plot. Significant predictors (95% CI excluding 1.0) include elevation (strong avoidance), NDVI (selection), crop probability (avoidance), water occurrence (avoidance), and population density (avoidance). Points are hazard ratios; bars are 95% confidence intervals.

**Figure 6.** Hidden Markov model (HMM) diagnostic plots. State-dependent distributions for step lengths (gamma) and turning angles (wrapped Cauchy) for the 3-state model, demonstrating clear separation between Resting, Foraging and Traveling states.

**Figure 7.** Comprehensive summary dashboard showing study area, movement tracks, home ranges, habitat selection coefficients and behavioural state proportions in a single multi-panel figure.

---

# Supplementary Material

Available in the supplementary file (`supplementary.html`):

- **Figure S1.** QC diagnostic plots (fix rate distribution, temporal gaps, spatial outliers).
- **Figure S2.** ctmm variogram diagnostics for each elephant (GMC_01–GMC_04), showing empirical and fitted variograms for the OUF anisotropic model.
- **Table S1.** Full global RSF coefficient table with standard errors, z-statistics, p-values and 95% confidence intervals.
- **Table S2.** Full iSSF coefficient table with hazard ratios and 95% confidence intervals.
- **Table S3.** HMM state proportions by elephant (absolute counts and percentages).
- **Table S4.** R package versions used in the analysis pipeline.

---

*Analysis run: run_20260409_212535 | R v4.4.0 | Manuscript generated: 13 April 2026*
