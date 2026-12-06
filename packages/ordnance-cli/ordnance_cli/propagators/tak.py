"""Propagator for OpenTAKServer and Cursor-on-Target (CoT) bridging."""

from __future__ import annotations

import json
from typing import Any

from .base import ApplyContext


def _build_ots_yaml(ident: dict[str, Any], tak: dict[str, Any], emcon: dict[str, Any]) -> str:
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
