# Publication Enhancement Recommendations
## Elephant Movement Ecology Figures (57 figures)

---

## EXECUTIVE SUMMARY

| Priority | Action | Figures Affected |
|----------|--------|------------------|
| **CRITICAL** | Regenerate 15 figures at higher pixel width for double-column 300 DPI | 28% of output |
| **HIGH** | Exclude test/scratch figure from submission | 1 figure |
| **MEDIUM** | Fix extreme aspect ratio figure | 1 figure |
| **LOW** | Add missing PDF vector exports | All 57 figures |
| **LOW** | Embed DPI metadata | All PNG files |

---

## 1. CRITICAL: Resolution Enhancements

### Problem
15 figures use `1.5col` or similar widths (~1400 px), yielding only **~210 DPI at double-column** (17 cm) print size. Journals like *Nature*, *Science*, and *Movement Ecology* require ≥300 DPI.

### Affected Figures

| Figure | Current Width | Current DPI@2col | Required Width for 300 DPI |
|--------|--------------|-------------------|---------------------------|
| `03_movement_track_by_state.png` | 1403 px | 210 | **2007 px** |
| `04_home_range_comparison.png` | 1403 px | 210 | **2007 px** |
| `05_selection_coefficients.png` | 1404 px | 210 | **2007 px** |
| `06_social_network.png` | 1404 px | 210 | **2007 px** |
| `09_04_diurnal_activity.png` | 1140 px | 170 | **2007 px** |
| `09_07_rsf_forest_plot.png` | 1602 px | 239 | **2007 px** |
| `10_bayesian_coefficient_summary.png` | 1404 px | 210 | **2007 px** |
| `10_bayesian_posterior_distributions.png` | 1787 px | 267 | **2007 px** |
| `11_conflict_risk_map.png` | 1389 px | 208 | **2007 px** |
| `11_lgcp_intensity_surface.png` | 1396 px | 209 | **2007 px** |
| `12_movement_synchrony_matrix.png` | 1243 px | 186 | **2007 px** |
| `15_conflict_risk_map.png` | 1396 px | 209 | **2007 px** |
| `20_dynamicworld_map.png` | 1408 px | 210 | **2007 px** |
| `20_worldcover_map.png` | 1410 px | 211 | **2007 px** |
| `basemap_test.png` | 1309 px | 196 | **EXCLUDE** |

### Fix Required

In each source script, change the figure size from `1.5col` to `2col`:

```python
# BEFORE (in scripts 03-12, 15, 20):
fig, ax = plt.subplots(figsize=JOURNAL_SIZES["1.5col"])

# AFTER:
fig, ax = plt.subplots(figsize=JOURNAL_SIZES["2col"])
```

Or, for even higher quality, use `2col_square`:
```python
fig, ax = plt.subplots(figsize=JOURNAL_SIZES["2col_square"])  # 7.20 × 7.20 in
```

**Specific scripts to modify:**
1. `06_analysis/03_movement_analysis.py` (line 324)
2. `06_analysis/04_home_range_analysis.py` (line 323)
3. `06_analysis/05_habitat_selection.py` (line 448)
4. `06_analysis/06_social_network_analysis.py` (line 459)
5. `06_analysis/09_visualization.py` — diurnal_activity panel only
6. `06_analysis/10_advanced_habitat_selection.py` — Bayesian figures
7. `06_analysis/11_advanced_conflict_modeling.py` — LGCP/risk map figures
8. `06_analysis/12_movement_synchrony.py` — synchrony matrix (line 258)
9. `06_analysis/15_early_warning_system.py` — both figures
10. `06_analysis/20_landscape_change_analysis.py` — DynamicWorld/WorldCover maps

---

## 2. HIGH: Exclude Non-Submission Figure

### `basemap_test.png` (1.7 MB, 1309×960)
- **Issue:** This is a test/debug file, not a publication figure
- **Action:** Move to a `scratch/` or `tests/` directory, or delete
- **Impact:** Including this in submission materials signals lack of curation

---

## 3. MEDIUM: Aspect Ratio Fix

### `21_conflict_hotspots.png` (2144×423 px)
- **Issue:** Extreme panoramic ratio (5.07:1) — only 423 px tall
- **Cause:** The `plot_hotspot_map()` function uses `JOURNAL_SIZES["2col"]` (7.20 × 3.60 in) but map content doesn't fill vertical space
- **Impact:** Will appear as a thin banner in print; labels may be hard to read

