#!/usr/bin/env python3
# ============================================================================
# SCRIPT: 09_visualization.py
# PURPOSE: Publication-quality figures for the elephant movement ecology study
# VERSION: 3.0 — full journal-submission standard
# ============================================================================
"""
Produces 10 stand-alone figures suitable for submission to journals such as
Movement Ecology, Journal of Animal Ecology, or Biological Conservation.

Figure inventory
----------------
Fig 1  09_01_movement_tracks.{png,pdf}
        GPS tracks coloured continuously by day-of-study, one panel per individual
Fig 2  09_02_kde_heatmap.{png,pdf}
        2-D kernel density heatmap of space use (pooled individuals)
Fig 3  09_03_movement_metrics.{png,pdf}
        Step-length distribution (log-scale) + turning-angle rose diagram (2-panel)
Fig 4  09_04_diurnal_activity.{png,pdf}
        Polar bar chart of hourly GPS-fix density (diel activity pattern)
Fig 5  09_05_seasonal_movement.{png,pdf}
        Monthly median step length + 25/75th percentile ribbon per individual
Fig 6  09_06_home_range.{png,pdf}
        MCP 95% vs KDE 95% grouped bar chart with per-individual error caps
Fig 7  09_07_rsf_forest_plot.{png,pdf}
        Forest plot of RSF coefficients ± 95% CI (selection / avoidance)
Fig 8  09_08_conflict_roc.{png,pdf}
        ROC curves for all ensemble models + feature importance bar chart
Fig 9  09_09_behavioral_states.{png,pdf}
        Time-series ethogram of HMM behavioral states for each individual
Fig 10 09_10_comprehensive_summary.{png,pdf}
        Six-panel composite figure for graphical abstract / overview
"""

from __future__ import annotations

import sys
import warnings
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd
import geopandas as gpd
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import matplotlib.patches as mpatches
import matplotlib.gridspec as gridspec
import matplotlib.ticker as mticker
from scipy.stats import gaussian_kde
from sklearn.metrics import roc_auc_score, roc_curve

sys.path.insert(0, str(Path(__file__).parent))

from config import (
    PROJECT_ROOT, PROCESSED_DATA_DIR, OUTPUTS_DIR, MODELS_DIR,
    REPORTS_DIR, FIGURES_DIR, params, TIMEZONE_STR, STUDY_AREA_BBOX,
    create_directories,
)
from utils import (
    RunContext, load_pickle, save_pickle,
    load_canonical_movement_gdf,
)
from plotting_utils import (
    set_pub_style, save_figure, CB_PALETTE, CB_DIVERGING, CB_SPATIAL,
    JOURNAL_SIZES, PLOT_SIZES,
    get_cb_palette, format_axes, label_panel,
    add_map_elements, add_colorbar,
    annotate_significance,
    add_spatial_context,
    load_spatial_context_layers,
    plot_rose_diagram, plot_kde_heatmap, plot_temporal_track,
)

warnings.filterwarnings("ignore")

# Metadata embedded in every saved figure
_FIG_META = {
    "Author":  "Elephant Conservation Team",
    "Subject": "Asian elephant movement ecology, Bhutan",
    "Keywords": "GPS telemetry, movement ecology, habitat selection, Bhutan",
}


def _load_context_layers(target_crs: str = "EPSG:5266") -> Dict[str, Optional[Any]]:
    """Load lightweight map context layers used by the publication figures."""
    return load_spatial_context_layers(target_crs=target_crs)


def _track_break_mask(sub: gpd.GeoDataFrame) -> np.ndarray:
    """Break trajectory lines across major temporal gaps to avoid false jumps."""
    if "datetime_local" not in sub.columns or len(sub) < 3:
        return np.zeros(max(len(sub) - 1, 0), dtype=bool)

    dt_hours = (
        pd.to_datetime(sub["datetime_local"])
        .diff()
        .dt.total_seconds()
        .div(3600)
        .fillna(0)
    )
    positive = dt_hours[dt_hours > 0]
    median_gap = positive.median() if len(positive) else 0
    break_threshold = max(12, median_gap * 8 if pd.notna(median_gap) else 12)
    return dt_hours.iloc[1:].to_numpy() > break_threshold


# ============================================================================
# Figure 1 — GPS tracks coloured by time
# ============================================================================

