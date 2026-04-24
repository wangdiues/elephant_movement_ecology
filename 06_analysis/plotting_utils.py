#!/usr/bin/env python3
"""
Publication-Quality Plotting Utilities — Elephant Movement Ecology

Targets
-------
* Nature / Science single-column (89 mm) and double-column (183 mm)
* Movement Ecology / Journal of Animal Ecology page widths
* Minimum 7 pt font (axis labels 8 pt, titles 9 pt, panel letters 9 pt bold)
* 300 DPI PNG  +  lossless PDF (vector) by default; 600 DPI TIFF on request
* Okabe-Ito colorblind-safe palette throughout
* Minimal chartjunk: top/right spines removed, no background grid by default
"""

from __future__ import annotations

from html import escape
import logging
import os
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

import matplotlib
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import numpy as np
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.patches import FancyArrow, FancyArrowPatch
from matplotlib.colors import LinearSegmentedColormap

logger = logging.getLogger(__name__)
_SPATIAL_CONTEXT_CACHE: Dict[Tuple[str, bool, bool, bool], Dict[str, Any]] = {}

MAPTILER_API_KEY_ENV = "MAPTILER_API_KEY"
# OpenTopoMap: free, no API key, natural green/terrain style — ideal for
# ecology and movement papers.  Stadia (Stamen) tiles require a paid key.
DEFAULT_STATIC_TILE_PROVIDER = "OpenTopoMap"
DEFAULT_INTERACTIVE_TILE_PROVIDER = "MapTiler.Streets"
FALLBACK_STATIC_TILE_PROVIDER = "CartoDB.PositronNoLabels"
FALLBACK_INTERACTIVE_TILE_PROVIDER = "CartoDB.Positron"
DEFAULT_TILE_ZOOM_ADJUST = -1
DEFAULT_BASEMAP_ALPHA = 0.74
LOCAL_RASTER_BASEMAP_LIGHTEN = 0.12

# Caption attribution strings
ATTRIBUTION_OPENTOPOMAP = "Basemap: OpenTopoMap (opentopomap.org)"
ATTRIBUTION_STAMEN = "Basemap: Stamen Terrain Background (Stadia Maps — API key required)"

_TILE_PROVIDER_ALIASES = {
    "openstreetmap": "OpenStreetMap.Mapnik",
    "openstreetmap.mapnik": "OpenStreetMap.Mapnik",
    "cartodb positron": "CartoDB.Positron",
    "cartodb.positron": "CartoDB.Positron",
    "cartodb positronnolabels": "CartoDB.PositronNoLabels",
    "cartodb.positronnolabels": "CartoDB.PositronNoLabels",
    "cartodb dark_matter": "CartoDB.DarkMatter",
    "cartodb.darkmatter": "CartoDB.DarkMatter",
    "esri worldimagery": "Esri.WorldImagery",
    "esri.worldimagery": "Esri.WorldImagery",
    "esri topo": "Esri.WorldTopoMap",
    "esri.worldtopomap": "Esri.WorldTopoMap",
    "maptiler": "MapTiler.Streets",
    "maptiler.streets": "MapTiler.Streets",
    "streets": "MapTiler.Streets",
    "maptiler.backdrop": "MapTiler.Backdrop",
    "backdrop": "MapTiler.Backdrop",
    # Natural terrain (free, no API key)
    "opentopomap": "OpenTopoMap",
    "topo": "OpenTopoMap",
    "green": "OpenTopoMap",
    # Stamen / Stadia — requires Stadia API key
    "stamen": "Stadia.StamenTerrainBackground",
    "stamen_green": "Stadia.StamenTerrainBackground",
    "stamen_terrain_bg": "Stadia.StamenTerrainBackground",
    "stamen terrain background": "Stadia.StamenTerrainBackground",
    "stadia.stamenterrainbackground": "Stadia.StamenTerrainBackground",
    "stamen_terrain": "Stadia.StamenTerrain",
    "stamen terrain": "Stadia.StamenTerrain",
    "stadia.stamenterrain": "Stadia.StamenTerrain",
}

# ============================================================================
# Journal figure-size presets  (width, height) in INCHES
# 1 inch = 25.4 mm
# ============================================================================

# Nature / Science — https://www.nature.com/nature/for-authors/formatting-guide
JOURNAL_SIZES: Dict[str, Tuple[float, float]] = {
    # Single column  ≈ 89 mm
    "1col":        (3.50, 2.63),   # 3:4 aspect
    "1col_square": (3.50, 3.50),
    "1col_tall":   (3.50, 4.33),
    # 1.5 column  ≈ 120 mm
    "1.5col":      (4.72, 3.54),
    "1.5col_tall": (4.72, 5.51),
    # Double column  ≈ 183 mm
    "2col":        (7.20, 3.60),   # wide landscape
    "2col_square": (7.20, 7.20),
    "2col_tall":   (7.20, 9.00),
    # Full-page poster / dashboard
    "poster":      (11.0, 8.50),
}

# Legacy size names kept for back-compat
PLOT_SIZES = {
    "small":   JOURNAL_SIZES["1col"],
    "medium":  JOURNAL_SIZES["1.5col"],
    "large":   JOURNAL_SIZES["2col"],
    "xlarge":  JOURNAL_SIZES["2col_tall"],
    "poster":  JOURNAL_SIZES["poster"],
}

DPI_PRESETS: Dict[str, int] = {
    "draft":       150,
    "publication": 300,
    "line_art":    600,
    "tiff":        600,
    "archive":    1200,
}

# ============================================================================
# Colorblind-safe palettes
# ============================================================================

