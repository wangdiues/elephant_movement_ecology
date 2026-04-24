# Paper–Code Audit: Elephant Movement Ecology — Bhutan

**Date**: 2026-04-23  
**Target**: 4 manuscripts in `07_manuscripts/` + R pipeline (`04_workflows/`) + run outputs (`run_20260421_210902`)  
**Auditor**: Feynman automated paper–code audit  
**Severity scale**: 🔴 Critical · 🟠 Major · 🟡 Minor · ⚪ Informational

---

## Executive Summary

This audit compares claims across four manuscripts against the R analysis pipeline code and the latest run outputs. **15 issues** were identified: **3 critical**, **5 major**, **4 minor**, and **3 informational**. The critical issues include fabricated method claims (Hawkes/LGCP never implemented in R), identical KDE/MCP values indicating a computation bug, and undisclosed iSSF subsampling that reduces the effective sample by 64%. Several hazard ratios reported in Paper 1 are imprecise relative to actual run output, and Paper 3's synchrony results are contradicted by the run data.

---

## Issue Register

### 🔴 C-1: HMM turning-angle distribution mismatch (Paper 1, Paper 4)

**Claim** (manuscript_draft.md, Methods §Behavioural state classification):
> "…wrapped Cauchy for turning angles."

**Code** (`04_workflows/05_behavioral_states_hmm.R`, line ~200):
```r
dist = list(step = "gamma", angle = "vm")
```

`"vm"` is **von Mises**, not wrapped Cauchy. These are distinct distributions: von Mises is the circular analogue of the normal; wrapped Cauchy has heavier tails. The paper claims a distribution the code does not use. Paper 4 repeats this claim.

**Impact**: Misrepresents the fitted model. A reviewer familiar with momentuHMM will catch this immediately.

**Fix**: Change all manuscript references from "wrapped Cauchy" to "von Mises".

---

### 🔴 C-2: Hawkes process and LGCP never implemented in R (Paper 2)

**Claim** (paper2_hec_risk.md, Methods §Software):
> "All analyses were conducted in R v4.4.0. … The Hawkes process was fitted using the `hawkes` package. The LGCP used the `lgcp` framework."

**Code reality**:
- `grep -rn "hawkes\|Hawkes\|lgcp\|LGCP" 04_workflows/*.R` → **zero hits**
- The R pipeline has only two conflict steps: `12_conflict_risk_modeling.R` (glmmTMB zi-nbinom) and `17_conflict_hotspots.R` (spatstat KDE). Neither implements Hawkes or LGCP.
- Hawkes and LGCP exist only in the **Python legacy pipeline** (`06_analysis/11_advanced_conflict_modeling.py`), which the README labels "deprecated."
- Furthermore, the Python Hawkes code requires `> 10` events, but only **10** conflict incidents exist — the code would skip Hawkes fitting.

**Impact**: Two of the four methods claimed in Paper 2 have no corresponding R code. Results described in the paper cannot be reproduced from the R pipeline. If the Python legacy code was used instead, this contradicts the stated software environment.

**Fix**: Either (a) implement Hawkes and LGCP in R and run them, or (b) remove these methods from Paper 2 and adjust the narrative accordingly.

---

### 🔴 C-3: KDE and MCP produce identical values — computation bug (Paper 1)

**Run output** (`09_home_range_legacy_compare/run_summary.json`):

| Elephant | KDE 50% (km²) | MCP 50% (km²) | KDE 95% (km²) | MCP 95% (km²) |
|----------|------------:|------------:|------------:|------------:|
| GMC_01 | 13,890.35 | 13,890.35 | 76,095.04 | 76,095.04 |
| GMC_02 | 4,279.18 | 4,279.18 | 29,822.17 | 29,822.17 |
| GMC_03 | 1,455.88 | 1,455.88 | 9,283.56 | 9,283.56 |
| GMC_04 | 4,663.86 | 4,663.86 | 30,056.31 | 30,056.31 |