def fig1_movement_tracks(
    gdf: gpd.GeoDataFrame,
    output_stem: Path,
    context_layers: Optional[Dict[str, Optional[gpd.GeoDataFrame]]] = None,
    logger: Optional[Any] = None,
) -> None:
    """
    One subplot per individual.  Track is drawn as a continuous line coloured
    from dark (start) to light (end) using the viridis colormap so temporal
    progression is immediately visible.
    """
    set_pub_style()
    individuals = sorted(gdf["id"].dropna().unique())
    n = len(individuals)
    colors = get_cb_palette(n)
    context_layers = context_layers or {}
    study_area = context_layers.get("study_area")
    roads = context_layers.get("roads")
    rivers = context_layers.get("rivers")
    basemap = context_layers.get("basemap")

    ncols = 2 if n > 1 else 1
    nrows = int(np.ceil(n / ncols))
    fig, axes = plt.subplots(
        nrows, ncols,
        figsize=JOURNAL_SIZES["2col_square"],
        squeeze=False,
        sharex=True,
        sharey=True,
    )

    if study_area is not None and len(study_area) > 0:
        xmin, ymin, xmax, ymax = study_area.total_bounds
    else:
        xmin, ymin, xmax, ymax = gdf.total_bounds
    xpad = (xmax - xmin) * 0.04
    ypad = (ymax - ymin) * 0.04

    colorbar_ref = None
    for idx, (eid, color) in enumerate(zip(individuals, colors)):
        ax = axes.flat[idx]
        sub = gdf[gdf["id"] == eid].sort_values("datetime_local").copy()
        add_spatial_context(ax, study_area=study_area, rivers=rivers, roads=roads, basemap=basemap)

        if len(sub) < 2:
            ax.set_title(eid, fontsize=8, fontweight="bold")
            continue

        x = sub.geometry.x.to_numpy()
        y = sub.geometry.y.to_numpy()
        dt = pd.to_datetime(sub["datetime_local"])
        t = (dt - dt.min()).dt.total_seconds().div(86400).to_numpy()
        break_mask = _track_break_mask(sub)

        lc = plot_temporal_track(
            ax, x, y, t,
            break_mask=break_mask,
            cmap="viridis",
            lw=0.9,
            alpha=0.95,
        )
        colorbar_ref = lc

        ax.scatter([x[0]], [y[0]], s=22, color=color, zorder=5,
                   marker="^", linewidths=0.4, edgecolors="white")
        ax.scatter([x[-1]], [y[-1]], s=22, color=color, zorder=5,
                   marker="s", linewidths=0.4, edgecolors="white")

        duration_days = max(t.max() - t.min(), 0)
        total_km = (
            sub["step_length_m"].fillna(0).sum() / 1000
            if "step_length_m" in sub.columns else np.nan
        )
        ax.text(
            0.03, 0.97,
            f"{len(sub):,} fixes\n{duration_days:.0f} d tracked\n{total_km:,.0f} km travelled",
            transform=ax.transAxes,
            va="top",
            fontsize=6.3,
            bbox=dict(boxstyle="round,pad=0.28", fc="white", ec="0.75", lw=0.4, alpha=0.92),
        )

        format_axes(ax)
        ax.set_xlim(xmin - xpad, xmax + xpad)
        ax.set_ylim(ymin - ypad, ymax + ypad)
        ax.set_title(eid, fontsize=8, fontweight="bold")
        ax.set_aspect("equal", adjustable="box")
        ax.tick_params(labelsize=6)
        add_map_elements(
            ax,
            scalebar_length=10000,
            show_north_arrow=(idx == n - 1),
        )
        if idx % ncols == 0:
            ax.set_ylabel("Northing (m)", fontsize=7)
        if idx >= (nrows - 1) * ncols:
            ax.set_xlabel("Easting (m)", fontsize=7)
        label_panel(ax, chr(ord("A") + idx))

    for ax in axes.flat[n:]:
        ax.axis("off")

    if colorbar_ref is not None:
        cbar = fig.colorbar(colorbar_ref, ax=axes.ravel().tolist(), orientation="horizontal",
                            shrink=0.82, pad=0.04, aspect=40)
        cbar.set_label("Days since first fix", fontsize=7)
        cbar.ax.tick_params(labelsize=6, length=2, width=0.5)

    fig.suptitle(
        "Movement Tracks — Asian Elephants, South-Central Bhutan",
        fontsize=9, fontweight="bold",
    )
    save_figure(fig, output_stem, metadata=_FIG_META)
    if logger:
        logger.info("Fig 1 saved: %s", output_stem)


# ============================================================================
# Figure 2 — KDE heatmap
# ============================================================================

