#==========================================
# @author: John S. Durham
# @date: 2026-12-09
# @file: app.py
# @description: Standalone GTK4 + Libadwaita application shell and CLI entrypoint for the 7-tab OrdnanceOS Control Center.
# @andMore: Package ordnance-control-center (repo kilodelta8/OrdnanceOS); implements responsive Adw.NavigationSplitView, persistent EMCON pill (NORMAL/RX-ONLY/BLACKOUT), Red-Light Night Vision toggle, 3 proprietary low-glare themes, and --check headless validation; offline-first, GPLv3.
#==========================================
"""Standalone Python + GTK4 + Libadwaita app for OrdnanceOS Control Center (v1.4).

@brief Implements the cross-desktop GTK4/Libadwaita window shell and CLI entrypoint
       for OrdnanceOS Control Center without forking upstream GNOME Settings.
@note Compatible with GNOME, MATE, and Raspberry Pi touchscreens via a responsive
      `Adw.NavigationSplitView` that collapses below `720sp`, paired with a persistent
      top header bar exposing the EMCON cycle pill, Red-Light Night Vision toggle,
      and declarative `Apply` commit button.
"""

from __future__ import annotations

import argparse
import sys
from typing import Any, Callable

from . import APP_ID, __version__
from .branding import (
    ASSET_LOGO,
    NIGHT_VISION_CSS,
    ORDNANCE_TACTICAL_CSS,
    PROPRIETARY_THEMES,
    resolve_branding_asset,
)
from .controller import ControlCenterController
from .pages import TAB_SPECS, build_all_pages

from ordnance_cli.schema import ValidationError


