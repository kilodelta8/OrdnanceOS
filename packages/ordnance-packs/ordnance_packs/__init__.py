#==========================================
# @author: John S. Durham
# @date: 2026-12-09
# @file: __init__.py
# @description: Public package exports and version identifier for the ordnance_packs library.
# @andMore: OrdnanceOS (packages/ordnance-packs/ordnance_packs/__init__.py); re-exports Tier 0/1/2 catalog lookup APIs, PackManager, operation/verification result dataclasses, and streaming SHA-256 hashing; GPL-3.0-or-later.
#==========================================

"""
@brief OrdnanceOS Tiered Offline Data System (`ordnance-packs`).
@note Exposes the built-in Tier 0/1/2 catalog (`DEFAULT_CATALOG`, `get_catalog`),
      offline USB import/export and SHA-256 verification manager (`PackManager`),
      and structured result dataclasses (`PackOperationResult`, `VerificationResult`).
"""

# @brief Semantic version string for the `ordnance-packs` package.
__version__ = "0.1.0"

from .catalog import DEFAULT_CATALOG, PackDefinition, get_catalog, get_pack_definition
from .manager import PackManager, PackOperationResult, VerificationResult, compute_sha256

# @brief Explicit public API surface exported by `ordnance_packs`.
__all__ = [
    "__version__",
    "DEFAULT_CATALOG",
    "PackDefinition",
    "get_catalog",
    "get_pack_definition",
    "PackManager",
    "PackOperationResult",
    "VerificationResult",
    "compute_sha256",
]
