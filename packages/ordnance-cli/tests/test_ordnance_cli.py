#==========================================
# @author: John S. Durham
# @date: 2026-12-09
# @file: test_ordnance_cli.py
# @description: Unit and integration test suite for ordnance-cli (schema validation, propagation, EMCON, dry-run, and export).
# @andMore: OrdnanceOS (packages/ordnance-cli/tests/test_ordnance_cli.py); runs fully offline inside isolated TemporaryDirectory roots using stdlib unittest with zero host mutation; GPL-3.0-or-later.
#==========================================

"""
@brief Unit and integration tests for `ordnance-cli` (`ordnance-apply` & `ordnance-export`).
@note Exercises schema validation, identity normalization, strict unknown-key rejection,
      secret redaction, `--dry-run` zero-mutation guarantees, full subsystem propagation
      idempotency, EMCON `silent` TX-inhibition + localhost Kiwix clamping, and
      live-state export round-tripping.
@warning All tests isolate filesystem side effects inside `tempfile.TemporaryDirectory()`
         using `--root`, `--home`, and `--no-restart` so they are safe on any host.
"""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from ordnance_cli.cli import main_apply, main_export
from ordnance_cli.engine import apply_profile, export_live_profile
from ordnance_cli.schema import (
    DEFAULT_PROFILE,
    ValidationError,
    load_ordnancefile_text,
    redact_profile,
    validate_profile,
)
from ordnance_cli.serializer import dumps_ordnancefile


# @brief Complete valid Ordnancefile v1 fixture exercising all 9 schema sections and secret paths.
SAMPLE_TOML = """
[meta]
schema_version = 1
profile_name = "alpha-portable"
description = "Field portable HF + Meshtastic + TAK station"
author = "KD8ABC"
target_spin = "mate"

[identity]
callsign = "kd8abc"
operator_name = "Alex Rivera"
team_name = "Alpha Comms"
dmr_id = 3139042
grid_square = "em79vw"
qth = "Dayton, OH"
ssid = 7
itu_zone = 8
cq_zone = 4
winlink_password = "super-secret-winlink"

[emcon]
mode = "normal"
kill_wifi = false
kill_bluetooth = false
inhibit_rf_tx = false
power_profile = "balanced"
night_vision = true
night_vision_intensity = 0.65

[hardware.gps]
enabled = true
device = "/dev/ordnance-gps"
baud_rate = 9600
usb_serial = "UBLOX-001"
pps_device = "/dev/pps0"
listen_network = true

[hardware.radio]
enabled = true
rig_model_id = 3085
rig_device = "/dev/ordnance-rig"
rig_baud = 19200
rig_usb_serial = "IC705-9942"
keyer_device = "/dev/ordnance-keyer"
keyer_usb_serial = "PICO-CW-01"
keyer_wpm = 22
audio_input = "plughw:CARD=IC705,DEV=0"
audio_output = "plughw:CARD=IC705,DEV=0"
ptt_method = "cat"
rigctld_port = 4532
aprs_enabled = true
aprs_frequency_mhz = 144.39
aprs_beacon_comment = "OrdnanceOS Portable"

[mesh.meshtastic]
enabled = true
device = "/dev/ordnance-mesh"
usb_serial = "RAK4631-A1"
region = "US"
modem_preset = "LONG_FAST"
role = "CLIENT"
channel_name = "OrdnanceTac"
channel_psk = "base64:TOPSECRETPSK=="
hop_limit = 4
meshcore_enabled = true
meshcore_device = "/dev/ordnance-meshcore"
meshcore_channel_key = "meshcore-secret-key"
bridge_enabled = true

[mesh.reticulum]
enabled = true
enable_transport = true
share_instance = true
rnode_device = "/dev/ordnance-mesh"
rnode_frequency_hz = 906875000
rnode_bandwidth_hz = 250000
rnode_txpower_dbm = 17
rnode_spreading_factor = 8
rnode_coding_rate = 5
tcp_interfaces = ["10.88.0.1:4242"]
identity_key = "rns-private-identity-hex"

[tak]
enabled = true
server_mode = "local"
host = "10.88.0.1"
cot_port = 8087
tls_port = 8089
webui_port = 8081
callsign_prefix = "ALPHA"
team_color = "Cyan"
role = "RTO"
cot_bridge_enabled = true
api_token = "tak-api-token-123"
enrollment_password = "tak-enroll-password"
ca_passphrase = "tak-ca-passphrase"

[offline]
kiwix_enabled = true
kiwix_port = 8088
serve_kiwix_on_lan = true
required_packs = ["tier0-core", "wikimed-en", "osm-us-regional-pmtiles"]
zim_dir = "/var/lib/ordnance/offline/zim"
zim_files = ["wikipedia_en_medicine.zim", "wikivoyage_en.zim"]
osm_tiles_dir = "/var/lib/ordnance/offline/maps"
osm_format = "pmtiles"
maps_port = 8090
tier2_archive_dir = "/mnt/ordnance-archive"
eas_monitor_enabled = true
eas_frequency_mhz = 162.475
hf_schedules_path = "/var/lib/ordnance/offline/hf-schedules.json"
"""


