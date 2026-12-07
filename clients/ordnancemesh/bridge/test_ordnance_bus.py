"""Unit tests for OrdnanceMesh OrdnanceBus Python client."""

from __future__ import annotations

import unittest

from ordnance_bus import (
    MeshPacket,
    OrdnanceMeshBusClient,
    build_cw_spot_cot,
    maidenhead_to_latlon,
    make_envelope,
)


class TestOrdnanceMeshBusClient(unittest.TestCase):
    def test_rf_decoded_forwards_to_mesh_and_cot_until_emcon_locks(self) -> None:
        mesh_sent: list[str] = []
        cot_sent: list[str] = []
        emcon_events: list[tuple[str, bool]] = []

        client = OrdnanceMeshBusClient(
            on_forward_mesh=mesh_sent.append,
            on_forward_cot=cot_sent.append,
            on_emcon_change=lambda lvl, locked: emcon_events.append((lvl, locked)),
        )

        rf_env = make_envelope(
            "kilocw",
            "ordnance.rf.decoded",
            {
                "mode": "CW",
                "freq_hz": 7030000,
                "wpm": 18,
                "callsign": "W1AW",
                "grid": "FN31",
                "text": "CQ POTA DE W1AW K",
                "snr_db": 12.4,
            },
        )
        client.handle_bus_event("ordnance.rf.decoded", rf_env)
        self.assertEqual(len(mesh_sent), 1)
        self.assertIn("W1AW", mesh_sent[0])
        self.assertEqual(len(cot_sent), 1)
        self.assertIn('callsign="W1AW"', cot_sent[0])

        # Engage EMCON RX_ONLY -> must halt all subsequent LoRa TX and CoT beacons
        emcon_env = make_envelope(
            "ordnanced",
            "ordnance.sys.emcon",
            {"level": "RX_ONLY", "rfkill_active": True, "tx_lock": True, "reason": "field"},
        )
        client.handle_bus_event("ordnance.sys.emcon", emcon_env)
        self.assertTrue(client.tx_locked)
        self.assertEqual(emcon_events[-1], ("RX_ONLY", True))

        client.handle_bus_event("ordnance.rf.decoded", rf_env)
        self.assertEqual(len(mesh_sent), 1)
        self.assertEqual(len(cot_sent), 1)

        pkt = MeshPacket(
            transport="meshtastic",
            channel=0,
            from_id="!a1b2c3d4",
            to_id="^all",
            cot_uid="KD8UFZ-NODE1",
            lat=39.8367,
            lon=-84.4113,
            text="RELAY CHECK GOOD",
        )
        self.assertFalse(client.publish_mesh_tx(pkt))

    def test_maidenhead_and_cot_xml(self) -> None:
        coords = maidenhead_to_latlon("EM79")
        self.assertIsNotNone(coords)
        xml = build_cw_spot_cot({"mode": "CW", "freq_hz": 7030000, "callsign": "KD8UFZ", "grid": "EM79", "text": "TEST"})
        self.assertIn("<event ", xml)
        self.assertIn('callsign="KD8UFZ"', xml)


if __name__ == "__main__":
    unittest.main()
