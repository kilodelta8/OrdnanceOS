#==========================================
# @author: John S. Durham
# @date: 2026-12-09
# @file: cli.py
# @description: Argparse command-line frontends for `ordnance-apply` and `ordnance-export`.
# @andMore: OrdnanceOS (packages/ordnance-cli/ordnance_cli/cli.py); supports --dry-run (zero disk/service mutation), --no-restart, --root/--home staging, --only subsystem filtering, --diff, --json, and --redact-keys for secret-safe exports; GPL-3.0-or-later.
#==========================================

"""
@brief Command-line interfaces for `ordnance-apply` and `ordnance-export`.
@note Provides deterministic human-readable and machine-readable (`--json`) output
      streams for validating, applying, diffing, and exporting Ordnancefile v1 TOML
      field profiles.
@warning All diagnostic errors and warnings are routed to `stderr` unless `--json`
         is active, ensuring stdout remains clean for shell pipelines and profile
         redirection (`ordnance-export --redact-keys > team.Ordnancefile`).
"""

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
    """
    @brief CLI entrypoint for `ordnance-apply` to validate and propagate an Ordnancefile.
    @param argv Optional list of CLI argument strings; defaults to `sys.argv[1:]` when `None`.
    @return Process exit code: `0` on successful validation/propagation, `1` on schema
            validation errors, or `2` when the specified Ordnancefile path does not exist.
    @note Passing `--dry-run` guarantees zero filesystem writes and zero systemd/helper
          invocations while still computing exact change plans and unified diffs.
    @note Passing `--only <subsystem>` (repeatable) restricts propagation to selected
          propagators while still persisting the canonical `/etc/ordnance/Ordnancefile`.
    @warning Running without `--dry-run` against `--root /` writes mode-0600 secret-bearing
             configs and may trigger `systemctl try-reload-or-restart` unless `--no-restart`
             is specified.
    """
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
        # @note Emit structured error payload on stdout when --json is requested so
        #       automated callers can inspect exact failing dotted schema paths.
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

    # @brief Render concise human-readable propagation summary and optional unified diffs.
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
    """
    @brief CLI entrypoint for `ordnance-export` to serialize live host state to TOML.
    @param argv Optional list of CLI argument strings; defaults to `sys.argv[1:]` when `None`.
    @return Process exit code: `0` on successful export, or `1` if the reconstructed
            live configuration fails Ordnancefile v1 schema validation.
    @note Writes serialized TOML to `stdout` when `-o -` (default), or creates parent
          directories and writes UTF-8 text to the requested output path.
    @warning Always pass `--redact-keys` when exporting profiles intended for version
             control, field handouts, or untrusted media so PSKs, tokens, and passwords
             are replaced with `REDACTED`.
    """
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
