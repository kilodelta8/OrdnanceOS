#==========================================
# @author: John S. Durham
# @date: 2026-12-09
# @file: test_ordnance_bus.py
# @description: Unit test suite verifying OrdnanceMeshBusClient RF-to-mesh/CoT forwarding, EMCON RX_ONLY TX lock enforcement, Maidenhead locator conversion, and CoT XML generation without requiring a live ordnanced broker.
# @andMore: Part of clients/ordnancemesh/bridge (OrdnanceOS). Runs offline under Python unittest with zero pyzmq or network dependencies. GPLv3.
#==========================================
"""Unit tests for OrdnanceMesh OrdnanceBus Python client.

@brief Validates schema-v1 event dispatch, EMCON TX suppression invariants, and CoT XML formatting.
"""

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
    """Test suite verifying `OrdnanceMeshBusClient` EMCON gating and CoT serialization."""

    def test_rf_decoded_forwards_to_mesh_and_cot_until_emcon_locks(self) -> None:
        """Verify RF spot forwarding succeeds in NORMAL mode and halts immediately on EMCON RX_ONLY.

        @brief Exercises `handle_bus_event()` for `ordnance.rf.decoded` and `ordnance.sys.emcon`,
               and confirms `publish_mesh_tx()` returns False once `tx_locked` is engaged.
        """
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
        """Verify 4-character Maidenhead grid conversion and CoT 2.0 XML `<event>` output."""
        coords = maidenhead_to_latlon("EM79")
        self.assertIsNotNone(coords)
        xml = build_cw_spot_cot({"mode": "CW", "freq_hz": 7030000, "callsign": "KD8UFZ", "grid": "EM79", "text": "TEST"})
        self.assertIn("<event ", xml)
        self.assertIn('callsign="KD8UFZ"', xml)


if __name__ == "__main__":
    unittest.main()
