# Audit Plan: elephant-movement-bhutan

## Target
- **Papers**: 4 manuscripts in `07_manuscripts/` covering movement ecology, HEC risk, connectivity, and behavioral dynamics of Asian elephants in Bhutan's Gelephu–Sarpang corridor.
- **Codebase**: R pipeline (`04_workflows/01-21 + 99`) and Python legacy pipeline (`06_analysis/`). Config in `00_governance/config.yml`.
- **Run outputs**: `04_outputs/r/runs/run_20260421_210902/` (latest complete run).

## Papers under audit
1. `manuscript_draft.md` — Movement ecology + habitat selection (Paper 1, primary)
2. `paper2_hec_risk.md` — HEC conflict risk modeling
3. `paper3_connectivity.md` — Landscape connectivity + corridors
4. `paper4_behavior_climate.md` — Behavioral states, FPT, phenology, seasonal HR

## Claims to verify
1. Data cleaning: fix counts, retention rate, removal reasons
2. ctmm AKDE: model selection (OUF), home-range areas, CIs, subsampling (n=800)
3. Legacy KDE/MCP comparison: reported areas, claimed bias ratios
4. iSSF: hazard ratios, predictors, random step count, strata definition
5. HMM: distribution families (wrapped Cauchy vs von Mises), state proportions, AIC, transition matrix
6. Conflict: n=10, model type, predictors, Hawkes/LGCP implementation
7. Connectivity: Circuitscape vs gdistance, resistance weights, corridor distances, pinch points
8. Synchrony: cross-correlation values, DTW, overlap days
9. FPT: optimal radii, ARS zones
10. CRS: paper claims vs code usage
11. Software versions: paper claims vs config requirements vs actual

## Method
- Direct comparison of manuscript tables/claims against `run_summary.json` outputs
- Code inspection of R workflow scripts against method descriptions
- Cross-check config defaults against paper-stated parameters
- Flag missing code for claimed analyses