# Okabe-Ito (Bang Wong 2011, Nature Methods)
CB_PALETTE: List[str] = [
    "#E69F00",  # Orange
    "#56B4E9",  # Sky Blue
    "#009E73",  # Bluish Green
    "#F0E442",  # Yellow
    "#0072B2",  # Blue
    "#D55E00",  # Vermillion
    "#CC79A7",  # Reddish Purple
    "#000000",  # Black
]

CB_DIVERGING: Dict[str, str] = {
    "positive": "#D55E00",  # Vermillion
    "negative": "#0072B2",  # Blue
    "neutral":  "#999999",  # Grey
}

CB_SEQUENTIAL: Dict[str, List[str]] = {
    "green":  ["#F7FCF5", "#C7E9C0", "#74C476", "#238B45", "#00441B"],
    "blue":   ["#F7FBFF", "#C6DBEF", "#6BAED6", "#2171B5", "#08306B"],
    "orange": ["#FFF5EB", "#FDD0A2", "#FD8D3C", "#D94801", "#7F2704"],
}

CB_SPATIAL: Dict[str, str] = {
    "elevation":   "YlOrBr",    # colorblind-safe elevation
    "vegetation":  "YlGn",
    "temperature": "RdBu_r",    # diverging, RdBu is CB-friendly
    "rainfall":    "YlGnBu",
    "risk":        "YlOrRd",
    "movement":    "viridis",
    "land_cover":  "tab20",
}

# Continuous sequential colormap built from Okabe-Ito blue→orange
_CB_CONTINUOUS = LinearSegmentedColormap.from_list(
    "cb_seq", ["#0072B2", "#56B4E9", "#F0E442", "#E69F00", "#D55E00"], N=256
)

# ============================================================================
# Publication rcParams
# ============================================================================

PUB_STYLE: Dict[str, Any] = {
    # Font — Arial is preferred by Nature; fall back to Liberation/DejaVu
    "font.family":      "sans-serif",
    "font.sans-serif":  ["Arial", "Helvetica", "Liberation Sans", "DejaVu Sans"],
    "font.size":        8,

    # Axes
    "axes.titlesize":   9,
    "axes.titleweight": "bold",
    "axes.titlepad":    4,
    "axes.labelsize":   8,
    "axes.labelweight": "normal",
    "axes.linewidth":   0.75,
    "axes.spines.top":  False,
    "axes.spines.right": False,
    "axes.grid":        False,
    "axes.axisbelow":   True,

    # Ticks — inward, matching Nature style
    "xtick.labelsize":  7,
    "ytick.labelsize":  7,
    "xtick.direction":  "in",
    "ytick.direction":  "in",
    "xtick.major.size": 3,
    "ytick.major.size": 3,
    "xtick.minor.size": 1.5,
    "ytick.minor.size": 1.5,
    "xtick.major.width": 0.75,
    "ytick.major.width": 0.75,
    "xtick.top":        False,
    "ytick.right":      False,

    # Legend
    "legend.fontsize":   7,
    "legend.title_fontsize": 8,
    "legend.framealpha": 0.9,
    "legend.edgecolor":  "0.8",
    "legend.fancybox":   False,
    "legend.borderpad":  0.4,
    "legend.handlelength": 1.5,

    # Lines and markers
    "lines.linewidth":  1.0,
    "lines.markersize": 3,

    # Patches
    "patch.linewidth":  0.5,

    # Error bars
    "errorbar.capsize": 3,

    # Figure
    "figure.dpi":             100,
    "figure.facecolor":       "white",
    "figure.constrained_layout.use": True,
    "figure.constrained_layout.h_pad": 0.04,
    "figure.constrained_layout.w_pad": 0.04,

    # Save
    "savefig.dpi":    300,
    "savefig.format": "png",
    "savefig.bbox":   "tight",
    "savefig.pad_inches": 0.02,
    "savefig.facecolor": "white",
}


def set_pub_style() -> None:
    """Apply Nature/Science publication rcParams globally."""
    plt.rcParams.update(PUB_STYLE)


def reset_style() -> None:
    """Restore matplotlib defaults."""
    plt.rcParams.update(matplotlib.rcParamsDefault)


@contextmanager
def publication_context(dpi: int = 300):
    """
    Context manager that temporarily applies publication style.

    Example
    -------
    >>> with publication_context():
    ...     fig, ax = plt.subplots(figsize=JOURNAL_SIZES["1col"])
    ...     ax.plot(x, y)
    ...     save_figure(fig, "figures/fig1")
    """
    original = matplotlib.rcParams.copy()
    try:
        set_pub_style()
        yield
    finally:
        plt.rcParams.update(original)


# ============================================================================
# Palette helpers
# ============================================================================

def get_cb_palette(n_colors: int) -> List[str]:
    """Return *n_colors* colorblind-safe hex codes (Okabe-Ito or interpolated)."""
    if n_colors <= len(CB_PALETTE):
        return CB_PALETTE[:n_colors]
    cmap = LinearSegmentedColormap.from_list("ext", CB_PALETTE, N=n_colors)
    return [matplotlib.colors.to_hex(cmap(i / (n_colors - 1))) for i in range(n_colors)]


def get_diverging_colors() -> Dict[str, str]:
    """Return dict with 'positive', 'negative', 'neutral' hex codes."""
    return CB_DIVERGING.copy()


# ============================================================================
# Figure creation
# ============================================================================