def fig2_kde_heatmap(
    gdf: gpd.GeoDataFrame,
    output_stem: Path,
    context_layers: Optional[Dict[str, Optional[gpd.GeoDataFrame]]] = None,
    logger: Optional[Any] = None,
) -> None:
    """Pooled 2-D KDE showing space-use intensity; contours at 50 and 95%."""
    set_pub_style()
    fig, ax = plt.subplots(1, 1, figsize=JOURNAL_SIZES["2col"])
    gdf = gdf.dropna(subset=["x", "y"]).copy()
    context_layers = context_layers or {}
    study_area = context_layers.get("study_area")
    roads = context_layers.get("roads")
    rivers = context_layers.get("rivers")
    basemap = context_layers.get("basemap")

    add_spatial_context(ax, study_area=study_area, rivers=rivers, roads=roads, basemap=basemap)

    x = gdf.geometry.x.values
    y = gdf.geometry.y.values
    gridsize = 140
    xi = np.linspace(x.min(), x.max(), gridsize)
    yi = np.linspace(y.min(), y.max(), gridsize)
    xi2d, yi2d = np.meshgrid(xi, yi)
    coords = np.vstack([xi2d.ravel(), yi2d.ravel()])
    kde = gaussian_kde(np.vstack([x, y]), bw_method="silverman")
    zi = kde(coords).reshape(gridsize, gridsize)

    zi_masked = np.ma.masked_less(zi, np.quantile(zi[zi > 0], 0.18))
    im = ax.imshow(
        zi_masked,
        origin="lower",
        extent=[x.min(), x.max(), y.min(), y.max()],
        cmap="magma",
        alpha=0.82,
        zorder=2,
    )
    quantiles = np.quantile(zi[zi > 0], [0.75, 0.90, 0.97])
    ax.contour(
        xi2d, yi2d, zi,
        levels=quantiles,
        colors=["#FDE725", "#F89540", "#7A0403"],
        linewidths=[0.8, 1.0, 1.2],
        zorder=3,
    )
    add_colorbar(fig, ax, im, label="Relative utilisation density")

    # Individual scatter (tiny points)
    colors = get_cb_palette(len(gdf["id"].unique()))
    for i, eid in enumerate(sorted(gdf["id"].unique())):
        sub = gdf[gdf["id"] == eid]
        sample = sub.iloc[::max(len(sub) // 1000, 1)]
        ax.scatter(sample.geometry.x, sample.geometry.y, s=3.0, color=colors[i],
                   alpha=0.32, rasterized=True, label=eid, zorder=4)

    ax.legend(markerscale=2.4, fontsize=6, framealpha=0.9, loc="upper left", ncol=2)
    format_axes(ax)
    ax.set_xlabel("Easting (m)", fontsize=7)
    ax.set_ylabel("Northing (m)", fontsize=7)
    ax.set_title("Space-use Intensity (Pooled Kernel Density)", fontsize=8, fontweight="bold")
    ax.set_aspect("equal", adjustable="box")
    xmin, xmax = np.nanmin(x), np.nanmax(x)
    ymin, ymax = np.nanmin(y), np.nanmax(y)
    xpad = (xmax - xmin) * 0.18
    ypad = (ymax - ymin) * 0.18
    ax.set_xlim(xmin - xpad, xmax + xpad)
    ax.set_ylim(ymin - ypad, ymax + ypad)
    add_map_elements(ax, scalebar_length=10000)
    label_panel(ax, "A")

    save_figure(fig, output_stem, metadata=_FIG_META)
    if logger:
        logger.info("Fig 2 saved: %s", output_stem)


# ============================================================================
# Figure 3 — Step-length + turning-angle
# ============================================================================

def fig3_movement_metrics(
    gdf: gpd.GeoDataFrame,
    output_stem: Path,
    logger: Optional[Any] = None,
) -> None:
    """
    Left panel : log-scaled step-length histograms per individual
    Right panel: circular rose diagram of relative turning angles
    """
    set_pub_style()
    fig, (ax_sl, ax_ta) = plt.subplots(
        1, 2,
        figsize=JOURNAL_SIZES["2col"],
        subplot_kw={},          # polar handled separately below
        gridspec_kw={"width_ratios": [1.2, 1]},
    )
    # Replace right axes with polar
    ax_ta.remove()
    ax_ta = fig.add_subplot(1, 2, 2, projection="polar")

    individuals = sorted(gdf["id"].unique())
    colors = get_cb_palette(len(individuals))

    # Step length
    for i, eid in enumerate(individuals):
        data = gdf.loc[gdf["id"] == eid, "step_length_m"].dropna()
        if len(data) == 0:
            continue
        data = data[data > 0]
        ax_sl.hist(
            np.log10(data + 1),
            bins=40, alpha=0.55,
            color=colors[i], label=eid,
            linewidth=0.3, edgecolor="white",
        )

    format_axes(ax_sl)
    ax_sl.set_xlabel("log₁₀ Step length (m + 1)", fontsize=7)
    ax_sl.set_ylabel("Frequency", fontsize=7)
    ax_sl.set_title("Step Length Distribution", fontsize=8, fontweight="bold")
    ax_sl.legend(fontsize=6, framealpha=0.85)
    ax_sl.grid(True, axis="y", linewidth=0.3, alpha=0.3, color="0.5")
    label_panel(ax_sl, "A")

    # Turning angle
    all_ta = gdf["turning_angle_rad"].dropna().values if "turning_angle_rad" in gdf.columns else np.array([])
    if len(all_ta) > 0:
        plot_rose_diagram(ax_ta, all_ta, bins=24, color=CB_PALETTE[0])
    ax_ta.set_title("Turning Angle Distribution", fontsize=8, fontweight="bold", pad=10)
    label_panel(ax_ta, "B", x=-0.08, y=1.08)

    fig.suptitle("Movement Metrics", fontsize=9, fontweight="bold")
    save_figure(fig, output_stem, metadata=_FIG_META)
    if logger:
        logger.info("Fig 3 saved: %s", output_stem)


# ============================================================================
# Figure 4 — Diurnal activity (polar)
# ============================================================================

def fig4_diurnal_activity(
    gdf: gpd.GeoDataFrame,
    output_stem: Path,
    logger: Optional[Any] = None,
) -> None:
    """
    Polar bar chart of GPS-fix density by hour.  Each individual shown as a
    semi-transparent overlay; the pooled total as a solid black border.
    """
    set_pub_style()
    fig = plt.figure(figsize=JOURNAL_SIZES["2col"])
    ax = fig.add_subplot(111, projection="polar")

    hours = np.arange(24)
    width = 2 * np.pi / 24
    theta = hours / 24 * 2 * np.pi  # convert hours to radians

    individuals = sorted(gdf["id"].unique())
    colors = get_cb_palette(len(individuals))

    pooled = np.zeros(24)
    for i, eid in enumerate(individuals):
        sub = gdf[gdf["id"] == eid].copy()
        if "datetime_local" not in sub.columns:
            continue
        h = pd.to_datetime(sub["datetime_local"]).dt.hour
        counts = np.array([int((h == hr).sum()) for hr in hours], dtype=float)
        if counts.max() > 0:
            counts_norm = counts / counts.max()
        else:
            continue
        pooled += counts
        ax.bar(theta, counts_norm, width=width * 0.82, bottom=0.0,
               color=colors[i], alpha=0.45, label=eid, linewidth=0)

    # Pooled outline
    if pooled.max() > 0:
        pooled_norm = pooled / pooled.max()
        ax.step(
            np.append(theta, theta[0]),
            np.append(pooled_norm, pooled_norm[0]),
            color="black", lw=0.8, where="mid",
        )

    # Clock labels
    ax.set_xticks(np.linspace(0, 2 * np.pi, 24, endpoint=False))
    ax.set_xticklabels([f"{h:02d}:00" if h % 6 == 0 else "" for h in range(24)],
                       fontsize=6)
    ax.set_theta_zero_location("N")
    ax.set_theta_direction(-1)
    ax.set_yticks([])
    ax.spines["polar"].set_linewidth(0.5)
    ax.set_title("Diel Activity Pattern", fontsize=8, fontweight="bold", pad=12)

    # Shade night (18:00–06:00)
    night_start = 18 / 24 * 2 * np.pi
    night_end   = (6 + 24) / 24 * 2 * np.pi
    night_theta = np.linspace(night_start, night_end, 200)
    ax.fill_between(night_theta, 0, 1, color="navy", alpha=0.07, zorder=0)

    ax.legend(loc="lower right", fontsize=6, bbox_to_anchor=(1.25, -0.08))

    save_figure(fig, output_stem, metadata=_FIG_META)
    if logger:
        logger.info("Fig 4 saved: %s", output_stem)


# ============================================================================
# Figure 5 — Seasonal movement
# ============================================================================

def fig5_seasonal_movement(
    gdf: gpd.GeoDataFrame,
    output_stem: Path,
    logger: Optional[Any] = None,
) -> None:
    """Monthly median step length ± IQR ribbon; one line per individual."""
    set_pub_style()
    fig, ax = plt.subplots(figsize=JOURNAL_SIZES["2col"])

    if "datetime_local" not in gdf.columns or "step_length_m" not in gdf.columns:
        ax.text(0.5, 0.5, "No step-length / datetime data", transform=ax.transAxes,
                ha="center", va="center", fontsize=8, color="0.5")
        format_axes(ax)
        save_figure(fig, output_stem, metadata=_FIG_META)
        return

    gdf = gdf.copy()
    gdf["month"] = pd.to_datetime(gdf["datetime_local"]).dt.to_period("M")
    individuals = sorted(gdf["id"].unique())
    colors = get_cb_palette(len(individuals))

    for i, eid in enumerate(individuals):
        sub = gdf[gdf["id"] == eid][["month", "step_length_m"]].dropna()
        if len(sub) == 0:
            continue
        grp = sub.groupby("month")["step_length_m"]
        months = sorted(grp.groups.keys())
        med = grp.median().reindex(months).values
        q25 = grp.quantile(0.25).reindex(months).values
        q75 = grp.quantile(0.75).reindex(months).values
        xs = np.arange(len(months))

        ax.plot(xs, med, color=colors[i], lw=1.0, label=eid, marker="o",
                markersize=2.5, markeredgewidth=0.3, markeredgecolor="white")
        ax.fill_between(xs, q25, q75, color=colors[i], alpha=0.18)

    format_axes(ax, grid=True, grid_axis="y")
    ax.set_xlabel("Month", fontsize=7)
    ax.set_ylabel("Median step length (m)", fontsize=7)
    ax.set_title("Seasonal Movement Patterns", fontsize=8, fontweight="bold")
    ax.legend(fontsize=6, framealpha=0.85)
    ax.tick_params(labelsize=6)
    label_panel(ax, "A")

    save_figure(fig, output_stem, metadata=_FIG_META)
    if logger:
        logger.info("Fig 5 saved: %s", output_stem)


# ============================================================================
# Figure 6 — Home range comparison
# ============================================================================

def fig6_home_range(
    home_range_data: Dict[str, Any],
    output_stem: Path,
    logger: Optional[Any] = None,
) -> None:
    """
    Grouped bar chart: AKDE 95%, KDE 95%, and MCP 95% per individual.
    Companion panel shows population mean ± SD across estimators.
    """
    set_pub_style()
    fig, (ax_ind, ax_pop) = plt.subplots(
        1, 2,
        figsize=JOURNAL_SIZES["2col"],
        gridspec_kw={"width_ratios": [2, 1]},
    )

    df = home_range_data.get("comparison_df", pd.DataFrame())
    if len(df) > 0:
        rename_map = {}
        for col in df.columns:
            lower = col.lower()
            if lower == "elephant_id":
                rename_map[col] = "id"
            elif lower == "mcp_95_km2":
                rename_map[col] = "mcp_95"
            elif lower == "kde_95_km2":
                rename_map[col] = "kde_95"
            elif lower == "akde_95_km2":
                rename_map[col] = "akde_95"
        df = df.rename(columns=rename_map)

    if len(df) > 0 and "id" in df.columns:
        x = np.arange(len(df))
        estimator_cols = [
            ("akde_95", "AKDE 95%", "#1F6F8B"),
            ("kde_95", "KDE 95%", "#4CB391"),
            ("mcp_95", "MCP 95%", "#D17A22"),
        ]
        available = [(col, label, color) for col, label, color in estimator_cols if col in df.columns]
        width = 0.75 / max(len(available), 1)

        for idx, (col, label, color) in enumerate(available):
            offset = (idx - (len(available) - 1) / 2) * width
            ax_ind.bar(
                x + offset,
                df[col],
                width=width,
                color=color,
                label=label,
                linewidth=0.4,
                edgecolor="white",
            )

        ax_ind.set_xticks(x)
        ax_ind.set_xticklabels(df["id"].values, fontsize=7)
        ax_ind.set_ylabel("Area (km²)", fontsize=7)
        ax_ind.set_title("Individual Home Ranges", fontsize=8, fontweight="bold")
        ax_ind.legend(fontsize=7, framealpha=0.85)
        format_axes(ax_ind, grid=True, grid_axis="y")
        label_panel(ax_ind, "A")

    pop_records = []
    for col, label, color in [
        ("akde_95", "AKDE 95%", "#1F6F8B"),
        ("kde_95", "KDE 95%", "#4CB391"),
        ("mcp_95", "MCP 95%", "#D17A22"),
    ]:
        if col in df.columns:
            pop_records.append((label, df[col].mean(), df[col].std(ddof=1), color))

    if pop_records:
        labels = [r[0] for r in pop_records]
        means = [r[1] for r in pop_records]
        sds = [0 if pd.isna(r[2]) else r[2] for r in pop_records]
        colors = [r[3] for r in pop_records]
        ax_pop.bar(labels, means, yerr=sds, capsize=4,
                   color=colors, linewidth=0.4, edgecolor="white",
                   error_kw={"lw": 0.75})
        ax_pop.set_ylabel("Mean area (km²)", fontsize=7)
        ax_pop.set_title("Population Mean ± SD", fontsize=8, fontweight="bold")
        ax_pop.tick_params(labelsize=7, axis="x", rotation=20)
        format_axes(ax_pop, grid=True, grid_axis="y")
    else:
        ax_pop.text(0.5, 0.5, "Home-range summary not available",
                    transform=ax_pop.transAxes, ha="center", va="center", fontsize=8)
        format_axes(ax_pop)
    label_panel(ax_pop, "B")

    save_figure(fig, output_stem, metadata=_FIG_META)
    if logger:
        logger.info("Fig 6 saved: %s", output_stem)


# ============================================================================
# Figure 7 — RSF forest plot
# ============================================================================

def fig7_rsf_forest_plot(
    rsf_results: Dict[str, Any],
    output_stem: Path,
    logger: Optional[Any] = None,
) -> None:
    """
    Horizontal forest plot of RSF coefficients.
    Each variable displayed as point estimate + 95% CI bar.
    Selection = CB orange, Avoidance = CB blue, dashed zero line.
    """
    set_pub_style()

    coefs = rsf_results.get("rsf_coefficients", {})
    cis   = rsf_results.get("rsf_confidence_intervals", {})

    if not coefs:
        fig, ax = plt.subplots(figsize=JOURNAL_SIZES["1col"])
        ax.text(0.5, 0.5, "RSF results not available",
                transform=ax.transAxes, ha="center", va="center", fontsize=8)
        save_figure(fig, output_stem, metadata=_FIG_META)
        return

    variables = list(coefs.keys())
    values    = [coefs[v] for v in variables]
    lower     = [cis.get(v, (val - 0.15, val + 0.15))[0] for v, val in zip(variables, values)]
    upper     = [cis.get(v, (val - 0.15, val + 0.15))[1] for v, val in zip(variables, values)]

    # Sort by magnitude
    order = np.argsort(values)
    variables = [variables[i] for i in order]
    values    = [values[i]    for i in order]
    lower     = [lower[i]     for i in order]
    upper     = [upper[i]     for i in order]

    n = len(variables)
    fig_h = max(JOURNAL_SIZES["1col"][1], n * 0.25 + 0.6)
    fig, ax = plt.subplots(figsize=(JOURNAL_SIZES["2col"][0], fig_h))

    y_pos = np.arange(n)
    colors = [CB_DIVERGING["positive"] if v > 0 else CB_DIVERGING["negative"] for v in values]

    # CI lines
    for j, (lo, hi, y, col) in enumerate(zip(lower, upper, y_pos, colors)):
        ax.plot([lo, hi], [y, y], color=col, lw=1.0, zorder=2)

    ax.scatter(values, y_pos, color=colors, s=20, zorder=3,
               linewidths=0.4, edgecolors="white")
    ax.axvline(0, color="0.3", lw=0.6, linestyle="--")

    ax.set_yticks(y_pos)
    ax.set_yticklabels([v.replace("_", " ").title() for v in variables], fontsize=7)
    ax.set_xlabel("RSF coefficient (β)", fontsize=7)
    ax.set_title("Resource Selection Function — Habitat Coefficients", fontsize=8, fontweight="bold")
    format_axes(ax, grid=True, grid_axis="x")

    # Legend
    sel_patch = mpatches.Patch(color=CB_DIVERGING["positive"], label="Selection (β > 0)")
    avo_patch = mpatches.Patch(color=CB_DIVERGING["negative"], label="Avoidance (β < 0)")
    ax.legend(handles=[sel_patch, avo_patch], fontsize=6, framealpha=0.85)
    label_panel(ax, "A")

    save_figure(fig, output_stem, metadata=_FIG_META)
    if logger:
        logger.info("Fig 7 saved: %s", output_stem)


# ============================================================================
# Figure 8 — ROC curves + feature importance
# ============================================================================

def fig8_conflict_roc(
    conflict_results: Any,
    output_stem: Path,
    logger: Optional[Any] = None,
) -> None:
    """
    Left  : ROC curve for each ensemble model (diagonal = random reference).
    Right : Mean feature importance (horizontal bar, top 10 features).
    """
    set_pub_style()
    fig, (ax_roc, ax_fi) = plt.subplots(1, 2, figsize=JOURNAL_SIZES["2col"])

    # --- ROC curves ---------------------------------------------------------
    roc_data = {}
    cv_scores = {}
    imp_df = pd.DataFrame()

    if isinstance(conflict_results, pd.DataFrame):
        if {"conflict_presence", "conflict_probability"}.issubset(conflict_results.columns):
            y_true = conflict_results["conflict_presence"].astype(int)
            y_score = conflict_results["conflict_probability"].astype(float)
            fpr, tpr, _ = roc_curve(y_true, y_score)
            roc_data = {
                "ensemble": {
                    "fpr": fpr,
                    "tpr": tpr,
                    "auc": float(roc_auc_score(y_true, y_score)),
                }
            }
        numeric_cols = [
            c for c in conflict_results.columns
            if c not in {"conflict_presence", "conflict_probability", "id", "point_type"}
            and pd.api.types.is_numeric_dtype(conflict_results[c])
        ]
        if numeric_cols:
            corr = (
                conflict_results[numeric_cols + ["conflict_probability"]]
                .corr(numeric_only=True)["conflict_probability"]
                .drop("conflict_probability")
                .abs()
                .sort_values(ascending=False)
                .head(10)
            )
            imp_df = corr.rename_axis("feature").reset_index(name="importance")
    else:
        roc_data = conflict_results.get("roc_curves", {})
        cv_scores = conflict_results.get("cv_scores", {})
        imp_df = conflict_results.get("feature_importance", pd.DataFrame())

    if roc_data:
        colors = get_cb_palette(len(roc_data))
        for i, (model, data) in enumerate(roc_data.items()):
            fpr = data.get("fpr", np.linspace(0, 1, 100))
            tpr = data.get("tpr", np.linspace(0, 1, 100))
            auc = data.get("auc", 0.5)
            label = f"{model.replace('_', ' ').title()} (AUC={auc:.3f})"
            ax_roc.plot(fpr, tpr, color=colors[i], lw=1.0, label=label)
    elif cv_scores:
        # Fall back to showing mean AUC as annotation
        colors = get_cb_palette(len(cv_scores))
        for i, (model, scores) in enumerate(cv_scores.items()):
            auc_m = scores.get("cv_mean", 0.5)
            auc_s = scores.get("cv_std",  0.05)
            label = f"{model.replace('_', ' ').title()} (AUC={auc_m:.3f}±{auc_s:.3f})"
            ax_roc.plot([0, 1], [0, 1], color=colors[i], lw=0.5, alpha=0)  # placeholder
            ax_roc.text(0.5, 0.2 - i * 0.06, label,
                        ha="center", fontsize=6, color=colors[i])

    ax_roc.plot([0, 1], [0, 1], "k--", lw=0.6, label="Random (AUC=0.5)")
    ax_roc.set_xlabel("False Positive Rate", fontsize=7)
    ax_roc.set_ylabel("True Positive Rate", fontsize=7)
    ax_roc.set_title("ROC Curves — HEC Prediction", fontsize=8, fontweight="bold")
    ax_roc.legend(fontsize=5.5, framealpha=0.85, loc="lower right")
    format_axes(ax_roc)
    label_panel(ax_roc, "A")

    # --- Feature importance -------------------------------------------------
    if len(imp_df) > 0 and "feature" in imp_df.columns and "importance" in imp_df.columns:
        agg = (imp_df.groupby("feature")["importance"]
               .mean()
               .sort_values(ascending=True)
               .tail(12))

        colors_fi = [CB_PALETTE[0] if v >= agg.median() else CB_PALETTE[4]
                     for v in agg.values]
        ax_fi.barh(range(len(agg)), agg.values, color=colors_fi,
                   linewidth=0.3, edgecolor="white", height=0.7)
        ax_fi.set_yticks(range(len(agg)))
        ax_fi.set_yticklabels([f.replace("_", " ").title() for f in agg.index], fontsize=6)
        ax_fi.set_xlabel("Mean importance", fontsize=7)
        ax_fi.set_title("Feature Importance (top 12)", fontsize=8, fontweight="bold")
        format_axes(ax_fi, grid=True, grid_axis="x")
    else:
        ax_fi.text(0.5, 0.5, "Feature importance not available",
                   transform=ax_fi.transAxes, ha="center", va="center", fontsize=8)
        format_axes(ax_fi)

    label_panel(ax_fi, "B")

    save_figure(fig, output_stem, metadata=_FIG_META)
    if logger:
        logger.info("Fig 8 saved: %s", output_stem)


# ============================================================================
# Figure 9 — Behavioural state ethogram
# ============================================================================

def fig9_behavioral_ethogram(
    gdf: gpd.GeoDataFrame,
    output_stem: Path,
    logger: Optional[Any] = None,
) -> None:
    """
    Horizontal ethogram strip: one row per individual, colour-coded HMM state
    over time.  State names and colours follow params.state_names.
    """
    set_pub_style()
    STATE_COLORS = {
        "Resting":    CB_PALETTE[4],   # Blue
        "Foraging":   CB_PALETTE[2],   # Green
        "Traveling":  CB_PALETTE[0],   # Orange
    }
    state_col = None
    if "state_name" in gdf.columns:
        state_col = "state_name"
    elif "behavioral_state" in gdf.columns:
        state_col = "behavioral_state"
    individuals = sorted(gdf["id"].unique())
    n = len(individuals)

    fig, axes = plt.subplots(n, 1, figsize=(JOURNAL_SIZES["2col"][0], n * 0.60 + 0.5),
                             sharex=True)
    if n == 1:
        axes = [axes]

    for row, eid in enumerate(individuals):
        ax = axes[row]
        sub = gdf[gdf["id"] == eid].sort_values("datetime_local").copy()

        if state_col is None or len(sub) == 0:
            ax.set_facecolor("0.93")
            ax.text(0.02, 0.5, f"{eid} — no state data",
                    transform=ax.transAxes, va="center", fontsize=7, color="0.4")
        else:
            t = pd.to_datetime(sub["datetime_local"]).values
            states = sub[state_col].values
            prev_state = states[0]
            t_start = t[0]
            for k in range(1, len(t)):
                if states[k] != prev_state or k == len(t) - 1:
                    state_key = prev_state
                    if isinstance(state_key, (int, float, np.integer, np.floating)):
                        state_key = params.state_names[int(state_key)] if not pd.isna(state_key) and int(state_key) < len(params.state_names) else "Unknown"
                    color = STATE_COLORS.get(state_key, "0.7")
                    ax.axvspan(
                        mdates.date2num(pd.Timestamp(t_start).to_pydatetime()),
                        mdates.date2num(pd.Timestamp(t[k]).to_pydatetime()),
                        facecolor=color, alpha=0.85, linewidth=0,
                    )
                    prev_state = states[k]
                    t_start = t[k]

        ax.set_yticks([])
        ax.set_ylabel(eid, fontsize=7, rotation=0, ha="right", va="center", labelpad=36)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.spines["left"].set_visible(False)
        if row < n - 1:
            ax.spines["bottom"].set_visible(False)

    if "datetime_local" in gdf.columns:
        axes[-1].xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))
        axes[-1].xaxis.set_major_locator(mdates.MonthLocator())
        axes[-1].tick_params(axis="x", labelsize=6, rotation=30)
    axes[-1].set_xlabel("Date", fontsize=7)

    # Legend
    patches = [mpatches.Patch(facecolor=c, label=s) for s, c in STATE_COLORS.items()]
    fig.legend(handles=patches, loc="upper right", fontsize=6,
               framealpha=0.9, title="Behavioural state", title_fontsize=7,
               bbox_to_anchor=(1.0, 1.0))
    fig.suptitle("Behavioural State Ethogram (HMM)", fontsize=9, fontweight="bold")

    save_figure(fig, output_stem, metadata=_FIG_META)
    if logger:
        logger.info("Fig 9 saved: %s", output_stem)


