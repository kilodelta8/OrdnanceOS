#==========================================
# @author: John S. Durham
# @date: 2026-12-09
# @file: __init__.py
# @description: Seven-tab GTK4/Libadwaita page builders for OrdnanceOS Control Center (Dashboard, Identity, Radio & Audio, Mesh & TAK, GPS & Time, Offline Data, Profiles).
# @andMore: Package ordnance-control-center (repo kilodelta8/OrdnanceOS); wires EMCON posture controls, 3 proprietary themes, offline Kiwix launcher (127.0.0.1:8088), two-step guarded panic modal (--dry-run default), Live OrdnanceBus Ticker (egress.sock), USB serial mapper, Meshtastic QR, Tier 0/1/2 packs, and Ordnancefile dry-run diff preview; offline-first, GPLv3.
#==========================================
"""Seven-tab GTK4/Libadwaita settings page builders for OrdnanceOS Control Center (v1.4).

@brief Constructs all seven touchscreen-friendly Control Center pages attached to the
       main `Gtk.Stack` in exact order:
       1. `Dashboard` — Live telemetry, EMCON quick controls, 3 proprietary themes,
          Offline Doctrine launcher, two-step guarded Panic Erasure modal (`--dry-run`
          checked by default), and Live OrdnanceBus Ticker (`ordnance.rf.decoded`,
          `ordnance.mesh.rx`).
       2. `Identity` — Callsign, operator/team name, DMR ID, and live GPS-to-Maidenhead sync.
       3. `Radio & Audio` — Visual USB Serial Mapper (`98-ordnance-local.rules`), Hamlib
          `rigctld`, CW keyer test, PipeWire/ALSA soundcard isolation, and APRS.
       4. `Mesh & TAK` — Meshtastic/MeshCore dual-radio bridge, offline QR code generator,
          Reticulum (`rnsd`), and OpenTAKServer/CoT bridge.
       5. `GPS & Time` — `gpsd` receiver config and offline `chrony` GPS/PPS clock discipline.
       6. `Offline Data` — Tier 0/1/2 pack catalog, USB import, SHA-256 verification, and
          `kiwix-serve` LAN broadcast controls.
       7. `Profiles` — Declarative `.Ordnancefile` switcher, import/export (`--redact-keys`),
          and non-destructive `--dry-run` unified diff preview.
@note All GTK widgets are passed in via the `Gtk` module parameter so `TAB_SPECS` and
      controller imports stay completely headless-safe in unit tests.
"""

from __future__ import annotations

from typing import Any, Callable

from ordnance_cli.schema import (
    VALID_MESHTASTIC_PRESETS,
    VALID_MESHTASTIC_REGIONS,
    VALID_MESHTASTIC_ROLES,
    VALID_OSM_FORMATS,
    VALID_POWER_PROFILES,
    VALID_PTT_METHODS,
    VALID_TAK_COLORS,
    VALID_TAK_MODES,
    VALID_TAK_ROLES,
)

from ..branding import ASSET_ICON, PROPRIETARY_THEMES, resolve_branding_asset
from ..controller import ControlCenterController

## Ordered specification of the 7 Control Center tabs (`(stack_child_id, display_title)`).
TAB_SPECS: tuple[tuple[str, str], ...] = (
    ("dashboard", "Dashboard"),
    ("identity", "Identity"),
    ("radio", "Radio & Audio"),
    ("mesh_tak", "Mesh & TAK"),
    ("gps_time", "GPS & Time"),
    ("offline_data", "Offline Data"),
    ("profiles", "Profiles"),
)


