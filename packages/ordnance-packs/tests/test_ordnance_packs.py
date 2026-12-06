"""Unit and integration tests for ordnance-packs (Tier 0/1/2 offline data manager)."""

from __future__ import annotations

import json
import tempfile
import unittest
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from ordnance_packs.cli import main as packs_main
from ordnance_packs.manager import PackManager, compute_sha256


class TestOrdnancePacks(unittest.TestCase):
    def test_catalog_tiers_and_tier0_detection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "root"
            (root / "usr/share/ordnance/tier0").mkdir(parents=True)
            mgr = PackManager(root=root)

            all_packs = mgr.list_packs()
            tiers = {p["tier"] for p in all_packs}
            self.assertEqual(tiers, {0, 1, 2})

            tier0 = [p for p in all_packs if p["id"] == "tier0-core"][0]
            self.assertTrue(tier0["installed"])

    def test_usb_import_verify_corruption_detection_and_export_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "root"
            usb_in = Path(tmp) / "usb_in"
            usb_out = Path(tmp) / "usb_out"
            usb_in.mkdir()

            # Stage a Tier 1 ZIM and PMTiles map with valid .sha256 sidecars on USB
            zim_src = usb_in / "wikipedia_en_medicine_maxi.zim"
            zim_src.write_bytes(b"ZIM\x04dummy-wikimed-payload-for-test")
            zim_sha = compute_sha256(zim_src)
            Path(f"{zim_src}.sha256").write_text(f"{zim_sha}  {zim_src.name}\n", encoding="utf-8")

            map_src = usb_in / "ordnance-region.pmtiles"
            map_src.write_bytes(b"PMTiles\x03dummy-osm-vector-tiles")
            map_sha = compute_sha256(map_src)
            Path(f"{map_src}.sha256").write_text(f"{map_sha}  {map_src.name}\n", encoding="utf-8")

            mgr = PackManager(root=root)

            # Dry-run import should touch nothing on disk
            dry = mgr.import_from_usb(usb_in, dry_run=True)
            self.assertEqual(len(dry), 2)
            self.assertTrue(all(r.action == "dry-run" for r in dry))
            self.assertFalse(mgr.zim_dir.exists())

            # Real offline USB import
            imported = mgr.import_from_usb(usb_in)
            by_id = {r.pack_id: r for r in imported}
            self.assertIn("wikimed-en", by_id)
            self.assertIn("osm-us-regional-pmtiles", by_id)
            self.assertTrue((mgr.zim_dir / zim_src.name).is_file())
            self.assertTrue((mgr.maps_dir / map_src.name).is_file())

            # Verify integrity passes
            ver = mgr.verify_packs()
            self.assertEqual(len(ver), 2)
            self.assertTrue(all(v.ok for v in ver))

            # Export back out to a second USB drive with manifest + sidecars
            exported = mgr.export_to_usb(usb_out)
            self.assertEqual(len(exported), 2)
            self.assertTrue((usb_out / "ordnance-usb-manifest.toml").is_file())
            self.assertTrue((usb_out / f"{zim_src.name}.sha256").is_file())

            # Simulate bit-rot on disk -> verify must catch it!
            (mgr.zim_dir / zim_src.name).write_bytes(b"CORRUPTED")
            ver_after = {v.pack_id: v for v in mgr.verify_packs()}
            self.assertFalse(ver_after["wikimed-en"].ok)
            self.assertTrue(ver_after["osm-us-regional-pmtiles"].ok)

            # Remove pack cleanly
            mgr.remove_pack("wikimed-en")
            self.assertFalse((mgr.zim_dir / zim_src.name).exists())

    def test_usb_import_rejects_bad_checksum(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "root"
            usb = Path(tmp) / "usb"
            usb.mkdir()
            zim = usb / "appropedia_en_all_maxi.zim"
            zim.write_bytes(b"ZIM\x04payload")
            Path(f"{zim}.sha256").write_text("0" * 64 + "  appropedia_en_all_maxi.zim\n", encoding="utf-8")

            mgr = PackManager(root=root)
            with self.assertRaises(ValueError):
                mgr.import_from_usb(usb)

    def test_install_from_local_file_url_via_catalog_override(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "root"
            mirror = Path(tmp) / "mirror"
            mirror.mkdir()
            pack_file = mirror / "custom-guide.zim"
            pack_file.write_bytes(b"ZIM\x04custom-survival-guide")
            expected_sha = compute_sha256(pack_file)

            override = root / "etc/ordnance/packs-catalog.toml"
            override.parent.mkdir(parents=True)
            override.write_text(
                f"""
[[packs]]
id = "custom-guide"
name = "Custom Field Guide"
tier = 1
kind = "zim"
size_mb = 1
filename = "custom-guide.zim"
url = "{pack_file.as_uri()}"
sha256 = "{expected_sha}"
description = "Local test mirror pack"
""",
                encoding="utf-8",
            )

            stdout = StringIO()
            with patch("sys.stdout", stdout):
                rc = packs_main(["--root", str(root), "install", "--json", "custom-guide"])
            self.assertEqual(rc, 0)
            payload = json.loads(stdout.getvalue())
            self.assertEqual(payload[0]["action"], "installed")
            self.assertEqual(payload[0]["sha256"], expected_sha)

            # Verify via CLI
            ver_out = StringIO()
            with patch("sys.stdout", ver_out):
                rc_v = packs_main(["--root", str(root), "verify", "--json"])
            self.assertEqual(rc_v, 0)
            self.assertTrue(json.loads(ver_out.getvalue())["ok"])


if __name__ == "__main__":
    unittest.main()
