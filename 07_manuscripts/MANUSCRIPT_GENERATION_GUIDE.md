# Manuscript Generation Guide

**Last updated:** 2026-04-13  
**Status:** Quarto-based system (recommended) — legacy Python script removed

---

## 🎯 Overview

This project uses **Quarto** (`.qmd` files) for manuscript generation, not a Python script.  
The system dynamically pulls results from your latest R pipeline run and embeds tables, figures, and statistics into a structured scientific paper.

### Architecture

```
05_reports_quarto/
├── _quarto.yml           ← Project config (HTML, PDF, DOCX output)
├── manuscript.qmd        ← Main manuscript (auto-populates from RUN_DIR)
├── supplementary.qmd     ← Supplementary materials
├── references.bib        ← 5 BibTeX entries (movement ecology methods)
└── nature.csl            ← Nature journal citation style

04_outputs/R_runs/
└── run_YYYYMMDD_HHMMSS/  ← Latest run (source of all data/figures)
    ├── 01_ingest_standardize/run_summary.json
    ├── 04_movement_metrics/movement_summary.csv
    ├── 07_resource_selection/rsf_coefficients.csv
    ├── 09_home_range_legacy_compare/home_range_comparison.csv
    ├── 10_step_selection_amt/issf_coefficients.csv
    ├── 19_figures_publication/figures/fig*.png
    └── ... (21 steps total)
```

---

## 🚀 Quick Start

### Prerequisites

```bash
# Install Quarto: https://quarto.org/docs/get-started/
# Verify installation:
quarto --version

# R must be available on PATH
Rscript --version
```

### Render the Manuscript

```bash
# Navigate to the Quarto directory
cd 05_reports_quarto

# Set RUN_DIR to your latest R run (REQUIRED — no default)
set RUN_DIR=E:\elephant_movement_ecology\04_outputs\R_runs\run_20260409_212535

# Render all formats (HTML, PDF, DOCX)
quarto render manuscript.qmd
quarto render supplementary.qmd

# Or render HTML only (fastest)
quarto render manuscript.qmd --to html

# Or render PDF (requires LaTeX engine)
quarto render manuscript.qmd --to pdf
```

### Windows Batch Shortcut

Create `render_manuscript.bat` in the project root:

```bat
@echo off
set RUN_DIR=E:\elephant_movement_ecology\04_outputs\R_runs\run_20260409_212535
cd 05_reports_quarto
echo Rendering manuscript...
quarto render manuscript.qmd
echo Rendering supplementary materials...
quarto render supplementary.qmd
echo Done. Check _output/ for results.
pause
```

---

## 📁 Output

After rendering, outputs appear in:

```
05_reports_quarto/_output/
├── manuscript.html           ← Browser-viewable (default)
├── manuscript.pdf            ← PDF (if --to pdf)
├── manuscript.docx           ← Word (if --to docx)
├── supplementary.html        ← Supplementary materials
└── supplementary.pdf         ← Supplementary PDF
```

---

## 🔧 How Auto-Population Works

Both `manuscript.qmd` and `supplementary.qmd` use the `RUN_DIR` environment variable to locate analysis outputs. If `RUN_DIR` is **not set or empty**, all dynamic chunks (tables, figures, statistics) will silently produce **no output**.

### What Gets Auto-Populated

| Section | Source File | Content |
|---------|------------|---------|
| Collar summary | `$RUN_DIR/01_ingest_standardize/run_summary.json` | Total fixes, retention rate, elephants |
| Movement summary | `$RUN_DIR/04_movement_metrics/movement_summary.csv` | Step lengths, distances per elephant |
| Home range table | `$RUN_DIR/09_home_range_legacy_compare/home_range_comparison.csv` | MCP, KDE, AKDE areas (km²) |
| Home range figure | `$RUN_DIR/19_figures_publication/figures/fig03_home_range_comparison.png` | Comparison map |
| RSF coefficients | `$RUN_DIR/19_figures_publication/figures/fig04_rsf_forest_plot.png` | Forest plot |
| iSSF coefficients | `$RUN_DIR/19_figures_publication/figures/fig05_issf_coefficients.png` | Selection coefficients |
| HMM states | `$RUN_DIR/19_figures_publication/figures/fig06_hmm_diagnostics.png` | Behavioral state diagnostics |
| Discussion stats | `$RUN_DIR/09_home_range_legacy_compare/home_range_comparison.csv` | AKDE range statistics |

### Supplementary Auto-Population

| Section | Source | Status |
|---------|--------|--------|
| QC figures | `$RUN_DIR/03_qc_spatiotemporal/figures/qc_diagnostics.png` | ✅ Works |
| ctmm variograms | `$RUN_DIR/08_home_range_ctmm/figures/variogram_*.png` | ✅ Works |
| RSF table | `$RUN_DIR/07_resource_selection/rsf_coefficients.csv` | ✅ Works |
| iSSF table | `$RUN_DIR/10_step_selection_amt/issf_coefficients.csv` | ✅ Works |
| HMM proportions | `$RUN_DIR/05_behavioral_states_hmm/state_proportions.csv` | ✅ Works |
| Package versions | `04_outputs/reports/r_package_versions.csv` | ⚠️ Stale (see Known Issues) |