def create_figure(
    size: Union[str, Tuple[float, float]] = "2col",
    nrows: int = 1,
    ncols: int = 1,
    **kwargs: Any,
) -> Tuple[Figure, Any]:
    """
    Create a figure pre-styled to publication dimensions.

    Parameters
    ----------
    size : str or (width, height) in inches
        Use a key from JOURNAL_SIZES (e.g. "1col", "2col") or explicit tuple.
    nrows, ncols : int
        Subplot grid dimensions.
    **kwargs :
        Forwarded to ``plt.subplots()``.

    Returns
    -------
    fig, ax(es)
    """
    set_pub_style()
    figsize = JOURNAL_SIZES[size] if isinstance(size, str) else size
    fig, axes = plt.subplots(nrows, ncols, figsize=figsize, **kwargs)
    return fig, axes


# ============================================================================
# Axes formatting
# ============================================================================

def format_axes(
    ax: Axes,
    despine: bool = True,
    grid: bool = False,
    grid_axis: str = "y",
    grid_alpha: float = 0.25,
    minorticks: bool = False,
) -> None:
    """
    Apply clean publication formatting to an axes.

    Parameters
    ----------
    despine : bool
        Remove top and right spines.
    grid : bool
        Add light grid lines.
    grid_axis : str
        'x', 'y', or 'both'.
    minorticks : bool
        Show minor tick marks.
    """
    if despine:
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
    if grid:
        ax.grid(True, axis=grid_axis, linewidth=0.4, alpha=grid_alpha, color="0.5")
    if minorticks:
        ax.minorticks_on()


def label_panel(
    ax: Axes,
    letter: str,
    x: float = -0.12,
    y: float = 1.05,
    fontsize: float = 9,
) -> None:
    """
    Add a bold panel letter (A, B, C …) in the upper-left of an axes.

    Parameters
    ----------
    ax : Axes
    letter : str
        The panel label, e.g. "A".
    x, y : float
        Position in axes-fraction coordinates.
    fontsize : float
        Font size (default 9 pt — slightly larger than axis labels).
    """
    ax.text(
        x, y, letter,
        transform=ax.transAxes,
        fontsize=fontsize,
        fontweight="bold",
        va="top", ha="right",
    )


# ============================================================================
# Statistical annotation helpers
# ============================================================================

def annotate_significance(
    ax: Axes,
    x1: float,
    x2: float,
    y: float,
    p_value: float,
    h: float = 0.02,
    fontsize: float = 7,
) -> None:
    """
    Draw a significance bracket between positions x1 and x2.

    Parameters
    ----------
    x1, x2 : float
        x-coordinates of the two groups.
    y : float
        y-coordinate of the bracket in data units.
    p_value : float
        The p-value; controls the annotation string.
    h : float
        Bracket height in data units.
    """
    if p_value < 0.001:
        sig = "***"
    elif p_value < 0.01:
        sig = "**"
    elif p_value < 0.05:
        sig = "*"
    else:
        sig = "ns"

    ax.plot([x1, x1, x2, x2], [y, y + h, y + h, y],
            lw=0.75, color="black")
    ax.text((x1 + x2) / 2, y + h * 1.1, sig,
            ha="center", va="bottom", fontsize=fontsize)


# ============================================================================
# Colorbar
# ============================================================================

def add_colorbar(
    fig: Figure,
    ax: Axes,
    mappable: Any,
    label: str = "",
    orientation: str = "vertical",
    shrink: float = 0.85,
    pad: float = 0.02,
) -> Any:
    """Add a compact, publication-formatted colorbar."""
    cbar = fig.colorbar(
        mappable, ax=ax,
        orientation=orientation,
        shrink=shrink,
        pad=pad,
        aspect=25,
    )
    cbar.set_label(label, fontsize=7)
    cbar.ax.tick_params(labelsize=6, length=2, width=0.5)
    cbar.outline.set_linewidth(0.5)
    return cbar


# ============================================================================
# Map decorations — scale bar & north arrow
# ============================================================================

def add_scalebar(
    ax: Axes,
    length: Optional[float] = None,
    location: Tuple[float, float] = (0.06, 0.06),
    units: str = "km",
    data_units_per_unit: float = 1000.0,
    fontsize: float = 6,
) -> None:
    """
    Draw a publication-quality scale bar inside the axes.

    Parameters
    ----------
    length : float, optional
        Bar length in data units. Auto-selected if None.
    location : (x, y) as axes fraction, bottom-left of bar.
    units : str
        Label suffix.
    """
    xlim = ax.get_xlim()
    ylim = ax.get_ylim()
    xr = xlim[1] - xlim[0]
    yr = ylim[1] - ylim[0]

    if length is None:
        target_units = (xr / 5) / data_units_per_unit
        length = _nice_number(target_units) * data_units_per_unit

    x0 = xlim[0] + xr * location[0]
    y0 = ylim[0] + yr * location[1]
    tick_h = yr * 0.012

    bar_kw = dict(color="black", lw=1.25, solid_capstyle="butt")
    ax.plot([x0, x0 + length], [y0, y0], **bar_kw)
    ax.plot([x0, x0], [y0, y0 + tick_h], **bar_kw)
    ax.plot([x0 + length, x0 + length], [y0, y0 + tick_h], **bar_kw)

    label_value = length / data_units_per_unit
    label = f"{label_value:g} {units}"
    ax.text(
        x0 + length / 2, y0 + tick_h * 2.2,
        label, ha="center", va="bottom",
        fontsize=fontsize, fontweight="bold",
        bbox=dict(boxstyle="round,pad=0.2", fc="white", ec="0.6", lw=0.4, alpha=0.85),
    )


