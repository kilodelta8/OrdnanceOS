#==========================================
# @author: John S. Durham
# @date: 2026-12-09
# @file: branding.py
# @description: Tactical olive-drab palette, 3 proprietary low-glare desktop theme profiles, GTK4/Libadwaita CSS (including Red-Light Night Vision), and offline branding asset resolver.
# @andMore: Package ordnance-control-center (repo kilodelta8/OrdnanceOS); supports Red-Shift EmComm, Woodland Ranger, and Slate Signal themes plus EMCON pill and night-vision CSS overlays; offline-first, GPLv3.
#==========================================
"""Official OrdnanceOS olive drab (#556B2F) tactical palette and SVG/PNG branding resolver.

@brief Centralizes color palettes, proprietary low-glare desktop theme definitions,
       GTK4 CSS stylesheets (base tactical, 3 theme overrides, EMCON status pills,
       and Red-Light Night Vision mode), and offline SVG/PNG branding lookup.
@note All visual assets resolve strictly from local installed paths or the local
      monorepo checkout with zero external network dependencies.
"""

from __future__ import annotations

from pathlib import Path

## Core OrdnanceOS olive drab (#556B2F) tactical palette used as the baseline color system.
THEME_OLIVE = {
    "olive_drab": "#556B2F",
    "olive_light": "#7A9447",
    "olive_dim": "#3B4A21",
    "bg_dark": "#141812",
    "surface": "#1C221A",
    "border": "#36422C",
    "text": "#EAECE6",
    "amber": "#C9A227",
    "alert_red": "#8B1E24",
}

## Catalog of the 3 proprietary low-glare OrdnanceOS desktop themes selectable from Tab 1 (Dashboard).
# Each entry maps a canonical theme ID to its display name, GTK window CSS class,
# installed wallpaper path, hex palette accents, and operational description.
PROPRIETARY_THEMES: dict[str, dict[str, str]] = {
    "ordnance-redshift-emcomm": {
        "id": "ordnance-redshift-emcomm",
        "name": "Red-Shift EmComm",
        "css_class": "theme-redshift",
        "wallpaper": "/usr/share/backgrounds/ordnanceos/ordnance-theme-redshift.png",
        "bg": "#0c0809",
        "accent": "#8e1d24",
        "secondary": "#b8741e",
        "description": "Obsidian-charcoal base with muted deep crimson and dark amber accents for night-vision preservation.",
    },
    "ordnance-woodland-ranger": {
        "id": "ordnance-woodland-ranger",
        "name": "Woodland Ranger",
        "css_class": "theme-woodland",
        "wallpaper": "/usr/share/backgrounds/ordnanceos/ordnance-theme-woodland.png",
        "bg": "#0d110c",
        "accent": "#556b2f",
        "secondary": "#7d9458",
        "description": "Low-glare dark forest charcoal base with olive drab (#556B2F) and mossy sage contour accents.",
    },
    "ordnance-slate-signal": {
        "id": "ordnance-slate-signal",
        "name": "Slate Signal",
        "css_class": "theme-slate",
        "wallpaper": "/usr/share/backgrounds/ordnanceos/ordnance-theme-slate.png",
        "bg": "#0e1216",
        "accent": "#4b7a6f",
        "secondary": "#6c7d8c",
        "description": "Deep slate-graphite base with cool steel-gray and muted teal-olive accents for RF/packet/mesh monitoring.",
    },
}

## Default proprietary theme ID applied when `/var/lib/ordnance/theme.state` is absent or invalid.
DEFAULT_THEME_ID = "ordnance-woodland-ranger"

## Backwards-compatible alias referencing THEME_OLIVE.
THEME_1776 = THEME_OLIVE

## Full emblem SVG filename used in the About dialog and documentation.
ASSET_LOGO = "ordnance-logo.svg"          # Full emblem SVG (About dialog, docs)

## 512x512 PNG emblem fallback used by Plymouth bootsplash and raster-only consumers.
ASSET_LOGO_PNG = "ordnance-logo-512.png"  # 512x512 PNG fallback (Plymouth bootsplash)

## Text-free emblem icon SVG used in the Dashboard header banner and desktop launcher.
ASSET_ICON = "ordnance-icon.svg"          # Text-free emblem icon SVG (Dashboard header, launcher)

## Backwards-compatible branding filename aliases.
ASSET_EMBLEM = ASSET_LOGO
ASSET_APP_ICON = ASSET_ICON
ASSET_HEADER_MARK = ASSET_ICON


def resolve_branding_asset(filename: str, *, root: Path = Path("/")) -> Path | None:
    """Locate an OrdnanceOS branding image in installed system paths or the local repo.

    @brief Searches alternate rootfs, standard system `/usr/share/ordnance/branding`,
           and local monorepo `assets/branding` directories in priority order.
    @param filename Basename of the SVG or PNG asset (e.g., `ASSET_LOGO`, `ASSET_ICON`).
    @param root Alternate filesystem root prefix for chroot/test execution.
    @return Absolute `Path` to the first existing asset file, or `None` if not found.
    @note Offline-only lookup; never fetches remote images or icons.
    """
    candidates = [
        root / "usr/share/ordnance/branding" / filename,
        Path("/usr/share/ordnance/branding") / filename,
        Path(__file__).resolve().parents[3] / "assets/branding" / filename,
    ]
    for path in candidates:
        if path.is_file():
            return path
    return None


