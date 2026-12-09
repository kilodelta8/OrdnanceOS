#==========================================
# @author: John S. Durham
# @date: 2026-12-09
# @file: __init__.py
# @description: Public package exports and version identifier for the ordnance_cli library.
# @andMore: OrdnanceOS (packages/ordnance-cli/ordnance_cli/__init__.py); re-exports Ordnancefile v1 schema validation, deterministic TOML serialization, secret redaction, and atomic apply/export engine APIs; GPL-3.0-or-later.
#==========================================

"""
@brief OrdnanceOS declarative profile CLI library (`ordnance-apply` and `ordnance-export`).
@note Exposes the public Python API for validating Ordnancefile v1 TOML profiles,
      redacting secret paths, serializing deterministic TOML, atomically propagating
      configuration files across host subsystems, and exporting live machine state.
@warning Direct callers of `apply_profile` / `apply_ordnancefile` should use `dry_run=True`
         or a staged `root` when testing to avoid mutating live `/etc` files or restarting
         system daemons.
"""

# @brief Semantic version string for the `ordnance-cli` package.
__version__ = "0.1.0"

from .schema import (
    DEFAULT_PROFILE,
    SCHEMA_VERSION,
    SECRET_PATHS,
    ValidationError,
    ValidationIssue,
    deep_merge_defaults,
    load_ordnancefile,
    load_ordnancefile_text,
    redact_profile,
    validate_profile,
)
from .serializer import dumps_ordnancefile
from .engine import ApplyResult, apply_profile, apply_ordnancefile, export_live_profile

# @brief Explicit public API surface exported by `ordnance_cli`.
__all__ = [
    "__version__",
    "SCHEMA_VERSION",
    "DEFAULT_PROFILE",
    "SECRET_PATHS",
    "ValidationError",
    "ValidationIssue",
    "deep_merge_defaults",
    "load_ordnancefile",
    "load_ordnancefile_text",
    "redact_profile",
    "validate_profile",
    "dumps_ordnancefile",
    "ApplyResult",
    "apply_profile",
    "apply_ordnancefile",
    "export_live_profile",
]