def add_north_arrow(
    ax: Axes,
    location: Tuple[float, float] = (0.94, 0.92),
    size: float = 0.055,
    fontsize: float = 7,
) -> None:
    """
    Draw a compact north arrow in axes-fraction coordinates.

    Parameters
    ----------
    location : (x, y) as axes fraction — tip of the arrow.
    size : float — arrow length as fraction of axes height.
    """
    xlim = ax.get_xlim()
    ylim = ax.get_ylim()
    xr = xlim[1] - xlim[0]
    yr = ylim[1] - ylim[0]

    cx = xlim[0] + xr * location[0]
    cy = ylim[0] + yr * location[1]
    alen = yr * size

    ax.annotate(
        "", xy=(cx, cy), xytext=(cx, cy - alen),
        arrowprops=dict(
            arrowstyle="->,head_width=0.25,head_length=0.3",
            lw=1.0, color="black",
        ),
    )
    ax.text(cx, cy + alen * 0.15, "N",
            ha="center", va="bottom",
            fontsize=fontsize, fontweight="bold")


def add_map_elements(
    ax: Axes,
    scalebar_length: Optional[float] = None,
    scalebar_location: Tuple[float, float] = (0.06, 0.06),
    north_arrow_location: Tuple[float, float] = (0.94, 0.92),
    show_scalebar: bool = True,
    show_north_arrow: bool = True,
) -> None:
    """Convenience wrapper — add scale bar and north arrow in one call."""
    if show_scalebar:
        add_scalebar(ax, length=scalebar_length, location=scalebar_location)
    if show_north_arrow:
        add_north_arrow(ax, location=north_arrow_location)


def _is_local_raster(value: Any) -> bool:
    """Return True if *value* looks like a local raster file path."""
    if not isinstance(value, (str, Path)):
        return False
    return Path(str(value)).suffix.lower() in (".tif", ".tiff", ".geotiff")


def _add_local_raster_basemap(
    ax: Axes,
    path: Union[str, Path],
    target_crs: str = "EPSG:5266",
    alpha: float = 0.85,
    zorder: int = 0,
    max_pixels: int = 1500,
) -> None:
    """
    Render a local GeoTIFF (e.g. true-colour satellite image) as a basemap.

    Handles float reflectance values (e.g. GEE exports) via 2–98th percentile
    stretch.  The raster is reprojected to *target_crs* on the fly so no
    pre-processing is required.
    """
    try:
        import rasterio
        from rasterio.warp import reproject as warp_reproject, Resampling, calculate_default_transform
        from rasterio.transform import array_bounds
    except ImportError:
        logger.warning("rasterio not available — local raster basemap skipped")
        return

    try:
        with rasterio.open(str(path)) as src:
            # Down-sample so the largest dimension ≤ max_pixels
            scale = max(src.width, src.height) / max_pixels
            ds_w = max(1, int(src.width / scale))
            ds_h = max(1, int(src.height / scale))

            # Output transform / shape in target CRS
            dst_transform, dst_w, dst_h = calculate_default_transform(
                src.crs, target_crs, ds_w, ds_h, *src.bounds
            )

            n_bands = min(src.count, 3)
            _NODATA = -9999.0
            dst = np.full((n_bands, dst_h, dst_w), _NODATA, dtype=np.float32)

            for i in range(n_bands):
                band = src.read(
                    i + 1,
                    out_shape=(ds_h, ds_w),
                    resampling=Resampling.bilinear,
                ).astype(np.float32)
                src_transform = rasterio.transform.from_bounds(*src.bounds, ds_w, ds_h)
                warp_reproject(
                    source=band,
                    destination=dst[i],
                    src_transform=src_transform,
                    src_crs=src.crs,
                    dst_transform=dst_transform,
                    dst_crs=target_crs,
                    resampling=Resampling.bilinear,
                    src_nodata=float("nan"),
                    dst_nodata=_NODATA,
                )

        # Replace sentinel nodata with NaN
        dst = np.where(dst == _NODATA, np.nan, dst)

        # 2–98 percentile contrast stretch
        valid = dst[np.isfinite(dst)]
        if valid.size > 0:
            p2, p98 = np.percentile(valid, [2, 98])
            dst = np.clip((dst - p2) / max(p98 - p2, 1e-6), 0.0, 1.0)
            dst = dst + (1.0 - dst) * LOCAL_RASTER_BASEMAP_LIGHTEN

        # Build masked RGB (H×W×3); NaN → transparent via masked array
        rgb = np.ma.masked_invalid(np.moveaxis(dst, 0, -1))

        west, south, east, north = array_bounds(dst_h, dst_w, dst_transform)
        ax.imshow(
            rgb,
            extent=[west, east, south, north],
            origin="upper",
            alpha=alpha,
            zorder=zorder,
            aspect="auto",
            interpolation="bilinear",
        )
        logger.info("Local raster basemap rendered: %s", Path(str(path)).name)

    except Exception as exc:
        logger.warning("Failed to render local raster basemap '%s': %s", path, exc)


def _provider_token(provider: Any) -> str:
    """Return a stable provider name for logging/caching."""
    if provider is None:
        return "none"
    if _is_local_raster(provider):
        return Path(str(provider)).name
    if hasattr(provider, "name"):
        return str(provider.name)
    return str(provider)


def _resolve_provider_path(provider: str) -> str:
    """Normalise provider aliases like 'OpenStreetMap' to xyzservices paths."""
    candidate = provider.strip()
    alias = _TILE_PROVIDER_ALIASES.get(candidate.lower())
    return alias or candidate


def _provider_from_root(root: Any, provider: str) -> Any:
    """Resolve a dotted provider path from an xyzservices/contextily root object."""
    current = root
    for part in provider.split("."):
        current = getattr(current, part)
    return current