---

## 📋 Manuscript Structure

### manuscript.qmd Sections

```markdown
# Title              — Species, location, methods
# Abstract           — ~100 words, structured
# Introduction       — Conservation context, methods overview
# Methods
  ├── Study Area
  ├── GPS Collar Data
  ├── Home Range Estimation (AKDE, KDE, MCP)
  ├── Step Selection Function (amt iSSF)
  └── Behavioral State Classification (momentuHMM)
# Results
  ├── Movement Summary (auto-table)
  ├── Home Range (auto-table + auto-figure)
  ├── Habitat Selection (auto-figure)
  └── Behavioral States (auto-figure)
# Discussion         — Partially auto-populated (AKDE ranges)
# Conclusions        — Static text
# References         — Auto-formatted via nature.csl
```

### supplementary.qmd Sections

```markdown
S1. QC Figures
S2. ctmm Variogram Diagnostics (per elephant)
S3. RSF Coefficient Table
S4. iSSF Coefficient Table
S5. HMM State Proportions
S6. R Package Versions
```

---

## ✏️ What You MUST Edit Manually

### Critical

1. **Author names and affiliations** — Currently institutional only ("Department of Forests and Park Services")
2. **RUN_DIR path** — Update to latest run each time you re-render
3. **Discussion section** — Currently prints raw AKDE ranges only; needs interpretation, literature comparison, and biological meaning
4. **Results narrative** — Auto-tables/figures are embedded, but the prose doesn't yet describe them (e.g., "GMC_01 had the largest home range at 1,004 km² MCP 95%")

### Recommended

5. **Introduction** — Add elephant-specific literature (e.g., Sukumar 2006, Williams 2020 Bhutan studies)
6. **References** — Only 5 method papers; add ecology, conservation, and regional studies (~30-50 total for a full paper)
7. **Ethics statement** — Add animal welfare protocol numbers
8. **Funding** — Add grant numbers and acknowledgments
9. **Data availability** — Add repository URL or statement

### Optional

10. **Target journal** — Adjust `_quarto.yml` format for specific journal templates
11. **Figure captions** — Currently generic; expand with statistical details
12. **Supplementary tables** — Add raw coefficient tables with confidence intervals

---

## 🎨 Output Formats

### HTML (Default — Fastest)
```bash
quarto render manuscript.qmd --to html
```
**Best for:** Preview, co-author sharing, web review

### PDF (Journal Submission)
```bash
quarto render manuscript.qmd --to pdf
```
**Requires:** TeX Live or MiKTeX installed  
**Best for:** Journal submission, archival

### DOCX (Word Editing)
```bash
quarto render manuscript.qmd --to docx
```
**Best for:** Co-authors who prefer Word, journal Word templates

---

## 🔄 Workflow: After a New R Run

```bash
# 1. Identify the latest run
dir 04_outputs\R_runs\ /od /b
# → run_20260409_212535 (or newer)

# 2. Update RUN_DIR
set RUN_DIR=E:\elephant_movement_ecology\04_outputs\R_runs\run_YYYYMMDD_HHMMSS

# 3. Render
cd 05_reports_quarto
quarto render manuscript.qmd
quarto render supplementary.qmd

# 4. Review output
start _output\manuscript.html
```

---

## 🐛 Known Issues

### Issue 1: `RUN_DIR` Has No Default

**Symptom:** Manuscript renders but tables/figures are missing.  
**Cause:** `RUN_DIR` not set in environment.  
**Fix:**
```bash
set RUN_DIR=E:\elephant_movement_ecology\04_outputs\R_runs\run_20260409_212535
```

**Proposed improvement:** Add a fallback in `manuscript.qmd`:
```r
run_dir <- Sys.getenv("RUN_DIR")
if (run_dir == "") {
  # Find most recent run automatically
  runs_dir <- file.path("E:/elephant_movement_ecology/04_outputs/R_runs")
  all_runs <- list.dirs(runs_dir, recursive = FALSE, full.names = TRUE)
  run_dir <- all_runs[length(all_runs)]
  message(sprintf("No RUN_DIR set; using latest: %s", run_dir))
}
```

### Issue 2: Stale Package Version Report

**Symptom:** `r_package_versions.csv` shows `ctmm: NOT_INSTALLED` despite ctmm being used.  
**Cause:** Report generated from a different R environment than the one that ran the pipeline.  
**Fix:** Regenerate after each run via `00_governance/packages.R`, or pull versions from `run_manifest.json` instead.

### Issue 3: RSF Model Non-Significant

**Symptom:** All 16 RSF covariates have p > 0.05 in `$RUN_DIR/07_resource_selection/rsf_coefficients.csv`.  
**Context:** The iSSF model (step 10) shows highly significant results (NDVI p=4e-9, elevation p<1e-85).  
**Interpretation:** Global RSF may suffer from spatial autocorrelation or pseudo-replication; iSSF accounts for movement autocorrelation and is the preferred analysis. The manuscript should clarify this distinction.

