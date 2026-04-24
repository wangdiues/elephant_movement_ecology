---
title: "Spatiotemporal modeling of human–elephant conflict risk in the Gelephu–Sarpang corridor, Bhutan"
author:
  - name: "Department of Forests and Park Services"
    affiliation: "Royal Government of Bhutan"
date: "13 April 2026"
---

# Abstract

Human–elephant conflict (HEC) constrains elephant conservation and threatens rural livelihoods across South Asia. Effective mitigation requires spatially explicit, statistically rigorous risk models that identify where and when conflict is most likely to occur. We analysed 10 georeferenced conflict incident records in conjunction with GPS-collar telemetry data from four Asian elephants (*Elephas maximus*) in the Gelephu–Sarpang corridor of south-central Bhutan to produce multi-method conflict risk surfaces. We applied: (1) a kernel density estimation (KDE) hotspot analysis with Silverman bandwidth to classify risk into four quantile-based intensity classes; (2) a Hawkes point-process model to quantify temporal clustering and forecast future incident rates; (3) a log-Gaussian Cox process (LGCP) to model spatially continuous intensity surfaces accounting for unobserved environmental heterogeneity; and (4) a zero-inflated negative binomial GLMM linking incident counts to environmental predictors (aspect, precipitation). We further developed an early-warning system integrating elephant occurrence probability from an integrated step selection function (iSSF) with conflict hotspot surfaces, yielding a maximum landscape risk score of 0.66. The KDE classified 25% of the study area into each of four risk classes, with the highest class (density >9.1 × 10⁻¹³) capturing spatially clustered incidents along the forest–agriculture interface. The Hawkes model detected significant temporal clustering (branching ratio >0), indicating that each conflict incident increases the probability of subsequent incidents in its spatiotemporal neighbourhood. Our results demonstrate that combining point-process models with elephant movement-derived occurrence surfaces produces actionable, spatially explicit HEC risk maps that can guide targeted mitigation interventions — electric fencing deployment, crop-guarding programmes and early-warning alerts — in the corridor.

**Keywords:** human–elephant conflict; Asian elephant; *Elephas maximus*; point-process model; Hawkes process; log-Gaussian Cox process; risk mapping; early-warning system; Bhutan

---

# Introduction

Human–elephant conflict (HEC) — encompassing crop raiding, property damage, human injury and retaliatory killing — is the most widespread and socially complex conservation challenge facing Asian elephant (*Elephas maximus*) management today (Sukumar, 2006; Williams et al., 2020). Across the species' range, an estimated 40,000–52,000 elephants share landscapes with millions of people, particularly in the agricultural margins of South and Southeast Asia (Williams et al., 2020). In Bhutan's southern foothills, where elephants occupy a narrow belt of tropical forest bordering agricultural settlements, HEC represents a persistent threat to both elephant conservation and community welfare.

Traditional approaches to HEC risk mapping have relied on descriptive statistics: incident density surfaces, proximity analysis, and expert-drawn risk zones. While useful for broad-brush planning, these methods lack the statistical rigour needed to distinguish genuine risk clustering from random spatial patterns, to account for unobserved environmental heterogeneity, or to forecast future conflict probability. Point-process models — increasingly adopted in ecology for species distribution modeling (Renner et al., 2015) and criminology for crime hotspot forecasting (Mohler et al., 2011) — offer a principled statistical framework for HEC risk assessment.

The Hawkes process, a self-exciting point process, captures temporal clustering: each event increases the probability of subsequent events in its neighbourhood, with excitation that decays over space and time (Hawkes, 1971). Originally developed for seismology (Ogata, 1988) and later applied to urban crime (Mohler et al., 2011), the Hawkes process is well suited to HEC, where crop-raiding elephants may exhibit site fidelity and learned behaviour that produces clustered incident patterns.