### Fix Options:
**Option A:** Use square format
```python
# In 21_conflict_hotspot_analysis.py, plot_hotspot_map():
fig, ax = plt.subplots(figsize=JOURNAL_SIZES["2col_square"])  # 7.20 × 7.20 in
```

**Option B:** Add a legend panel or supplementary inset
```python
# Split into 2-panel figure: map + summary statistics
fig, (ax_map, ax_stats) = plt.subplots(1, 2, figsize=JOURNAL_SIZES["2col"])
```

---

## 4. LOW: Embed DPI Metadata

### Issue
PNG files lack embedded DPI metadata. Some journal submission systems (e.g., Elsevier Editorial Manager) use this to verify resolution compliance.

### Fix
In `plotting_utils.py`, `save_figure()` function, add DPI to PNG metadata:
```python
if fmt == "png":
    dpi_meta = {"dpi": dpi, **_meta}
    fig.savefig(out, dpi=dpi, metadata=dpi_meta, **save_kw)
```

---

## 5. COSMETIC: Minor Visual Enhancements

### 5.1 Font Readability at Print Size
**Concern:** At single-column width (8.5 cm), 7 pt axis labels may be challenging for readers with visual impairments.

**Fix:** Bump minimum font sizes in `PUB_STYLE`:
```python
"xtick.labelsize": 7,   # → 8
"ytick.labelsize": 7,   # → 8
"legend.fontsize": 7,   # → 8
```

### 5.2 Colorblind Palette Verification
**Status:** ✅ Already using Okabe-Ito palette — excellent.

**Enhancement:** For the land-cover maps (`20_*.png`), ensure the categorical colormap for classification is also colorblind-safe. The default `tab20` is acceptable but not optimal. Consider:
```python
from plotting_utils import CB_PALETTE
# Use Okabe-Ito for categorical land cover instead of tab20
```

### 5.3 Scale Bars and North Arrows
**Status:** ✅ `add_map_elements()` is called on all spatial figures.

**Enhancement:** For double-column maps, increase scale bar font:
```python
add_scalebar(ax, fontsize=7)  # default is 6; bump to 7 for 2-col figures
```

### 5.4 Panel Letters
**Status:** ✅ All multi-panel figures use `label_panel()` with bold letters.

**Enhancement:** Ensure panel letters are black (not inherited from colormap):
```python
ax.text(x, y, letter, color="black", ...)  # explicit color
```

---

## 6. FILE SIZE CONSIDERATIONS

### Large Files (>2 MB)
| Figure | Size | Notes |
|--------|------|-------|
| `09_01_movement_tracks.png` | 2.4 MB | Complex multi-panel track — acceptable |
| `09_02_kde_heatmap.png` | 2.4 MB | Dense raster — acceptable |
| `08_connectivity_analysis.png` | 2.4 MB | Basemap-heavy — acceptable |
| `22_centroid_shifts.png` | 2.4 MB | Basemap-heavy — acceptable |
| `20_dynamicworld_map.png` | 2.0 MB | Satellite-like — acceptable |

**Verdict:** All large files are justified by their content complexity. No compression needed.

### Journal Submission Limits
- **Nature:** ≤10 MB per figure ✅
- **Science:** ≤5 MB per figure ✅
- **Elsevier:** ≤10 MB per figure ✅

---

## 7. REPRODUCTION CHECKLIST

Before final submission:

- [ ] Regenerate all 15 low-DPI figures at `2col` or wider size
- [ ] Remove/relocate `basemap_test.png`
- [ ] Fix aspect ratio for `21_conflict_hotspots.png`
- [ ] Embed DPI metadata in PNG files
- [ ] Verify all figures open cleanly in image viewer
- [ ] Confirm colorblind-safe rendering via simulation (e.g., Coblis tool)
- [ ] Check font embedding (no system-font dependencies on journal side)
- [ ] Ensure all axis labels have units where applicable
- [ ] Verify scale bar lengths are meaningful (round numbers: 1, 2, 5, 10 km)
- [ ] Add figure captions as separate text files for submission

---

## PRIORITY ORDER FOR IMPLEMENTATION

1. **Immediate (5 min):** Remove `basemap_test.png` from submission set
2. **High (2-3 hrs):** Change 15 scripts from `1.5col` → `2col` and regenerate
3. **Medium (1 hr):** Fix `21_conflict_hotspots.png` aspect ratio
4. **Low (15 min):** Embed DPI metadata in PNG files

**Total effort:** ~3.5-4.5 hours for publication-ready output.
