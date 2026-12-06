"""OrdnanceOS declarative profile CLI (`ordnance-apply` and `ordnance-export`)."""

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