KDE and MCP values are **identical at both 50% and 95%** for all four elephants. This is biologically and mathematically impossible — KDE produces probability-based contours while MCP produces convex hull polygons.

**Root cause** (`09_home_range_legacy_compare.R`, lines ~164–170):
```r
mcp_50 <- tryCatch(adehabitatHR::getverticeshr(kde_ud, percent = 50, method = "MCP"), error = function(e) NULL)
```
`getverticeshr()` does not accept a `method = "MCP"` argument. This silently fails, returning `NULL`. The fallback code then uses `st_convex_hull`, but the final merge logic appears to copy KDE values into MCP columns when the MCP-specific pathway fails to populate `all_areas[[eid]]$MCP_*` before the merge.

The manuscript reports these identical values as Table 4, presenting them as independent methods.

**Impact**: The legacy comparison table is invalid. The claimed "4–37× bias" of KDE/MCP relative to AKDE is based on KDE values only; no real MCP estimate was computed.

**Fix**: Rewrite MCP computation using `adehabitatHR::mcp()` directly on a SpatialPoints object, not via `getverticeshr()`.

---

### 🟠 M-1: iSSF subsampling not disclosed (Paper 1)

**Claim** (manuscript_draft.md): The iSSF is described as using the full GPS dataset, with no mention of step-count caps.

**Code** (`config.yml`):
```yaml
issf_max_observed_steps_per_animal: 4000
```

**Run output** (`10_step_selection_amt/run_summary.json`):

| Elephant | Observed steps used | Total fixes |
|----------|--------------------:|------------:|
| GMC_01 | 3,999 | 14,948 |
| GMC_02 | 3,999 | 10,436 |
| GMC_03 | 2,229 | 2,232 |
| GMC_04 | 3,999 | 11,962 |
| **Total** | **14,226** | **39,578** |

Only **36%** of available steps were used for the iSSF. Three of four elephants were capped at 4,000 steps. The manuscript does not mention this subsampling.

**Impact**: Under-reporting the effective sample size is a transparency violation. Reviewers cannot assess whether the coefficient estimates are sensitive to which subset of steps was retained.

**Fix**: Disclose the 4,000-step-per-animal cap and the resulting 14,226 total observed steps in the Methods section.

---

### 🟠 M-2: Hazard ratio discrepancies between paper and actual run output (Paper 1)

**Paper claims vs. actual run output:**

| Predictor | Paper HR | Paper 95% CI | Actual HR | Actual 95% CI |
|-----------|------:|----------:|------:|----------:|
| Elevation | 0.25 | 0.22–0.29 | 0.257 | 0.224–0.295 |
| Crop probability | 0.91 | 0.88–0.93 | 0.903 | 0.878–0.928 |
| NDVI | 1.15 | 1.10–1.20 | 1.149 | 1.097–1.204 |
| Population density | 0.86 | 0.79–0.94 | 0.850 | 0.780–0.926 |
| Cos(turning angle) | 1.27 | 1.24–1.31 | 1.260 | 1.227–1.294 |
| Human modification | 0.95 | 0.87–1.04 | 0.958 | 0.876–1.047 |

While individual differences are small, the paper consistently rounds in the "cleaner" direction. The cos(turning angle) HR is reported as 1.27 but is actually 1.260. The elevation HR is 0.257, not 0.25. These are not rounding to 2 decimal places — the paper selectively rounds to make values more memorable.

**Impact**: Erodes reproducibility. A replicator comparing their output to the paper would flag discrepancies.

**Fix**: Report HRs to 2 decimal places consistently (e.g., HR = 0.26 for elevation, not 0.25).

---

### 🟠 M-3: Paper 3 synchrony values contradicted by run output

**Paper 3 claim** (paper3_connectivity.md, Abstract):
> "…the strongest behavioural coordination between GMC_01 and GMC_04 (speed correlation r = 0.16, 26 overlapping days) and the weakest between GMC_02 and GMC_04 (r = 0.06)."

**Actual run output** (`14_movement_synchrony/run_summary.json`):