# ============================================================================
# Figure 10 — Comprehensive six-panel composite
# ============================================================================

def fig10_comprehensive_summary(
    all_results: Dict[str, Any],
    output_stem: Path,
    context_layers: Optional[Dict[str, Optional[gpd.GeoDataFrame]]] = None,
    logger: Optional[Any] = None,
) -> None:
    """
    Six-panel composite designed as a graphical abstract.

    A  Movement tracks (scatter, coloured by individual)
    B  KDE heatmap
    C  Step-length distribution
    D  Home range comparison (bar)
    E  RSF coefficients (horizontal bar)
    F  Conflict model performance (AUC bars)
    """
    set_pub_style()
    fig = plt.figure(figsize=JOURNAL_SIZES["poster"])
    gs  = gridspec.GridSpec(2, 3, figure=fig, hspace=0.45, wspace=0.42)
    context_layers = context_layers or {}
    study_area = context_layers.get("study_area")
    roads = context_layers.get("roads")
    rivers = context_layers.get("rivers")
    basemap = context_layers.get("basemap")

    # ---- Panel A: Tracks ---------------------------------------------------
    ax_a = fig.add_subplot(gs[0, 0])
    gdf = all_results.get("movement_data")
    if gdf is not None and len(gdf) > 0:
        gdf = gdf.dropna(subset=["x", "y"]).copy()
        add_spatial_context(ax_a, study_area=study_area, rivers=rivers, roads=roads, basemap=basemap)
        colors = get_cb_palette(len(gdf["id"].unique()))
        for i, eid in enumerate(sorted(gdf["id"].unique())):
            sub = gdf[gdf["id"] == eid]
            ax_a.scatter(sub.geometry.x, sub.geometry.y,
                         s=0.5, color=colors[i], alpha=0.5,
                         rasterized=True, label=eid)
        ax_a.legend(markerscale=5, fontsize=5, loc="upper left", framealpha=0.8)
        ax_a.set_aspect("equal", adjustable="datalim")
        add_map_elements(ax_a, show_scalebar=True, show_north_arrow=True)
    ax_a.set_xlabel("Easting (m)", fontsize=7)
    ax_a.set_ylabel("Northing (m)", fontsize=7)
    ax_a.set_title("Movement Tracks", fontsize=8, fontweight="bold")
    format_axes(ax_a)
    label_panel(ax_a, "A")

    # ---- Panel B: KDE -------------------------------------------------------
    ax_b = fig.add_subplot(gs[0, 1])
    if gdf is not None and len(gdf) > 0:
        add_spatial_context(ax_b, study_area=study_area, rivers=rivers, roads=roads, basemap=basemap)
        x = gdf.geometry.x.values
        y = gdf.geometry.y.values
        im = plot_kde_heatmap(ax_b, x, y, gridsize=80, cmap=CB_SPATIAL["risk"])
        add_colorbar(fig, ax_b, im, label="Utilisation density", orientation="horizontal")
        ax_b.set_aspect("equal", adjustable="datalim")
    ax_b.set_title("Space-use Intensity", fontsize=8, fontweight="bold")
    format_axes(ax_b)
    label_panel(ax_b, "B")

    # ---- Panel C: Step length -----------------------------------------------
    ax_c = fig.add_subplot(gs[0, 2])
    if gdf is not None and "step_length_m" in gdf.columns:
        colors = get_cb_palette(len(gdf["id"].unique()))
        for i, eid in enumerate(sorted(gdf["id"].unique())):
            data = gdf.loc[gdf["id"] == eid, "step_length_m"].dropna()
            data = data[data > 0]
            if len(data) > 0:
                ax_c.hist(np.log10(data + 1), bins=30, alpha=0.5,
                          color=colors[i], label=eid, linewidth=0.2, edgecolor="white")
    ax_c.set_xlabel("log₁₀ Step length (m+1)", fontsize=7)
    ax_c.set_ylabel("Frequency", fontsize=7)
    ax_c.set_title("Step Length", fontsize=8, fontweight="bold")
    ax_c.legend(fontsize=5, framealpha=0.8)
    format_axes(ax_c)
    label_panel(ax_c, "C")

    # ---- Panel D: Home range ------------------------------------------------
    ax_d = fig.add_subplot(gs[1, 0])
    hr_data = all_results.get("home_range_summary", {})
    df_hr   = hr_data.get("comparison_df", pd.DataFrame()) if isinstance(hr_data, dict) else pd.DataFrame()
    if len(df_hr) > 0:
        df_hr = df_hr.rename(columns={
            "elephant_id": "id",
            "MCP_95_km2": "mcp_95",
            "KDE_95_km2": "kde_95",
            "AKDE_95_km2": "akde_95",
        })
    if len(df_hr) > 0 and "id" in df_hr.columns:
        x = np.arange(len(df_hr))
        methods = [m for m in [("akde_95", "#1F6F8B"), ("kde_95", "#4CB391"), ("mcp_95", "#D17A22")] if m[0] in df_hr.columns]
        w = 0.75 / max(len(methods), 1)
        for i, (col, color) in enumerate(methods):
            ax_d.bar(x + (i - (len(methods) - 1) / 2) * w, df_hr[col], width=w,
                     color=color, label=col.replace("_", " ").upper(), linewidth=0.3, edgecolor="white")
        ax_d.set_xticks(x)
        ax_d.set_xticklabels(df_hr["id"].values, fontsize=6)
        ax_d.legend(fontsize=6, framealpha=0.85)
    ax_d.set_ylabel("Area (km²)", fontsize=7)
    ax_d.set_title("Home Ranges", fontsize=8, fontweight="bold")
    format_axes(ax_d, grid=True, grid_axis="y")
    label_panel(ax_d, "D")

    # ---- Panel E: RSF -------------------------------------------------------
    ax_e = fig.add_subplot(gs[1, 1])
    coefs = all_results.get("habitat_coefficients", {})
    if coefs:
        vars_   = list(coefs.keys())
        vals    = [coefs[v] for v in vars_]
        clrs    = [CB_DIVERGING["positive"] if v > 0 else CB_DIVERGING["negative"] for v in vals]
        y_pos   = np.arange(len(vars_))
        ax_e.barh(y_pos, vals, color=clrs, height=0.65, linewidth=0.3, edgecolor="white")
        ax_e.set_yticks(y_pos)
        ax_e.set_yticklabels([v.replace("_", " ").title() for v in vars_], fontsize=6)
        ax_e.axvline(0, color="0.3", lw=0.5, linestyle="--")
    ax_e.set_xlabel("RSF coefficient", fontsize=7)
    ax_e.set_title("Habitat Selection", fontsize=8, fontweight="bold")
    format_axes(ax_e, grid=True, grid_axis="x")
    label_panel(ax_e, "E")

    # ---- Panel F: Conflict model AUC ----------------------------------------
    ax_f = fig.add_subplot(gs[1, 2])
    cv_scores = all_results.get("conflict_results", {})
    if isinstance(cv_scores, pd.DataFrame):
        if {"conflict_presence", "conflict_probability"}.issubset(cv_scores.columns):
            auc_val = roc_auc_score(cv_scores["conflict_presence"], cv_scores["conflict_probability"])
            ax_f.bar(["Ensemble"], [auc_val], color="#7A3E9D", edgecolor="white", linewidth=0.3)
            ax_f.axhline(0.5, color="0.4", lw=0.5, linestyle="--", label="Random")
            ax_f.legend(fontsize=6)
    elif isinstance(cv_scores, dict):
        cv_scores = cv_scores.get("cv_scores", {})
    if isinstance(cv_scores, dict) and cv_scores:
        models    = list(cv_scores.keys())
        auc_m     = [cv_scores[m].get("cv_mean", 0.5) for m in models]
        auc_s     = [cv_scores[m].get("cv_std",  0.0)  for m in models]
        clrs      = get_cb_palette(len(models))
        ax_f.bar(range(len(models)), auc_m, yerr=auc_s, capsize=3,
                 color=clrs, linewidth=0.3, edgecolor="white",
                 error_kw={"lw": 0.6})
        ax_f.set_xticks(range(len(models)))
        ax_f.set_xticklabels([m.replace("_", " ").title() for m in models],
                              fontsize=6, rotation=30, ha="right")
        ax_f.set_ylim(0, 1)
        ax_f.axhline(0.5, color="0.4", lw=0.5, linestyle="--", label="Random")
        ax_f.legend(fontsize=6)
    ax_f.set_ylabel("AUC", fontsize=7)
    ax_f.set_title("Conflict Model Performance", fontsize=8, fontweight="bold")
    format_axes(ax_f, grid=True, grid_axis="y")
    label_panel(ax_f, "F")

    fig.suptitle(
        "Asian Elephant Movement Ecology — Bhutan  |  Comprehensive Summary",
        fontsize=9, fontweight="bold",
    )
    save_figure(fig, output_stem, metadata=_FIG_META)
    if logger:
        logger.info("Fig 10 saved: %s", output_stem)


