#==========================================
# @author: John S. Durham
# @date: 2026-12-09
# @file: cli.py
# @description: Argparse command-line interface for the `ordnance-packs` Tier 0/1/2 offline pack manager.
# @andMore: OrdnanceOS (packages/ordnance-packs/ordnance_packs/cli.py); exposes list, info, install, import, export-usb, verify, and remove subcommands with --dry-run, --json, and --root/--zim-dir/--maps-dir/--tier2-dir overrides; GPL-3.0-or-later.
#==========================================

"""
@brief Command-line interface for `ordnance-packs`.
@note Provides both human-readable tables/status lines and structured `--json` output
      for managing Tier 0 core references, Tier 1 portable ZIM/PMTiles packs, and
      Tier 2 base-station archives across online mirrors and air-gapped USB transfers.
@warning Errors (unknown pack IDs, SHA-256 mismatches, missing USB paths, I/O errors)
         are emitted to `stderr` and return non-zero exit codes (`1` or `2`).
"""

from __future__ import annotations

import argparse
import json
import sys

from . import __version__
from .manager import PackManager


def main(argv: list[str] | None = None) -> int:
    """
    @brief CLI entrypoint dispatching all `ordnance-packs` subcommands.
    @param argv Optional argument list; defaults to `sys.argv[1:]` when `None`.
    @return Process exit code:
            - `0` on success (or all verified packs passing integrity check),
            - `1` on verification failure, checksum mismatch, unknown install/remove pack, or I/O error,
            - `2` when `info <pack_id>` cannot locate the requested pack ID.
    @note Subcommands:
          - `list`: Display built-in and custom USB-imported packs filtered by `--tier` / `--installed`.
          - `info`: Print full metadata for a single pack ID.
          - `install`: Download from catalog URL (`http`, `https`, `file`), verify SHA-256, and register.
          - `import`: Offline USB import from a directory or single `.zim`/`.pmtiles`/`.mbtiles` file.
          - `export-usb`: Bundle installed packs with `.sha256` sidecars and `ordnance-usb-manifest.toml`.
          - `verify`: Re-hash installed Tier 1/2 files on disk to detect storage corruption/bit-rot.
          - `remove`: Delete an installed Tier 1/2 pack file and prune its registry entry.
    @warning Passing `--no-verify` to `import` bypasses sidecar/manifest SHA-256 validation and
             should only be used for operator-trusted local files without checksums.
    """
    parser = argparse.ArgumentParser(
        prog="ordnance-packs",
        description="Manage OrdnanceOS Tier 0/1/2 offline knowledge (ZIM) and map (PMTiles/MBTiles) packs.",
    )
    parser.add_argument("--root", default="/", help="Alternate filesystem root prefix")
    parser.add_argument("--zim-dir", default=None, help="Override ZIM storage directory")
    parser.add_argument("--maps-dir", default=None, help="Override OSM maps storage directory")
    parser.add_argument("--tier2-dir", default=None, help="Override Tier 2 external SSD/NVMe directory")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")

    sub = parser.add_subparsers(dest="command", required=True)

    # @brief Subcommand: list available and installed packs across Tiers 0, 1, and 2.
    p_list = sub.add_parser("list", help="List available and installed packs across Tiers 0, 1, and 2")
    p_list.add_argument("--tier", type=int, choices=[0, 1, 2], default=None)
    p_list.add_argument("--installed", action="store_true")
    p_list.add_argument("--json", action="store_true")

    # @brief Subcommand: show detailed metadata for one pack ID.
    p_info = sub.add_parser("info", help="Show detailed metadata for a pack ID")
    p_info.add_argument("pack_id")
    p_info.add_argument("--json", action="store_true")

    # @brief Subcommand: download, verify SHA-256, and install catalog Tier 1/2 packs.
    p_inst = sub.add_parser("install", help="Download, verify SHA-256, and install Tier 1/2 packs")
    p_inst.add_argument("pack_ids", nargs="+")
    p_inst.add_argument("--storage-dir", default=None)
    p_inst.add_argument("--sha256", default="", help="Override expected SHA-256 digest")
    p_inst.add_argument("--force", action="store_true")
    p_inst.add_argument("--dry-run", action="store_true")
    p_inst.add_argument("--json", action="store_true")

    # @brief Subcommand: offline USB import with manifest/sidecar SHA-256 integrity checks.
    p_imp = sub.add_parser("import", help="Import ZIM/PMTiles/MBTiles packs offline from USB media or path")
    p_imp.add_argument("source", help="USB mount directory or single .zim/.pmtiles/.mbtiles file")
    p_imp.add_argument("--pack-id", default=None, help="Explicit pack ID when importing a single file")
    p_imp.add_argument("--tier", type=int, choices=[1, 2], default=None)
    p_imp.add_argument("--storage-dir", default=None)
    p_imp.add_argument("--no-verify", action="store_true", help="Skip SHA-256 verification against sidecar/manifest")
    p_imp.add_argument("--move", action="store_true", help="Move files instead of copying")
    p_imp.add_argument("--dry-run", action="store_true")
    p_imp.add_argument("--json", action="store_true")

    # @brief Subcommand: export installed packs + sidecar checksums + USB manifest for peer sharing.
    p_exp = sub.add_parser("export-usb", help="Export installed packs + manifest + SHA-256 sidecars to USB")
    p_exp.add_argument("dest_dir", help="Destination USB directory")
    p_exp.add_argument("pack_ids", nargs="*", help="Specific pack IDs (defaults to all installed)")
    p_exp.add_argument("--dry-run", action="store_true")
    p_exp.add_argument("--json", action="store_true")

    # @brief Subcommand: re-hash installed packs to detect missing files or on-disk bit-rot.
    p_ver = sub.add_parser("verify", help="Re-hash installed packs to verify on-disk integrity")
    p_ver.add_argument("pack_ids", nargs="*")
    p_ver.add_argument("--json", action="store_true")

    # @brief Subcommand: remove an installed Tier 1 or Tier 2 pack and update the registry.
    p_rem = sub.add_parser("remove", help="Uninstall a Tier 1 or Tier 2 pack")
    p_rem.add_argument("pack_id")
    p_rem.add_argument("--dry-run", action="store_true")
    p_rem.add_argument("--json", action="store_true")

    args = parser.parse_args(argv)
    mgr = PackManager(
        root=args.root,
        zim_dir=args.zim_dir,
        maps_dir=args.maps_dir,
        tier2_dir=args.tier2_dir,
    )

    try:
        if args.command == "list":
            items = mgr.list_packs(tier=args.tier, installed_only=args.installed)
            if args.json:
                print(json.dumps(items, indent=2))
            else:
                print(f"{'TIER':<5} {'STATUS':<10} {'KIND':<10} {'SIZE':>8}  {'PACK ID':<28} NAME")
                for it in items:
                    st = "installed" if it["installed"] else "available"
                    sz = f"{it['size_mb']} MB" if it["size_mb"] < 1024 else f"{it['size_mb']/1024:.1f} GB"
                    print(f"T{it['tier']:<4} {st:<10} {it['kind']:<10} {sz:>8}  {it['id']:<28} {it['name']}")
            return 0

        if args.command == "info":
            matches = [p for p in mgr.list_packs() if p["id"] == args.pack_id]
            if not matches:
                print(f"error: pack '{args.pack_id}' not found", file=sys.stderr)
                return 2
            item = matches[0]
            if args.json:
                print(json.dumps(item, indent=2))
            else:
                for k, v in item.items():
                    print(f"{k}: {v}")
            return 0

        if args.command == "install":
            results = []
            for pid in args.pack_ids:
                res = mgr.install_pack(
                    pid,
                    storage_dir=args.storage_dir,
                    expected_sha256=args.sha256,
                    dry_run=args.dry_run,
                    force=args.force,
                )
                results.append(res)
            if args.json:
                print(json.dumps([r.to_dict() for r in results], indent=2))
            else:
                for r in results:
                    extra = f" ({r.detail})" if r.detail else ""
                    print(f"[{r.action.upper()}] {r.pack_id} -> {r.path}{extra}")
            return 0

        if args.command == "import":
            results = mgr.import_from_usb(
                args.source,
                pack_id=args.pack_id,
                tier=args.tier,
                storage_dir=args.storage_dir,
                verify_checksum=not args.no_verify,
                move=args.move,
                dry_run=args.dry_run,
            )
            if args.json:
                print(json.dumps([r.to_dict() for r in results], indent=2))
            else:
                for r in results:
                    extra = f" ({r.detail})" if r.detail else ""
                    print(f"[{r.action.upper()}] {r.pack_id} (T{r.tier}/{r.kind}) -> {r.path}{extra}")
            return 0

        if args.command == "export-usb":
            results = mgr.export_to_usb(
                args.dest_dir,
                pack_ids=args.pack_ids or None,
                dry_run=args.dry_run,
            )
            if args.json:
                print(json.dumps([r.to_dict() for r in results], indent=2))
            else:
                for r in results:
                    print(f"[{r.action.upper()}] {r.pack_id} -> {r.path}")
            return 0

        if args.command == "verify":
            results = mgr.verify_packs(args.pack_ids or None)
            all_ok = all(r.ok for r in results)
            if args.json:
                print(json.dumps({"ok": all_ok, "results": [r.to_dict() for r in results]}, indent=2))
            else:
                if not results:
                    print("No installed Tier 1/2 packs registered.")
                for r in results:
                    tag = "OK" if r.ok else "FAIL"
                    print(f"[{tag}] {r.pack_id}: {r.reason} ({r.path})")
            return 0 if all_ok else 1

        if args.command == "remove":
            res = mgr.remove_pack(args.pack_id, dry_run=args.dry_run)
            if args.json:
                print(json.dumps(res.to_dict(), indent=2))
            else:
                print(f"[{res.action.upper()}] {res.pack_id}: {res.path}")
            return 0

    except (KeyError, ValueError, FileNotFoundError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    return 0