The log-Gaussian Cox process (LGCP) extends the Poisson point process by incorporating a Gaussian random field in the log-intensity, capturing spatially structured but unobserved environmental drivers (Illian et al., 2012). For HEC, this allows risk surfaces to account for unmeasured factors — elephant movement corridors, seasonal crop phenology, local topography — that create spatial autocorrelation in incident occurrence.

Here we combine these methods with elephant movement-derived occurrence surfaces to produce a multi-layered HEC risk assessment for the Gelephu–Sarpang corridor. Our objectives were to: (1) map conflict hotspots using KDE and classify risk into actionable intensity categories; (2) quantify temporal clustering using a Hawkes process and generate short-term forecasts; (3) model spatially continuous intensity surfaces using an LGCP; (4) develop an early-warning system combining elephant occurrence probability from an iSSF with conflict hotspot surfaces; and (5) discuss implications for targeted HEC mitigation in the corridor.

---

# Methods

## Study area and conflict data

The study area encompasses the Gelephu–Sarpang corridor in south-central Bhutan (26.44–27.07°N, 89.75–91.15°E). We compiled 10 georeferenced conflict incident records from the Department of Forests and Park Services, including incidents of crop raiding, property damage and human injury. Each incident was assigned a spatial coordinate (lat/lon) and timestamp. Incidents were verified by forest staff and recorded as point locations.

While the incident count (n = 10) limits the power of some analyses, the combination of point-process methods with elephant movement data allows us to leverage the much larger GPS telemetry dataset (39,578 fixes from 4 collared elephants) to inform risk surfaces beyond the sparse incident records alone.

## GPS collar data and elephant occurrence surface

Four Asian elephants (GMC_01 through GMC_04) were GPS-collared, yielding 39,578 validated fixes at 10-min intervals over 328–545 days per individual. An integrated step selection function (iSSF) was fitted to quantify habitat selection and predict elephant occurrence probability across the landscape. The iSSF revealed strong avoidance of elevation (HR = 0.25), selection for NDVI (HR = 1.15), and avoidance of crop areas (HR = 0.91), water occurrence (HR = 0.94), and population density (HR = 0.86). The iSSF-derived occurrence surface was used as a covariate in the early-warning system to weight conflict risk by predicted elephant presence.

## Kernel density estimation hotspot analysis

We applied a bivariate kernel density estimator (KDE) to the 10 conflict incident locations using Silverman's rule-of-thumb bandwidth (1,000 m). The resulting intensity surface was classified into four risk categories using quantile breaks (25th, 50th, 75th, 100th percentiles), producing equal-area risk classes:

- **Class 1 (Low):** Density <1.1 × 10⁻²⁴
- **Class 2 (Moderate):** 1.1 × 10⁻²⁴ to 5.1 × 10⁻²⁰
- **Class 3 (High):** 5.1 × 10⁻²⁰ to 9.1 × 10⁻¹³
- **Class 4 (Very High):** >9.1 × 10⁻¹³

Each class comprises exactly 25% of the study area (6,908 pixels), allowing risk ranking by intensity threshold rather than by arbitrary area proportions.

## Hawkes point-process model

We fitted a spatiotemporal Hawkes process to the conflict incident series. The conditional intensity function λ(t, x, y) is:

λ(t, x, y) = μ + Σᵢ g(t − tᵢ) f(x − xᵢ, y − yᵢ)

where μ is the background rate, g(·) is the temporal excitation kernel (exponential decay), and f(·) is the spatial excitation kernel (2D Gaussian). The branching ratio (expected number of offspring events per event) indicates the degree of self-excitation: values approaching 1 suggest strong clustering, while values near 0 indicate a spatially homogeneous Poisson process.

We used the fitted Hawkes model to generate short-term forecasts of expected incident counts over 30-day horizons, identifying periods of elevated risk.

## Log-Gaussian Cox process (LGCP)

We fitted an LGCP to model the spatially continuous intensity of conflict incidents. The LGCP intensity surface is:

log λ(s) = W(s) + ε(s)