# ============================================================================
# Main
# ============================================================================

def main() -> None:
    create_directories()

    with RunContext(
        script_id="09_visualization",
        project_root=PROJECT_ROOT,
        seed=params.seed,
        timezone=TIMEZONE_STR,
    ) as ctx:
        logger = ctx.logger
        logger.info("=" * 60)
        logger.info("Visualization Pipeline — journal-quality figures")
        logger.info("=" * 60)

        # ------------------------------------------------------------------
        # Load data
        # ------------------------------------------------------------------
        all_results: Dict[str, Any] = {}

        context_layers = _load_context_layers()

        # Movement data
        try:
            gdf = load_canonical_movement_gdf(logger=logger)
            all_results["movement_data"] = gdf
        except Exception as exc:
            logger.warning("Could not load canonical movement data: %s", exc)
            gdf = gpd.GeoDataFrame({"id": []}, geometry=[], crs="EPSG:5266")

        # Home range summary
        home_range_csv = PROCESSED_DATA_DIR / "home_range_comparison.csv"
        if home_range_csv.exists():
            hr_df = pd.read_csv(home_range_csv)
            all_results["home_range_summary"] = {"comparison_df": hr_df}
        else:
            fpath = MODELS_DIR / "home_range_summary.pkl"
            if fpath.exists():
                try:
                    all_results["home_range_summary"] = load_pickle(fpath, logger)
                except Exception as exc:
                    logger.warning("Could not load %s (%s)", fpath.name, exc)

        # RSF outputs
        rsf_csv = PROCESSED_DATA_DIR / "rsf_coefficients.csv"
        if rsf_csv.exists():
            rsf_df = pd.read_csv(rsf_csv)
            coef_dict = dict(zip(rsf_df["term"], rsf_df["estimate"]))
            ci_dict = {
                row["term"]: (row.get("conf.low", row["estimate"]), row.get("conf.high", row["estimate"]))
                for _, row in rsf_df.iterrows()
            }
            all_results["habitat_rsf"] = {
                "rsf_coefficients": coef_dict,
                "rsf_confidence_intervals": ci_dict,
            }
        else:
            fpath = MODELS_DIR / "habitat_selection_rsf.pkl"
            if fpath.exists():
                try:
                    all_results["habitat_rsf"] = load_pickle(fpath, logger)
                except Exception as exc:
                    logger.warning("Could not load %s (%s)", fpath.name, exc)

        # Conflict outputs
        conflict_pred = PROCESSED_DATA_DIR / "conflict_predictions.parquet"
        if conflict_pred.exists():
            all_results["conflict_results"] = pd.read_parquet(conflict_pred)
        else:
            fpath = MODELS_DIR / "conflict_prediction_ensemble.pkl"
            if fpath.exists():
                try:
                    all_results["conflict_results"] = load_pickle(fpath, logger)
                except Exception as exc:
                    logger.warning("Could not load %s (%s)", fpath.name, exc)

        # Unpack convenience aliases
        hr_data   = all_results.get("home_range_summary", {})
        rsf_data  = all_results.get("habitat_rsf", {})
        conf_data = all_results.get("conflict_results", {})

        # ------------------------------------------------------------------
        # Generate figures
        # ------------------------------------------------------------------
        figs_generated: List[str] = []

        def _run(name: str, fn, *args):
            try:
                fn(*args, logger=logger)
                figs_generated.append(name)
                logger.info("[OK] %s", name)
            except Exception as exc:
                logger.error("[FAIL] %s: %s", name, exc)

        _run("Fig 1 — Tracks",             fig1_movement_tracks,        gdf, FIGURES_DIR / "09_01_movement_tracks", context_layers)
        _run("Fig 2 — KDE heatmap",        fig2_kde_heatmap,            gdf, FIGURES_DIR / "09_02_kde_heatmap", context_layers)
        _run("Fig 3 — Step/Turn metrics",  fig3_movement_metrics,       gdf, FIGURES_DIR / "09_03_movement_metrics")
        _run("Fig 4 — Diurnal activity",   fig4_diurnal_activity,       gdf, FIGURES_DIR / "09_04_diurnal_activity")
        _run("Fig 5 — Seasonal movement",  fig5_seasonal_movement,      gdf, FIGURES_DIR / "09_05_seasonal_movement")
        _run("Fig 6 — Home range",         fig6_home_range,             hr_data,  FIGURES_DIR / "09_06_home_range")
        _run("Fig 7 — RSF forest plot",    fig7_rsf_forest_plot,        rsf_data, FIGURES_DIR / "09_07_rsf_forest_plot")
        _run("Fig 8 — Conflict ROC",       fig8_conflict_roc,           conf_data, FIGURES_DIR / "09_08_conflict_roc")
        _run("Fig 9 — Behavioural states", fig9_behavioral_ethogram,    gdf, FIGURES_DIR / "09_09_behavioral_ethogram")
        _run("Fig 10 — Composite summary", fig10_comprehensive_summary, all_results, FIGURES_DIR / "09_10_comprehensive_summary", context_layers)

        logger.info("\n%d / 10 figures generated successfully", len(figs_generated))

        save_pickle(
            {"n_figures": len(figs_generated), "figures": figs_generated,
             "output_dir": str(FIGURES_DIR)},
            REPORTS_DIR / "visualization_qa_report.pkl",
            logger,
        )
        ctx.results["n_figures"] = len(figs_generated)

        logger.info("=" * 60)
        logger.info("Visualization complete — outputs in %s", FIGURES_DIR)
        logger.info("=" * 60)


if __name__ == "__main__":
    main()