class _PageBuilder:
    """Builds consistent, touchscreen-friendly GTK4 form rows bound to `ControlCenterController`.

    @brief Wraps a `Gtk.ScrolledWindow` + vertical `Gtk.Box` and records per-widget
           refresh closures so reloading a profile or toggling EMCON cleanly updates
           every control without triggering feedback loops (`_suppress` guard).
    """

    def __init__(
        self,
        Gtk: Any,
        controller: ControlCenterController,
        on_change: Callable[[], None] | None = None,
    ) -> None:
        """Initialize a scrollable page container bound to the controller.

        @param Gtk Imported `gi.repository.Gtk` module reference.
        @param controller Shared `ControlCenterController` instance.
        @param on_change Optional callback invoked whenever a bound field changes.
        """
        self.Gtk = Gtk
        self.controller = controller
        self.on_change = on_change
        self.refreshers: list[Callable[[], None]] = []
        self._suppress = False

        self.scroller = Gtk.ScrolledWindow()
        self.scroller.set_vexpand(True)
        self.scroller.set_hexpand(True)

        self.box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.box.set_margin_top(16)
        self.box.set_margin_bottom(18)
        self.box.set_margin_start(20)
        self.box.set_margin_end(20)
        self.scroller.set_child(self.box)

    def add_title(self, title: str, subtitle: str = "") -> None:
        """Append a styled top-level section title and optional dimmed subtitle.

        @param title Primary heading text rendered with `.section-title`.
        @param subtitle Optional explanatory line below the heading.
        """
        lbl = self.Gtk.Label(label=title, xalign=0.0)
        lbl.add_css_class("section-title")
        self.box.append(lbl)
        if subtitle:
            sub = self.Gtk.Label(label=subtitle, xalign=0.0)
            sub.set_wrap(True)
            sub.set_opacity(0.75)
            self.box.append(sub)

    def add_group(self, heading: str) -> None:
        """Append a subsection group heading styled with `.group-heading`.

        @param heading Group heading label text.
        """
        lbl = self.Gtk.Label(label=heading, xalign=0.0)
        lbl.add_css_class("group-heading")
        self.box.append(lbl)

    def _row(self, label_text: str, widget: Any) -> Any:
        """Append a two-column horizontal form row with fixed-width label and expanding widget.

        @param label_text Left-aligned field label text.
        @param widget Interactive GTK4 input widget.
        @return Created horizontal `Gtk.Box` row.
        """
        row = self.Gtk.Box(orientation=self.Gtk.Orientation.HORIZONTAL, spacing=12)
        lbl = self.Gtk.Label(label=label_text, xalign=0.0)
        lbl.set_size_request(210, -1)
        lbl.set_hexpand(False)
        widget.set_hexpand(True)
        row.append(lbl)
        row.append(widget)
        self.box.append(row)
        return row

    def add_entry(self, label: str, key_path: str, *, secret: bool = False) -> Any:
        """Add a text or password entry two-way bound to a dotted Ordnancefile key path.

        @param label Human-readable row label.
        @param key_path Dotted profile key path (e.g., `'identity.callsign'`).
        @param secret When `True`, uses `Gtk.PasswordEntry` to mask sensitive tokens/PSKs.
        @return Created `Gtk.Entry` or `Gtk.PasswordEntry` widget.
        """
        entry = self.Gtk.PasswordEntry() if secret else self.Gtk.Entry()
        entry.set_text(str(self.controller.get_value(key_path)))

        def _changed(w: Any) -> None:
            if not self._suppress:
                self.controller.set_value(key_path, w.get_text())
                if self.on_change:
                    self.on_change()

        entry.connect("changed", _changed)

        def _refresh() -> None:
            self._suppress = True
            entry.set_text(str(self.controller.get_value(key_path)))
            self._suppress = False

        self.refreshers.append(_refresh)
        self._row(label, entry)
        return entry

    def add_switch(self, label: str, key_path: str) -> Any:
        """Add a boolean `Gtk.Switch` two-way bound to a dotted Ordnancefile key path.

        @param label Human-readable row label.
        @param key_path Dotted boolean key path.
        @return Created `Gtk.Switch` widget.
        """
        sw = self.Gtk.Switch()
        sw.set_halign(self.Gtk.Align.START)
        sw.set_active(bool(self.controller.get_value(key_path)))

        def _toggled(w: Any, _pspec: Any) -> None:
            if not self._suppress:
                self.controller.set_value(key_path, bool(w.get_active()))
                if self.on_change:
                    self.on_change()

        sw.connect("notify::active", _toggled)

        def _refresh() -> None:
            self._suppress = True
            sw.set_active(bool(self.controller.get_value(key_path)))
            self._suppress = False

        self.refreshers.append(_refresh)
        self._row(label, sw)
        return sw

    def add_spin_int(self, label: str, key_path: str, low: int, high: int, step: int = 1) -> Any:
        """Add an integer `Gtk.SpinButton` two-way bound to a dotted Ordnancefile key path.

        @param label Human-readable row label.
        @param key_path Dotted integer key path.
        @param low Minimum allowed integer value.
        @param high Maximum allowed integer value.
        @param step Increment step size.
        @return Created `Gtk.SpinButton` widget.
        """
        spin = self.Gtk.SpinButton.new_with_range(low, high, step)
        spin.set_digits(0)
        spin.set_value(int(self.controller.get_value(key_path)))

        def _changed(w: Any) -> None:
            if not self._suppress:
                self.controller.set_value(key_path, int(w.get_value()))
                if self.on_change:
                    self.on_change()

        spin.connect("value-changed", _changed)

        def _refresh() -> None:
            self._suppress = True
            spin.set_value(int(self.controller.get_value(key_path)))
            self._suppress = False

        self.refreshers.append(_refresh)
        self._row(label, spin)
        return spin

    def add_spin_float(
        self, label: str, key_path: str, low: float, high: float, step: float = 0.05, digits: int = 3
    ) -> Any:
        """Add a floating-point `Gtk.SpinButton` two-way bound to a dotted Ordnancefile key path.

        @param label Human-readable row label.
        @param key_path Dotted numeric key path (e.g., APRS/EAS frequencies in MHz).
        @param low Minimum allowed value.
        @param high Maximum allowed value.
        @param step Increment step size.
        @param digits Decimal precision displayed and rounded on commit.
        @return Created `Gtk.SpinButton` widget.
        """
        spin = self.Gtk.SpinButton.new_with_range(low, high, step)
        spin.set_digits(digits)
        spin.set_value(float(self.controller.get_value(key_path)))

        def _changed(w: Any) -> None:
            if not self._suppress:
                self.controller.set_value(key_path, round(float(w.get_value()), digits))
                if self.on_change:
                    self.on_change()

        spin.connect("value-changed", _changed)

        def _refresh() -> None:
            self._suppress = True
            spin.set_value(float(self.controller.get_value(key_path)))
            self._suppress = False

        self.refreshers.append(_refresh)
        self._row(label, spin)
        return spin

    def add_dropdown(self, label: str, key_path: str, options: list[str]) -> Any:
        """Add a `Gtk.DropDown` selector two-way bound to an enum Ordnancefile key path.

        @param label Human-readable row label.
        @param key_path Dotted string enum key path.
        @param options Ordered list of valid schema option strings.
        @return Created `Gtk.DropDown` widget.
        """
        dd = self.Gtk.DropDown.new_from_strings(options)
        current = str(self.controller.get_value(key_path))
        if current in options:
            dd.set_selected(options.index(current))

        def _changed(w: Any, _pspec: Any) -> None:
            if not self._suppress:
                idx = w.get_selected()
                if 0 <= idx < len(options):
                    self.controller.set_value(key_path, options[idx])
                    if self.on_change:
                        self.on_change()

        dd.connect("notify::selected", _changed)

        def _refresh() -> None:
            self._suppress = True
            val = str(self.controller.get_value(key_path))
            if val in options:
                dd.set_selected(options.index(val))
            self._suppress = False

        self.refreshers.append(_refresh)
        self._row(label, dd)
        return dd


