#==========================================
# @author: John S. Durham
# @date: 2026-12-09
# @file: base.py
# @description: Atomic/idempotent file-writing context, diff generation, helper runner, and systemd restart queue for propagators.
# @andMore: OrdnanceOS (packages/ordnance-cli/ordnance_cli/propagators/base.py); enforces temp-file + os.chmod + os.replace atomicity, strict --dry-run isolation, and --root/--home path redirection for safe chroot/test execution; GPL-3.0-or-later.
#==========================================

"""
@brief Base utilities for OrdnanceOS configuration propagators.
@note Provides `ApplyContext` and `ChangeRecord` so every propagator shares identical
      atomic write semantics, unified diff generation, idempotent no-op detection,
      `--dry-run` guarantees, and bounded-timeout helper/systemd execution.
@warning Never write files directly via `Path.write_text` inside propagators; always
         route writes through `ApplyContext.write_text` so `--dry-run`, permissions,
         and change tracking remain consistent.
"""

from __future__ import annotations

import difflib
import os
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class ChangeRecord:
    """
    @brief Immutable audit record for a single planned or applied propagator action.
    @param subsystem Owning subsystem tag (e.g. `core`, `udev`, `radio`, `systemd`).
    @param path Target file path, helper binary name, or systemd unit name.
    @param action Action category: `"create"`, `"update"`, `"unchanged"`, `"command"`, or `"service"`.
    @param detail Optional concise human-readable detail (e.g. full helper command or `"restart"`).
    @param diff Optional unified diff string computed for `"create"` and `"update"` file writes.
    """

    subsystem: str
    path: str
    action: str  # "create" | "update" | "unchanged" | "command" | "service"
    detail: str = ""
    diff: str = ""