class TestSchemaValidation(unittest.TestCase):
    """
    @brief Unit tests covering Ordnancefile v1 schema parsing, normalization, and redaction.
    """

    def test_valid_full_profile_normalizes_identity(self) -> None:
        """
        @brief Verify full profile parsing normalizes callsign case and Maidenhead grid casing.
        @return `None`.
        """
        profile = load_ordnancefile_text(SAMPLE_TOML)
        self.assertEqual(profile["identity"]["callsign"], "KD8ABC")
        self.assertEqual(profile["identity"]["grid_square"], "EM79vw")
        self.assertEqual(profile["hardware"]["radio"]["rig_model_id"], 3085)
        self.assertEqual(profile["mesh"]["meshtastic"]["hop_limit"], 4)

    def test_invalid_schema_version_and_grid_and_callsign(self) -> None:
        """
        @brief Verify invalid schema version, spin, callsign, grid, and SSID all report structured errors.
        @return `None`.
        """
        bad = """
[meta]
schema_version = 2
profile_name = ""
target_spin = "windows"

[identity]
callsign = "!!!"
grid_square = "ZZ99"
ssid = 99
"""
        with self.assertRaises(ValidationError) as ctx:
            load_ordnancefile_text(bad)
        paths = {issue.path for issue in ctx.exception.issues}
        self.assertIn("meta.schema_version", paths)
        self.assertIn("meta.profile_name", paths)
        self.assertIn("meta.target_spin", paths)
        self.assertIn("identity.callsign", paths)
        self.assertIn("identity.grid_square", paths)
        self.assertIn("identity.ssid", paths)

    def test_unknown_key_rejected(self) -> None:
        """
        @brief Verify strict unknown-key checking rejects unrecognized TOML fields.
        @return `None`.
        """
        bad = """
[meta]
schema_version = 1
profile_name = "test"
bogus_key = true

[identity]
callsign = "W1AW"
grid_square = "FN31pr"
"""
        with self.assertRaises(ValidationError) as ctx:
            load_ordnancefile_text(bad)
        self.assertTrue(any(i.path == "meta.bogus_key" for i in ctx.exception.issues))

    def test_redact_keys_masks_all_secrets(self) -> None:
        """
        @brief Verify `redact_profile` replaces every `SECRET_PATHS` credential while preserving non-secrets.
        @return `None`.
        """
        profile = load_ordnancefile_text(SAMPLE_TOML)
        redacted = redact_profile(profile)
        self.assertEqual(redacted["identity"]["winlink_password"], "REDACTED")
        self.assertEqual(redacted["mesh"]["meshtastic"]["channel_psk"], "REDACTED")
        self.assertEqual(redacted["mesh"]["meshtastic"]["meshcore_channel_key"], "REDACTED")
        self.assertEqual(redacted["mesh"]["reticulum"]["identity_key"], "REDACTED")
        self.assertEqual(redacted["tak"]["api_token"], "REDACTED")
        self.assertEqual(redacted["tak"]["enrollment_password"], "REDACTED")
        self.assertEqual(redacted["tak"]["ca_passphrase"], "REDACTED")
        # @note Non-secret identity and channel names must remain completely untouched.
        self.assertEqual(redacted["identity"]["callsign"], "KD8ABC")
        self.assertEqual(redacted["mesh"]["meshtastic"]["channel_name"], "OrdnanceTac")


