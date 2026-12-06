"""1776 Patriot / Military-Grade visual palette and branding asset resolver for OrdnanceOS."""

from __future__ import annotations

from pathlib import Path

THEME_1776 = {
    "crimson": "#8B1E24",
    "crimson_bright": "#B2282F",
    "navy": "#162233",
    "navy_surface": "#1D2D44",
    "navy_border": "#314663",
    "oxidized_white": "#EAE6DF",
    "gold": "#C9A227",
}

ASSET_EMBLEM = "icon_logo001.png"      # Main circular 1776 EmComms emblem (alpha PNG)
ASSET_APP_ICON = "icon_logo002.png"    # Square O-OS app icon (alpha PNG)
ASSET_HEADER_MARK = "icon_logo003.png" # Eagle & Shield O-OS mark (alpha PNG)


def resolve_branding_asset(filename: str, *, root: Path = Path("/")) -> Path | None:
    """Locate an OrdnanceOS branding image in installed system paths or the local repo."""
    candidates = [
        root / "usr/share/ordnance/branding" / filename,
        Path("/usr/share/ordnance/branding") / filename,
        Path(__file__).resolve().parents[3] / "assets/branding" / filename,
    ]
    for path in candidates:
        if path.is_file():
            return path
    return None


PATRIOT_1776_CSS = b"""
window.ordnance-1776 {
    background-color: #162233;
    color: #EAE6DF;
}
window.ordnance-1776 headerbar {
    background-color: #101A28;
    color: #EAE6DF;
    border-bottom: 2px solid #8B1E24;
}
window.ordnance-1776 .navigation-sidebar {
    background-color: #131E2E;
    color: #EAE6DF;
}
window.ordnance-1776 .navigation-sidebar row:selected {
    background-color: #8B1E24;
    color: #EAE6DF;
    border-left: 3px solid #C9A227;
}
window.ordnance-1776 .section-title {
    font-size: 18px;
    font-weight: 700;
    color: #C9A227;
    margin-bottom: 4px;
}
window.ordnance-1776 .group-heading {
    font-size: 13px;
    font-weight: 700;
    color: #C9A227;
    opacity: 0.92;
    margin-top: 12px;
    margin-bottom: 4px;
}
window.ordnance-1776 .dashboard-banner {
    background-color: #1D2D44;
    border: 1px solid #C9A227;
    border-radius: 8px;
    padding: 12px;
}
window.ordnance-1776 button.suggested-action {
    background-color: #8B1E24;
    color: #EAE6DF;
    border: 1px solid #C9A227;
    font-weight: 700;
}
window.ordnance-1776 button.suggested-action:hover {
    background-color: #B2282F;
}
.status-banner-ok {
    background-color: #1B3B2B;
    color: #EAE6DF;
    border-left: 4px solid #C9A227;
    padding: 8px 12px;
    border-radius: 6px;
}
.status-banner-err {
    background-color: #5C1519;
    color: #EAE6DF;
    border-left: 4px solid #C9A227;
    padding: 8px 12px;
    border-radius: 6px;
}
.emcon-pill-normal {
    background-color: #1D4D33;
    color: #EAE6DF;
    border: 1px solid #C9A227;
    font-weight: 700;
    padding: 3px 10px;
    border-radius: 999px;
}
.emcon-pill-rxonly {
    background-color: #9A7410;
    color: #101A28;
    border: 1px solid #EAE6DF;
    font-weight: 700;
    padding: 3px 10px;
    border-radius: 999px;
}
.emcon-pill-blackout {
    background-color: #8B1E24;
    color: #EAE6DF;
    border: 1px solid #C9A227;
    font-weight: 700;
    padding: 3px 10px;
    border-radius: 999px;
}
"""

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