## Base GTK4 CSS stylesheet for OrdnanceOS Control Center chrome, proprietary theme
# classes (`.theme-redshift`, `.theme-slate`, default woodland/olive), status banners,
# and color-coded EMCON posture pills (`NORMAL`, `RX-ONLY`, `BLACKOUT`).
ORDNANCE_TACTICAL_CSS = b"""
window.ordnance-tactical {
    background-color: #141812;
    color: #EAECE6;
}
window.ordnance-tactical headerbar {
    background-color: #0F130E;
    color: #EAECE6;
    border-bottom: 2px solid #556B2F;
}
window.ordnance-tactical .navigation-sidebar {
    background-color: #121710;
    color: #EAECE6;
}
window.ordnance-tactical .navigation-sidebar row:selected {
    background-color: #556B2F;
    color: #EAECE6;
    border-left: 3px solid #9DB866;
}
window.ordnance-tactical .section-title {
    font-size: 18px;
    font-weight: 700;
    color: #9DB866;
    margin-bottom: 4px;
}
window.ordnance-tactical .group-heading {
    font-size: 13px;
    font-weight: 700;
    color: #9DB866;
    opacity: 0.92;
    margin-top: 12px;
    margin-bottom: 4px;
}
window.ordnance-tactical .dashboard-banner {
    background-color: #1C221A;
    border: 1px solid #556B2F;
    border-radius: 8px;
    padding: 12px;
}
window.ordnance-tactical button.suggested-action {
    background-color: #556B2F;
    color: #EAECE6;
    border: 1px solid #9DB866;
    font-weight: 700;
}
window.ordnance-tactical button.suggested-action:hover {
    background-color: #678238;
}
window.theme-redshift {
    background-color: #0c0809;
    color: #d8c4be;
}
window.theme-redshift headerbar {
    background-color: #140b0d;
    border-bottom: 2px solid #8e1d24;
}
window.theme-redshift .navigation-sidebar row:selected,
window.theme-redshift button.suggested-action {
    background-color: #8e1d24;
    border-color: #b8741e;
}
window.theme-redshift .section-title,
window.theme-redshift .group-heading {
    color: #b8741e;
}
window.theme-slate {
    background-color: #0e1216;
    color: #dfe5ea;
}
window.theme-slate headerbar {
    background-color: #12171c;
    border-bottom: 2px solid #4b7a6f;
}
window.theme-slate .navigation-sidebar row:selected,
window.theme-slate button.suggested-action {
    background-color: #4b7a6f;
    border-color: #6c7d8c;
}
window.theme-slate .section-title,
window.theme-slate .group-heading {
    color: #7ea89d;
}
.status-banner-ok {
    background-color: #1F2E1A;
    color: #EAECE6;
    border-left: 4px solid #556B2F;
    padding: 8px 12px;
    border-radius: 6px;
}
.status-banner-err {
    background-color: #5C1519;
    color: #EAECE6;
    border-left: 4px solid #C9A227;
    padding: 8px 12px;
    border-radius: 6px;
}
.emcon-pill-normal {
    background-color: #556B2F;
    color: #EAECE6;
    border: 1px solid #9DB866;
    font-weight: 700;
    padding: 3px 10px;
    border-radius: 999px;
}
.emcon-pill-rxonly {
    background-color: #9A7410;
    color: #141812;
    border: 1px solid #EAECE6;
    font-weight: 700;
    padding: 3px 10px;
    border-radius: 999px;
}
.emcon-pill-blackout {
    background-color: #8B1E24;
    color: #EAECE6;
    border: 1px solid #C9A227;
    font-weight: 700;
    padding: 3px 10px;
    border-radius: 999px;
}
"""

## Backwards-compatible CSS constant alias.
PATRIOT_1776_CSS = ORDNANCE_TACTICAL_CSS

## High-specificity Red-Light Night Vision CSS overlay toggled manually from the header bar
# or automatically activated when transitioning EMCON to BLACKOUT / SILENT.
NIGHT_VISION_CSS = b"""
window.night-vision {
    background-color: #100000;
    color: #ff3b30;
}
window.night-vision headerbar,
window.night-vision .navigation-sidebar,
window.night-vision .dashboard-banner {
    background-color: #160202;
    color: #ff3b30;
    border-color: #7a1010;
}
window.night-vision .section-title,
window.night-vision .group-heading {
    color: #ff453a;
}
window.night-vision entry,
window.night-vision spinbutton,
window.night-vision dropdown,
window.night-vision textview,
window.night-vision list {
    background-color: #1c0303;
    color: #ff5247;
    border-color: #7a1010;
}
window.night-vision button {
    background-color: #290505;
    color: #ff665c;
    border-color: #8f1616;
}
"""
