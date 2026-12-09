#==========================================
# @author: John S. Durham
# @date: 2026-12-09
# @file: mesh.py
# @description: Propagator for Meshtastic, MeshCore / OrdnanceMesh dual-radio bridge, and Reticulum (RNS).
# @andMore: OrdnanceOS (packages/ordnance-cli/ordnance_cli/propagators/mesh.py); enforces EMCON RF TX-inhibition across meshtastic.yaml, mesh-bridge.toml, and ~/.reticulum/config; writes all credential-bearing mesh files with mode 0600; GPL-3.0-or-later.
#==========================================

"""
@brief Propagators for Meshtastic, MeshCore / OrdnanceMesh bridge, and Reticulum (RNS).
@note Writes `/etc/ordnance/meshtastic.yaml`, `/etc/ordnance/mesh-bridge.toml`, and
      `~/.reticulum/config` using mode `0600` to protect channel PSKs, MeshCore keys,
      and network peering topology.
@warning EMCON TX-inhibition invariant: whenever `emcon.mode != "normal"` OR
         `emcon.inhibit_rf_tx` is `True`, Meshtastic `tx_enabled` is forced `false`,
         the dual-radio bridge is forced disabled, all Reticulum interfaces are set
         `enabled = No`, and no mesh systemd daemon restarts are queued.
"""

from __future__ import annotations

import json
from typing import Any

from .base import ApplyContext


def _build_meshtastic_yaml(ident: dict[str, Any], mt: dict[str, Any], emcon: dict[str, Any]) -> str:
    """
    @brief Render `/etc/ordnance/meshtastic.yaml` from identity, Meshtastic, and EMCON sections.
    @param ident Normalized `[identity]` table providing operator name and 4-char short callsign.
    @param mt Validated `[mesh.meshtastic]` table with LoRa PHY, role, and primary channel settings.
    @param emcon Validated `[emcon]` table controlling RF transmit inhibition.
    @return YAML configuration text for `meshtasticd`.
    @warning Sets `lora.tx_enabled: false` unless `mt["enabled"]`, `emcon["mode"] == "normal"`,
             and `not emcon["inhibit_rf_tx"]` are all simultaneously satisfied.
    """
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
    """
    @brief Render `/etc/ordnance/mesh-bridge.toml` for the Meshtastic <-> MeshCore bridge.
    @param mt Validated `[mesh.meshtastic]` table including MeshCore device and channel key.
    @param emcon Validated `[emcon]` table controlling whether bridging may transmit.
    @return TOML configuration string for `ordnance-mesh-bridge.service`.
    @warning Forces `[bridge] enabled = false` whenever EMCON mode is not `"normal"` or
             `emcon.inhibit_rf_tx` is enabled.
    """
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
    """
    @brief Render `~/.reticulum/config` (ConfigObj INI syntax) for Reticulum (`rnsd`).
    @param rns Validated `[mesh.reticulum]` table with transport, RNode LoRa PHY, and TCP peers.
    @param emcon Validated `[emcon]` table controlling interface transmit/announce activity.
    @return ConfigObj-formatted Reticulum configuration text.
    @note Configures `AutoInterface`, optional `RNodeInterface` (when `rnode_device` is non-empty),
          and one `TCPClientInterface` per entry in `rns["tcp_interfaces"]` (default port `4242`).
    @warning All interfaces emit `enabled = No` during EMCON silence or `inhibit_rf_tx`.
    """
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
    """
    @brief Atomically write Meshtastic, MeshCore bridge, and Reticulum configurations.
    @param profile Validated Ordnancefile v1 dictionary.
    @param ctx Shared `ApplyContext` handling atomic mode-0600 writes and service restarts.
    @return `None`.
    @note Queues restarts for `meshtasticd.service`, `ordnance-mesh-bridge.service`, and
          `rnsd.service` only when enabled, under `emcon.mode == "normal"`, and when the
          target configuration file was newly created or updated.
    """
    ident = profile["identity"]
    mt = profile["mesh"]["meshtastic"]
    rns = profile["mesh"]["reticulum"]
    emcon = profile["emcon"]

    # @brief 1. Meshtastic config (mode 0600 due to channel_psk).
    mt_path = ctx.resolve_sys_path("/etc/ordnance/meshtastic.yaml")
    mt_action = ctx.write_text(
        mt_path, _build_meshtastic_yaml(ident, mt, emcon), subsystem="meshtastic", mode=0o600
    )
    if mt["enabled"] and emcon["mode"] == "normal" and mt_action in ("create", "update"):
        ctx.queue_service_restart("meshtasticd.service")

    # @brief 2. OrdnanceMesh dual-radio bridge (Meshtastic <-> MeshCore, mode 0600).
    bridge_path = ctx.resolve_sys_path("/etc/ordnance/mesh-bridge.toml")
    br_action = ctx.write_text(
        bridge_path, _build_mesh_bridge_toml(mt, emcon), subsystem="mesh-bridge", mode=0o600
    )
    if mt["bridge_enabled"] and emcon["mode"] == "normal" and br_action in ("create", "update"):
        ctx.queue_service_restart("ordnance-mesh-bridge.service")

    # @brief 3. Reticulum (RNS) per-user config (mode 0600).
    rns_path = ctx.resolve_user_path(".reticulum/config")
    rns_action = ctx.write_text(
        rns_path, _build_reticulum_config(rns, emcon), subsystem="reticulum", mode=0o600
    )
    if rns["enabled"] and emcon["mode"] == "normal" and rns_action in ("create", "update"):
        ctx.queue_service_restart("rnsd.service")