def _with_provider_credentials(provider: Any, interactive: bool = False) -> Any:
    """Inject required provider credentials from environment variables when needed."""
    provider_name = _provider_token(provider)
    if not provider_name.startswith("MapTiler."):
        return provider

    api_key = os.environ.get(MAPTILER_API_KEY_ENV, "").strip()
    if api_key:
        provider = provider.copy()
        provider["key"] = api_key
        return provider

    fallback_path = (
        FALLBACK_INTERACTIVE_TILE_PROVIDER if interactive else FALLBACK_STATIC_TILE_PROVIDER
    )
    logger.warning(
        "%s is not set; falling back from %s to %s",
        MAPTILER_API_KEY_ENV,
        provider_name,
        fallback_path,
    )

    try:
        if interactive:
            import xyzservices.providers as provider_root
        else:
            import contextily as cx
            provider_root = cx.providers
        return _provider_from_root(provider_root, fallback_path)
    except Exception:
        logger.debug("Failed to resolve fallback provider %s", fallback_path, exc_info=True)
        return provider


def resolve_tile_provider(provider: Optional[Any] = None, interactive: bool = False) -> Optional[Any]:
    """
    Resolve a tile provider reference into an xyzservices TileProvider object.

    Parameters
    ----------
    provider : str or TileProvider, optional
        Dotted provider path (for example ``"CartoDB.Positron"``) or an
        xyzservices TileProvider instance. Common aliases such as
        ``"OpenStreetMap"`` and ``"CartoDB positron"`` are also accepted.
    interactive : bool
        When True, resolve against ``xyzservices.providers`` for Folium use.
        Otherwise resolve against ``contextily.providers`` for static maps.
    """
    default_provider = (
        DEFAULT_INTERACTIVE_TILE_PROVIDER if interactive else DEFAULT_STATIC_TILE_PROVIDER
    )
    fallback_provider = (
        FALLBACK_INTERACTIVE_TILE_PROVIDER if interactive else FALLBACK_STATIC_TILE_PROVIDER
    )

    try:
        if interactive:
            import xyzservices.providers as provider_root
        else:
            import contextily as cx
            provider_root = cx.providers
    except ImportError:
        logger.warning("Web tile provider libraries are not installed; basemap support disabled")
        return None

    if provider is None:
        provider = default_provider

    # Local raster file — pass through as-is; add_basemap handles rendering
    if _is_local_raster(provider):
        return str(provider)

    if hasattr(provider, "build_url"):
        return _with_provider_credentials(provider, interactive=interactive)

    if isinstance(provider, str):
        provider_path = _resolve_provider_path(provider)
        try:
            resolved = _provider_from_root(provider_root, provider_path)
            return _with_provider_credentials(resolved, interactive=interactive)
        except AttributeError:
            logger.warning(
                "Unknown tile provider '%s'; falling back to %s",
                provider,
                fallback_provider,
            )
            resolved = _provider_from_root(provider_root, fallback_provider)
            return _with_provider_credentials(resolved, interactive=interactive)

    return provider


def _infer_spatial_crs(*layers: Any) -> Optional[Any]:
    """Infer a plotting CRS from GeoDataFrames or basemap metadata."""
    for layer in layers:
        if layer is None:
            continue
        if isinstance(layer, dict) and layer.get("crs") is not None:
            return layer.get("crs")
        if hasattr(layer, "crs") and getattr(layer, "crs", None) is not None:
            return layer.crs
    return None


def _layer_bounds(*layers: Any) -> Optional[Tuple[float, float, float, float]]:
    """Return combined finite bounds from one or more GeoDataFrame-like layers."""
    bounds_list: List[Tuple[float, float, float, float]] = []
    for layer in layers:
        if layer is None or not hasattr(layer, "total_bounds"):
            continue
        if len(layer) == 0:
            continue
        xmin, ymin, xmax, ymax = map(float, layer.total_bounds)
        if np.all(np.isfinite([xmin, ymin, xmax, ymax])):
            bounds_list.append((xmin, ymin, xmax, ymax))

    if not bounds_list:
        return None

    return (
        min(b[0] for b in bounds_list),
        min(b[1] for b in bounds_list),
        max(b[2] for b in bounds_list),
        max(b[3] for b in bounds_list),
    )


def load_spatial_context_layers(
    target_crs: Any = "EPSG:5266",
    include_basemap: bool = True,
    include_roads: bool = True,
    include_rivers: bool = True,
    basemap_provider: Optional[Any] = None,
) -> Dict[str, Optional[Any]]:
    """
    Load study area, roads, rivers, and web basemap metadata for a target CRS.

    Layers are cached per CRS so multi-panel scripts can reuse the same clipped
    context without repeated disk reads and reprojection.
    """
    from utils import load_study_area
    from config import ROADS_FILE, RIVERS_FILE, BASEMAP_FILE

    # Prefer the local true-colour satellite raster when no explicit provider given
    if basemap_provider is None and include_basemap and BASEMAP_FILE.exists():
        basemap_provider = str(BASEMAP_FILE)

    crs_key = str(target_crs)
    provider = resolve_tile_provider(basemap_provider, interactive=False) if include_basemap else None
    cache_key = (
        crs_key,
        include_basemap,
        include_roads,
        include_rivers,
    )
    if cache_key in _SPATIAL_CONTEXT_CACHE:
        cached = _SPATIAL_CONTEXT_CACHE[cache_key].copy()
        if include_basemap:
            cached["basemap"] = {
                "source": provider,
                "crs": crs_key,
                "provider_name": _provider_token(provider),
                "zoom_adjust": DEFAULT_TILE_ZOOM_ADJUST,
            }
        return cached

    study_area = load_study_area(target_crs=target_crs)
    roads = rivers = None

    try:
        import geopandas as gpd
    except ImportError:
        gpd = None

    if gpd is not None and include_roads and ROADS_FILE.exists():
        roads = gpd.read_file(ROADS_FILE)
        if target_crs and roads.crs is not None:
            roads = roads.to_crs(target_crs)
    if gpd is not None and include_rivers and RIVERS_FILE.exists():
        rivers = gpd.read_file(RIVERS_FILE)
        if target_crs and rivers.crs is not None:
            rivers = rivers.to_crs(target_crs)

    if study_area is not None and len(study_area) > 0:
        try:
            if roads is not None and len(roads) > 0:
                roads = gpd.clip(roads, study_area)
            if rivers is not None and len(rivers) > 0:
                rivers = gpd.clip(rivers, study_area)
        except Exception:
            logger.debug("Failed to clip context layers to study area", exc_info=True)

    basemap = None
    if include_basemap:
        basemap = {
            "source": provider,
            "crs": crs_key,
            "provider_name": _provider_token(provider),
            "zoom_adjust": DEFAULT_TILE_ZOOM_ADJUST,
        }

    layers = {"study_area": study_area, "roads": roads, "rivers": rivers, "basemap": basemap}
    _SPATIAL_CONTEXT_CACHE[cache_key] = layers
    return layers


