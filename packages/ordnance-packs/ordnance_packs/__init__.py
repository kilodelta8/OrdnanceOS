"""OrdnanceOS Tiered Offline Data System (`ordnance-packs`)."""

__version__ = "0.1.0"

from .catalog import DEFAULT_CATALOG, PackDefinition, get_catalog, get_pack_definition
from .manager import PackManager, PackOperationResult, VerificationResult, compute_sha256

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
