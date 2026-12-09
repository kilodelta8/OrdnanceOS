"""Headless state controller for OrdnanceOS Control Center, backed by ordnance-cli and ordnance-packs."""

from __future__ import annotations

import copy
import glob
import json
import os
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from ordnance_cli.engine import ApplyResult, apply_profile, export_live_profile
from ordnance_cli.schema import ValidationError, load_ordnancefile, validate_profile
from ordnance_cli.serializer import dumps_ordnancefile
from ordnance_packs.manager import PackManager, PackOperationResult, VerificationResult

from .branding import DEFAULT_THEME_ID, PROPRIETARY_THEMES
from .bus_adapter import OrdnanceBusAdapter
from .diagnostics import (
    build_meshtastic_qr_payload,
    query_chrony_status,
    query_daemon_health,
    query_gpsd_fix,
    query_power_status,
    run_cw_keyer_test,
)

EMCON_MODE_TO_PILL = {
    "normal": "NORMAL",
    "receive-only": "RX-ONLY",
    "silent": "BLACKOUT",
}
PILL_TO_EMCON_MODE = {v: k for k, v in EMCON_MODE_TO_PILL.items()}


class ControlCenterController:
    """Thin state/orchestration layer over ordnance-cli and ordnance-packs."""

    def __init__(
        self,
        *,
        root: str | Path = "/",
        user_home: str | Path | None = None,
        initial_profile_path: str | Path | None = None,
        profiles_dir: str | Path | None = None,
        ipc_dir: str | Path = "/run/ordnance",
    ) -> None:
        self.root = Path(root)
        self.user_home = Path(user_home) if user_home is not None else Path.home()
        self.profiles_dir = Path(profiles_dir) if profiles_dir else self._default_profiles_dir()
        self.bus = OrdnanceBusAdapter(ipc_dir=ipc_dir)
        if initial_profile_path:
            self.profile = load_ordnancefile(initial_profile_path)
        else:
            self.profile = export_live_profile(root=self.root, user_home=self.user_home)

    def _default_profiles_dir(self) -> Path:
        sys_dir = self.root / "etc/ordnance/profiles"
        if sys_dir.is_dir():
            return sys_dir
        repo_profiles = Path(__file__).resolve().parents[3] / "profiles"
        if repo_profiles.is_dir():
            return repo_profiles
        return sys_dir

    def emcon_pill_label(self) -> str:
        return EMCON_MODE_TO_PILL.get(self.profile["emcon"]["mode"], "NORMAL")

    def set_emcon_by_pill(self, pill: str) -> str:
        mode = PILL_TO_EMCON_MODE.get(pill.upper(), "normal")
        self.profile["emcon"]["mode"] = mode
        if mode == "normal":
            self.profile["emcon"]["kill_wifi"] = False
            self.profile["emcon"]["kill_bluetooth"] = False
            self.profile["emcon"]["inhibit_rf_tx"] = False
        elif mode == "receive-only":
            self.profile["emcon"]["kill_wifi"] = True
            self.profile["emcon"]["kill_bluetooth"] = True
            self.profile["emcon"]["inhibit_rf_tx"] = True
        elif mode == "silent":
            self.profile["emcon"]["kill_wifi"] = True
            self.profile["emcon"]["kill_bluetooth"] = True
            self.profile["emcon"]["inhibit_rf_tx"] = True
            self.profile["emcon"]["night_vision"] = True
        bus_reply = self.bus.set_emcon(pill, reason="control-center")
        if bus_reply.get("activate_red_light"):
            self.profile["emcon"]["night_vision"] = True
        return mode

    def reload_live_state(self) -> dict[str, Any]:
        self.profile = export_live_profile(root=self.root, user_home=self.user_home)
        return self.profile

    def import_file(self, path: str | Path) -> dict[str, Any]:
        self.profile = load_ordnancefile(path)
        return self.profile

    def list_saved_profiles(self) -> list[dict[str, str]]:
        """List available .Ordnancefile templates in the profiles directory."""
        found: list[dict[str, str]] = []
        if not self.profiles_dir.is_dir():
            return found
        for p in sorted(self.profiles_dir.glob("*.Ordnancefile")):
            name = p.stem
            desc = ""
            try:
                loaded = load_ordnancefile(p)
                name = loaded["meta"]["profile_name"]
                desc = loaded["meta"]["description"]
            except Exception:
                desc = "(invalid Ordnancefile)"
            found.append({"name": name, "description": desc, "path": str(p)})
        return found

    def export_toml(self, *, redact_keys: bool = True) -> str:
        validated = validate_profile(self.profile)
        return dumps_ordnancefile(validated, redact_keys=redact_keys)

    def export_to_file(self, path: str | Path, *, redact_keys: bool = True) -> Path:
        out = Path(path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(self.export_toml(redact_keys=redact_keys), encoding="utf-8")
        return out

    def get_value(self, dotted_path: str) -> Any:
        node: Any = self.profile
        for part in dotted_path.split("."):
            node = node[part]
        return node

    def set_value(self, dotted_path: str, value: Any) -> None:
        parts = dotted_path.split(".")
        node: Any = self.profile
        for part in parts[:-1]:
            node = node[part]
        node[parts[-1]] = value

    def validate(self) -> dict[str, Any]:
        self.profile = validate_profile(self.profile)
        return self.profile

    def preview_apply(self) -> ApplyResult:
        """Run a non-destructive dry-run via ordnance-cli."""
        validated = self.validate()
        return apply_profile(
            validated,
            root=self.root,
            user_home=self.user_home,
            dry_run=True,
            no_restart=True,
        )

    def preview_diff_text(self) -> str:
        """Return a human-readable --dry-run unified diff preview of all planned file changes."""
        res = self.preview_apply()
        lines = [f"Dry-Run Diff Preview for profile '{res.profile['meta']['profile_name']}':", ""]
        changed = [c for c in res.changes if c.action in ("create", "update")]
        if not changed:
            lines.append("No configuration file changes required (system matches profile).")
        for c in changed:
            lines.append(f"=== [{c.subsystem}] {c.action.upper()}: {c.path} ===")
            if c.diff:
                lines.append(c.diff.rstrip())
            lines.append("")
        for warn in res.warnings:
            lines.append(f"WARNING: {warn}")
        return "\n".join(lines).rstrip() + "\n"

    def apply(self, *, no_restart: bool = False, use_pkexec_if_needed: bool = True) -> ApplyResult:
        """Apply current settings via ordnance-cli (escalating with pkexec if writing /etc as non-root)."""
        validated = self.validate()

        if (
            use_pkexec_if_needed
            and str(self.root) == "/"
            and hasattr(os, "geteuid")
            and os.geteuid() != 0
        ):
            return self._apply_via_pkexec(validated, no_restart=no_restart)

        return apply_profile(
            validated,
            root=self.root,
            user_home=self.user_home,
            dry_run=False,
            no_restart=no_restart,
        )

    def _apply_via_pkexec(self, validated: dict[str, Any], *, no_restart: bool) -> ApplyResult:
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".Ordnancefile", encoding="utf-8", delete=False
        ) as tf:
            tf.write(dumps_ordnancefile(validated, redact_keys=False))
            tmp_path = Path(tf.name)

        try:
            cmd = ["pkexec", "ordnance-apply", "--json", "--home", str(self.user_home)]
            if no_restart:
                cmd.append("--no-restart")
            cmd.append(str(tmp_path))
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
            if proc.returncode != 0:
                raise RuntimeError(
                    proc.stderr.strip() or proc.stdout.strip() or f"pkexec exited {proc.returncode}"
                )
            data = json.loads(proc.stdout)
            from ordnance_cli.propagators.base import ChangeRecord

            changes = [
                ChangeRecord(
                    subsystem=c["subsystem"],
                    path=c["path"],
                    action=c["action"],
                    detail=c.get("detail", ""),
                    diff=c.get("diff", ""),
                )
                for c in data.get("changes", [])
            ]
            return ApplyResult(
                profile=validated,
                dry_run=False,
                changes=changes,
                restarted_services=data.get("restarted_services", []),
                warnings=data.get("warnings", []),
            )
        finally:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass

    # -----------------------------------------------------------------------
    # Live Diagnostics, GPS->Grid Sync, USB Mapper, QR & CW Keyer Test
    # -----------------------------------------------------------------------
    def get_dashboard_status(self) -> dict[str, Any]:
        return {
            "emcon_pill": self.emcon_pill_label(),
            "gps": query_gpsd_fix(),
            "chrony": query_chrony_status(),
            "power": query_power_status(root=self.root),
            "daemons": query_daemon_health(),
        }

    def sync_grid_from_gps(self, gps_fix: dict[str, Any] | None = None) -> tuple[bool, str]:
        """Update identity.grid_square from live GPSD fix (or injected fix dict for tests)."""
        fix = gps_fix if gps_fix is not None else query_gpsd_fix()
        grid = str(fix.get("grid_square", "")).strip()
        if not grid:
            return False, fix.get("error") or "No valid GPS fix available to compute Maidenhead grid."
        self.profile["identity"]["grid_square"] = grid
        return True, f"Synced Maidenhead Grid Square from GPS: {grid}"

    def bind_usb_device(self, role: str, usb_serial: str, device_path: str = "") -> None:
        """Bind a scanned USB serial device to a persistent /dev/ordnance-* role."""
        if role == "rig":
            self.profile["hardware"]["radio"]["rig_usb_serial"] = usb_serial
            self.profile["hardware"]["radio"]["rig_device"] = "/dev/ordnance-rig"
        elif role == "keyer":
            self.profile["hardware"]["radio"]["keyer_usb_serial"] = usb_serial
            self.profile["hardware"]["radio"]["keyer_device"] = "/dev/ordnance-keyer"
        elif role == "mesh":
            self.profile["mesh"]["meshtastic"]["usb_serial"] = usb_serial
            self.profile["mesh"]["meshtastic"]["device"] = "/dev/ordnance-mesh"
        elif role == "gps":
            self.profile["hardware"]["gps"]["usb_serial"] = usb_serial
            self.profile["hardware"]["gps"]["device"] = "/dev/ordnance-gps"
        else:
            raise ValueError(f"Unsupported USB bind role: {role}")

    def generate_meshtastic_qr(self) -> dict[str, str]:
        mt = self.profile["mesh"]["meshtastic"]
        return build_meshtastic_qr_payload(
            channel_name=mt["channel_name"],
            channel_psk=mt["channel_psk"],
            region=mt["region"],
            modem_preset=mt["modem_preset"],
        )

    def test_cw_keyer(self) -> dict[str, Any]:
        radio = self.profile["hardware"]["radio"]
        ident = self.profile["identity"]
        return run_cw_keyer_test(
            device=radio["keyer_device"],
            wpm=int(radio["keyer_wpm"]),
            callsign=ident["callsign"],
        )

    def discover_hardware(self) -> dict[str, Any]:
        try:
            proc = subprocess.run(
                ["ordnance-udev-helper", "--json"],
                capture_output=True,
                text=True,
                timeout=5,
            )
            if proc.returncode == 0:
                return json.loads(proc.stdout)
        except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError):
            pass

        symlinks = {}
        for role in ("rig", "keyer", "mesh", "gps"):
            link = Path(f"/dev/ordnance-{role}")
            symlinks[role] = {
                "symlink": str(link),
                "target": str(link.resolve()) if link.exists() else None,
                "present": link.exists(),
            }
        serials = []
        for pattern in ("/dev/ttyUSB*", "/dev/ttyACM*", "/dev/cu.usb*"):
            for dev in sorted(glob.glob(pattern)):
                serials.append(
                    {
                        "device": dev,
                        "vendor_id": "",
                        "product_id": "",
                        "serial": "",
                        "model": Path(dev).name,
                        "interface": "",
                    }
                )
        return {"symlinks": symlinks, "serial_devices": serials}

    def discover_audio_devices(self) -> dict[str, list[str]]:
        inputs = ["default"]
        outputs = ["default"]
        for cmd, target in ((["arecord", "-L"], inputs), (["aplay", "-L"], outputs)):
            try:
                proc = subprocess.run(cmd, capture_output=True, text=True, timeout=4)
                if proc.returncode == 0:
                    for line in proc.stdout.splitlines():
                        if line and not line.startswith((" ", "\t")):
                            if line.startswith(("plughw:", "hw:", "pulse", "pipewire")):
                                if line not in target:
                                    target.append(line)
            except (OSError, subprocess.TimeoutExpired):
                pass
        return {"inputs": inputs, "outputs": outputs}

    def clone_profile(self) -> dict[str, Any]:
        return copy.deepcopy(self.profile)

    # -----------------------------------------------------------------------
    # Tiered Offline Data System (ordnance-packs) integration
    # -----------------------------------------------------------------------
    def _pack_manager(self) -> PackManager:
        off = self.profile["offline"]
        zim_dir = self.root / off["zim_dir"].lstrip("/") if str(self.root) != "/" else Path(off["zim_dir"])
        maps_dir = (
            self.root / off["osm_tiles_dir"].lstrip("/")
            if str(self.root) != "/"
            else Path(off["osm_tiles_dir"])
        )
        tier2_dir = (
            self.root / off["tier2_archive_dir"].lstrip("/")
            if str(self.root) != "/"
            else Path(off["tier2_archive_dir"])
        )
        return PackManager(root=self.root, zim_dir=zim_dir, maps_dir=maps_dir, tier2_dir=tier2_dir)

    def list_packs(self, *, tier: int | None = None) -> list[dict[str, Any]]:
        required_set = set(self.profile["offline"].get("required_packs", []))
        packs = self._pack_manager().list_packs(tier=tier)
        for p in packs:
            p["required"] = p["id"] in required_set
        return packs

    def set_pack_required(self, pack_id: str, required: bool) -> list[str]:
        req = list(self.profile["offline"].get("required_packs", []))
        if required and pack_id not in req:
            req.append(pack_id)
        elif not required and pack_id in req:
            req.remove(pack_id)
        self.profile["offline"]["required_packs"] = req
        return req

    def import_packs_from_usb(
        self, source: str | Path, *, verify_checksum: bool = True
    ) -> list[PackOperationResult]:
        return self._pack_manager().import_from_usb(source, verify_checksum=verify_checksum)

    def verify_installed_packs(self) -> list[VerificationResult]:
        return self._pack_manager().verify_packs()

    # -----------------------------------------------------------------------
    # Proprietary Desktop Theme Profiles (Red-Shift / Woodland / Slate)
    # -----------------------------------------------------------------------
    def list_themes(self) -> list[dict[str, str]]:
        active = self.get_active_theme()
        out: list[dict[str, str]] = []
        for tid, meta in PROPRIETARY_THEMES.items():
            item = dict(meta)
            item["active"] = "true" if tid == active else "false"
            out.append(item)
        return out

    def get_active_theme(self) -> str:
        sf = self.root / "var/lib/ordnance/theme.state"
        if sf.is_file():
            val = sf.read_text(encoding="utf-8").strip()
            if val in PROPRIETARY_THEMES:
                return val
        return DEFAULT_THEME_ID

    def apply_theme(self, theme_id: str, *, dry_run: bool = False) -> dict[str, Any]:
        if theme_id not in PROPRIETARY_THEMES:
            raise ValueError(f"Unknown theme '{theme_id}'")
        theme_bin = (
            Path(__file__).resolve().parents[3] / "packages/ordnance-core/bin/ordnance-theme"
        )
        cmd_bin = str(theme_bin) if theme_bin.is_file() else "ordnance-theme"
        cmd = [
            cmd_bin,
            "--root",
            str(self.root),
            "--home",
            str(self.user_home),
            "apply",
            theme_id,
            "--json",
        ]
        if dry_run:
            cmd.append("--dry-run")
        if str(self.root) != "/":
            cmd.append("--no-desktop")
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
            if proc.returncode == 0 and proc.stdout.strip():
                return json.loads(proc.stdout)
        except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError):
            pass

        # Fallback: persist state file directly
        if not dry_run:
            sf = self.root / "var/lib/ordnance/theme.state"
            sf.parent.mkdir(parents=True, exist_ok=True)
            sf.write_text(f"{theme_id}\n", encoding="utf-8")
        meta = PROPRIETARY_THEMES[theme_id]
        return {"ok": True, "theme_id": theme_id, "name": meta["name"], "dry_run": dry_run}
