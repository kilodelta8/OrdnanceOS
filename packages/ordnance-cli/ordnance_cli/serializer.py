"""Deterministic TOML serializer for Ordnancefile v1 profiles."""

from __future__ import annotations

import json
from typing import Any

from .schema import redact_profile


def _toml_value(val: Any) -> str:
    if isinstance(val, bool):
        return "true" if val else "false"
    if isinstance(val, int):
        return str(val)
    if isinstance(val, float):
        # Preserve clean decimal formatting
        return f"{val:g}" if "." in f"{val:g}" else f"{val:.1f}"
    if isinstance(val, str):
        return json.dumps(val, ensure_ascii=False)
    if isinstance(val, list):
        items = ", ".join(_toml_value(item) for item in val)
        return f"[{items}]"
    raise TypeError(f"Unsupported TOML value type: {type(val).__name__}")


def _emit_table(lines: list[str], header: str, table: dict[str, Any]) -> None:
    lines.append(f"[{header}]")
    for key, val in table.items():
        if isinstance(val, dict):
            continue
        lines.append(f"{key} = {_toml_value(val)}")
    lines.append("")


def dumps_ordnancefile(profile: dict[str, Any], *, redact_keys: bool = False) -> str:
    """Serialize a validated Ordnancefile dictionary to canonical TOML."""
    data = redact_profile(profile) if redact_keys else profile
    lines: list[str] = [
        "# OrdnanceOS Declarative Field Profile (Ordnancefile v1)",
        "# Apply with: sudo ordnance-apply <this-file>",
    ]
    if redact_keys:
        lines.append("# NOTE: Sensitive keys, PSKs, and passwords have been REDACTED.")
    lines.append("")

    _emit_table(lines, "meta", data["meta"])
    _emit_table(lines, "identity", data["identity"])
    _emit_table(lines, "emcon", data["emcon"])
    _emit_table(lines, "hardware.gps", data["hardware"]["gps"])
    _emit_table(lines, "hardware.radio", data["hardware"]["radio"])
    _emit_table(lines, "mesh.meshtastic", data["mesh"]["meshtastic"])
    _emit_table(lines, "mesh.reticulum", data["mesh"]["reticulum"])
    _emit_table(lines, "tak", data["tak"])
    _emit_table(lines, "offline", data["offline"])

    return "\n".join(lines).rstrip() + "\n"
