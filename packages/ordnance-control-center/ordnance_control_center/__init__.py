#==========================================
# @author: John S. Durham
# @date: 2026-12-09
# @file: __init__.py
# @description: Top-level package metadata and D-Bus/GTK application identifier for OrdnanceOS Control Center.
# @andMore: Package ordnance-control-center (repo kilodelta8/OrdnanceOS); exposes semantic version and freedesktop APP_ID for standalone cross-desktop GTK4/Libadwaita execution; offline-first, GPLv3.
#==========================================
"""OrdnanceOS Control Center — Standalone cross-desktop GTK4 settings application.

@brief Defines package-level constants (`__version__`, `APP_ID`) shared across
       the GTK4/Libadwaita window shell, About dialog, and CLI entrypoint.
@note The 7-tab Control Center operates offline-first over `ordnance-cli`,
      `ordnance-packs`, and OrdnanceBus IPC (`/run/ordnance`).
"""

## Semantic package version surfaced in the window title, CLI `--version`, and About dialog.
__version__ = "0.1.0"

## Reverse-DNS GTK/Adw application identifier matching the installed `.desktop` launcher.
APP_ID = "org.ordnanceos.ControlCenter"