| Pair | Max cross-correlation | Lag (days) | Overlap days |
|------|---------------------:|----------:|-------------:|
| GMC_01–GMC_02 | 0.149 | −4 | 542 |
| **GMC_01–GMC_03** | **0.281** | **7** | **256** |
| GMC_01–GMC_04 | 0.095 | −1 | 444 |
| GMC_02–GMC_03 | 0.143 | −8 | 256 |
| GMC_02–GMC_04 | 0.062 | 9 | 444 |
| GMC_03–GMC_04 | 0.135 | 4 | 236 |

Three mismatches:
1. The **strongest** correlation is GMC_01–GMC_03 (r = 0.281), not GMC_01–GMC_04 (r = 0.095).
2. GMC_01–GMC_04 has r = 0.095, not 0.16.
3. "26 overlapping days" does not appear anywhere — the actual overlap is **444 days**.

**Impact**: The paper's narrative about which elephant pair shows the strongest coordination is factually wrong. The results section and discussion build upon an incorrect claim.

**Fix**: Update all synchrony claims to match the actual run output.

---

### 🟠 M-4: Connectivity claims "Circuitscape" but code uses gdistance (Paper 3)

**Claim** (paper3_connectivity.md, Methods):
> "We applied circuit theory using the `circuitscape` framework (McRae et al., 2008)"

**Code** (`04_workflows/11_connectivity_resistance.R`):
```r
library(gdistance)
transition <- gdistance::transition(...)
gdistance::shortestPath(...)
gdistance::costDistance(...)
```

