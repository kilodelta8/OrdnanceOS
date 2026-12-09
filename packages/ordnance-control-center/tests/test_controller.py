#==========================================
# @author: John S. Durham
# @date: 2026-12-09
# @file: test_controller.py
# @description: Headless unit and integration test suite validating the 7-tab OrdnanceOS Control Center controller, branding, EMCON transitions, OrdnanceBus adapter, guarded panic dry-run, offline packs, and proprietary themes.
# @andMore: Package ordnance-control-center (repo kilodelta8/OrdnanceOS); runs completely offline in isolated temp roots without requiring GTK4 display or root privileges; GPLv3.
#==========================================
"""Headless unit and integration tests for v1.4 7-tab OrdnanceOS Control Center.

@brief Verifies Control Center invariants without requiring an X11/Wayland display:
       - Olive drab (#556B2F) vector/PNG branding assets and hicolor icons
       - Exact ordering of the 7 Control Center tabs (`TAB_SPECS`)
       - Maidenhead grid locator math and GPS-to-grid synchronization
       - EMCON pill transitions (`NORMAL`, `RX-ONLY`, `BLACKOUT`), USB serial pinning,
         Meshtastic QR payload generation, and non-destructive `--dry-run` diffs
       - Tiered offline pack USB import, SHA-256 verification, and `kiwix-serve` LAN binding
       - Schema `ValidationError` enforcement and `--check` CLI mode
       - Live OrdnanceBus Ticker formatting, Red-Light Night Vision auto-activation on
         `BLACKOUT`, loopback Kiwix doctrine launcher, and two-step guarded panic `--dry-run`
       - All 3 proprietary low-glare desktop themes (`Red-Shift`, `Woodland`, `Slate`)
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from ordnance_cli.schema import ValidationError
from ordnance_control_center.app import main as cc_main
from ordnance_control_center.branding import (
    ASSET_ICON,
    ASSET_LOGO,
    ASSET_LOGO_PNG,
    THEME_OLIVE,
    resolve_branding_asset,
)
from ordnance_control_center.controller import ControlCenterController
from ordnance_control_center.diagnostics import latlon_to_maidenhead
from ordnance_control_center.pages import TAB_SPECS


class TestControlCenterV14(unittest.TestCase):
    """End-to-end headless unittest suite for `ordnance-control-center`."""

    def test_olive_drab_vector_branding_assets_and_hicolor_icons(self) -> None:
        """Verify olive drab primary color, local SVG/PNG branding files, and hicolor icon sizes."""
        self.assertEqual(THEME_OLIVE["olive_drab"], "#556B2F")
        for asset in (ASSET_LOGO, ASSET_ICON, ASSET_LOGO_PNG):
            resolved = resolve_branding_asset(asset)
            self.assertIsNotNone(resolved, f"Missing branding asset: {asset}")
            self.assertTrue(resolved.is_file())
        brand_root = resolve_branding_asset(ASSET_LOGO).parent
        for sz in (16, 32, 48, 64, 128, 256):
            icon_png = brand_root / f"icons/hicolor/{sz}x{sz}/apps/ordnance-os.png"
            self.assertTrue(icon_png.is_file(), f"Missing hicolor icon: {icon_png}")
        self.assertTrue((brand_root / "icons/hicolor/scalable/apps/ordnance-os.svg").is_file())

    def test_seven_tabs_defined_in_exact_order(self) -> None:
        """Verify `TAB_SPECS` declares all 7 Control Center tabs in canonical v1.4 order."""
        titles = [title for _, title in TAB_SPECS]
        self.assertEqual(
            titles,
            [
                "Dashboard",
                "Identity",
                "Radio & Audio",
                "Mesh & TAK",
                "GPS & Time",
                "Offline Data",
                "Profiles",
            ],
        )

    def test_maidenhead_grid_calculator_and_gps_sync(self) -> None:
        """Verify WGS84-to-Maidenhead conversion accuracy and controller GPS grid sync."""
        # W1AW Newington, CT (~41.714775, -72.727260 -> FN31pr)
        self.assertEqual(latlon_to_maidenhead(41.714775, -72.727260), "FN31pr")
        # Dayton, OH (~39.7589, -84.1916 -> EM79vs)
        grid_dayton = latlon_to_maidenhead(39.7589, -84.1916)
        self.assertTrue(grid_dayton.startswith("EM79"))

        with tempfile.TemporaryDirectory() as tmp:
            ctrl = ControlCenterController(root=Path(tmp) / "r", user_home=Path(tmp) / "h")
            ok, msg = ctrl.sync_grid_from_gps({"grid_square": "FN31pr"})
            self.assertTrue(ok)
            self.assertIn("FN31pr", msg)
            self.assertEqual(ctrl.get_value("identity.grid_square"), "FN31pr")

    def test_emcon_pill_transitions_usb_binder_qr_and_diff_preview(self) -> None:
        """Verify EMCON pill mapping, USB role binding, QR generation, dry-run diffs, and apply."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "root"
            home = Path(tmp) / "home"
            ctrl = ControlCenterController(root=root, user_home=home)

            # EMCON pill mapping NORMAL / RX-ONLY / BLACKOUT
            self.assertEqual(ctrl.emcon_pill_label(), "NORMAL")
            ctrl.set_emcon_by_pill("RX-ONLY")
            self.assertEqual(ctrl.get_value("emcon.mode"), "receive-only")
            self.assertEqual(ctrl.emcon_pill_label(), "RX-ONLY")
            ctrl.set_emcon_by_pill("BLACKOUT")
            self.assertEqual(ctrl.get_value("emcon.mode"), "silent")
            self.assertEqual(ctrl.emcon_pill_label(), "BLACKOUT")
            ctrl.set_emcon_by_pill("NORMAL")

            # Identity DMR ID + Team Name + Visual USB Serial Mapper bindings
            ctrl.set_value("identity.callsign", "k8ord")
            ctrl.set_value("identity.team_name", "Bravo")
            ctrl.set_value("identity.dmr_id", 3139042)
            ctrl.bind_usb_device("rig", "IC705-SER1")
            ctrl.bind_usb_device("keyer", "PICO-CW-SER2")
            ctrl.bind_usb_device("mesh", "RAK4631-SER3")

            # Meshtastic QR payload generation
            qr = ctrl.generate_meshtastic_qr()
            self.assertTrue(qr["uri"].startswith("https://meshtastic.org/e/#"))
            self.assertTrue(len(qr["qr_text"]) > 10)

            # Dry-run unified diff preview
            diff_text = ctrl.preview_diff_text()
            self.assertIn("IC705-SER1", diff_text)
            self.assertIn("PICO-CW-SER2", diff_text)
            self.assertIn("refclock SHM 0 refid GPS", diff_text)
            self.assertFalse((root / "etc/ordnance/Ordnancefile").exists())

            # Apply and verify persisted files
            applied = ctrl.apply(no_restart=True, use_pkexec_if_needed=False)
            self.assertFalse(applied.dry_run)
            self.assertIn("IC705-SER1", (root / "etc/udev/rules.d/98-ordnance-local.rules").read_text())
            self.assertIn("refclock SHM 0", (root / "etc/chrony/conf.d/ordnance-gps.conf").read_text())

            # Saved profile switcher detects repo profiles
            saved = ctrl.list_saved_profiles()
            self.assertGreaterEqual(len(saved), 4)

    def test_packs_management_and_usb_import_via_controller(self) -> None:
        """Verify offline USB ZIM import, SHA-256 verification, and kiwix-serve LAN propagation."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "root"
            home = Path(tmp) / "home"
            usb = Path(tmp) / "usb"
            usb.mkdir()
            zim = usb / "wikipedia_en_medicine_maxi.zim"
            zim.write_bytes(b"ZIM\x04wikimed-test-data")

            ctrl = ControlCenterController(root=root, user_home=home)
            ctrl.set_pack_required("wikimed-en", True)
            ctrl.set_value("offline.serve_kiwix_on_lan", True)

            imported = ctrl.import_packs_from_usb(usb)
            self.assertEqual(imported[0].pack_id, "wikimed-en")

            ver = ctrl.verify_installed_packs()
            self.assertTrue(len(ver) == 1 and ver[0].ok)

            applied = ctrl.apply(no_restart=True, use_pkexec_if_needed=False)
            self.assertIn('KIWIX_BIND_ADDRESS="0.0.0.0"', (root / "etc/ordnance/kiwix-serve.env").read_text())
            self.assertFalse(any("wikimed-en" in w for w in applied.warnings))

    def test_validation_error_blocks_apply_and_check_flag(self) -> None:
        """Verify invalid Maidenhead grids block apply and `--check` exits cleanly with code 0."""
        with tempfile.TemporaryDirectory() as tmp:
            ctrl = ControlCenterController(root=Path(tmp) / "r", user_home=Path(tmp) / "h")
            ctrl.set_value("identity.grid_square", "INVALID")
            with self.assertRaises(ValidationError):
                ctrl.apply(no_restart=True, use_pkexec_if_needed=False)

            rc = cc_main(["--check", "--root", str(Path(tmp) / "r2"), "--home", str(Path(tmp) / "h2")])
            self.assertEqual(rc, 0)

    def test_pillar5_bus_ticker_red_light_doctrine_and_guarded_panic(self) -> None:
        """Verify BLACKOUT red-light auto-enable, Live Bus Ticker, Kiwix launcher, and guarded panic dry-run."""
        with tempfile.TemporaryDirectory() as tmp:
            ctrl = ControlCenterController(
                root=Path(tmp) / "r",
                user_home=Path(tmp) / "h",
                ipc_dir=Path(tmp) / "ipc",
            )
            # SILENT / BLACKOUT automatically enables red-light night vision
            ctrl.set_emcon_by_pill("BLACKOUT")
            self.assertTrue(ctrl.get_value("emcon.night_vision"))

            # Live Bus Ticker formats rf.decoded & mesh.rx
            ctrl.bus.ingest_event(
                "ordnance.rf.decoded",
                {
                    "v": 1,
                    "ts": 1796672760,
                    "src": "kilocw",
                    "topic": "ordnance.rf.decoded",
                    "data": {"mode": "CW", "freq_hz": 7030000, "callsign": "W1AW", "grid": "FN31", "text": "CQ"},
                },
            )
            ctrl.bus.ingest_event(
                "ordnance.mesh.rx",
                {
                    "v": 1,
                    "ts": 1796672761,
                    "src": "ordnancemesh",
                    "topic": "ordnance.mesh.rx",
                    "data": {"transport": "meshtastic", "from_id": "!a1b2c3d4", "text": "RELAY CHECK GOOD"},
                },
            )
            lines = ctrl.bus.recent_ticker_lines()
            self.assertEqual(len(lines), 2)
            self.assertIn("RELAY CHECK GOOD", lines[0])
            self.assertIn("W1AW", lines[1])

            # Doctrine launcher dry-run points at 127.0.0.1:8088
            ok_doc, msg_doc = ctrl.bus.launch_doctrine(dry_run=True)
            self.assertTrue(ok_doc)
            self.assertIn("http://127.0.0.1:8088", msg_doc)

            # Two-step guarded panic rejects unarmed or wrong confirmation phrase
            with self.assertRaises(PermissionError):
                ctrl.bus.execute_panic(confirmation_phrase="ERASE", dry_run=True)
            ctrl.bus.arm_panic(True)
            with self.assertRaises(ValueError):
                ctrl.bus.execute_panic(confirmation_phrase="WRONG", dry_run=True)

            # Valid armed + 'ERASE' executes ordnance-panic.sh --dry-run cleanly
            res = ctrl.bus.execute_panic(confirmation_phrase="ERASE", dry_run=True)
            self.assertTrue(res["ok"])
            self.assertTrue(res["dry_run"])
            self.assertIn("cryptsetup luksErase --batch-mode", res["stderr"])

    def test_proprietary_low_glare_theme_profiles(self) -> None:
        """Verify all 3 proprietary low-glare desktop themes apply and persist GTK4/LXDE-pi assets."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "r"
            home = Path(tmp) / "h"
            ctrl = ControlCenterController(root=root, user_home=home)

            themes = {t["id"]: t for t in ctrl.list_themes()}
            self.assertEqual(
                set(themes.keys()),
                {"ordnance-redshift-emcomm", "ordnance-woodland-ranger", "ordnance-slate-signal"},
            )

            for tid in ("ordnance-redshift-emcomm", "ordnance-slate-signal", "ordnance-woodland-ranger"):
                res = ctrl.apply_theme(tid)
                self.assertTrue(res["ok"])
                self.assertEqual(ctrl.get_active_theme(), tid)
                self.assertTrue((home / ".config/gtk-4.0/ordnance-theme.css").is_file())
                self.assertTrue((home / ".config/pcmanfm/LXDE-pi/desktop-items-0.conf").is_file())


if __name__ == "__main__":
    unittest.main()