class TestApplyAndExport(unittest.TestCase):
    """
    @brief Integration tests for `ordnance-apply` propagation, EMCON enforcement, and `ordnance-export`.
    """

    def test_dry_run_makes_no_changes_to_disk(self) -> None:
        """
        @brief Verify `--dry-run --json` returns a valid plan without creating `--root` or `--home`.
        @return `None`.
        """
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "root"
            home = Path(tmp) / "home"
            profile_file = Path(tmp) / "field.Ordnancefile"
            profile_file.write_text(SAMPLE_TOML, encoding="utf-8")

            stdout = StringIO()
            with patch("sys.stdout", stdout):
                rc = main_apply(
                    [
                        "--dry-run",
                        "--no-restart",
                        "--root",
                        str(root),
                        "--home",
                        str(home),
                        "--json",
                        str(profile_file),
                    ]
                )
            self.assertEqual(rc, 0)
            payload = json.loads(stdout.getvalue())
            self.assertTrue(payload["ok"])
            self.assertTrue(payload["dry_run"])
            self.assertFalse(root.exists())
            self.assertFalse(home.exists())

    def test_apply_propagates_all_subsystems_and_is_idempotent(self) -> None:
        """
        @brief Verify full apply writes every subsystem config and a second apply reports all `unchanged`.
        @return `None`.
        """
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "root"
            home = Path(tmp) / "home"
            profile = load_ordnancefile_text(SAMPLE_TOML)

            res1 = apply_profile(profile, root=root, user_home=home, no_restart=True)
            self.assertTrue(any(c.action == "create" for c in res1.changes))

            # @brief Verify generated files across all subsystems (udev, gpsd, chrony, radio, mesh, TAK, offline, EMCON).
            self.assertIn("UBLOX-001", (root / "etc/udev/rules.d/98-ordnance-local.rules").read_text())
            self.assertIn("IC705-9942", (root / "etc/udev/rules.d/98-ordnance-local.rules").read_text())
            self.assertIn("/dev/ordnance-gps", (root / "etc/default/gpsd").read_text())
            self.assertIn("refclock PPS /dev/pps0", (root / "etc/chrony/conf.d/ordnance-gps.conf").read_text())
            self.assertTrue(any(c.diff for c in res1.changes if c.action == "create"))
            self.assertIn("<MYCALL>KD8ABC</MYCALL>", (home / ".fldigi/ordnance-profile.xml").read_text())
            self.assertIn("MYCALL KD8ABC-7", (root / "etc/ordnance/direwolf.conf").read_text())
            self.assertIn("wpm = 22", (home / ".config/kilocw/config.toml").read_text())
            self.assertIn("RIG_MODEL=3085", (root / "etc/default/ordnance-rigctld").read_text())
            self.assertIn("OrdnanceTac", (root / "etc/ordnance/meshtastic.yaml").read_text())
            self.assertIn("RNodeInterface", (home / ".reticulum/config").read_text())
            self.assertIn("OTS_CALLSIGN_PREFIX: \"ALPHA\"", (root / "etc/ordnance/opentakserver.yml").read_text())
            self.assertIn("KIWIX_PORT=8088", (root / "etc/ordnance/kiwix-serve.env").read_text())
            self.assertIn('KIWIX_BIND_ADDRESS="0.0.0.0"', (root / "etc/ordnance/kiwix-serve.env").read_text())
            self.assertIn('REQUIRED_PACKS="tier0-core wikimed-en osm-us-regional-pmtiles"', (root / "etc/ordnance/offline.conf").read_text())
            self.assertTrue(any("missing required pack" in w for w in res1.warnings))
            self.assertEqual((root / "var/lib/ordnance/emcon.state").read_text().strip(), "normal")
            self.assertEqual((root / "var/lib/ordnance/nightvision.state").read_text().strip(), "on")

            # @note Second apply with identical profile must be 100% idempotent (`unchanged`).
            res2 = apply_profile(profile, root=root, user_home=home, no_restart=True)
            self.assertTrue(all(c.action == "unchanged" for c in res2.changes))

    def test_emcon_silent_inhibits_tx_configs(self) -> None:
        """
        @brief Verify `emcon.mode == "silent"` inhibits Meshtastic TX, APRS beaconing, OTS, and Kiwix LAN bind.
        @return `None`.
        """
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "root"
            home = Path(tmp) / "home"
            profile = load_ordnancefile_text(SAMPLE_TOML)
            profile["emcon"]["mode"] = "silent"
            profile["emcon"]["inhibit_rf_tx"] = True

            apply_profile(profile, root=root, user_home=home, no_restart=True)
            self.assertIn("tx_enabled: false", (root / "etc/ordnance/meshtastic.yaml").read_text())
            self.assertIn("APRS beaconing disabled (EMCON active)", (root / "etc/ordnance/direwolf.conf").read_text())
            self.assertIn("OTS_ENABLED: false", (root / "etc/ordnance/opentakserver.yml").read_text())
            # @note EMCON silent forces kiwix-serve onto localhost even if serve_kiwix_on_lan=true.
            self.assertIn('KIWIX_BIND_ADDRESS="127.0.0.1"', (root / "etc/ordnance/kiwix-serve.env").read_text())

    def test_export_round_trip_and_redact_keys(self) -> None:
        """
        @brief Verify `ordnance-export --redact-keys` overlays live EMCON toggles, masks secrets, and round-trips cleanly.
        @return `None`.
        """
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "root"
            home = Path(tmp) / "home"
            profile = load_ordnancefile_text(SAMPLE_TOML)
            apply_profile(profile, root=root, user_home=home, no_restart=True)

            # @note Simulate live EMCON toggle written outside ordnance-apply.
            (root / "var/lib/ordnance/emcon.state").write_text("silent\n", encoding="utf-8")

            stdout = StringIO()
            with patch("sys.stdout", stdout):
                rc = main_export(["--redact-keys", "--root", str(root), "--home", str(home)])
            self.assertEqual(rc, 0)
            exported_toml = stdout.getvalue()
            self.assertNotIn("TOPSECRETPSK", exported_toml)
            self.assertNotIn("super-secret-winlink", exported_toml)
            self.assertIn("REDACTED", exported_toml)

            # @brief Re-parse exported TOML and confirm live EMCON overlay + schema validity.
            reparsed = load_ordnancefile_text(exported_toml)
            self.assertEqual(reparsed["identity"]["callsign"], "KD8ABC")
            self.assertEqual(reparsed["emcon"]["mode"], "silent")
            self.assertTrue(reparsed["emcon"]["kill_wifi"])

            # @brief Verify dumps_ordnancefile round-trips DEFAULT_PROFILE cleanly.
            reserialized = load_ordnancefile_text(dumps_ordnancefile(validate_profile(DEFAULT_PROFILE)))
            self.assertEqual(reserialized["identity"]["callsign"], "N0CALL")


if __name__ == "__main__":
    unittest.main()