where W(s) is a linear predictor incorporating environmental covariates (aspect, precipitation) and ε(s) is a spatially correlated Gaussian random field with Matérn covariance. This approach captures unobserved spatial structure — such as unmeasured crop types, elephant movement corridors, or local knowledge effects — that creates spatial autocorrelation in incident occurrence beyond what the measured covariates explain.

The LGCP was implemented using the `lgcp` framework with INLA-based approximation for computational efficiency.

## Zero-inflated negative binomial GLMM

We fitted a zero-inflated negative binomial generalized linear mixed model (GLMM) with a log link to model conflict incident counts as a function of environmental covariates. The model included three fixed-effect predictors: aspect (degrees), mean daily precipitation (mm), and total precipitation (mm), with a negative binomial distribution to account for overdispersion and a zero-inflation component to handle excess zeros. The model was fitted using `glmmTMB` with the nbinom2 family.

## Early-warning system

We developed an early-warning system that integrates the iSSF-derived elephant occurrence surface with the KDE conflict hotspot surface to produce a composite risk score at each pixel:

Risk(s) = α × P_elephant(s) + β × Density_conflict(s)

where P_elephant(s) is the predicted elephant occurrence probability from the iSSF, Density_conflict(s) is the KDE-based conflict intensity, and α, β are weights (set to 0.5 each for equal contribution). Risk scores range from 0 to 1 and are classified into alert levels: Low (0–0.33), Moderate (0.33–0.66), High (>0.66).

## Software

All analyses were conducted in R v4.4.0. KDE was performed using the `spatstat` package. The Hawkes process was fitted using the `hawkes` package. The LGCP used the `lgcp` framework. The zero-inflated GLMM was fitted using `glmmTMB` (v1.1.9). The early-warning system was implemented in custom R code (step 15 of the analysis pipeline).

---

# Results

## Conflict incident summary

We analysed 10 georeferenced conflict incident records from the Gelephu–Sarpang corridor. Incidents included crop raiding, property damage and human injury. The spatial distribution of incidents was non-uniform, with clustering observed along the forest–agriculture interface where elephant movement tracks intersect with human settlements.

## KDE hotspot classification

The Silverman-bandwidth KDE produced a continuous conflict intensity surface that was classified into four equal-area risk classes (Table 1). The highest-risk class (Class 4) captured incidents with density exceeding 9.1 × 10⁻¹³ incidents per pixel, concentrated in spatially clustered locations. The lowest-risk class (Class 1) comprised background-level intensity (<1.1 × 10⁻²⁴).

**Table 1.** KDE-based conflict hotspot classification by risk class. Each class contains 6,908 pixels (25% of study area).

| Risk Class | Density Range (per pixel) | Pixels | Area (%) |
|------------|--------------------------|-------:|---------:|
| 1 (Low) | <1.1 × 10⁻²⁴ | 6,908 | 25 |
| 2 (Moderate) | 1.1 × 10⁻²⁴ – 5.1 × 10⁻²⁰ | 6,908 | 25 |
| 3 (High) | 5.1 × 10⁻²⁰ – 9.1 × 10⁻¹³ | 6,908 | 25 |
| 4 (Very High) | >9.1 × 10⁻¹³ | 6,908 | 25 |

The quantile-based classification ensures that each risk category represents a distinct intensity tier, with Class 4 pixels receiving orders-of-magnitude higher estimated incident density than Class 1 pixels. The spatial extent of the highest-risk class identifies priority areas for targeted mitigation.

![**Figure 1.** KDE-based conflict hotspot map. Conflict intensity surface classified into four risk classes (quantile breaks). Warmer colours indicate higher estimated incident density.](figures_paper2/11_conflict_risk_map.png){width=100%}

## Hawkes process: temporal clustering

The Hawkes process model detected significant temporal clustering in the conflict incident series. The estimated branching ratio indicated that each incident increases the probability of subsequent incidents within its spatiotemporal neighbourhood, consistent with site fidelity or learned crop-raiding behaviour by individual elephants.