### Issue 4: Missing Figures in Manuscript

Currently embedded: fig03 (home range), fig04 (RSF), fig06 (HMM).

**Not embedded but available:**
- `fig01_study_area_map.png` — Should appear in Methods → Study Area
- `fig02_movement_tracks_by_state.png` — Should appear in Results → Movement
- `fig05_issf_coefficients.png` — Should appear in Results → Step Selection
- `fig07_comprehensive_summary.png` — Candidate for Discussion or cover figure

### Issue 5: `Sys.Date()` Produces Moving Date

The manuscript date field uses `r Sys.Date()`, which changes every render.  
**Fix:** Use a fixed date or the run start time from `run_manifest.json`.

---

## 📊 Target Journal Adaptation

The manuscript currently uses `nature.csl` (superscript numeric citations). To adapt for other journals:

| Journal | CSL File | Format Notes |
|---------|----------|-------------|
| **Nature** | `nature.csl` (current) | ≤3,000 words main text |
| **Science** | Download from Zotero | ≤4,500 words |
| **Biological Conservation** | `elsevier-harvard.csl` | Word preferred |
| **Journal of Applied Ecology** | `ecology-letters.csl` | ≤7,500 words |
| **Movement Ecology** | `biomed-central.csl` | LaTeX preferred, no word limit |
| **PLOS ONE** | `plos.csl` | No word limit |

Update `_quarto.yml`:
```yaml
csl: elsevier-harvard.csl  # Change for target journal
```

Download CSL files from: https://github.com/citation-style-language/styles

---

## 🛠️ Advanced: Converting to Word for Co-Authors

```bash
# Via Quarto
quarto render manuscript.qmd --to docx

# Via Pandoc (if Quarto not available)
cd 05_reports_quarto
set RUN_DIR=E:\elephant_movement_ecology\04_outputs\R_runs\run_20260409_212535
pandoc manuscript.qmd -o manuscript.docx --bibliography=references.bib --csl=nature.csl
```

---

## 📋 Pre-Submission Checklist

### Content
- [ ] Author names, affiliations, and emails filled in
- [ ] Abstract <250 words (or per journal limit)
- [ ] All results verified against actual R run outputs
- [ ] Discussion expanded with biological interpretation and literature comparison
- [ ] References expanded to 30-50 citations (currently 5)
- [ ] Ethics statement with protocol numbers
- [ ] Funding acknowledgments with grant numbers
- [ ] Data availability statement

### Technical
- [ ] `RUN_DIR` set to latest run
- [ ] Manuscript renders without errors (`quarto render manuscript.qmd`)
- [ ] Supplementary renders (`quarto render supplementary.qmd`)
- [ ] All figures load correctly in output
- [ ] Tables render with proper formatting (not raw CSV)
- [ ] Citations resolve (check References section populates)
- [ ] PDF compiles (if submitting PDF)

### Figures
- [ ] 15 low-DPI figures regenerated per `ENHANCEMENT_RECOMMENDATIONS.md`
- [ ] `basemap_test.png` removed from figure set
- [ ] All figures cited in text appear in output
- [ ] Figure captions complete with statistical details
- [ ] Scale bars and north arrows present on maps

### Reproducibility
- [ ] Run ID recorded in manuscript (e.g., "Analysis run: run_20260409_212535")
- [ ] R version and key package versions listed (supplementary)
- [ ] `run_manifest.json` archived with submission

---

## 💡 Recommended Workflow

```
Phase 1: Generate
  └── Run full R pipeline → Set RUN_DIR → quarto render manuscript.qmd

Phase 2: Edit (Markdown/HTML)
  └── Open _output/manuscript.html in browser for review
  └── Edit manuscript.qmd in VS Code or RStudio
  └── Re-render frequently to check changes

Phase 3: Expand
  └── Add 25-40 more references to references.bib
  └── Expand Discussion with literature comparison
  └── Add Results prose describing auto-populated numbers

Phase 4: Co-Review
  └── Render to DOCX → share with co-authors
  └── Collect feedback → edit manuscript.qmd → re-render

Phase 5: Submit
  └── Adjust CSL and format for target journal
  └── Render final PDF
  └── Verify all checklist items
```

---

## 📝 Summary

| Feature | Status | Notes |
|---------|--------|-------|
| Quarto manuscript | ✅ Working | `manuscript.qmd` |
| Supplementary materials | ✅ Working (1 bug) | QC figure path was wrong — fixed |
| Auto-population from R runs | ✅ Working | Requires `RUN_DIR` set |
| Multi-format output (HTML/PDF/DOCX) | ✅ Working | `quarto render --to ...` |
| Citation management | ⚠️ Partial | 5 references, need 30-50 |
| Figure embedding | ⚠️ Partial | 3 of 7 publication figures embedded |
| Table rendering | ✅ Working | gt or kable fallback |
| Run versioning | ✅ Working | Timestamped `R_runs/` directories |
| Legacy Python script | ❌ Removed | `generate_manuscript.py` never existed |

**Bottom line:** The Quarto system works well. The main work remaining is editorial — expanding references, adding prose to Results and Discussion, and filling in author/ethics information.
