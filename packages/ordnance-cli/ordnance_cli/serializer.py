#==========================================
# @author: John S. Durham
# @date: 2026-12-09
# @file: serializer.py
# @description: Deterministic, stdlib-only TOML serializer for validated Ordnancefile v1 profiles.
# @andMore: OrdnanceOS (packages/ordnance-cli/ordnance_cli/serializer.py); emits fixed section ordering for idempotent diffs/round-trips with tomllib and supports --redact-keys secret masking without third-party TOML writers; GPL-3.0-or-later.
#==========================================

"""
@brief Deterministic TOML serializer for Ordnancefile v1 profiles.
@note Emits canonical table ordering (`meta`, `identity`, `emcon`, `hardware.gps`,
      `hardware.radio`, `mesh.meshtastic`, `mesh.reticulum`, `tak`, `offline`) so
      repeated `ordnance-apply` runs produce zero spurious diffs against
      `/etc/ordnance/Ordnancefile`.
@warning Python stdlib includes `tomllib` for reading TOML but no TOML writer; this
         module intentionally supports only the scalar/list value types valid in
         Ordnancefile v1 and raises `TypeError` on unsupported objects.
"""

from __future__ import annotations

import json
from typing import Any

from .schema import redact_profile


def _toml_value(val: Any) -> str:
    """
    @brief Format a single Python value as a TOML v1.0 literal string.
    @param val Scalar (`bool`, `int`, `float`, `str`) or homogeneous `list` of values.
    @return Valid TOML literal representation.
    @note Checks `bool` before `int` because `bool` is a subclass of `int` in Python,
          and ensures floats retain a decimal point (`144.0` instead of `144`) so
          `tomllib` round-trips them as floats rather than integers.
    @warning Raises `TypeError` for unsupported types (e.g. `None`, `dict`, custom objects).
    """
    if isinstance(val, bool):
        return "true" if val else "false"
    if isinstance(val, int):
        return str(val)
    if isinstance(val, float):
        # @note Preserve clean decimal formatting while keeping TOML float semantics.
        return f"{val:g}" if "." in f"{val:g}" else f"{val:.1f}"
    if isinstance(val, str):
        return json.dumps(val, ensure_ascii=False)
    if isinstance(val, list):
        items = ", ".join(_toml_value(item) for item in val)
        return f"[{items}]"
    raise TypeError(f"Unsupported TOML value type: {type(val).__name__}")


def _emit_table(lines: list[str], header: str, table: dict[str, Any]) -> None:
    """
    @brief Append a single TOML `[header]` table and its scalar/list keys to `lines`.
    @param lines Mutable output line buffer to append serialized TOML lines into.
    @param header Dotted TOML table header name (e.g. `hardware.radio`).
    @param table Key-value mapping for the table; nested `dict` entries are skipped
                 because sub-tables are emitted explicitly by the caller.
    @return `None` (mutates `lines` in place).
    """
    lines.append(f"[{header}]")
    for key, val in table.items():
        if isinstance(val, dict):
            continue
        lines.append(f"{key} = {_toml_value(val)}")
    lines.append("")


def dumps_ordnancefile(profile: dict[str, Any], *, redact_keys: bool = False) -> str:
    """
    @brief Serialize a validated Ordnancefile dictionary to canonical TOML text.
    @param profile Validated Ordnancefile v1 dictionary containing all canonical sections.
    @param redact_keys When `True`, masks all non-empty paths in `SECRET_PATHS` with
                       `REDACTED` and adds a header warning comment before serializing.
    @return UTF-8 TOML document string terminated with a single trailing newline.
    @note Does not mutate the caller's `profile` dictionary (`redact_profile` deep-copies).
    @warning Setting `redact_keys=False` emits plaintext PSKs, tokens, and passwords;
             ensure destination files written with `redact_keys=False` use mode `0600`.
    """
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