def add_basemap(
    ax: Axes,
    basemap: Optional[Any],
    alpha: float = 0.82,
    zorder: int = 0,
    crs: Optional[Any] = None,
    attribution_size: float = 5.0,
    zoom_adjust: Optional[int] = None,
) -> None:
    """
    Render a web-tile basemap on *ax* using contextily.

    The current axis extent is used for tile requests, so callers should set an
    extent before invoking this function.
    """
    if basemap is None:
        return

    try:
        import contextily as cx
    except ImportError:
        logger.warning("contextily is not available — basemap will not be shown")
        return

    source = basemap
    effective_crs = crs
    effective_zoom_adjust = zoom_adjust if zoom_adjust is not None else DEFAULT_TILE_ZOOM_ADJUST

    if isinstance(basemap, dict):
        source = basemap.get("source")
        effective_crs = effective_crs or basemap.get("crs")
        effective_zoom_adjust = basemap.get("zoom_adjust", effective_zoom_adjust)

    if source is None:
        return

    if hasattr(effective_crs, "to_string"):
        effective_crs = effective_crs.to_string()
    elif effective_crs is not None:
        effective_crs = str(effective_crs)

    # Local raster — bypass contextily web-tile machinery entirely
    if _is_local_raster(source):
        _add_local_raster_basemap(
            ax,
            path=source,
            target_crs=effective_crs or "EPSG:5266",
            alpha=alpha,
            zorder=zorder,
        )
        return

    try:
        cx.add_basemap(
            ax,
            source=source,
            crs=effective_crs,
            zoom="auto",
            zoom_adjust=effective_zoom_adjust,
            interpolation="bilinear",
            attribution_size=attribution_size,
            reset_extent=True,
            alpha=alpha,
            zorder=zorder,
        )
    except Exception as exc:
        logger.warning(
            "Failed to fetch web basemap from %s: %s",
            _provider_token(source),
            exc,
        )


def add_spatial_context(
    ax: Axes,
    study_area: Any = None,
    rivers: Any = None,
    roads: Any = None,
    study_fill: str = "#F5F2E8",
    study_edge: str = "#B09A76",
    basemap: Optional[Any] = None,
    basemap_alpha: float = DEFAULT_BASEMAP_ALPHA,
) -> None:
    """Add a web basemap, study-area outline, river, and road context beneath data layers."""
    plot_crs = _infer_spatial_crs(study_area, rivers, roads, basemap)
    context_bounds = _layer_bounds(study_area, rivers, roads)

    if study_area is not None and len(study_area) > 0:
        study_area.plot(
            ax=ax,
            facecolor=study_fill,
            edgecolor="none",
            alpha=1.0,
            zorder=0,
        )

    if context_bounds is not None:
        set_spatial_extent(
            ax,
            context_bounds,
            pad_fraction=0.03,
            equal_aspect=bool(getattr(plot_crs, "is_projected", False)),
        )

    add_basemap(ax, basemap, alpha=basemap_alpha, zorder=0.5, crs=plot_crs)

    if study_area is not None and len(study_area) > 0:
        study_area.plot(
            ax=ax,
            facecolor="none",
            edgecolor=study_edge,
            linewidth=0.85,
            alpha=0.85,
            zorder=1.5,
        )
    if rivers is not None and len(rivers) > 0:
        rivers.plot(ax=ax, color="#6AAED6", linewidth=0.55, alpha=0.7, zorder=2)
    if roads is not None and len(roads) > 0:
        roads.plot(ax=ax, color="#8F8377", linewidth=0.4, alpha=0.4, zorder=2)


def set_spatial_extent(
    ax: Axes,
    bounds: Tuple[float, float, float, float],
    pad_fraction: float = 0.06,
    min_pad: float = 0.0,
    equal_aspect: bool = True,
) -> None:
    """Set consistent map limits from ``(xmin, ymin, xmax, ymax)`` bounds."""
    xmin, ymin, xmax, ymax = bounds
    if not np.all(np.isfinite([xmin, ymin, xmax, ymax])):
        return

    xspan = max(xmax - xmin, 1e-9)
    yspan = max(ymax - ymin, 1e-9)
    xpad = max(xspan * pad_fraction, min_pad)
    ypad = max(yspan * pad_fraction, min_pad)
    ax.set_xlim(xmin - xpad, xmax + xpad)
    ax.set_ylim(ymin - ypad, ymax + ypad)
    if equal_aspect:
        ax.set_aspect("equal", adjustable="box")


# ============================================================================
# Specialised plot helpers
# ============================================================================