@dataclass
class ApplyContext:
    """
    @brief Shared execution context passed to every subsystem propagator during `ordnance-apply`.
    @param root Filesystem root prefix for system paths (`/etc`, `/var/lib`, `/usr/share`).
    @param user_home Operator home directory for per-user dotfiles (`.fldigi`, `.config/kilocw`, `.reticulum`).
    @param dry_run When `True`, guarantees zero disk mutations, zero subprocesses, and zero restarts.
    @param no_restart When `True`, skips queued systemd reloads/restarts and live EMCON helper calls.
    @param changes Accumulated audit list of `ChangeRecord` entries across the apply run.
    @param services_to_restart Deduplicated queue of systemd units pending reload/restart.
    @param warnings Non-fatal diagnostic warnings surfaced on `stderr` or in JSON output.
    """

    root: Path = Path("/")
    user_home: Path = field(default_factory=lambda: Path.home())
    dry_run: bool = False
    no_restart: bool = False
    changes: list[ChangeRecord] = field(default_factory=list)
    services_to_restart: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def resolve_sys_path(self, absolute_path: str) -> Path:
        """
        @brief Map a system absolute path (e.g. `/etc/default/gpsd`) under `self.root`.
        @param absolute_path Canonical POSIX absolute path string.
        @return `Path` rooted beneath `self.root`.
        @note Leading slashes are stripped so `Path.__truediv__` never escapes `self.root`
              during staged `--root` builds or unit tests.
        """
        rel = absolute_path.lstrip("/")
        return self.root / rel

    def resolve_user_path(self, relative_path: str) -> Path:
        """
        @brief Map a per-user config path beneath `self.user_home`.
        @param relative_path Home-relative path such as `.config/kilocw/config.toml`.
        @return `Path` rooted beneath `self.user_home`.
        """
        return self.user_home / relative_path.lstrip("/")

    def write_text(
        self,
        target: Path,
        content: str,
        *,
        subsystem: str,
        mode: int = 0o644,
    ) -> str:
        """
        @brief Atomically write UTF-8 text if content changed, respecting `dry_run`.
        @param target Destination file path (typically resolved via `resolve_sys_path`/`resolve_user_path`).
        @param content Full desired UTF-8 file contents.
        @param subsystem Subsystem label recorded in the emitted `ChangeRecord`.
        @param mode POSIX permission bits applied to the staging file before atomic rename
                    (use `0o600` for secret-bearing files like `/etc/ordnance/Ordnancefile`,
                    `meshtastic.yaml`, `mesh-bridge.toml`, `opentakserver.yml`, and `.reticulum/config`).
        @return Action string: `"unchanged"`, `"create"`, or `"update"`.
        @note Guarantees idempotency: if `target` already exists with identical UTF-8 content,
              no temp file is created and `"unchanged"` is returned so services are not
              unnecessarily restarted.
        @note Atomicity protocol: writes `<target>.ordnance.tmp`, applies `os.chmod(tmp, mode)`,
              and swaps into place with `os.replace(tmp, target)`.
        @warning When `self.dry_run` is `True`, records the diff and planned action and returns
                 immediately without creating parent directories or writing any file.
        """
        if target.exists():
            try:
                existing = target.read_text(encoding="utf-8")
            except OSError:
                existing = ""
            if existing == content:
                self.changes.append(ChangeRecord(subsystem, str(target), "unchanged"))
                return "unchanged"
            action = "update"
            diff_text = "".join(
                difflib.unified_diff(
                    existing.splitlines(keepends=True),
                    content.splitlines(keepends=True),
                    fromfile=f"a/{target}",
                    tofile=f"b/{target}",
                )
            )
        else:
            action = "create"
            diff_text = "".join(
                difflib.unified_diff(
                    [],
                    content.splitlines(keepends=True),
                    fromfile="/dev/null",
                    tofile=f"b/{target}",
                )
            )

        self.changes.append(ChangeRecord(subsystem, str(target), action, diff=diff_text))
        if self.dry_run:
            return action

        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(target.suffix + ".ordnance.tmp")
        tmp.write_text(content, encoding="utf-8")
        try:
            os.chmod(tmp, mode)
        except OSError:
            pass
        os.replace(tmp, target)
        return action

    def queue_service_restart(self, service_name: str) -> None:
        """
        @brief Enqueue a systemd unit for deferred reload/restart after all propagators finish.
        @param service_name Full systemd unit name (e.g. `gpsd.service`, `kiwix-serve.service`).
        @return `None`.
        @note Deduplicates repeated queue requests while preserving first-queued order.
        """
        if service_name not in self.services_to_restart:
            self.services_to_restart.append(service_name)

    def run_helper(
        self,
        cmd: list[str],
        *,
        subsystem: str,
        env_extra: dict[str, str] | None = None,
    ) -> None:
        """
        @brief Execute an external system helper binary with timeout and graceful degradation.
        @param cmd Argv list starting with the executable name (e.g. `["udevadm", "control", "--reload-rules"]`).
        @param subsystem Subsystem tag recorded in `self.changes` and `self.warnings`.
        @param env_extra Optional extra environment variables merged into the child process env.
        @return `None`.
        @note Records a `"command"` `ChangeRecord` and returns immediately during `dry_run`.
        @note Passes `ORDNANCE_ROOT` in the child environment whenever `self.root != "/"`.
        @warning Non-zero exit codes, missing binaries (`FileNotFoundError`), and 15-second
                 timeouts are converted into non-fatal `self.warnings` so missing optional
                 packages on minimal spins do not abort propagation.
        """
        cmd_str = " ".join(cmd)
        self.changes.append(ChangeRecord(subsystem, cmd[0], "command", detail=cmd_str))
        if self.dry_run:
            return
        env = os.environ.copy()
        if str(self.root) != "/":
            env["ORDNANCE_ROOT"] = str(self.root)
        if env_extra:
            env.update(env_extra)
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=15)
            if proc.returncode != 0:
                msg = proc.stderr.strip() or proc.stdout.strip() or f"exit {proc.returncode}"
                self.warnings.append(f"{subsystem}: command `{cmd_str}` failed: {msg}")
        except FileNotFoundError:
            self.warnings.append(f"{subsystem}: helper binary `{cmd[0]}` not installed; skipped")
        except subprocess.TimeoutExpired:
            self.warnings.append(f"{subsystem}: command `{cmd_str}` timed out")

    def execute_service_restarts(self) -> list[str]:
        """
        @brief Reload or restart every queued systemd unit unless suppressed by `no_restart`.
        @return List of service unit names successfully restarted (or planned when `dry_run=True`).
        @note Only restarts units that are currently active or enabled according to `systemctl`,
              avoiding starting disabled services unexpectedly.
        @warning If `systemctl` is unavailable (e.g. containers, chroots, or non-systemd hosts),
                 appends a single warning and aborts remaining restart attempts cleanly.
        """
        restarted: list[str] = []
        if self.no_restart:
            return restarted
        for svc in self.services_to_restart:
            self.changes.append(ChangeRecord("systemd", svc, "service", detail="restart"))
            if self.dry_run:
                restarted.append(svc)
                continue
            try:
                proc = subprocess.run(
                    ["systemctl", "is-active", "--quiet", svc],
                    capture_output=True,
                    timeout=5,
                )
                # @note Restart unit only if it is currently active or enabled on the host.
                enabled = subprocess.run(
                    ["systemctl", "is-enabled", "--quiet", svc],
                    capture_output=True,
                    timeout=5,
                )
                if proc.returncode == 0 or enabled.returncode == 0:
                    res = subprocess.run(
                        ["systemctl", "try-reload-or-restart", svc],
                        capture_output=True,
                        text=True,
                        timeout=15,
                    )
                    if res.returncode == 0:
                        restarted.append(svc)
                    else:
                        self.warnings.append(
                            f"systemd: could not restart {svc}: {res.stderr.strip()}"
                        )
            except FileNotFoundError:
                self.warnings.append("systemd: systemctl not available; service restarts skipped")
                break
            except subprocess.TimeoutExpired:
                self.warnings.append(f"systemd: restart of {svc} timed out")
        return restarted


def shell_quote(value: str) -> str:
    """
    @brief Wrap a string in double quotes suitable for POSIX/systemd `EnvironmentFile` lines.
    @param value Raw string value to quote.
    @return Double-quoted string with backslashes and embedded double quotes escaped.
    """
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'
