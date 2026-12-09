#==========================================
# @author: John S. Durham
# @date: 2026-12-09
# @file: tak.py
# @description: Propagator for OpenTAKServer and Cursor-on-Target (CoT) bridging configurations.
# @andMore: OrdnanceOS (packages/ordnance-cli/ordnance_cli/propagators/tak.py); writes mode-0600 opentakserver.yml and cot-bridge.toml containing API tokens/passphrases and disables both services under non-normal EMCON modes; GPL-3.0-or-later.
#==========================================

"""
@brief Propagator for OpenTAKServer and Cursor-on-Target (CoT) bridging.
@note Generates `/etc/ordnance/opentakserver.yml` and `/etc/ordnance/cot-bridge.toml`
      with mode `0600` because OpenTAKServer credentials (`api_token`,
      `enrollment_password`, `ca_passphrase`) are persisted in the YAML file.
@warning EMCON invariant: whenever `emcon.mode != "normal"`, both `OTS_ENABLED` and
         `[cot_bridge] enabled` are forced `false` and neither `opentakserver.service`
         nor `ordnance-cot-bridge.service` is restarted.
"""

from __future__ import annotations

import json
from typing import Any

from .base import ApplyContext


def _build_ots_yaml(ident: dict[str, Any], tak: dict[str, Any], emcon: dict[str, Any]) -> str:
    """
    @brief Render `/etc/ordnance/opentakserver.yml` from identity, TAK, and EMCON sections.
    @param ident Normalized `[identity]` table providing the operator's callsign.
    @param tak Validated `[tak]` table containing mode, host, ports, styling, and credentials.
    @param emcon Validated `[emcon]` table; disables `OTS_ENABLED` whenever `mode != "normal"`.
    @return YAML configuration string for `opentakserver.service`.
    """
    active = tak["enabled"] and emcon["mode"] == "normal"
    return "\n".join(
        [
            "# Managed by OrdnanceOS (ordnance-apply)",
            f"OTS_ENABLED: {'true' if active else 'false'}",
            f"OTS_SERVER_MODE: {json.dumps(tak['server_mode'])}",
            f"OTS_HOST: {json.dumps(tak['host'])}",
            f"OTS_COT_PORT: {tak['cot_port']}",
            f"OTS_SSL_COT_PORT: {tak['tls_port']}",
            f"OTS_WEBUI_PORT: {tak['webui_port']}",
            f"OTS_CALLSIGN_PREFIX: {json.dumps(tak['callsign_prefix'])}",
            f"OTS_OPERATOR_CALLSIGN: {json.dumps(ident['callsign'])}",
            f"OTS_TEAM_COLOR: {json.dumps(tak['team_color'])}",
            f"OTS_ROLE: {json.dumps(tak['role'])}",
            f"OTS_API_TOKEN: {json.dumps(tak['api_token'])}",
            f"OTS_ENROLLMENT_PASSWORD: {json.dumps(tak['enrollment_password'])}",
            f"OTS_CA_PASSPHRASE: {json.dumps(tak['ca_passphrase'])}",
            "",
        ]
    )


def _build_cot_bridge_toml(ident: dict[str, Any], tak: dict[str, Any], emcon: dict[str, Any]) -> str:
    """
    @brief Render `/etc/ordnance/cot-bridge.toml` for the OrdnanceOS RF/Mesh -> CoT bridge.
    @param ident Normalized `[identity]` table providing callsign and Maidenhead grid square.
    @param tak Validated `[tak]` table providing host, ports, callsign prefix, team color, and role.
    @param emcon Validated `[emcon]` table; forces bridging disabled unless `mode == "normal"`.
    @return TOML configuration text for `ordnance-cot-bridge.service`.
    """
    active = tak["enabled"] and tak["cot_bridge_enabled"] and emcon["mode"] == "normal"
    cot_callsign = f"{tak['callsign_prefix']}-{ident['callsign']}"
    return "\n".join(
        [
            "# Managed by OrdnanceOS (ordnance-apply)",
            "[cot_bridge]",
            f"enabled = {'true' if active else 'false'}",
            f"tak_host = {json.dumps(tak['host'])}",
            f"tak_port = {tak['cot_port']}",
            f"tls_port = {tak['tls_port']}",
            f"callsign = {json.dumps(cot_callsign)}",
            f"grid_square = {json.dumps(ident['grid_square'])}",
            f"team_color = {json.dumps(tak['team_color'])}",
            f"role = {json.dumps(tak['role'])}",
            "",
        ]
    )


def propagate_tak(profile: dict[str, Any], ctx: ApplyContext) -> None:
    """
    @brief Atomically write OpenTAKServer and CoT bridge configs with mode `0600`.
    @param profile Validated Ordnancefile v1 dictionary.
    @param ctx Shared `ApplyContext` handling atomic writes and service restart queuing.
    @return `None`.
    @note Only queues `opentakserver.service` when `tak.server_mode` is `"local"` or
          `"federated"` (never in `"client"` mode) and `emcon.mode == "normal"`.
    """
    ident = profile["identity"]
    tak = profile["tak"]
    emcon = profile["emcon"]

    ots_path = ctx.resolve_sys_path("/etc/ordnance/opentakserver.yml")
    ots_action = ctx.write_text(
        ots_path, _build_ots_yaml(ident, tak, emcon), subsystem="opentakserver", mode=0o600
    )

    cot_path = ctx.resolve_sys_path("/etc/ordnance/cot-bridge.toml")
    cot_action = ctx.write_text(
        cot_path, _build_cot_bridge_toml(ident, tak, emcon), subsystem="cot-bridge", mode=0o600
    )

    if tak["enabled"] and emcon["mode"] == "normal":
        if ots_action in ("create", "update") and tak["server_mode"] in ("local", "federated"):
            ctx.queue_service_restart("opentakserver.service")
        if tak["cot_bridge_enabled"] and cot_action in ("create", "update"):
            ctx.queue_service_restart("ordnance-cot-bridge.service")
