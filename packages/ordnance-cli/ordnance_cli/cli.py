"""Command-line interfaces for `ordnance-apply` and `ordnance-export`."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .engine import apply_ordnancefile, export_live_profile
from .propagators import PROPAGATORS
from .schema import ValidationError
from .serializer import dumps_ordnancefile


def main_apply(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="ordnance-apply",
        description="Validate an Ordnancefile (TOML) and apply it to system & radio configs.",
    )
    parser.add_argument("file", help="Path to the Ordnancefile to validate and apply")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate and display planned changes without writing files or restarting services",
    )
    parser.add_argument(
        "--no-restart",
        action="store_true",
        help="Write configuration files without reloading or restarting system services",
    )
    parser.add_argument(
        "--root",
        default="/",
        help="Alternate filesystem root prefix (useful for staging, chroots, and testing)",
    )
    parser.add_argument(
        "--home",
        default=None,
        help="Alternate user home directory for per-user app configs (fldigi, KiloCW, Reticulum)",
    )
    parser.add_argument(
        "--only",
        action="append",
        choices=sorted(PROPAGATORS.keys()),
        help="Restrict propagation to one or more specific subsystems (may be repeated)",
    )
    parser.add_argument(
        "--diff",
        action="store_true",
        help="Show unified file diffs alongside planned or applied changes",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit machine-readable JSON summary",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")

    args = parser.parse_args(argv)
    profile_path = Path(args.file)
    if not profile_path.is_file():
        print(f"error: Ordnancefile not found: {profile_path}", file=sys.stderr)
        return 2

    try:
        result = apply_ordnancefile(
            profile_path,
            root=args.root,
            user_home=args.home,
            dry_run=args.dry_run,
            no_restart=args.no_restart,
            only=args.only,
        )
    except ValidationError as exc:
        if args.json:
            print(
                json.dumps(
                    {
                        "ok": False,
                        "errors": [{"path": i.path, "message": i.message} for i in exc.issues],
                    },
                    indent=2,
                )
            )
        else:
            print(str(exc), file=sys.stderr)
        return 1

    if args.json:
        payload = result.to_dict()
        payload["ok"] = True
        print(json.dumps(payload, indent=2))
        return 0

    mode_label = "DRY-RUN" if result.dry_run else "APPLIED"
    prof_name = result.profile["meta"]["profile_name"]
    callsign = result.profile["identity"]["callsign"]
    grid = result.profile["identity"]["grid_square"]
    print(f"[{mode_label}] Profile '{prof_name}' ({callsign} / {grid})")
    for change in result.changes:
        extra = f" ({change.detail})" if change.detail else ""
        print(f"  {change.action:10s} [{change.subsystem}] {change.path}{extra}")
        if args.diff and change.diff:
            print(change.diff.rstrip())
    if result.restarted_services:
        print("  restarted : " + ", ".join(result.restarted_services))
    for warn in result.warnings:
        print(f"  warning   : {warn}", file=sys.stderr)
    return 0


def main_export(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="ordnance-export",
        description="Export the live OrdnanceOS machine state to a declarative Ordnancefile (TOML).",
    )
    parser.add_argument(
        "-o",
        "--output",
        default="-",
        help="Destination file path (defaults to stdout '-')",
    )
    parser.add_argument(
        "--redact-keys",
        action="store_true",
        help="Replace sensitive PSKs, API tokens, and passwords with REDACTED for safe sharing",
    )
    parser.add_argument(
        "--root",
        default="/",
        help="Alternate filesystem root prefix",
    )
    parser.add_argument(
        "--home",
        default=None,
        help="Alternate user home directory",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")

    args = parser.parse_args(argv)
    try:
        profile = export_live_profile(root=args.root, user_home=args.home)
    except ValidationError as exc:
        print(f"error: live configuration failed validation:\n{exc}", file=sys.stderr)
        return 1

    rendered = dumps_ordnancefile(profile, redact_keys=args.redact_keys)
    if args.output == "-":
        sys.stdout.write(rendered)
    else:
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(rendered, encoding="utf-8")
        print(f"Exported Ordnancefile to {out_path}", file=sys.stderr)
    return 0