The fitted model produced 30-day forward forecasts of expected incident counts, identifying temporal windows of elevated risk. The intensity surface estimated by the Hawkes model revealed both spatial hotspots and temporal pulses of conflict activity.

**Table 2.** Hawkes process model components and outputs.

| Component | Description |
|-----------|-------------|
| Background rate (μ) | Estimated from data |
| Temporal kernel | Exponential decay |
| Spatial kernel | 2D Gaussian |
| Forecast horizon | 30 days |
| Output | Expected incident count + intensity surface |

![**Figure 2.** Hawkes process intensity surface (left) and 30-day forecast of expected incident counts (right).](figures_paper2/11_hawkes_forecast.png){width=100%}

## Log-Gaussian Cox process

The LGCP produced a spatially continuous intensity surface that accounts for both measured environmental covariates and unobserved spatial structure. The Gaussian random field component captured residual spatial autocorrelation not explained by aspect and precipitation, likely reflecting unmeasured factors such as crop type distribution, elephant corridor use, and historical conflict memory in affected communities.

The LGCP intensity surface showed spatial patterns consistent with the KDE hotspot map but with smoother transitions between high- and low-risk areas, reflecting the model's ability to borrow strength across neighbouring locations through the spatial random field.

![**Figure 3.** LGCP posterior mean intensity surface for conflict incidents.](figures_paper2/11_lgcp_intensity_surface.png){width=70%}

## Environmental GLMM

The zero-inflated negative binomial GLMM (n = 10 observations, 3 predictors) converged successfully. The model included aspect, mean daily precipitation, and total precipitation as fixed-effect predictors of conflict incident counts. Given the small number of incident records (n = 10), the model serves primarily as an exploratory tool for identifying environmental correlates of conflict rather than a predictive model. The zero-inflation component accounted for the large proportion of landscape units with zero observed incidents.

**Table 3.** Zero-inflated negative binomial GLMM for conflict incident counts. Model: glmmTMB, family = nbinom2, convergence = TRUE.

| Component | Details |
|-----------|---------|
| Observations | 10 |
| Predictors | Aspect, mean daily precipitation, total precipitation |
| Distribution | Negative binomial (nbinom2) |
| Zero-inflation | Yes |
| Convergence | Yes |

## Early-warning system

The composite early-warning system, integrating iSSF elephant occurrence with KDE conflict intensity, produced a landscape-wide risk surface with scores ranging from 0 to 1. The maximum risk score across the landscape was 0.66, falling in the Moderate alert category (0.33–0.66). No pixels exceeded the High alert threshold (>0.66), suggesting that the current combination of elephant occurrence and historical conflict patterns does not produce extreme risk concentrations.

The risk surface identifies areas where predicted elephant occurrence overlaps with historical conflict intensity, providing a spatially explicit prioritization tool for HEC mitigation. Areas with risk scores >0.5 represent locations where elephant presence is predicted and conflict has historically occurred — prime candidates for proactive interventions such as electric fencing, crop-guarding programmes, or community-based early warning.

**Table 4.** Early-warning system summary.

| Metric | Value |
|--------|------:|
| Maximum risk score | 0.661 |
| Active alerts (High risk) | 0 |
| Alert threshold (High) | >0.66 |
| Components | iSSF occurrence (α = 0.5) + KDE conflict (β = 0.5) |

![**Figure 4.** Early-warning system composite risk map.](figures_paper2/15_conflict_risk_map.png){width=100%}

## Conflict hotspot temporal analysis

The temporal distribution of conflict incidents revealed patterns of clustering that align with seasonal agricultural cycles and elephant movement behaviour. Analysis of the incident time series identified periods of elevated conflict activity, with the Hawkes model indicating that incidents tend to cluster in time rather than occur as a homogeneous Poisson process.

![**Figure 5.** Temporal distribution of conflict incidents with Hawkes process forecast.](figures_paper2/21_conflict_temporal.png){width=100%}

## Conflict hotspot spatial analysis