def build_all_pages(
    Gtk: Any,
    stack: Any,
    controller: ControlCenterController,
    *,
    on_chrome_changed: Callable[[], None] | None = None,
    on_status: Callable[..., None] | None = None,
    on_reload_all: Callable[[], None] | None = None,
) -> list[Callable[[], None]]:
    """Build all 7 v1.4 Control Center pages and attach them to the `Gtk.Stack`.

    @brief Instantiates Dashboard, Identity, Radio & Audio, Mesh & TAK, GPS & Time,
           Offline Data, and Profiles pages, wires their signal handlers to
           `controller`, and collects refresh closures for synchronized updates.
    @param Gtk Imported `gi.repository.Gtk` module reference.
    @param stack Target `Gtk.Stack` inside the main `Adw.NavigationSplitView`.
    @param controller Active `ControlCenterController` managing profile and bus state.
    @param on_chrome_changed Optional callback refreshing top-bar theme, EMCON pill, and night mode.
    @param on_status Optional status banner notifier `(message, *, error=False)`.
    @param on_reload_all Optional callback reloading all page widgets after profile import/USB bind.
    @return List of zero-argument refresher callbacks across all 7 tabs.
    @warning The Dashboard Panic Erasure modal defaults its `--dry-run` checkbox to `True`
             and enforces Step 1 arming (`PANIC_ARM`) + exact `'ERASE'` phrase entry before
             invoking `ordnance-panic`.
    """
    refreshers: list[Callable[[], None]] = []

    def _notify(msg: str, *, error: bool = False) -> None:
        if on_status:
            on_status(msg, error=error)

    # =========================================================================
    # TAB 1: Dashboard (OrdnanceOS header, GPS fix, chrony, power, daemons, EMCON)
    # =========================================================================
    p_dash = _PageBuilder(Gtk, controller, on_change=on_chrome_changed)
    banner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
    banner.add_css_class("dashboard-banner")
    icon_path = resolve_branding_asset(ASSET_ICON, root=controller.root)
    if icon_path is not None:
        pic = Gtk.Picture.new_for_filename(str(icon_path))
        pic.set_size_request(72, 72)
        banner.append(pic)
    banner_text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    b_title = Gtk.Label(label="OrdnanceOS — Field Station Dashboard", xalign=0.0)
    b_title.add_css_class("section-title")
    b_sub = Gtk.Label(
        label="Live GPS fix, offline chrony clock sync, power endurance, daemon health, and EMCON posture.",
        xalign=0.0,
    )
    b_sub.set_wrap(True)
    b_sub.set_opacity(0.82)
    banner_text.append(b_title)
    banner_text.append(b_sub)
    banner.append(banner_text)
    p_dash.box.append(banner)
    p_dash.add_group("Quick Emissions Control (EMCON) & Power")
    emcon_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    for pill in ("NORMAL", "RX-ONLY", "BLACKOUT"):
        b = Gtk.Button(label=pill)

        def _set_emcon(_btn: Any, target_pill: str = pill) -> None:
            controller.set_emcon_by_pill(target_pill)
            if on_chrome_changed:
                on_chrome_changed()
            _notify(f"EMCON posture set to {target_pill} (click Apply to enforce).")

        b.connect("clicked", _set_emcon)
        emcon_row.append(b)
    p_dash.box.append(emcon_row)
    p_dash.add_dropdown("Power Profile", "emcon.power_profile", sorted(VALID_POWER_PROFILES))

    p_dash.add_group("Proprietary Low-Glare Desktop Theme")
    theme_ids = list(PROPRIETARY_THEMES.keys())
    theme_labels = [PROPRIETARY_THEMES[t]["name"] for t in theme_ids]
    theme_dd = Gtk.DropDown.new_from_strings(theme_labels)
    cur_theme = controller.get_active_theme()
    if cur_theme in theme_ids:
        theme_dd.set_selected(theme_ids.index(cur_theme))

    def _on_theme_selected(w: Any, _pspec: Any) -> None:
        idx = w.get_selected()
        if 0 <= idx < len(theme_ids):
            tid = theme_ids[idx]
            res = controller.apply_theme(tid)
            if on_chrome_changed:
                on_chrome_changed()
            _notify(f"Applied desktop theme: {res.get('name', tid)}")

    theme_dd.connect("notify::selected", _on_theme_selected)
    p_dash._row("Theme Profile", theme_dd)

    p_dash.add_group("Offline Field Doctrine & Cryptographic Erasure")
    tools_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    btn_doctrine = Gtk.Button(label="Open Offline Doctrine (127.0.0.1:8088)")
    btn_doctrine.connect("clicked", lambda _b: _notify(controller.bus.launch_doctrine()[1]))
    btn_panic = Gtk.Button(label="Panic Erasure…")
    btn_panic.add_css_class("destructive-action")

    def _open_panic_modal(_b: Any) -> None:
        """Present the two-step guarded cryptographic erasure modal dialog.

        @brief Enforces Step 1 (`PANIC_ARM` via `ordnanced` `ctl.sock`) before enabling
               the Step 2 confirmation phrase input (`'ERASE'`) and Execute button, with
               `--dry-run` pre-selected by default to prevent accidental disk erasure.
        """
        dlg = Gtk.Window(title="OrdnanceOS Panic Cryptographic Erasure", modal=True)
        dlg.set_default_size(460, 280)
        dlg.add_css_class("ordnance-tactical")
        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        vbox.set_margin_top(16)
        vbox.set_margin_bottom(16)
        vbox.set_margin_start(16)
        vbox.set_margin_end(16)
        dlg.set_child(vbox)

        warn_lbl = Gtk.Label(
            label="Two-Step Guarded Erasure: Broadcasts EMCON SILENT, drops caches/swap, "
            "destroys LUKS2 keyslots via cryptsetup luksErase, and triggers sysrq poweroff.",
            xalign=0.0,
        )
        warn_lbl.set_wrap(True)
        vbox.append(warn_lbl)

        dry_cb = Gtk.CheckButton(label="Safe Dev Dry-Run (--dry-run, no disk wipe)")
        dry_cb.set_active(True)
        vbox.append(dry_cb)

        phrase_entry = Gtk.Entry()
        phrase_entry.set_placeholder_text("Step 2: Type ERASE to confirm")
        phrase_entry.set_sensitive(False)
        vbox.append(phrase_entry)

        out_lbl = Gtk.Label(xalign=0.0)
        out_lbl.set_wrap(True)
        vbox.append(out_lbl)

        act_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        btn_arm = Gtk.Button(label="Step 1: Arm Panic")
        btn_exec = Gtk.Button(label="Step 2: Execute Erasure")
        btn_exec.set_sensitive(False)
        btn_cancel = Gtk.Button(label="Cancel")

        def _on_arm(_btn: Any) -> None:
            controller.bus.arm_panic(True)
            phrase_entry.set_sensitive(True)
            btn_exec.set_sensitive(True)
            out_lbl.set_text("Armed via ordnanced PANIC_ARM. Enter 'ERASE' to proceed.")

        def _on_exec(_btn: Any) -> None:
            try:
                res = controller.bus.execute_panic(
                    confirmation_phrase=phrase_entry.get_text(),
                    dry_run=bool(dry_cb.get_active()),
                )
                out_lbl.set_text(res["stderr"].strip() or f"Completed (ok={res['ok']})")
                _notify(f"Panic trigger executed (dry_run={res['dry_run']}, ok={res['ok']}).")
            except Exception as exc:
                out_lbl.set_text(str(exc))

        btn_arm.connect("clicked", _on_arm)
        btn_exec.connect("clicked", _on_exec)
        btn_cancel.connect("clicked", lambda *_: (controller.bus.arm_panic(False), dlg.close()))
        act_row.append(btn_arm)
        act_row.append(btn_exec)
        act_row.append(btn_cancel)
        vbox.append(act_row)
        dlg.present()

    btn_panic.connect("clicked", _open_panic_modal)
    tools_row.append(btn_doctrine)
    tools_row.append(btn_panic)
    p_dash.box.append(tools_row)

    p_dash.add_group("Live OrdnanceBus Ticker (ordnance.rf.decoded & ordnance.mesh.rx)")
    ticker_view = Gtk.TextView(editable=False, monospace=True)
    ticker_view.set_size_request(-1, 110)

    def _refresh_ticker() -> None:
        """Render the latest `ordnance.rf.decoded` and `ordnance.mesh.rx` events from the bus buffer."""
        lines = controller.bus.recent_ticker_lines()
        ticker_view.get_buffer().set_text(
            "\n".join(lines) if lines else "(awaiting ordnance.rf.decoded / ordnance.mesh.rx events)"
        )

    controller.bus.start_ticker()
    p_dash.box.append(ticker_view)
    _refresh_ticker()
    refreshers.append(_refresh_ticker)

    p_dash.add_group("Live System Telemetry & Daemon Health")
    dash_view = Gtk.TextView(editable=False, monospace=True)
    dash_view.set_size_request(-1, 240)

    def _refresh_dashboard(_btn: Any = None) -> None:
        """Poll GPS, chrony, power, EMCON, and systemd daemon health into the Dashboard text view."""
        snap = controller.get_dashboard_status()
        gps = snap["gps"]
        chrony = snap["chrony"]
        pwr = snap["power"]
        lines = [
            f"EMCON Posture : {snap['emcon_pill']}",
            f"Power Profile : {pwr['power_profile']} | Battery: "
            + (f"{pwr['battery_percent']}% ({pwr['battery_status']})" if pwr["battery_percent"] is not None else pwr["battery_status"]),
            f"GPS Fix       : {gps['mode_label']}"
            + (f" | {gps['lat']:.5f}, {gps['lon']:.5f} ({gps['grid_square']}) | Sats: {gps['satellites_used']}/{gps['satellites_visible']}" if gps["lat"] is not None else f" ({gps['error'] or 'awaiting lock'})"),
            f"Clock Sync    : {chrony['reference']} (stratum={chrony['stratum']}, leap={chrony['leap_status']})",
            "",
            "Daemon Health:",
        ]
        for d in snap["daemons"]:
            lines.append(f"  {d['service']:30s} : {d['state']}")
        dash_view.get_buffer().set_text("\n".join(lines))

    btn_dash_refresh = Gtk.Button(label="Refresh Telemetry")
    btn_dash_refresh.set_halign(Gtk.Align.START)
    btn_dash_refresh.connect("clicked", _refresh_dashboard)
    p_dash.box.append(btn_dash_refresh)
    p_dash.box.append(dash_view)
    _refresh_dashboard()
    refreshers.extend(p_dash.refreshers)
    refreshers.append(_refresh_dashboard)
    stack.add_titled(p_dash.scroller, "dashboard", "Dashboard")

    # =========================================================================
    # TAB 2: Identity (Callsign, Operator/Team Name, DMR ID, Grid auto-sync)
    # =========================================================================
    p_ident = _PageBuilder(Gtk, controller)
    p_ident.add_title(
        "Operator & Station Identity",
        "Propagated across fldigi, Direwolf, KiloCW, Meshtastic, and OpenTAKServer.",
    )
    p_ident.add_entry("Operator Callsign", "identity.callsign")
    p_ident.add_entry("Operator Name", "identity.operator_name")
    p_ident.add_entry("Team / Unit Name", "identity.team_name")
    p_ident.add_spin_int("DMR ID (RadioID)", "identity.dmr_id", 0, 16777215)
    grid_entry = p_ident.add_entry("Maidenhead Grid Square", "identity.grid_square")

    btn_sync_grid = Gtk.Button(label="Auto-Sync Grid Square from Live GPS")
    btn_sync_grid.set_halign(Gtk.Align.START)

    def _on_sync_grid(_btn: Any) -> None:
        ok, msg = controller.sync_grid_from_gps()
        if ok:
            grid_entry.set_text(controller.get_value("identity.grid_square"))
        _notify(msg, error=not ok)

    btn_sync_grid.connect("clicked", _on_sync_grid)
    p_ident.box.append(btn_sync_grid)

    p_ident.add_entry("QTH / Location", "identity.qth")
    p_ident.add_spin_int("APRS SSID (0-15)", "identity.ssid", 0, 15)
    p_ident.add_spin_int("ITU Zone", "identity.itu_zone", 1, 90)
    p_ident.add_spin_int("CQ Zone", "identity.cq_zone", 1, 40)
    p_ident.add_entry("Winlink Password", "identity.winlink_password", secret=True)
    refreshers.extend(p_ident.refreshers)
    stack.add_titled(p_ident.scroller, "identity", "Identity")

    # =========================================================================
    # TAB 3: Radio & Audio (Visual USB Serial Mapper, rigctld, PipeWire/ALSA, CW Test)
    # =========================================================================
    p_radio = _PageBuilder(Gtk, controller)
    p_radio.add_title(
        "Radio, USB Serial Mapper & Audio Routing",
        "Pin USB ports to /dev/ordnance-rig & /dev/ordnance-keyer, configure Hamlib rigctld, isolate PipeWire/ALSA audio, and test CW keyer.",
    )
    p_radio.add_group("Visual USB Serial Port Mapper (generates 98-ordnance-local.rules)")
    usb_list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)

    def _scan_usb_mapper(_btn: Any = None) -> None:
        """Scan connected USB serial ports and render one-click Rig/Keyer/Mesh udev bind buttons."""
        while True:
            ch = usb_list_box.get_first_child()
            if ch is None:
                break
            usb_list_box.remove(ch)

        hw = controller.discover_hardware()
        devs = hw.get("serial_devices", [])
        if not devs:
            usb_list_box.append(
                Gtk.Label(label="No USB serial devices detected (/dev/ttyUSB*, /dev/ttyACM*).", xalign=0.0)
            )
        for d in devs:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            desc = f"{d['device']}  [{d['vendor_id']}:{d['product_id']}]  serial={d['serial'] or 'none'}  {d['model']}"
            lbl = Gtk.Label(label=desc, xalign=0.0)
            lbl.set_hexpand(True)
            row.append(lbl)
            for role, btitle in (("rig", "Bind Rig"), ("keyer", "Bind Keyer"), ("mesh", "Bind Mesh")):
                btn = Gtk.Button(label=btitle)
                ser = d["serial"] or d["device"]

                def _bind(_w: Any, r: str = role, s: str = ser) -> None:
                    controller.bind_usb_device(r, s)
                    if on_reload_all:
                        on_reload_all()
                    _notify(f"Pinned USB serial '{s}' to /dev/ordnance-{r} (click Apply to write udev rules).")

                btn.connect("clicked", _bind)
                row.append(btn)
            usb_list_box.append(row)

    btn_scan_usb = Gtk.Button(label="Scan Connected USB Serial Devices")
    btn_scan_usb.set_halign(Gtk.Align.START)
    btn_scan_usb.connect("clicked", _scan_usb_mapper)
    p_radio.box.append(btn_scan_usb)
    p_radio.box.append(usb_list_box)
    _scan_usb_mapper()

    p_radio.add_group("Hamlib rigctld & CAT Control")
    p_radio.add_switch("Enable Radio Stack", "hardware.radio.enabled")
    p_radio.add_spin_int("Hamlib Rig Model ID", "hardware.radio.rig_model_id", 1, 99999)
    p_radio.add_entry("Rig Symlink / Device", "hardware.radio.rig_device")
    p_radio.add_spin_int("Rig CAT Baud Rate", "hardware.radio.rig_baud", 1200, 115200, step=1200)
    p_radio.add_entry("Rig USB Serial Pin", "hardware.radio.rig_usb_serial")
    p_radio.add_dropdown("PTT Method", "hardware.radio.ptt_method", sorted(VALID_PTT_METHODS))
    p_radio.add_spin_int("rigctld TCP Port", "hardware.radio.rigctld_port", 1, 65535)

    p_radio.add_group("CW Keyer (KiloCW / WinKeyer)")
    p_radio.add_entry("Keyer Symlink / Device", "hardware.radio.keyer_device")
    p_radio.add_entry("Keyer USB Serial Pin", "hardware.radio.keyer_usb_serial")
    p_radio.add_spin_int("Keyer Speed (WPM)", "hardware.radio.keyer_wpm", 5, 60)
    btn_cw_test = Gtk.Button(label="Run CW Keyer Test")
    btn_cw_test.set_halign(Gtk.Align.START)

    def _on_cw_test(_btn: Any) -> None:
        res = controller.test_cw_keyer()
        _notify(res["detail"], error=not res["ok"])

    btn_cw_test.connect("clicked", _on_cw_test)
    p_radio.box.append(btn_cw_test)

    p_radio.add_group("PipeWire / ALSA Soundcard Isolation & APRS")
    p_radio.add_switch("Isolate Digital-Mode Soundcard (PipeWire)", "hardware.radio.audio_isolate_pipewire")
    p_radio.add_entry("Audio Capture Device", "hardware.radio.audio_input")
    p_radio.add_entry("Audio Playback Device", "hardware.radio.audio_output")
    p_radio.add_switch("Enable Direwolf APRS Beaconing", "hardware.radio.aprs_enabled")
    p_radio.add_spin_float("APRS Frequency (MHz)", "hardware.radio.aprs_frequency_mhz", 1.8, 1300.0, step=0.01, digits=3)
    p_radio.add_entry("APRS Beacon Comment", "hardware.radio.aprs_beacon_comment")
    refreshers.extend(p_radio.refreshers)
    stack.add_titled(p_radio.scroller, "radio", "Radio & Audio")

    # =========================================================================
    # TAB 4: Mesh & TAK (Meshtastic/MeshCore + QR, Reticulum, OpenTAKServer + CoT)
    # =========================================================================
    p_mesh = _PageBuilder(Gtk, controller)
    p_mesh.add_title(
        "Mesh Networking & Tactical Awareness (TAK)",
        "Bind /dev/ordnance-mesh, share Meshtastic channel PSK via QR code, configure Reticulum and OpenTAKServer.",
    )
    p_mesh.add_group("Meshtastic & MeshCore Dual-Radio Bridge")
    p_mesh.add_switch("Enable Meshtastic", "mesh.meshtastic.enabled")
    p_mesh.add_entry("Mesh Device Path", "mesh.meshtastic.device")
    p_mesh.add_entry("Mesh USB Serial Pin", "mesh.meshtastic.usb_serial")
    p_mesh.add_dropdown("LoRa Region", "mesh.meshtastic.region", sorted(VALID_MESHTASTIC_REGIONS))
    p_mesh.add_dropdown("Modem Preset", "mesh.meshtastic.modem_preset", sorted(VALID_MESHTASTIC_PRESETS))
    p_mesh.add_dropdown("Node Role", "mesh.meshtastic.role", sorted(VALID_MESHTASTIC_ROLES))
    p_mesh.add_entry("Primary Channel Name", "mesh.meshtastic.channel_name")
    p_mesh.add_entry("Primary Channel PSK", "mesh.meshtastic.channel_psk", secret=True)
    p_mesh.add_spin_int("Hop Limit (1-7)", "mesh.meshtastic.hop_limit", 1, 7)

    qr_view = Gtk.TextView(editable=False, monospace=True)
    qr_view.set_size_request(-1, 140)
    btn_qr = Gtk.Button(label="Generate Meshtastic Channel QR Code")
    btn_qr.set_halign(Gtk.Align.START)

    def _on_gen_qr(_btn: Any) -> None:
        payload = controller.generate_meshtastic_qr()
        qr_view.get_buffer().set_text(f"{payload['uri']}\n\n{payload['qr_text']}")

    btn_qr.connect("clicked", _on_gen_qr)
    p_mesh.box.append(btn_qr)
    p_mesh.box.append(qr_view)

    p_mesh.add_switch("Enable MeshCore Radio", "mesh.meshtastic.meshcore_enabled")
    p_mesh.add_entry("MeshCore Device Path", "mesh.meshtastic.meshcore_device")
    p_mesh.add_entry("MeshCore Channel Key", "mesh.meshtastic.meshcore_channel_key", secret=True)
    p_mesh.add_switch("Enable OrdnanceMesh Dual-Radio Bridge", "mesh.meshtastic.bridge_enabled")

    p_mesh.add_group("Reticulum Network Stack (rnsd)")
    p_mesh.add_switch("Enable Reticulum Daemon", "mesh.reticulum.enabled")
    p_mesh.add_switch("Enable Transport Relay", "mesh.reticulum.enable_transport")
    p_mesh.add_entry("RNode Serial Device", "mesh.reticulum.rnode_device")
    p_mesh.add_spin_int("RNode Frequency (Hz)", "mesh.reticulum.rnode_frequency_hz", 137000000, 1020000000, step=125000)
    p_mesh.add_spin_int("RNode TX Power (dBm)", "mesh.reticulum.rnode_txpower_dbm", 0, 30)
    p_mesh.add_spin_int("RNode Spreading Factor", "mesh.reticulum.rnode_spreading_factor", 7, 12)

    p_mesh.add_group("OpenTAKServer & CoT Bridge")
    p_mesh.add_switch("Enable TAK Integration", "tak.enabled")
    p_mesh.add_dropdown("Server Mode", "tak.server_mode", sorted(VALID_TAK_MODES))
    p_mesh.add_entry("TAK Server Host", "tak.host")
    p_mesh.add_spin_int("CoT TCP Port", "tak.cot_port", 1, 65535)
    p_mesh.add_spin_int("CoT TLS Port", "tak.tls_port", 1, 65535)
    p_mesh.add_spin_int("WebUI Port", "tak.webui_port", 1, 65535)
    p_mesh.add_entry("Callsign Prefix", "tak.callsign_prefix")
    p_mesh.add_dropdown("Team Color", "tak.team_color", sorted(VALID_TAK_COLORS))
    p_mesh.add_dropdown("Tactical Role", "tak.role", sorted(VALID_TAK_ROLES))
    p_mesh.add_switch("Enable CoT Bridge", "tak.cot_bridge_enabled")
    p_mesh.add_entry("TAK API Token", "tak.api_token", secret=True)
    p_mesh.add_entry("Enrollment Password", "tak.enrollment_password", secret=True)
    refreshers.extend(p_mesh.refreshers)
    stack.add_titled(p_mesh.scroller, "mesh_tak", "Mesh & TAK")

    # =========================================================================
    # TAB 5: GPS & Time (gpsd device/baud, live NMEA/PPS status, offline chrony)
    # =========================================================================
    p_gps = _PageBuilder(Gtk, controller)
    p_gps.add_title(
        "GPS Receiver & Offline Chrony Time Sync",
        "Configure gpsd hardware binding and offline GPS/PPS clock discipline for digital RF modes (FT8/JS8Call).",
    )
    p_gps.add_switch("Enable local gpsd", "hardware.gps.enabled")
    p_gps.add_entry("GPS Device Path", "hardware.gps.device")
    p_gps.add_spin_int("NMEA Baud Rate", "hardware.gps.baud_rate", 4800, 230400, step=4800)
    p_gps.add_entry("GPS USB Serial Pin (udev)", "hardware.gps.usb_serial")
    p_gps.add_entry("PPS Device (e.g. /dev/pps0)", "hardware.gps.pps_device")
    p_gps.add_switch("Share GPSD on LAN (-G)", "hardware.gps.listen_network")
    p_gps.add_switch("Offline chrony GPS/PPS Clock Sync", "hardware.gps.chrony_gps_sync")

    p_gps.add_group("Live NMEA / GPSD & Chrony Tracking Status")
    gps_status_view = Gtk.TextView(editable=False, monospace=True)
    gps_status_view.set_size_request(-1, 160)

    def _refresh_gps_time(_btn: Any = None) -> None:
        snap = controller.get_dashboard_status()
        g = snap["gps"]
        c = snap["chrony"]
        lines = [
            f"GPSD Connected : {g['connected']} | Mode: {g['mode_label']}",
            f"Position       : {g['lat']}, {g['lon']} | Alt: {g['alt_m']} m | Grid: {g['grid_square'] or '-'}",
            f"Satellites     : {g['satellites_used']} used / {g['satellites_visible']} visible",
            f"GPS UTC Time   : {g['time_utc'] or '-'}",
            "",
            "Chrony Tracking:",
            c["raw"] or "(chronyc unavailable)",
        ]
        gps_status_view.get_buffer().set_text("\n".join(lines))

    btn_gps_refresh = Gtk.Button(label="Poll Live GPSD & Chrony Status")
    btn_gps_refresh.set_halign(Gtk.Align.START)
    btn_gps_refresh.connect("clicked", _refresh_gps_time)
    p_gps.box.append(btn_gps_refresh)
    p_gps.box.append(gps_status_view)
    _refresh_gps_time()
    refreshers.extend(p_gps.refreshers)
    stack.add_titled(p_gps.scroller, "gps_time", "GPS & Time")

    # =========================================================================
    # TAB 6: Offline Data (Tier 0/1/2 packs, USB import, kiwix-serve LAN toggle)
    # =========================================================================
    p_off = _PageBuilder(Gtk, controller)
    p_off.add_title(
        "Offline Data & Knowledge Packs (ordnance-packs)",
        "Manage Tier 0/1/2 Kiwix ZIMs & OSM vector tiles, import offline from USB, and control kiwix-serve LAN broadcast.",
    )
    p_off.add_group("Kiwix Web Server & Offline Storage")
    p_off.add_switch("Enable kiwix-serve", "offline.kiwix_enabled")
    p_off.add_switch("Broadcast kiwix-serve on LAN (0.0.0.0)", "offline.serve_kiwix_on_lan")
    p_off.add_spin_int("Kiwix HTTP Port", "offline.kiwix_port", 1, 65535)
    p_off.add_entry("ZIM Library Directory", "offline.zim_dir")
    p_off.add_entry("OSM Vector Tiles Directory", "offline.osm_tiles_dir")
    p_off.add_dropdown("OSM Tile Format", "offline.osm_format", sorted(VALID_OSM_FORMATS))
    p_off.add_entry("Tier 2 External SSD/NVMe Dir", "offline.tier2_archive_dir")
    p_off.add_switch("Enable EAS/SAME Weather Alert Monitor", "offline.eas_monitor_enabled")
    p_off.add_spin_float("NOAA / EAS Frequency (MHz)", "offline.eas_frequency_mhz", 162.4, 162.55, step=0.025, digits=3)

    p_off.add_group("Tier 0 / 1 / 2 Pack Catalog & Offline USB Import")
    usb_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    usb_entry = Gtk.Entry()
    usb_entry.set_placeholder_text("/media/operator/ORDNANCE_USB")
    usb_entry.set_hexpand(True)
    btn_usb_import = Gtk.Button(label="Import from USB")
    btn_verify = Gtk.Button(label="Verify SHA-256")
    usb_row.append(usb_entry)
    usb_row.append(btn_usb_import)
    usb_row.append(btn_verify)
    p_off.box.append(usb_row)

    packs_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    p_off.box.append(packs_box)

    def _rebuild_packs() -> None:
        """Rebuild the Tier 0/1/2 offline pack checklist reflecting install and required states."""
        while True:
            ch = packs_box.get_first_child()
            if ch is None:
                break
            packs_box.remove(ch)

        for pack in controller.list_packs():
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            cb = Gtk.CheckButton(label=f"[Tier {pack['tier']}] {pack['name']}")
            cb.set_active(bool(pack["required"]))
            cb.set_hexpand(True)
            pid = pack["id"]

            def _toggle(btn: Any, pack_id: str = pid) -> None:
                controller.set_pack_required(pack_id, bool(btn.get_active()))

            cb.connect("toggled", _toggle)
            st = "INSTALLED" if pack["installed"] else f"~{pack['size_mb']} MB"
            lbl = Gtk.Label(label=f"{pack['kind'].upper()} | {st}")
            lbl.set_opacity(0.8)
            row.append(cb)
            row.append(lbl)
            packs_box.append(row)

    def _on_usb_import(_btn: Any) -> None:
        src = usb_entry.get_text().strip()
        if not src:
            _notify("Enter a USB directory or .zim/.pmtiles/.mbtiles path first.", error=True)
            return
        try:
            res = controller.import_packs_from_usb(src)
            _rebuild_packs()
            _notify(f"Imported {len(res)} pack(s): " + ", ".join(r.pack_id for r in res))
        except Exception as exc:
            _notify(f"USB import failed: {exc}", error=True)

    def _on_verify(_btn: Any) -> None:
        results = controller.verify_installed_packs()
        if not results:
            _notify("No Tier 1/2 packs installed yet (Tier 0 core reference is baked in).")
            return
        failed = [r.pack_id for r in results if not r.ok]
        if failed:
            _notify("Integrity check FAILED for: " + ", ".join(failed), error=True)
        else:
            _notify(f"SHA-256 verification passed for all {len(results)} installed pack(s).")

    btn_usb_import.connect("clicked", _on_usb_import)
    btn_verify.connect("clicked", _on_verify)
    _rebuild_packs()
    refreshers.extend(p_off.refreshers)
    refreshers.append(_rebuild_packs)
    stack.add_titled(p_off.scroller, "offline_data", "Offline Data")

    # =========================================================================
    # TAB 7: Profiles (Import w/ --dry-run diff, Export w/ --redact-keys, Switcher)
    # =========================================================================
    p_prof = _PageBuilder(Gtk, controller)
    p_prof.add_title(
        "Declarative Field Profiles (Ordnancefile)",
        "Switch saved profiles, inspect --dry-run diffs before applying, or export with --redact-keys.",
    )
    p_prof.add_entry("Active Profile Name", "meta.profile_name")
    p_prof.add_entry("Profile Description", "meta.description")

    p_prof.add_group("Saved Profile Switcher")
    saved_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)

    def _rebuild_saved_profiles() -> None:
        """Populate the saved `.Ordnancefile` template switcher rows from `profiles_dir`."""
        while True:
            ch = saved_box.get_first_child()
            if ch is None:
                break
            saved_box.remove(ch)

        saved = controller.list_saved_profiles()
        if not saved:
            saved_box.append(Gtk.Label(label="No saved profiles found in profiles directory.", xalign=0.0))
        for item in saved:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            lbl = Gtk.Label(label=f"{item['name']} — {item['description']}", xalign=0.0)
            lbl.set_wrap(True)
            lbl.set_hexpand(True)
            btn_load = Gtk.Button(label="Load")
            path_str = item["path"]

            def _load(_b: Any, p: str = path_str) -> None:
                try:
                    controller.import_file(p)
                    if on_reload_all:
                        on_reload_all()
                    _notify(f"Loaded profile from {p} (preview diff or click Apply).")
                except Exception as exc:
                    _notify(f"Failed to load {p}: {exc}", error=True)

            btn_load.connect("clicked", _load)
            row.append(lbl)
            row.append(btn_load)
            saved_box.append(row)

    p_prof.box.append(saved_box)
    _rebuild_saved_profiles()

    p_prof.add_group("Import, Export (--redact-keys) & Dry-Run Diff Preview")
    prof_path_entry = Gtk.Entry()
    prof_path_entry.set_placeholder_text("/path/to/station.Ordnancefile")
    p_prof.box.append(prof_path_entry)

    redact_cb = Gtk.CheckButton(label="Redact sensitive keys / PSKs / passwords (--redact-keys)")
    redact_cb.set_active(True)
    p_prof.box.append(redact_cb)

    btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    btn_imp = Gtk.Button(label="Import File")
    btn_exp = Gtk.Button(label="Export File")
    btn_diff = Gtk.Button(label="Preview --dry-run Diff")
    btn_row.append(btn_imp)
    btn_row.append(btn_exp)
    btn_row.append(btn_diff)
    p_prof.box.append(btn_row)

    diff_view = Gtk.TextView(editable=False, monospace=True)
    diff_view.set_size_request(-1, 220)
    p_prof.box.append(diff_view)

    def _on_imp_path(_b: Any) -> None:
        src = prof_path_entry.get_text().strip()
        if not src:
            _notify("Enter a source Ordnancefile path to import.", error=True)
            return
        try:
            controller.import_file(src)
            if on_reload_all:
                on_reload_all()
            diff_view.get_buffer().set_text(controller.preview_diff_text())
            _notify(f"Imported {src} and generated dry-run diff.")
        except Exception as exc:
            _notify(f"Import failed: {exc}", error=True)

    def _on_exp_path(_b: Any) -> None:
        dst = prof_path_entry.get_text().strip()
        if not dst:
            _notify("Enter a destination Ordnancefile path to export.", error=True)
            return
        try:
            out = controller.export_to_file(dst, redact_keys=bool(redact_cb.get_active()))
            _notify(f"Exported Ordnancefile to {out} (redact_keys={bool(redact_cb.get_active())}).")
        except Exception as exc:
            _notify(f"Export failed: {exc}", error=True)

    def _on_preview_diff(_b: Any) -> None:
        try:
            diff_view.get_buffer().set_text(controller.preview_diff_text())
            _notify("Generated --dry-run unified diff preview.")
        except Exception as exc:
            _notify(str(exc), error=True)

    btn_imp.connect("clicked", _on_imp_path)
    btn_exp.connect("clicked", _on_exp_path)
    btn_diff.connect("clicked", _on_preview_diff)

    refreshers.extend(p_prof.refreshers)
    stack.add_titled(p_prof.scroller, "profiles", "Profiles")

    return refreshers