def plot_rose_diagram(
    ax: Axes,
    angles_rad: np.ndarray,
    bins: int = 24,
    color: str = CB_PALETTE[0],
    label: str = "",
) -> None:
    """
    Draw a circular rose diagram of turning angles or bearings.

    Parameters
    ----------
    ax : Axes
        Must be created with ``subplot_kw={"projection": "polar"}``.
    angles_rad : array-like
        Angles in radians.
    bins : int
        Number of directional bins.
    """
    angles = np.asarray(angles_rad)
    counts, bin_edges = np.histogram(angles, bins=bins, range=(-np.pi, np.pi))
    width = 2 * np.pi / bins
    centres = (bin_edges[:-1] + bin_edges[1:]) / 2

    bars = ax.bar(
        centres, counts / counts.max(),
        width=width * 0.9,
        bottom=0.0,
        color=color,
        alpha=0.75,
        edgecolor="white",
        linewidth=0.3,
        label=label,
    )
    ax.set_theta_zero_location("N")
    ax.set_theta_direction(-1)          # clockwise = geographic
    ax.set_yticks([])
    ax.tick_params(labelsize=6)
    ax.spines["polar"].set_linewidth(0.5)


def plot_kde_heatmap(
    ax: Axes,
    x: np.ndarray,
    y: np.ndarray,
    gridsize: int = 80,
    cmap: str = "YlOrRd",
    vmin: Optional[float] = None,
    vmax: Optional[float] = None,
) -> Any:
    """
    Plot a 2-D kernel density estimate as a filled heatmap.

    Parameters
    ----------
    x, y : array-like
        Coordinates (projected, metres).
    gridsize : int
        Resolution of the KDE grid.

    Returns
    -------
    matplotlib image object (for colorbar).
    """
    from scipy.stats import gaussian_kde

    xi = np.linspace(x.min(), x.max(), gridsize)
    yi = np.linspace(y.min(), y.max(), gridsize)
    xi2d, yi2d = np.meshgrid(xi, yi)
    coords = np.vstack([xi2d.ravel(), yi2d.ravel()])

    kde = gaussian_kde(np.vstack([x, y]), bw_method="silverman")
    zi = kde(coords).reshape(gridsize, gridsize)

    im = ax.imshow(
        zi,
        origin="lower",
        extent=[x.min(), x.max(), y.min(), y.max()],
        cmap=cmap,
        aspect="auto",
        vmin=vmin,
        vmax=vmax,
        alpha=0.85,
        interpolation="bilinear",
    )
    return im


def plot_temporal_track(
    ax: Axes,
    x: np.ndarray,
    y: np.ndarray,
    time_index: np.ndarray,
    break_mask: Optional[np.ndarray] = None,
    cmap: str = "viridis",
    lw: float = 0.6,
    alpha: float = 0.8,
) -> Any:
    """
    Plot a GPS track as a line coloured continuously by time.

    Parameters
    ----------
    x, y : array-like
        Projected coordinates.
    time_index : array-like of float
        Numeric time values (e.g. day-of-study); used for colour mapping.

    Returns
    -------
    matplotlib LineCollection (attach to colorbar).
    """
    from matplotlib.collections import LineCollection

    x = np.asarray(x)
    y = np.asarray(y)
    t = np.asarray(time_index, dtype=float)

    points = np.column_stack([x, y]).reshape(-1, 1, 2)
    segments = np.concatenate([points[:-1], points[1:]], axis=1)
    color_values = t[:-1]

    if break_mask is not None:
        keep = ~np.asarray(break_mask, dtype=bool)
        segments = segments[keep]
        color_values = color_values[keep]

    norm = plt.Normalize(t.min(), t.max())
    lc = LineCollection(segments, cmap=cmap, norm=norm, linewidth=lw, alpha=alpha)
    lc.set_array(color_values)
    ax.add_collection(lc)
    ax.autoscale()
    return lc