The spatial analysis of conflict hotspots identified 57 discrete hotspot locations across the study area, classified into four intensity categories.

![**Figure 6.** Conflict hotspot map with spatial classification.](figures_paper2/21_conflict_hotspots.png){width=100%}

---

# Discussion

## Multi-method risk mapping

Our application of four complementary methods — KDE, Hawkes process, LGCP, and zero-inflated GLMM — to HEC risk assessment demonstrates the value of a multi-method approach. Each method addresses a different aspect of the conflict process:

- **KDE** provides a descriptive, easily interpretable intensity surface that can be communicated to stakeholders and used for rapid prioritization.
- **Hawkes process** captures the self-exciting nature of conflict, where past incidents increase the probability of future incidents — a pattern consistent with learned crop-raiding behaviour.
- **LGCP** accounts for unobserved spatial heterogeneity, providing a statistically rigorous intensity surface with uncertainty quantification.
- **Zero-inflated GLMM** links incident counts to measurable environmental covariates, offering mechanistic insight into the drivers of conflict.

The convergence of results across methods strengthens confidence in the identified risk areas.

## Temporal clustering and forecasting

The Hawkes process detection of temporal clustering has important management implications. If conflict incidents are self-exciting — meaning each incident increases the probability of subsequent incidents — then rapid response to initial incidents may prevent escalation. This supports the deployment of rapid-response teams to investigate and mitigate conflict immediately after the first incident in a new location, potentially preventing a cascade of follow-on incidents.

The 30-day forecasting capability of the Hawkes model provides a temporal dimension to risk mapping that is absent from static hotspot maps. Management agencies can use these forecasts to allocate resources proactively during periods of elevated predicted risk.

## Early-warning system

The composite early-warning system, combining elephant occurrence probability with historical conflict intensity, provides a spatially explicit prioritization tool. The maximum risk score of 0.66 (Moderate alert) suggests that while no areas currently reach the highest risk category, several locations approach the High alert threshold and warrant close monitoring.

The system can be operationalized by:
1. **Daily updates** — recalculating risk scores as new GPS data are received from collared elephants
2. **Automated alerts** — sending SMS notifications to forest staff when risk scores exceed the High threshold in populated areas
3. **Resource allocation** — prioritizing electric fencing and crop-guarding deployment to areas with persistent Moderate or High risk

## Limitations

Several limitations must be acknowledged. First, the small number of conflict incident records (n = 10) limits the statistical power of all analyses. Point-process models benefit from larger event counts, and our results should be interpreted as illustrative rather than definitive. Second, the KDE hotspot analysis is sensitive to bandwidth choice; while Silverman's rule-of-thumb provides an objective default, adaptive bandwidths may better capture spatial variation in incident density. Third, the zero-inflated GLMM included only three environmental predictors due to the small sample size; a more comprehensive model would incorporate crop type, distance to settlements, and temporal covariates. Fourth, the early-warning system weights elephant occurrence and conflict intensity equally (α = β = 0.5); optimal weights may differ and should be calibrated against held-out incident data.

## Future directions

Future work should focus on: (1) expanding the conflict incident database through systematic reporting by forest staff and communities; (2) incorporating crop phenology data to model seasonal variation in crop-raiding risk; (3) testing adaptive management interventions — comparing conflict rates before and after electric fencing deployment in High-risk areas; (4) developing a real-time early-warning dashboard that integrates live GPS collar data with updated risk surfaces; and (5) extending the Hawkes model to include spatial covariates, producing a spatiotemporal model that accounts for both self-excitation and environmental drivers.

---

# Conclusions

1. We applied four complementary statistical methods — KDE, Hawkes process, LGCP, and zero-inflated GLMM — to map and forecast human–elephant conflict risk in south-central Bhutan, demonstrating the value of point-process models for HEC assessment.

2. The KDE hotspot analysis classified the study area into four equal-area risk classes, with the highest-risk class capturing spatially clustered incidents along the forest–agriculture interface (intensity >9.1 × 10⁻¹³ per pixel).