def run_gtk_app(
    controller: ControlCenterController,
    *,
    gtk_argv: list[str] | None = None,
) -> int:
    """Instantiate and run the GTK4/Libadwaita `OrdnanceControlCenterApp` main loop.

    @brief Lazily imports PyGObject (`Gtk 4.0` and `Adw 1`) so headless CLI checks and
           unit tests can import this module without a display server, then launches
           the 7-tab Control Center window.
    @param controller Pre-initialized `ControlCenterController` backing all 7 settings pages.
    @param gtk_argv Optional argument vector forwarded to `Adw.Application.run()`.
    @return Process exit code (`0` on clean exit, `1` if GTK4/Libadwaita bindings are absent).
    """
    try:
        import gi

        gi.require_version("Gtk", "4.0")
        gi.require_version("Adw", "1")
        from gi.repository import Adw, Gdk, Gio, Gtk
    except (ImportError, ValueError) as exc:
        print(
            "error: PyGObject with GTK 4.0 and Libadwaita 1 (python3-gi, gir1.2-gtk-4.0, gir1.2-adw-1) "
            "is required to launch the GUI.\n"
            f"details: {exc}",
            file=sys.stderr,
        )
        return 1

    class OrdnanceControlCenterApp(Adw.Application):
        """Primary `Adw.Application` hosting the 7-tab responsive Control Center window.

        @brief Coordinates persistent header chrome (sidebar toggle, EMCON posture pill,
               Red-Light Night Vision CSS toggle, Apply action, About dialog), 3 proprietary
               low-glare themes, status banners, and page refresh callbacks.
        """

        def __init__(self) -> None:
            """Construct the `Adw.Application` instance bound to `APP_ID`."""
            super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.FLAGS_NONE)
            self.controller = controller
            self.window: Adw.ApplicationWindow | None = None
            self.status_label: Gtk.Label | None = None
            self.emcon_pill_btn: Gtk.Button | None = None
            self.night_toggle: Gtk.ToggleButton | None = None
            self.refresh_callbacks: list[Callable[[], None]] = []
            self._suppress_night = False

        def do_activate(self) -> None:
            """Build and present the 7-tab responsive Control Center window on activation.

            @brief Installs combined tactical + night-vision CSS, configures the `720sp`
                   responsive `Adw.NavigationSplitView` breakpoint, populates the persistent
                   top header bar, constructs all 7 pages via `build_all_pages()`, and
                   synchronizes initial chrome styling.
            """
            if self.window is not None:
                self.window.present()
                return

            provider = Gtk.CssProvider()
            provider.load_from_data(ORDNANCE_TACTICAL_CSS + NIGHT_VISION_CSS)
            Gtk.StyleContext.add_provider_for_display(
                Gdk.Display.get_default(),
                provider,
                Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
            )

            win = Adw.ApplicationWindow(application=self)
            win.set_title(f"OrdnanceOS Control Center v{__version__}")
            win.set_default_size(1040, 700)
            win.add_css_class("ordnance-tactical")
            self.window = win

            # Responsive Libadwaita split view (collapses cleanly on Pi touchscreens)
            split_view = Adw.NavigationSplitView()
            split_view.set_min_sidebar_width(210)
            split_view.set_max_sidebar_width(260)

            bp = Adw.Breakpoint.new(Adw.BreakpointCondition.parse("max-width: 720sp"))
            bp.add_setter(split_view, "collapsed", True)
            win.add_breakpoint(bp)

            # Main persistent top header bar with EMCON Pill, Night Mode CSS toggle, and Apply
            toolbar_view = Adw.ToolbarView()
            header = Adw.HeaderBar()
            toolbar_view.add_top_bar(header)

            sidebar_toggle = Gtk.ToggleButton(icon_name="sidebar-show-symbolic")
            sidebar_toggle.set_tooltip_text("Toggle navigation sidebar")
            sidebar_toggle.set_active(True)
            sidebar_toggle.connect(
                "toggled", lambda btn: split_view.set_collapsed(not btn.get_active())
            )
            header.pack_start(sidebar_toggle)

            self.emcon_pill_btn = Gtk.Button()
            self.emcon_pill_btn.set_tooltip_text("Click to cycle EMCON state: NORMAL -> RX-ONLY -> BLACKOUT")
            self.emcon_pill_btn.connect("clicked", self._on_emcon_pill_clicked)
            header.pack_start(self.emcon_pill_btn)

            btn_about = Gtk.Button(label="About")
            btn_about.set_tooltip_text("About OrdnanceOS")
            btn_about.connect("clicked", self._on_about_clicked)
            header.pack_end(btn_about)

            self.night_toggle = Gtk.ToggleButton(label="Night Mode")
            self.night_toggle.set_tooltip_text("Toggle Red-Light Night Vision CSS & display filter")
            self.night_toggle.connect("toggled", self._on_night_toggled)
            header.pack_end(self.night_toggle)

            btn_apply = Gtk.Button(label="Apply")
            btn_apply.add_css_class("suggested-action")
            btn_apply.set_tooltip_text("Validate and apply active Ordnancefile via ordnance-cli")
            btn_apply.connect("clicked", self._on_apply_clicked)
            header.pack_end(btn_apply)

            # Content body inside ToolbarView: status banner + NavigationSplitView
            outer_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            self.status_label = Gtk.Label(xalign=0.0)
            self.status_label.set_wrap(True)
            self.status_label.set_margin_start(12)
            self.status_label.set_margin_end(12)
            self.status_label.set_margin_top(6)
            self.status_label.set_margin_bottom(4)
            self.status_label.set_visible(False)
            outer_box.append(self.status_label)

            split_view.set_vexpand(True)
            outer_box.append(split_view)
            toolbar_view.set_content(outer_box)
            win.set_content(toolbar_view)

            # Build 7-tab Gtk.Stack + ListBox sidebar
            stack = Gtk.Stack()
            stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
            stack.set_hexpand(True)
            stack.set_vexpand(True)

            sidebar_list = Gtk.ListBox()
            sidebar_list.add_css_class("navigation-sidebar")
            sidebar_list.set_selection_mode(Gtk.SelectionMode.SINGLE)

            for tab_id, tab_title in TAB_SPECS:
                row = Gtk.ListBoxRow()
                row._tab_id = tab_id
                lbl = Gtk.Label(label=tab_title, xalign=0.0)
                lbl.set_margin_top(10)
                lbl.set_margin_bottom(10)
                lbl.set_margin_start(12)
                lbl.set_margin_end(12)
                row.set_child(lbl)
                sidebar_list.append(row)

            def _on_row_selected(_lb: Any, row: Any) -> None:
                """Switch the active `Gtk.Stack` page when a sidebar row is selected."""
                if row is not None:
                    stack.set_visible_child_name(row._tab_id)
                    split_view.set_show_content(True)

            sidebar_list.connect("row-selected", _on_row_selected)

            sidebar_scroll = Gtk.ScrolledWindow()
            sidebar_scroll.set_child(sidebar_list)
            split_view.set_sidebar(Adw.NavigationPage.new(sidebar_scroll, "Sections"))
            split_view.set_content(Adw.NavigationPage.new(stack, "OrdnanceOS"))

            self.refresh_callbacks = build_all_pages(
                Gtk,
                stack,
                self.controller,
                on_chrome_changed=self._sync_chrome,
                on_status=self._set_status,
                on_reload_all=self._refresh_all_pages,
            )

            first_row = sidebar_list.get_row_at_index(0)
            if first_row is not None:
                sidebar_list.select_row(first_row)

            self._sync_chrome()
            win.present()

        def _sync_chrome(self) -> None:
            """Synchronize active proprietary theme class, Night Vision overlay, and EMCON pill styling.

            @brief Reconciles window CSS classes (`theme-redshift`, `theme-woodland`, `theme-slate`,
                   and `night-vision`) and header EMCON pill classes (`emcon-pill-normal`,
                   `emcon-pill-rxonly`, `emcon-pill-blackout`) with controller state.
            """
            if not self.window or not self.emcon_pill_btn or not self.night_toggle:
                return
            active_theme = self.controller.get_active_theme()
            for meta in PROPRIETARY_THEMES.values():
                self.window.remove_css_class(meta["css_class"])
            if active_theme in PROPRIETARY_THEMES:
                self.window.add_css_class(PROPRIETARY_THEMES[active_theme]["css_class"])
            nv = bool(self.controller.profile["emcon"]["night_vision"])
            if nv:
                self.window.add_css_class("night-vision")
            else:
                self.window.remove_css_class("night-vision")
            self._suppress_night = True
            self.night_toggle.set_active(nv)
            self._suppress_night = False

            pill = self.controller.emcon_pill_label()
            for cls in ("emcon-pill-normal", "emcon-pill-rxonly", "emcon-pill-blackout"):
                self.emcon_pill_btn.remove_css_class(cls)
            self.emcon_pill_btn.set_label(f"EMCON: {pill}")
            if pill == "NORMAL":
                self.emcon_pill_btn.add_css_class("emcon-pill-normal")
            elif pill == "RX-ONLY":
                self.emcon_pill_btn.add_css_class("emcon-pill-rxonly")
            else:
                self.emcon_pill_btn.add_css_class("emcon-pill-blackout")

        def _on_emcon_pill_clicked(self, _btn: Any) -> None:
            """Cycle the persistent header EMCON pill (`NORMAL -> RX-ONLY -> BLACKOUT -> NORMAL`).

            @brief Transitions EMCON via `controller.set_emcon_by_pill()` (automatically engaging
                   Red-Light Night Vision on `BLACKOUT`/`SILENT`) and refreshes all tabs.
            @param _btn Unused GTK button signal sender.
            """
            cycle = {"NORMAL": "RX-ONLY", "RX-ONLY": "BLACKOUT", "BLACKOUT": "NORMAL"}
            next_pill = cycle.get(self.controller.emcon_pill_label(), "NORMAL")
            self.controller.set_emcon_by_pill(next_pill)
            self._refresh_all_pages()
            self._set_status(f"EMCON staged to {next_pill} (click Apply to commit to system).")

        def _on_night_toggled(self, btn: Any) -> None:
            """Toggle Red-Light Night Vision CSS mode from the top header bar button.

            @param btn GTK `ToggleButton` whose active state updates `emcon.night_vision`.
            """
            if self._suppress_night:
                return
            self.controller.set_value("emcon.night_vision", bool(btn.get_active()))
            self._sync_chrome()

        def _set_status(self, message: str, *, error: bool = False) -> None:
            """Display a colored confirmation or error banner above the split view.

            @param message Operator-facing status message text.
            @param error When `True`, applies `.status-banner-err`; otherwise `.status-banner-ok`.
            """
            if not self.status_label:
                return
            self.status_label.remove_css_class("status-banner-ok")
            self.status_label.remove_css_class("status-banner-err")
            self.status_label.add_css_class("status-banner-err" if error else "status-banner-ok")
            self.status_label.set_text(message)
            self.status_label.set_visible(True)

        def _refresh_all_pages(self) -> None:
            """Invoke every registered tab refresher callback and re-sync header chrome."""
            for cb in self.refresh_callbacks:
                cb()
            self._sync_chrome()

        def _on_apply_clicked(self, _btn: Any) -> None:
            """Validate and commit the active Ordnancefile profile via `ordnance-cli`.

            @brief Applies staged settings (escalating via `pkexec` if running non-root on `/`),
                   then updates the status banner with changed file and restarted service counts.
            @param _btn Unused GTK button signal sender.
            """
            try:
                res = self.controller.apply()
            except (ValidationError, RuntimeError, OSError) as exc:
                self._set_status(str(exc), error=True)
                return

            changed = sum(1 for c in res.changes if c.action in ("create", "update"))
            self._sync_chrome()
            warn_note = f" ({len(res.warnings)} warning(s))" if res.warnings else ""
            self._set_status(
                f"Applied '{res.profile['meta']['profile_name']}': "
                f"{changed} file(s) updated, {len(res.restarted_services)} service(s) restarted{warn_note}.",
                error=False,
            )

        def _on_about_clicked(self, _btn: Any) -> None:
            """Open the modal About dialog displaying the local OrdnanceOS vector emblem and license.

            @param _btn Unused GTK button signal sender.
            """
            dlg = Gtk.Window(title="About OrdnanceOS", transient_for=self.window, modal=True)
            dlg.set_default_size(440, 360)
            dlg.add_css_class("ordnance-tactical")
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
            box.set_margin_top(18)
            box.set_margin_bottom(18)
            box.set_margin_start(18)
            box.set_margin_end(18)
            dlg.set_child(box)

            logo_path = resolve_branding_asset(ASSET_LOGO, root=self.controller.root)
            if logo_path is not None:
                pic = Gtk.Picture.new_for_filename(str(logo_path))
                pic.set_size_request(180, 180)
                pic.set_halign(Gtk.Align.CENTER)
                box.append(pic)

            title = Gtk.Label(label=f"OrdnanceOS Control Center v{__version__}")
            title.add_css_class("section-title")
            box.append(title)
            sub = Gtk.Label(
                label="Emergency Preparedness, Survival & Off-Grid Communications\n"
                "Repository: kilodelta8/OrdnanceOS | License: GPLv3"
            )
            sub.set_justify(Gtk.Justification.CENTER)
            sub.set_wrap(True)
            box.append(sub)
            close_btn = Gtk.Button(label="Close")
            close_btn.set_halign(Gtk.Align.CENTER)
            close_btn.connect("clicked", lambda *_: dlg.close())
            box.append(close_btn)
            dlg.present()

    app = OrdnanceControlCenterApp()
    return app.run(gtk_argv if gtk_argv is not None else [])


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint parsing Control Center options and launching headless `--check` or GTK4 GUI.

    @brief Parses `--profile`, `--root`, `--home`, `--check`, and `--version`, initializes
           `ControlCenterController`, and either performs a non-destructive dry-run validation
           check or launches the GTK4/Libadwaita desktop application.
    @param argv Optional argument list (defaults to `sys.argv[1:]`).
    @return Exit code (`0` on success, non-zero on error).
    """
    parser = argparse.ArgumentParser(
        prog="ordnance-control-center",
        description="OrdnanceOS Control Center (GTK4/Libadwaita 7-tab settings application)",
    )
    parser.add_argument("--profile", help="Open with a specific Ordnancefile loaded")
    parser.add_argument("--root", default="/", help="Alternate filesystem root prefix")
    parser.add_argument("--home", default=None, help="Alternate operator home directory")
    parser.add_argument(
        "--check",
        action="store_true",
        help="Run headless controller validation check and exit without opening a GUI window",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")

    args, remaining = parser.parse_known_args(argv)
    controller = ControlCenterController(
        root=args.root,
        user_home=args.home,
        initial_profile_path=args.profile,
    )

    if args.check:
        res = controller.preview_apply()
        print(
            f"Control Center check OK: tabs={len(TAB_SPECS)} "
            f"profile={res.profile['meta']['profile_name']} "
            f"emcon={controller.emcon_pill_label()} "
            f"planned_actions={len(res.changes)}"
        )
        return 0

    return run_gtk_app(controller, gtk_argv=["ordnance-control-center", *remaining])
