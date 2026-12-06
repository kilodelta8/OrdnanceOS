"""Base utilities for OrdnanceOS configuration propagators."""

from __future__ import annotations

import difflib
import os
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class ChangeRecord:
    subsystem: str
    path: str
    action: str  # "create" | "update" | "unchanged" | "command" | "service"
    detail: str = ""
    diff: str = ""


@dataclass
class ApplyContext:
    root: Path = Path("/")
    user_home: Path = field(default_factory=lambda: Path.home())
    dry_run: bool = False
    no_restart: bool = False
    changes: list[ChangeRecord] = field(default_factory=list)
    services_to_restart: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def resolve_sys_path(self, absolute_path: str) -> Path:
        """Map a system absolute path like '/etc/default/gpsd' under self.root."""
        rel = absolute_path.lstrip("/")
        return self.root / rel

    def resolve_user_path(self, relative_path: str) -> Path:
        """Map a path relative to the operator home directory."""
        return self.user_home / relative_path.lstrip("/")

    def write_text(
        self,
        target: Path,
        content: str,
        *,
        subsystem: str,
        mode: int = 0o644,
    ) -> str:
        """Write text atomically if changed, respecting dry_run."""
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
        if service_name not in self.services_to_restart:
            self.services_to_restart.append(service_name)

    def run_helper(
        self,
        cmd: list[str],
        *,
        subsystem: str,
        env_extra: dict[str, str] | None = None,
    ) -> None:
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
                # Restart if active or enabled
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
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'