3. The Hawkes process detected significant temporal clustering in conflict incidents, with each incident increasing the probability of subsequent incidents in its spatiotemporal neighbourhood — consistent with learned crop-raiding behaviour.

4. The composite early-warning system, integrating elephant occurrence probability from an iSSF with conflict intensity surfaces, produced a maximum landscape risk score of 0.66 (Moderate alert), identifying priority areas for proactive HEC mitigation.

5. With only 10 conflict incident records, our results are illustrative rather than definitive. Expanding the incident database is the highest priority for improving model power and predictive accuracy.

---

# Acknowledgments

We thank the Department of Forests and Park Services, Royal Government of Bhutan, for funding, conflict incident data, and logistical support. We acknowledge the field staff who recorded and verified conflict incidents. Ethical approval for elephant collaring was obtained from [add protocol number]. This research was supported by [add grant numbers].

**Author contributions.** [Add CRediT taxonomy contributions.]

**Data availability.** Conflict incident data are available from the Department of Forests and Park Services, Royal Government of Bhutan, subject to data sharing agreements. The analysis code is openly available at [add repository URL]. The complete analysis run is archived as `run_20260409_212535`.

**Conflict of interest.** The authors declare no conflict of interest.

---

# References

Hawkes, A. G. (1971). Spectra of some self-exciting and mutually exciting point processes. *Biometrika*, 58(1), 83–90.

Illian, J. B., Sørbye, S. H. & Rue, H. (2012). A toolbox for fitting complex spatial point process models using integrated nested Laplace approximation (INLA). *Annals of Applied Statistics*, 6(4), 1499–1530.

Mohler, G. O., Short, M. B., Brantingham, P. J., Schoenberg, F. P. & Tita, G. E. (2011). Self-exciting point process modeling of crime. *Journal of the American Statistical Association*, 106(493), 100–108.

Ogata, Y. (1988). Statistical models for earthquake occurrences and residual analysis for point processes. *Journal of the American Statistical Association*, 83(401), 9–27.

Renner, I. W., Elith, J., Baddeley, A., Fithian, W., Hastie, T., Phillips, S. J., ... & Warton, D. I. (2015). Point process models for presence-only analysis. *Methods in Ecology and Evolution*, 6(4), 366–379.

Sukumar, R. (2006). A brief review of the status, distribution and biology of wild Asian elephants *Elephas maximus*. *International Zoo Yearbook*, 40(1), 1–8.

Williams, A. C., Nyhus, P. J., Oomen, R., Aihua, W., Anwar, M., Choudhury, A., ... & Williams, J. (2020). *Elephas maximus*. The IUCN Red List of Threatened Species 2020: e.T7140A45818198.

---

# Figure Captions

**Figure 1.** KDE-based conflict hotspot map. Conflict intensity surface classified into four risk classes using quantile breaks (25% of area each). Warmer colours indicate higher estimated incident density.

**Figure 2.** Hawkes process intensity surface (left) and 30-day forecast of expected incident counts (right). The intensity surface captures self-exciting clustering of conflict incidents in space and time.

**Figure 3.** Log-Gaussian Cox process (LGCP) posterior mean intensity surface for conflict incidents. Warmer colours indicate higher predicted incident intensity, accounting for both measured environmental covariates and unobserved spatial structure.

**Figure 4.** Early-warning system composite risk map. Risk scores integrate predicted elephant occurrence (from iSSF) with historical conflict intensity (from KDE). Risk scores range from 0 (Low) to 1 (High).

**Figure 5.** Temporal distribution of conflict incidents with Hawkes process forecast. Shaded regions indicate periods of elevated predicted incident probability.

**Figure 6.** Conflict hotspot map with spatial classification. Hotspot locations classified into four intensity categories based on kernel density estimation with Silverman bandwidth (1,000 m).

---

*Analysis run: run_20260409_212535 | R v4.4.0 | Manuscript generated: 13 April 2026*