def save_interactive_map(
    gdf: Any,
    filepath: Union[str, Path],
    popup_fields: Optional[Sequence[str]] = None,
    tooltip_fields: Optional[Sequence[str]] = None,
    tiles: Optional[Any] = None,
    color_field: Optional[str] = None,
    color_map: Optional[Dict[Any, str]] = None,
    default_color: str = CB_PALETTE[4],
    point_radius: float = 4.5,
    weight: float = 2.0,
    fill_opacity: float = 0.75,
    line_opacity: float = 0.85,
    zoom_start: int = 9,
) -> Optional[Path]:
    """
    Save a lightweight interactive HTML map from a GeoDataFrame.

    Point layers are rendered as CircleMarkers, while lines and polygons are
    exported as styled GeoJSON layers.
    """
    try:
        import folium
    except ImportError:
        logger.warning("folium is not available — interactive map will not be written")
        return None

    if gdf is None or len(gdf) == 0:
        return None

    if getattr(gdf, "crs", None) is None:
        raise ValueError("Interactive maps require a GeoDataFrame with a defined CRS")

    filepath = Path(filepath)
    filepath.parent.mkdir(parents=True, exist_ok=True)

    gdf_wgs84 = gdf.to_crs(epsg=4326)
    popup_fields = [field for field in (popup_fields or []) if field in gdf_wgs84.columns]
    tooltip_fields = [field for field in (tooltip_fields or []) if field in gdf_wgs84.columns]

    xmin, ymin, xmax, ymax = map(float, gdf_wgs84.total_bounds)
    center_lat = (ymin + ymax) / 2
    center_lon = (xmin + xmax) / 2

    tile_provider = resolve_tile_provider(tiles, interactive=True)
    map_kwargs = {
        "location": [center_lat, center_lon],
        "zoom_start": zoom_start,
        "control_scale": True,
    }
    if tile_provider is not None and hasattr(tile_provider, "build_url"):
        map_kwargs["tiles"] = tile_provider.build_url()
        map_kwargs["attr"] = tile_provider.get("html_attribution") or tile_provider.get("attribution")
    else:
        map_kwargs["tiles"] = "OpenStreetMap"

    m = folium.Map(**map_kwargs)

    color_map = color_map or {}
    geom_types = set(gdf_wgs84.geometry.geom_type.unique())
    point_like = geom_types.issubset({"Point", "MultiPoint"})

    if point_like:
        for _, row in gdf_wgs84.iterrows():
            if row.geometry is None or row.geometry.is_empty:
                continue

            value = row.get(color_field) if color_field else None
            color = color_map.get(value, default_color)
            popup_html = None
            tooltip_text = None

            if popup_fields:
                popup_html = "<br>".join(
                    f"<b>{escape(str(field))}</b>: {escape(str(row.get(field, '')))}"
                    for field in popup_fields
                )
            if tooltip_fields:
                tooltip_text = " | ".join(
                    f"{field}: {row.get(field, '')}"
                    for field in tooltip_fields
                )

            folium.CircleMarker(
                location=[row.geometry.y, row.geometry.x],
                radius=point_radius,
                color=color,
                weight=1,
                fill=True,
                fill_color=color,
                fill_opacity=fill_opacity,
                opacity=line_opacity,
                popup=folium.Popup(popup_html, max_width=350) if popup_html else None,
                tooltip=tooltip_text,
            ).add_to(m)
    else:
        geojson_data = gdf_wgs84.to_json()

        def style_function(feature: Dict[str, Any]) -> Dict[str, Any]:
            props = feature.get("properties", {})
            value = props.get(color_field) if color_field else None
            color = color_map.get(value, default_color)
            geom_type = feature.get("geometry", {}).get("type", "")
            is_line = geom_type in {"LineString", "MultiLineString"}
            return {
                "color": color,
                "weight": weight,
                "opacity": line_opacity,
                "fillColor": color,
                "fillOpacity": 0.0 if is_line else fill_opacity,
            }

        geojson_kwargs: Dict[str, Any] = {
            "data": geojson_data,
            "name": "data",
            "style_function": style_function,
        }
        if tooltip_fields:
            geojson_kwargs["tooltip"] = folium.GeoJsonTooltip(
                fields=list(tooltip_fields),
                aliases=[f"{field}:" for field in tooltip_fields],
                sticky=False,
            )
        if popup_fields:
            geojson_kwargs["popup"] = folium.GeoJsonPopup(
                fields=list(popup_fields),
                aliases=[f"{field}:" for field in popup_fields],
                labels=True,
            )
        folium.GeoJson(**geojson_kwargs).add_to(m)

    m.fit_bounds([[ymin, xmin], [ymax, xmax]])
    folium.LayerControl(collapsed=False).add_to(m)
    m.save(str(filepath))
    logger.info("Saved interactive map → %s", filepath)
    return filepath


# ============================================================================
# Figure saving
# ============================================================================

def save_figure(
    fig: Figure,
    filepath: Union[str, Path],
    dpi: int = 300,
    formats: Optional[List[str]] = None,
    metadata: Optional[Dict[str, str]] = None,
    close: bool = True,
    **kwargs: Any,
) -> List[Path]:
    """
    Save a figure to PNG + PDF (and optionally TIFF / SVG).

    Parameters
    ----------
    fig : Figure
    filepath : str or Path
        Stem path without extension, e.g. ``"04_outputs/figures/fig1"``.
    dpi : int
        Raster resolution (PNG / TIFF).  Vector formats (PDF, SVG) ignore this.
    formats : list of str
        Formats to write.  Default: ``["png", "pdf"]``.
    metadata : dict, optional
        PDF / PNG metadata dict, e.g. ``{"Title": "Fig 1", "Author": "…"}``.
    close : bool
        Close figure after saving (default True — avoids memory leaks).

    Returns
    -------
    List[Path] of written files.
    """
    if formats is None:
        formats = ["png"]

    filepath = Path(filepath)
    filepath.parent.mkdir(parents=True, exist_ok=True)

    _meta = {"Software": "matplotlib", **(metadata or {})}

    save_kw: Dict[str, Any] = {"bbox_inches": "tight", "pad_inches": 0.02, **kwargs}

    saved: List[Path] = []
    for fmt in formats:
        out = filepath.with_suffix(f".{fmt}")
        try:
            if fmt in ("png", "tiff", "tif"):
                fig.savefig(out, dpi=dpi, metadata=_meta if fmt == "png" else None,
                            **save_kw)
            elif fmt == "pdf":
                from matplotlib.backends.backend_pdf import PdfPages
                with PdfPages(out, metadata=_meta) as pdf:
                    pdf.savefig(fig, **save_kw)
            elif fmt in ("svg", "eps"):
                fig.savefig(out, **save_kw)
            else:
                raise ValueError(f"Unsupported format: {fmt}")
            saved.append(out)
        except Exception as exc:
            logger.error("Failed to save %s: %s", out, exc)
            raise

    if close:
        plt.close(fig)

    logger.info("Saved %d format(s) → %s", len(saved), filepath)
    return saved


# ============================================================================
# Utility
# ============================================================================

def _nice_number(value: float) -> float:
    """Return the nearest 'nice' round number (1, 2, 5, 10 …) to *value*."""
    if value <= 0:
        return 1.0
    exp = np.floor(np.log10(value))
    frac = value / 10 ** exp
    if frac <= 1.5:
        nice = 1.0
    elif frac <= 3.5:
        nice = 2.0
    elif frac <= 7.5:
        nice = 5.0
    else:
        nice = 10.0
    return nice * 10 ** exp