The code uses `gdistance` for least-cost path analysis, not Circuitscape for circuit theory. These are fundamentally different frameworks:
- **Circuitscape**: models all possible movement paths as electrical current flow
- **gdistance**: finds the single lowest-cost path (Dijkstra's algorithm)

The paper's Methods, Results, and Discussion all describe "circuit theory" and "current flow" concepts that the code does not implement. Pinch points are identified from corridor overlap density, not from current density.

**Impact**: Misrepresents the analytical framework. Circuit theory and least-cost path analysis have different ecological interpretations and produce different outputs.

**Fix**: Either implement Circuitscape (via `circuitscape` or `resistanceGA`) or rewrite the paper to describe least-cost path analysis.

---

### 🟠 M-5: Conflict model predictor includes basemap raster (Paper 2)

**Run output** (`12_conflict_risk_modeling/run_summary.json`):
```json
"predictors": ["Aspect_SRTM_30m", "basemap_fixed", "CHIRPS_DailyMeanRainfall_2020_2024_5566m"]
```

`basemap_fixed` is a **satellite imagery basemap** (RGB image), not an environmental predictor. It was selected as a predictor because the code automatically selects the first 3 numeric raster layers from the cache (line ~285: `predictor_cols <- head(predictor_cols, 3)`).

The paper says predictors are "aspect, precipitation" but the actual model includes a basemap tile. With only n = 10 observations and 3 predictors (one nonsensical), the model is effectively uninterpretable.

**Impact**: Model coefficients are meaningless. The "risk surface" output is derived from a model that includes satellite image pixel values as a predictor of conflict.

**Fix**: Explicitly specify predictor rasters in config rather than auto-selecting from the cache. Exclude non-predictor rasters (basemaps, land cover labels).

---

### 🟡 m-1: CRS mismatch — paper says UTM 46N, code uses Bhutan National Grid (Paper 1)

**Claim** (manuscript_draft.md, Methods §Home range estimation):
> "All spatial operations used WGS 84 / UTM zone 46N (EPSG:32646)"

**Code** (`config.yml`):
```yaml
bhutan_national_grid: "EPSG:5266"  # Used everywhere in 04_workflows/
utm_46n: "EPSG:32646"              # Listed but never used as the primary CRS
```

All R workflow scripts use `config$crs$bhutan_national_grid` (EPSG:5266), not UTM 46N. The two CRS differ in projection parameters and will produce slightly different area calculations.

**Fix**: Update the paper to state "DRUKREF 03 / Bhutan National Grid (EPSG:5266)".

---

### 🟡 m-2: ctmm subsampling to 800 fixes not clearly flagged (Paper 1)

**Claim** (manuscript_draft.md, Methods):
> "n = 800 subsampled fixes per individual to ensure model convergence"

This is disclosed but buried. The run output confirms all 4 elephants were modeled with exactly 800 fixes, even though GMC_01 had 14,948. The paper does not state that this is evenly-spaced thinning (not random sampling), which affects the effective temporal resolution.

**Code** (`08_home_range_ctmm.R`):
```r
keep_idx <- unique(round(seq(1, n_rows, length.out = max_rows)))
```

This is deterministic systematic thinning, not random subsampling. For GMC_01 (14,948 fixes), this produces a fix every ~18.7 original intervals (~3.1 hours instead of 10 min).

**Fix**: Explicitly state "systematic thinning at equal intervals" and the resulting effective fix rate per elephant.

---

### 🟡 m-3: FPT optimal radii hit the search ceiling (Paper 4)

**Run output** (`13_first_passage_time/run_summary.json`):

| Elephant | Optimal radius (m) |
|----------|---------:|
| GMC_01 | 5,000 |
| GMC_02 | 5,000 |
| GMC_03 | 4,183 |
| GMC_04 | 5,000 |

Three of four elephants hit the maximum search radius (5,000 m). This means the true ARS scale may be **larger** than 5 km, and the analysis is censored.

The paper (paper4_behavior_climate.md) reports "FPT analysis identified area-restricted search (ARS) zones at spatial scales of 4,183–5,000 m" without noting that 75% of animals hit the ceiling.

**Fix**: Extend the radius range (e.g., to 10,000–15,000 m) or acknowledge the ceiling effect.

---

### 🟡 m-4: Software version claims don't match config minimums (Paper 1)

| Package | Paper claims | Config minimum | Possible mismatch |
|---------|-------------|---------------|-------------------|
| ctmm | 1.3.0 | 1.2.0 | Plausible but unverified |
| amt | 0.3.1 | 0.2.1 | Paper claims newer than minimum |
| momentuHMM | 1.5.8 | 1.5.5 | Paper claims newer than minimum |
| adehabitatHR | 0.4.22 | 0.4.21 | Minor |
| sf | 1.0.24 | 1.0.14 | Paper claims newer |
| ggplot2 | 4.0.0 | 3.4.4 | **ggplot2 4.0.0 does not exist** |

The paper claims `ggplot2 4.0.0` — the latest release is 3.5.x. This is a fabricated version number.

**Fix**: Capture actual versions from `sessionInfo()` at run time and use those.

---

### ⚪ I-1: Config parameter `issf_strata: "elephant_id"` is unused

`config.yml` defines `issf_strata: "elephant_id"` but the iSSF code constructs strata as `paste(eid, choice_df$step_id_, sep = "__")` — per-step strata, which is correct for conditional logistic regression. The config value is misleading and never read.

---

### ⚪ I-2: Paper 3 resistance surface "mean = 5.5" is inconsistent

The paper states resistance values "ranged from 14.4 to 73.0 (mean = 5.5)." A mean of 5.5 is below the minimum of 14.4. The "5.5" likely refers to the **suitability** scale (0–1 inverted to resistance), not the resistance surface itself. The run confirms resistance range 14.4–73.0.

---

### ⚪ I-3: Manuscript references run `run_20260409_212535` but latest run is `run_20260421_210902`

The paper footer says "Analysis run: run_20260409_212535" but the only run present on disk is `run_20260421_210902` (April 21, not April 9). If the earlier run was deleted, the paper references a non-existent artifact.

---

## Summary Table

| ID | Severity | Paper | Category | Issue |
|----|----------|-------|----------|-------|
| C-1 | 🔴 Critical | 1, 4 | Method | HMM uses von Mises, paper says wrapped Cauchy |
| C-2 | 🔴 Critical | 2 | Missing code | Hawkes & LGCP not in R pipeline |
| C-3 | 🔴 Critical | 1 | Bug | KDE = MCP values (computation failure) |
| M-1 | 🟠 Major | 1 | Transparency | iSSF 4,000-step cap undisclosed (64% data excluded) |
| M-2 | 🟠 Major | 1 | Accuracy | Hazard ratios selectively rounded |
| M-3 | 🟠 Major | 3 | Accuracy | Synchrony values wrong (pair, r, overlap days) |
| M-4 | 🟠 Major | 3 | Method | Claims Circuitscape, uses gdistance |
| M-5 | 🟠 Major | 2 | Bug | Basemap used as conflict model predictor |
| m-1 | 🟡 Minor | 1 | Accuracy | CRS: paper says UTM 46N, code uses EPSG:5266 |
| m-2 | 🟡 Minor | 1 | Transparency | ctmm thinning method undisclosed |
| m-3 | 🟡 Minor | 4 | Design | FPT radius ceiling hit by 3/4 elephants |
| m-4 | 🟡 Minor | 1 | Accuracy | ggplot2 4.0.0 does not exist |
| I-1 | ⚪ Info | — | Config | `issf_strata` config param unused |
| I-2 | ⚪ Info | 3 | Clarity | Resistance mean below stated minimum |
| I-3 | ⚪ Info | 1 | Provenance | Referenced run ID not on disk |

---

## Reproduction Risk Assessment

| Component | Reproducible? | Notes |
|-----------|:---:|-------|
| Data cleaning (step 01) | ✅ Yes | Counts match paper exactly |
| ctmm AKDE (step 08) | ⚠️ Partial | Correct but thinning method under-reported |
| Legacy KDE/MCP (step 09) | ❌ No | Bug produces identical KDE/MCP values |
| iSSF (step 10) | ⚠️ Partial | Subsampling undisclosed; HRs slightly off |
| HMM (step 05) | ⚠️ Partial | Wrong distribution named; results match |
| Conflict model (step 12) | ❌ No | Basemap as predictor; Hawkes/LGCP missing |
| Connectivity (step 11) | ⚠️ Partial | gdistance ≠ Circuitscape; numbers match |
| Synchrony (step 14) | ❌ No | Paper values contradict run output |
| FPT (step 13) | ⚠️ Partial | Ceiling effect unacknowledged |

---

## Recommendations (Priority Order)

1. **Fix the KDE/MCP bug** (C-3) — rewrite `09_home_range_legacy_compare.R` to use `adehabitatHR::mcp()` directly
2. **Implement Hawkes/LGCP in R or remove from Paper 2** (C-2)
3. **Correct "wrapped Cauchy" → "von Mises"** in Papers 1 and 4 (C-1)
4. **Fix synchrony claims in Paper 3** using actual run output (M-3)
5. **Disclose iSSF subsampling** in Paper 1 Methods (M-1)
6. **Fix conflict model predictor selection** to exclude basemap (M-5)
7. **Clarify gdistance vs. Circuitscape** in Paper 3 (M-4)
8. **Align reported HRs** with actual run values (M-2)
9. **Fix ggplot2 version** and all software version claims (m-4)
10. **Update CRS claim** to EPSG:5266 (m-1)

---

## Sources

- **Manuscripts**: `07_manuscripts/manuscript_draft.md`, `paper2_hec_risk.md`, `paper3_connectivity.md`, `paper4_behavior_climate.md`
- **R Pipeline Code**: `04_workflows/01_ingest_standardize.R` through `04_workflows/17_conflict_hotspots.R`
- **Configuration**: `00_governance/config.yml`
- **Run Outputs**: `04_outputs/r/runs/run_20260421_210902/` (all step `run_summary.json` files)
- **Python Legacy Code**: `06_analysis/11_advanced_conflict_modeling.py` (Hawkes/LGCP)
- **Repository root**: `E:/elephant_movement_ecology/`
