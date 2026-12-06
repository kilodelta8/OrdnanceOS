"""Propagators for Meshtastic, MeshCore / OrdnanceMesh bridge, and Reticulum (RNS)."""

from __future__ import annotations

import json
from typing import Any

from .base import ApplyContext


def _build_meshtastic_yaml(ident: dict[str, Any], mt: dict[str, Any], emcon: dict[str, Any]) -> str:
    tx_enabled = (
        mt["enabled"]
        and emcon["mode"] == "normal"
        and not emcon["inhibit_rf_tx"]
    )
    lines = [
        "# Managed by OrdnanceOS (ordnance-apply)",
        f"owner: {json.dumps(ident['operator_name'])}",
        f"owner_short: {json.dumps(ident['callsign'][:4])}",
        "serial:",
        f"  device: {json.dumps(mt['device'])}",
        "lora:",
        f"  region: {mt['region']}",
        f"  modem_preset: {mt['modem_preset']}",
        f"  hop_limit: {mt['hop_limit']}",
        f"  tx_enabled: {'true' if tx_enabled else 'false'}",
        "device:",
        f"  role: {mt['role']}",
        "channels:",
        "  - index: 0",
        "    role: PRIMARY",
        "    settings:",
        f"      name: {json.dumps(mt['channel_name'])}",
        f"      psk: {json.dumps(mt['channel_psk'])}",
        "",
    ]
    return "\n".join(lines)


def _build_mesh_bridge_toml(mt: dict[str, Any], emcon: dict[str, Any]) -> str:
    active = mt["bridge_enabled"] and emcon["mode"] == "normal" and not emcon["inhibit_rf_tx"]
    return "\n".join(
        [
            "# Managed by OrdnanceOS (ordnance-apply)",
            "[bridge]",
            f"enabled = {'true' if active else 'false'}",
            "",
            "[meshtastic]",
            f"enabled = {'true' if mt['enabled'] else 'false'}",
            f"device = {json.dumps(mt['device'])}",
            f"channel_name = {json.dumps(mt['channel_name'])}",
            "",
            "[meshcore]",
            f"enabled = {'true' if mt['meshcore_enabled'] else 'false'}",
            f"device = {json.dumps(mt['meshcore_device'])}",
            f"channel_key = {json.dumps(mt['meshcore_channel_key'])}",
            "",
        ]
    )


def _build_reticulum_config(rns: dict[str, Any], emcon: dict[str, Any]) -> str:
    tx_allowed = rns["enabled"] and emcon["mode"] == "normal" and not emcon["inhibit_rf_tx"]
    lines = [
        "# Managed by OrdnanceOS (ordnance-apply)",
        "[reticulum]",
        f"  enable_transport = {'Yes' if rns['enable_transport'] else 'No'}",
        f"  share_instance = {'Yes' if rns['share_instance'] else 'No'}",
        "  shared_instance_port = 37428",
        "  instance_control_port = 37429",
        "",
        "[logging]",
        "  loglevel = 4",
        "",
        "[interfaces]",
        "",
        "  [[Default Interface]]",
        "    type = AutoInterface",
        f"    enabled = {'Yes' if tx_allowed else 'No'}",
        "",
    ]
    if rns["rnode_device"]:
        lines.extend(
            [
                "  [[Ordnance RNode LoRa]]",
                "    type = RNodeInterface",
                f"    enabled = {'Yes' if tx_allowed else 'No'}",
                f"    port = {rns['rnode_device']}",
                f"    frequency = {rns['rnode_frequency_hz']}",
                f"    bandwidth = {rns['rnode_bandwidth_hz']}",
                f"    txpower = {rns['rnode_txpower_dbm']}",
                f"    spreadingfactor = {rns['rnode_spreading_factor']}",
                f"    codingrate = {rns['rnode_coding_rate']}",
                "",
            ]
        )
    for idx, endpoint in enumerate(rns["tcp_interfaces"], start=1):
        host, _, port = endpoint.partition(":")
        port = port or "4242"
        lines.extend(
            [
                f"  [[TCP Peer {idx}]]",
                "    type = TCPClientInterface",
                f"    enabled = {'Yes' if tx_allowed else 'No'}",
                f"    target_host = {host}",
                f"    target_port = {port}",
                "",
            ]
        )
    return "\n".join(lines)


def propagate_mesh(profile: dict[str, Any], ctx: ApplyContext) -> None:
    ident = profile["identity"]
    mt = profile["mesh"]["meshtastic"]
    rns = profile["mesh"]["reticulum"]
    emcon = profile["emcon"]

    # 1. Meshtastic config (0600 due to channel_psk)
    mt_path = ctx.resolve_sys_path("/etc/ordnance/meshtastic.yaml")
    mt_action = ctx.write_text(
        mt_path, _build_meshtastic_yaml(ident, mt, emcon), subsystem="meshtastic", mode=0o600
    )
    if mt["enabled"] and emcon["mode"] == "normal" and mt_action in ("create", "update"):
        ctx.queue_service_restart("meshtasticd.service")

    # 2. OrdnanceMesh dual-radio bridge (Meshtastic <-> MeshCore)
    bridge_path = ctx.resolve_sys_path("/etc/ordnance/mesh-bridge.toml")
    br_action = ctx.write_text(
        bridge_path, _build_mesh_bridge_toml(mt, emcon), subsystem="mesh-bridge", mode=0o600
    )
    if mt["bridge_enabled"] and emcon["mode"] == "normal" and br_action in ("create", "update"):
        ctx.queue_service_restart("ordnance-mesh-bridge.service")

    # 3. Reticulum (RNS)
    rns_path = ctx.resolve_user_path(".reticulum/config")
    rns_action = ctx.write_text(
        rns_path, _build_reticulum_config(rns, emcon), subsystem="reticulum", mode=0o600
    )
    if rns["enabled"] and emcon["mode"] == "normal" and rns_action in ("create", "update"):
        ctx.queue_service_restart("rnsd.service")
