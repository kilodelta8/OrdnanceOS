#==========================================
# @author: John S. Durham
# @date: 2026-12-09
# @file: manager.py
# @description: Core PackManager implementing streaming SHA-256 verification, atomic installs, and offline USB pack import/export.
# @andMore: OrdnanceOS (packages/ordnance-packs/ordnance_packs/manager.py); manages Tier 0/1/2 offline storage, atomic .part staging + os.replace commits, JSON registry persistence at /var/lib/ordnance/packs/installed.json, and air-gapped USB bundle verification; GPL-3.0-or-later.
#==========================================

"""
@brief Core `PackManager` for downloading, verifying, and offline USB importing OrdnanceOS packs.
@note Implements 1 MiB streaming SHA-256 hashing so 100+ GB Tier 2 ZIM/OSM archives can be
      downloaded, imported, exported, and verified on low-RAM field devices (such as Raspberry Pi)
      without memory exhaustion.
@warning Integrity invariant: any checksum mismatch during `install_pack` or `import_from_usb`
         immediately aborts the operation, removes `.part` staging files, and leaves the
         installed pack registry untouched.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import tomllib
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from .catalog import PackDefinition, get_catalog

# @brief Streaming read/hash chunk size (1 MiB) to keep RAM usage constant for multi-GB Tier 2 files.
CHUNK_SIZE = 1024 * 1024  # 1 MiB streaming hash/copy chunks

# @brief Mapping of supported offline archive extensions to OrdnanceOS pack kinds.
SUPPORTED_EXTENSIONS = {
    ".zim": "zim",
    ".pmtiles": "pmtiles",
    ".mbtiles": "mbtiles",
}


@dataclass
class PackOperationResult:
    """
    @brief Structured audit outcome returned by pack install, import, export, and remove operations.
    @param pack_id Resolved catalog or custom pack identifier.
    @param action Operation outcome (`"installed"`, `"imported"`, `"exported"`, `"removed"`, `"skipped"`, or `"dry-run"`).
    @param path Target or affected filesystem path string.
    @param sha256 Verified or computed 64-character lowercase SHA-256 hex digest (empty if skipped/dry-run).
    @param size_bytes Size of the archive in bytes.
    @param tier Storage tier (`0`, `1`, or `2`).
    @param kind Archive format (`"reference"`, `"zim"`, `"pmtiles"`, `"mbtiles"`, or `"archive"`).
    @param detail Optional human-readable explanation (e.g. verification note or dry-run plan).
    """

    pack_id: str
    action: str  # "installed" | "imported" | "removed" | "skipped" | "dry-run"
    path: str
    sha256: str = ""
    size_bytes: int = 0
    tier: int = 1
    kind: str = "zim"
    detail: str = ""

    def to_dict(self) -> dict[str, Any]:
        """
        @brief Serialize this operation result into a JSON-compatible dictionary.
        @return Dictionary containing all `PackOperationResult` fields.
        """
        return {
            "pack_id": self.pack_id,
            "action": self.action,
            "path": self.path,
            "sha256": self.sha256,
            "size_bytes": self.size_bytes,
            "tier": self.tier,
            "kind": self.kind,
            "detail": self.detail,
        }


@dataclass
class VerificationResult:
    """
    @brief Integrity check report produced by `PackManager.verify_packs` for a single pack.
    @param pack_id Pack identifier verified against the installed registry.
    @param path Recorded on-disk archive path.
    @param ok `True` if file exists and its SHA-256 matches `expected_sha256` (or no digest was recorded).
    @param expected_sha256 Lowercase SHA-256 hex digest recorded at install/import time.
    @param actual_sha256 Freshly re-computed SHA-256 hex digest from disk (empty if missing).
    @param reason Diagnostic status string (`"ok"`, `"not installed"`, `"file missing on disk"`, or mismatch reason).
    """

    pack_id: str
    path: str
    ok: bool
    expected_sha256: str
    actual_sha256: str
    reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        """
        @brief Serialize this verification result into a JSON-compatible dictionary.
        @return Dictionary containing all `VerificationResult` fields.
        """
        return {
            "pack_id": self.pack_id,
            "path": self.path,
            "ok": self.ok,
            "expected_sha256": self.expected_sha256,
            "actual_sha256": self.actual_sha256,
            "reason": self.reason,
        }


def compute_sha256(path: Path) -> str:
    """
    @brief Compute the lowercase SHA-256 hex digest of a file using bounded 1 MiB streaming reads.
    @param path Path to the file to hash.
    @return 64-character lowercase hexadecimal SHA-256 digest string.
    @warning Raises `OSError` if `path` cannot be opened or read.
    """
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(CHUNK_SIZE)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def _read_sidecar_sha256(file_path: Path) -> str:
    """
    @brief Read an adjacent `<file>.sha256` sidecar checksum file if present and valid.
    @param file_path Path to the primary archive file whose `<file_path>.sha256` sidecar is checked.
    @return Validated 64-character lowercase hex digest, or `""` if missing or malformed.
    @note Parses standard GNU `sha256sum` output (`<64-hex>  <filename>`) by taking the first
          whitespace-delimited token of the first line and validating hex length/characters.
    """
    sidecar = Path(f"{file_path}.sha256")
    if not sidecar.is_file():
        return ""
    first_line = sidecar.read_text(encoding="utf-8", errors="ignore").strip().splitlines()
    if not first_line:
        return ""
    token = first_line[0].split()[0].strip().lower()
    if len(token) == 64 and all(c in "0123456789abcdef" for c in token):
        return token
    return ""


class PackManager:
    """
    @brief Manages Tier 0, Tier 1, and Tier 2 offline data packs under an OrdnanceOS root.
    @note Coordinates catalog resolution, storage directory routing (`zim_dir`, `maps_dir`,
          `tier2_dir`, `tier0_dir`), atomic JSON registry updates (`/var/lib/ordnance/packs/installed.json`),
          HTTP/HTTPS/`file://` installs, air-gapped USB import/export, and SHA-256 integrity checks.
    """

    def __init__(
        self,
        *,
        root: str | Path = "/",
        zim_dir: str | Path | None = None,
        maps_dir: str | Path | None = None,
        tier2_dir: str | Path | None = None,
    ) -> None:
        """
        @brief Initialize a `PackManager` rooted at `root` with optional storage directory overrides.
        @param root Alternate filesystem root prefix (defaults to `/`).
        @param zim_dir Optional override for Tier 1 ZIM archive storage (`/var/lib/ordnance/offline/zim`).
        @param maps_dir Optional override for Tier 1 OSM vector map storage (`/var/lib/ordnance/offline/maps`).
        @param tier2_dir Optional override for Tier 2 external SSD/NVMe root (`/mnt/ordnance-archive`).
        """
        self.root = Path(root)
        self.zim_dir = Path(zim_dir) if zim_dir else self._sys("/var/lib/ordnance/offline/zim")
        self.maps_dir = Path(maps_dir) if maps_dir else self._sys("/var/lib/ordnance/offline/maps")
        self.tier2_dir = Path(tier2_dir) if tier2_dir else self._sys("/mnt/ordnance-archive")
        self.tier0_dir = self._sys("/usr/share/ordnance/tier0")
        self.registry_path = self._sys("/var/lib/ordnance/packs/installed.json")
        self.catalog = get_catalog(root=self.root)

    def _sys(self, abs_path: str) -> Path:
        """
        @brief Resolve a POSIX system absolute path beneath `self.root`.
        @param abs_path System path string such as `/var/lib/ordnance/packs/installed.json`.
        @return `Path` rooted at `self.root`.
        """
        return self.root / abs_path.lstrip("/")

    def load_registry(self) -> dict[str, dict[str, Any]]:
        """
        @brief Load the installed packs JSON registry from disk.
        @return Dictionary keyed by pack ID; returns an empty dict if missing or unreadable/corrupt.
        """
        if not self.registry_path.is_file():
            return {}
        try:
            data = json.loads(self.registry_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except (OSError, json.JSONDecodeError):
            pass
        return {}

    def save_registry(self, registry: dict[str, dict[str, Any]]) -> None:
        """
        @brief Atomically persist the installed packs JSON registry to disk.
        @param registry Complete mapping of installed pack IDs to metadata records.
        @return `None`.
        @note Writes sorted pretty-printed JSON to `.json.tmp` and swaps via `os.replace`
              so sudden power loss in field deployments cannot truncate `installed.json`.
        """
        self.registry_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.registry_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(registry, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        os.replace(tmp, self.registry_path)

    def target_dir_for(self, tier: int, kind: str, *, storage_dir: Path | None = None) -> Path:
        """
        @brief Resolve the canonical destination directory for a pack based on tier and archive kind.
        @param tier Pack tier (`0`, `1`, or `2`).
        @param kind Archive format (`"zim"`, `"pmtiles"`, `"mbtiles"`, etc.).
        @param storage_dir Explicit operator override directory; returned verbatim when provided.
        @return Destination directory `Path` (`tier0_dir`, `tier2_dir/{zim,maps}`, or `zim_dir`/`maps_dir`).
        """
        if storage_dir is not None:
            return storage_dir
        if tier == 0:
            return self.tier0_dir
        if tier == 2:
            sub = "zim" if kind == "zim" else "maps"
            return self.tier2_dir / sub
        return self.zim_dir if kind == "zim" else self.maps_dir

    def list_packs(self, *, tier: int | None = None, installed_only: bool = False) -> list[dict[str, Any]]:
        """
        @brief Return combined catalog and custom USB-imported pack listings with installation status.
        @param tier Optional filter restricting output to Tier `0`, `1`, or `2`.
        @param installed_only When `True`, omit packs not currently present on disk.
        @return List of pack metadata dicts sorted by `(tier, id)`.
        @note Tier 0 packs are automatically marked installed whenever `/usr/share/ordnance/tier0`
              exists as a directory under `self.root` (or when explicitly registered).
        """
        registry = self.load_registry()
        items: list[dict[str, Any]] = []
        seen: set[str] = set()

        for pack_id, pdef in self.catalog.items():
            seen.add(pack_id)
            reg_entry = registry.get(pack_id)
            installed = False
            installed_path = ""
            installed_sha256 = ""
            size_bytes = 0

            if pdef.tier == 0:
                # @note Tier 0 is baked-in if /usr/share/ordnance/tier0 exists or is registered.
                if self.tier0_dir.is_dir() or reg_entry is not None:
                    installed = True
                    installed_path = str(self.tier0_dir)
            elif reg_entry is not None:
                p = Path(reg_entry["path"])
                installed = p.exists()
                installed_path = reg_entry["path"]
                installed_sha256 = reg_entry.get("sha256", "")
                size_bytes = reg_entry.get("size_bytes", 0)

            if tier is not None and pdef.tier != tier:
                continue
            if installed_only and not installed:
                continue

            entry = pdef.to_dict()
            entry.update(
                {
                    "installed": installed,
                    "installed_path": installed_path,
                    "installed_sha256": installed_sha256,
                    "installed_size_bytes": size_bytes,
                }
            )
            items.append(entry)

        # @brief Include custom USB-imported packs not present in the built-in catalog.
        for pack_id, reg_entry in registry.items():
            if pack_id in seen:
                continue
            entry_tier = int(reg_entry.get("tier", 1))
            if tier is not None and entry_tier != tier:
                continue
            p = Path(reg_entry["path"])
            installed = p.exists()
            if installed_only and not installed:
                continue
            items.append(
                {
                    "id": pack_id,
                    "name": reg_entry.get("name", pack_id),
                    "tier": entry_tier,
                    "kind": reg_entry.get("kind", "zim"),
                    "size_mb": round(reg_entry.get("size_bytes", 0) / (1024 * 1024)),
                    "filename": p.name,
                    "url": reg_entry.get("source", ""),
                    "sha256": reg_entry.get("sha256", ""),
                    "description": reg_entry.get("description", "Custom offline imported pack"),
                    "tags": ["custom", "usb-import"],
                    "installed": installed,
                    "installed_path": reg_entry["path"],
                    "installed_sha256": reg_entry.get("sha256", ""),
                    "installed_size_bytes": reg_entry.get("size_bytes", 0),
                }
            )

        items.sort(key=lambda x: (x["tier"], x["id"]))
        return items

    def install_pack(
        self,
        pack_id: str,
        *,
        storage_dir: str | Path | None = None,
        expected_sha256: str = "",
        dry_run: bool = False,
        force: bool = False,
        progress_cb: Callable[[int, int | None], None] | None = None,
    ) -> PackOperationResult:
        """
        @brief Download (`http`/`https`/`file` URL), verify SHA-256, and register a catalog pack.
        @param pack_id Catalog pack ID to install.
        @param storage_dir Optional explicit destination directory overriding tier routing.
        @param expected_sha256 Optional CLI SHA-256 override taking precedence over catalog digest.
        @param dry_run When `True`, report download URL and destination without writing disk.
        @param force When `True`, re-download even if the destination archive already exists.
        @param progress_cb Optional callback invoked as `progress_cb(downloaded_bytes, total_bytes)`.
        @return `PackOperationResult` describing `"installed"`, `"skipped"`, or `"dry-run"`.
        @note Streams directly to `<dest>.part` while computing SHA-256 on the fly, then
              commits atomically via `os.replace` only after digest verification succeeds.
        @warning Raises `KeyError` for unknown pack IDs, `ValueError` for missing URLs or
                 SHA-256 mismatches (cleaning up `.part` on any exception), and network/IO errors
                 on download failure.
        """
        pdef = self.catalog.get(pack_id)
        if pdef is None:
            raise KeyError(f"Unknown pack ID '{pack_id}'. Run `ordnance-packs list` to view available packs.")
        if pdef.tier == 0:
            return PackOperationResult(
                pack_id=pack_id,
                action="skipped",
                path=str(self.tier0_dir),
                tier=0,
                kind=pdef.kind,
                detail="Tier 0 core reference is baked into OrdnanceOS.",
            )
        if not pdef.url:
            raise ValueError(f"Pack '{pack_id}' has no download URL; import offline via USB.")

        dest_dir = self.target_dir_for(
            pdef.tier, pdef.kind, storage_dir=Path(storage_dir) if storage_dir else None
        )
        dest_file = dest_dir / pdef.filename
        if dest_file.exists() and not force:
            sha = compute_sha256(dest_file)
            return PackOperationResult(
                pack_id=pack_id,
                action="skipped",
                path=str(dest_file),
                sha256=sha,
                size_bytes=dest_file.stat().st_size,
                tier=pdef.tier,
                kind=pdef.kind,
                detail="Already installed (pass --force to re-download).",
            )

        if dry_run:
            return PackOperationResult(
                pack_id=pack_id,
                action="dry-run",
                path=str(dest_file),
                tier=pdef.tier,
                kind=pdef.kind,
                detail=f"Would download {pdef.url} (~{pdef.size_mb} MB) to {dest_file}",
            )

        dest_dir.mkdir(parents=True, exist_ok=True)
        tmp_file = dest_file.with_suffix(dest_file.suffix + ".part")
        digest = hashlib.sha256()
        downloaded = 0

        try:
            with urllib.request.urlopen(pdef.url, timeout=60) as resp, tmp_file.open("wb") as out:
                total_hdr = resp.headers.get("Content-Length")
                total_bytes = int(total_hdr) if total_hdr and total_hdr.isdigit() else None
                while True:
                    chunk = resp.read(CHUNK_SIZE)
                    if not chunk:
                        break
                    out.write(chunk)
                    digest.update(chunk)
                    downloaded += len(chunk)
                    if progress_cb:
                        progress_cb(downloaded, total_bytes)

            actual_sha = digest.hexdigest()
            check_sha = (expected_sha256 or pdef.sha256).strip().lower()
            if check_sha and actual_sha != check_sha:
                tmp_file.unlink(missing_ok=True)
                raise ValueError(
                    f"SHA-256 verification failed for '{pack_id}': expected {check_sha}, got {actual_sha}"
                )

            os.replace(tmp_file, dest_file)
        except Exception:
            tmp_file.unlink(missing_ok=True)
            raise

        self._record_installed(
            pack_id=pack_id,
            name=pdef.name,
            tier=pdef.tier,
            kind=pdef.kind,
            path=dest_file,
            sha256=actual_sha,
            source=pdef.url,
        )
        return PackOperationResult(
            pack_id=pack_id,
            action="installed",
            path=str(dest_file),
            sha256=actual_sha,
            size_bytes=dest_file.stat().st_size,
            tier=pdef.tier,
            kind=pdef.kind,
        )

    def _match_catalog_by_filename(self, filename: str) -> PackDefinition | None:
        """
        @brief Match an imported USB archive filename against built-in/override catalog definitions.
        @param filename Basename of the candidate `.zim`, `.pmtiles`, or `.mbtiles` file.
        @return Matching `PackDefinition` if found, otherwise `None`.
        """
        for pdef in self.catalog.values():
            if pdef.filename == filename:
                return pdef
        return None

    def import_from_usb(
        self,
        source: str | Path,
        *,
        pack_id: str | None = None,
        tier: int | None = None,
        storage_dir: str | Path | None = None,
        verify_checksum: bool = True,
        move: bool = False,
        dry_run: bool = False,
    ) -> list[PackOperationResult]:
        """
        @brief Import one or more ZIM / PMTiles / MBTiles packs offline from a USB drive or file.
        @param source USB mount directory (recursively scanned) or a single pack archive file.
        @param pack_id Explicit pack ID override (honored when importing a single file).
        @param tier Optional explicit tier override (`1` or `2`); falls back to manifest, catalog, or `1`.
        @param storage_dir Optional explicit destination directory overriding tier routing.
        @param verify_checksum When `True` (default), verify computed SHA-256 against expected digest.
        @param move When `True`, move files off USB instead of staging an atomic copy.
        @param dry_run When `True`, hash and verify sources without writing destination directories or registry.
        @return List of `PackOperationResult` objects (one per discovered pack file).
        @note Expected SHA-256 precedence: `ordnance-usb-manifest.toml` -> `<file>.sha256` sidecar -> catalog digest.
        @note Non-move imports copy to `<dest>.part` and commit atomically via `os.replace`.
        @warning Raises `FileNotFoundError` if `source` does not exist, or `ValueError` if no
                 supported pack files are found, an unsupported extension is supplied, or a
                 SHA-256 checksum mismatch is detected.
        """
        src_path = Path(source)
        if not src_path.exists():
            raise FileNotFoundError(f"USB import source not found: {src_path}")

        manifest_entries: dict[str, dict[str, Any]] = {}
        files_to_import: list[Path] = []

        if src_path.is_file():
            files_to_import.append(src_path)
        else:
            manifest_file = src_path / "ordnance-usb-manifest.toml"
            if manifest_file.is_file():
                raw = tomllib.loads(manifest_file.read_text(encoding="utf-8"))
                for item in raw.get("packs", []):
                    fname = str(item.get("filename", ""))
                    if fname:
                        manifest_entries[fname] = item
            for candidate in sorted(src_path.rglob("*")):
                if candidate.is_file() and candidate.suffix.lower() in SUPPORTED_EXTENSIONS:
                    files_to_import.append(candidate)

        if not files_to_import:
            raise ValueError(
                f"No supported pack files ({', '.join(sorted(SUPPORTED_EXTENSIONS))}) found in {src_path}"
            )

        results: list[PackOperationResult] = []
        for fpath in files_to_import:
            ext = fpath.suffix.lower()
            if ext not in SUPPORTED_EXTENSIONS:
                raise ValueError(f"Unsupported pack file extension: {fpath.name}")

            kind = SUPPORTED_EXTENSIONS[ext]
            manifest_meta = manifest_entries.get(fpath.name, {})
            matched_def = self._match_catalog_by_filename(fpath.name)

            resolved_id = (
                pack_id
                if (pack_id and len(files_to_import) == 1)
                else str(manifest_meta.get("id") or (matched_def.id if matched_def else fpath.stem))
            )
            resolved_tier = (
                tier
                if tier is not None
                else int(manifest_meta.get("tier") or (matched_def.tier if matched_def else 1))
            )
            resolved_name = str(
                manifest_meta.get("name") or (matched_def.name if matched_def else fpath.stem)
            )

            expected_sha = (
                str(manifest_meta.get("sha256", "")).strip().lower()
                or _read_sidecar_sha256(fpath)
                or (matched_def.sha256.strip().lower() if matched_def else "")
            )

            actual_sha = compute_sha256(fpath)
            if verify_checksum and expected_sha and actual_sha != expected_sha:
                raise ValueError(
                    f"USB checksum mismatch for {fpath.name}: expected {expected_sha}, got {actual_sha}"
                )

            dest_dir = self.target_dir_for(
                resolved_tier, kind, storage_dir=Path(storage_dir) if storage_dir else None
            )
            dest_file = dest_dir / fpath.name

            if dry_run:
                results.append(
                    PackOperationResult(
                        pack_id=resolved_id,
                        action="dry-run",
                        path=str(dest_file),
                        sha256=actual_sha,
                        size_bytes=fpath.stat().st_size,
                        tier=resolved_tier,
                        kind=kind,
                        detail=f"Would {'move' if move else 'copy'} {fpath} -> {dest_file}",
                    )
                )
                continue

            dest_dir.mkdir(parents=True, exist_ok=True)
            if move:
                shutil.move(str(fpath), str(dest_file))
            else:
                tmp_dest = dest_file.with_suffix(dest_file.suffix + ".part")
                shutil.copy2(fpath, tmp_dest)
                os.replace(tmp_dest, dest_file)

            self._record_installed(
                pack_id=resolved_id,
                name=resolved_name,
                tier=resolved_tier,
                kind=kind,
                path=dest_file,
                sha256=actual_sha,
                source=f"usb:{fpath}",
            )
            results.append(
                PackOperationResult(
                    pack_id=resolved_id,
                    action="imported",
                    path=str(dest_file),
                    sha256=actual_sha,
                    size_bytes=dest_file.stat().st_size,
                    tier=resolved_tier,
                    kind=kind,
                    detail="verified" if expected_sha else "imported (checksum recorded)",
                )
            )

        return results

    def export_to_usb(
        self,
        dest_dir: str | Path,
        pack_ids: list[str] | None = None,
        *,
        dry_run: bool = False,
    ) -> list[PackOperationResult]:
        """
        @brief Export installed packs, `.sha256` sidecars, and `ordnance-usb-manifest.toml` to USB media.
        @param dest_dir Target USB directory path (created if needed unless `dry_run=True`).
        @param pack_ids Specific installed pack IDs to export; defaults to all registered packs.
        @param dry_run When `True`, validate registry/files and return planned operations without copying.
        @return List of `PackOperationResult` entries (`"exported"` or `"dry-run"`).
        @note Produces a self-contained sneakernet bundle verifiable on any receiving air-gapped
              OrdnanceOS station via `ordnance-packs import <usb-dir>`.
        @warning Raises `KeyError` if a requested pack ID is not installed or `FileNotFoundError`
                 if its registered file is missing on disk.
        """
        registry = self.load_registry()
        target_ids = pack_ids if pack_ids else sorted(registry.keys())
        out_root = Path(dest_dir)
        manifest_lines = [
            "# OrdnanceOS Offline USB Pack Bundle",
            f'generated_at = "{datetime.now(timezone.utc).isoformat()}"',
            "",
        ]
        results: list[PackOperationResult] = []

        for pid in target_ids:
            entry = registry.get(pid)
            if entry is None:
                raise KeyError(f"Pack '{pid}' is not installed.")
            src = Path(entry["path"])
            if not src.is_file():
                raise FileNotFoundError(f"Installed pack file missing on disk: {src}")

            dest_file = out_root / src.name
            sha = entry.get("sha256") or compute_sha256(src)
            manifest_lines.extend(
                [
                    "[[packs]]",
                    f"id = {json.dumps(pid)}",
                    f"name = {json.dumps(entry.get('name', pid))}",
                    f"tier = {int(entry.get('tier', 1))}",
                    f"kind = {json.dumps(entry.get('kind', 'zim'))}",
                    f"filename = {json.dumps(src.name)}",
                    f"sha256 = {json.dumps(sha)}",
                    "",
                ]
            )

            if dry_run:
                results.append(
                    PackOperationResult(
                        pack_id=pid,
                        action="dry-run",
                        path=str(dest_file),
                        sha256=sha,
                        size_bytes=src.stat().st_size,
                        tier=int(entry.get("tier", 1)),
                        kind=entry.get("kind", "zim"),
                    )
                )
                continue

            out_root.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest_file)
            Path(f"{dest_file}.sha256").write_text(f"{sha}  {src.name}\n", encoding="utf-8")
            results.append(
                PackOperationResult(
                    pack_id=pid,
                    action="exported",
                    path=str(dest_file),
                    sha256=sha,
                    size_bytes=dest_file.stat().st_size,
                    tier=int(entry.get("tier", 1)),
                    kind=entry.get("kind", "zim"),
                )
            )

        if not dry_run and results:
            (out_root / "ordnance-usb-manifest.toml").write_text(
                "\n".join(manifest_lines), encoding="utf-8"
            )
        return results

    def verify_packs(self, pack_ids: list[str] | None = None) -> list[VerificationResult]:
        """
        @brief Re-compute streaming SHA-256 digests of installed packs to verify on-disk integrity.
        @param pack_ids Optional list of pack IDs to check; defaults to all registered packs.
        @return List of `VerificationResult` records detailing pass/fail and expected vs actual digests.
        @note Detects unregistered IDs (`"not installed"`), deleted files (`"file missing on disk"`),
              and silent SD-card/USB bit-rot (`"SHA-256 mismatch (corrupted file)"`).
        """
        registry = self.load_registry()
        targets = pack_ids if pack_ids else sorted(registry.keys())
        results: list[VerificationResult] = []

        for pid in targets:
            entry = registry.get(pid)
            if entry is None:
                results.append(
                    VerificationResult(
                        pack_id=pid,
                        path="",
                        ok=False,
                        expected_sha256="",
                        actual_sha256="",
                        reason="not installed",
                    )
                )
                continue

            fpath = Path(entry["path"])
            expected = str(entry.get("sha256", "")).strip().lower()
            if not fpath.is_file():
                results.append(
                    VerificationResult(
                        pack_id=pid,
                        path=str(fpath),
                        ok=False,
                        expected_sha256=expected,
                        actual_sha256="",
                        reason="file missing on disk",
                    )
                )
                continue

            actual = compute_sha256(fpath)
            ok = (not expected) or (actual == expected)
            results.append(
                VerificationResult(
                    pack_id=pid,
                    path=str(fpath),
                    ok=ok,
                    expected_sha256=expected,
                    actual_sha256=actual,
                    reason="ok" if ok else "SHA-256 mismatch (corrupted file)",
                )
            )
        return results

    def remove_pack(self, pack_id: str, *, dry_run: bool = False) -> PackOperationResult:
        """
        @brief Uninstall an installed Tier 1 or Tier 2 pack and remove it from `installed.json`.
        @param pack_id Registered pack ID to uninstall.
        @param dry_run When `True`, report the path that would be removed without deleting it.
        @return `PackOperationResult` with action `"removed"` or `"dry-run"`.
        @warning Raises `KeyError` if `pack_id` is not present in the installed registry.
        """
        registry = self.load_registry()
        entry = registry.get(pack_id)
        if entry is None:
            raise KeyError(f"Pack '{pack_id}' is not installed.")
        fpath = Path(entry["path"])
        if dry_run:
            return PackOperationResult(
                pack_id=pack_id,
                action="dry-run",
                path=str(fpath),
                tier=int(entry.get("tier", 1)),
                kind=entry.get("kind", "zim"),
                detail=f"Would remove {fpath}",
            )
        if fpath.is_file():
            fpath.unlink()
        del registry[pack_id]
        self.save_registry(registry)
        return PackOperationResult(
            pack_id=pack_id,
            action="removed",
            path=str(fpath),
            tier=int(entry.get("tier", 1)),
            kind=entry.get("kind", "zim"),
        )

    def _record_installed(
        self,
        *,
        pack_id: str,
        name: str,
        tier: int,
        kind: str,
        path: Path,
        sha256: str,
        source: str,
    ) -> None:
        """
        @brief Record or update an installed pack entry in `/var/lib/ordnance/packs/installed.json`.
        @param pack_id Resolved pack identifier.
        @param name Human-readable display title.
        @param tier Pack tier (`1` or `2`).
        @param kind Archive format (`"zim"`, `"pmtiles"`, `"mbtiles"`).
        @param path Final committed filesystem path on disk.
        @param sha256 Verified lowercase SHA-256 hex digest.
        @param source Provenance string (upstream URL or `"usb:<source-path>"`).
        @return `None`.
        """
        registry = self.load_registry()
        registry[pack_id] = {
            "id": pack_id,
            "name": name,
            "tier": tier,
            "kind": kind,
            "path": str(path),
            "sha256": sha256,
            "size_bytes": path.stat().st_size if path.is_file() else 0,
            "source": source,
            "installed_at": datetime.now(timezone.utc).isoformat(),
        }
        self.save_registry(registry)
