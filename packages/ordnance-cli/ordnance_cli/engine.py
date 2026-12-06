"""Core apply & live-state export orchestration engine for OrdnanceOS."""

from __future__ import annotations

import copy
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .propagators import PROPAGATORS, ApplyContext, ChangeRecord
from .schema import DEFAULT_PROFILE, load_ordnancefile, validate_profile
from .serializer import dumps_ordnancefile

ACTIVE_PROFILE_SYS_PATH = "/etc/ordnance/Ordnancefile"


@dataclass
class ApplyResult:
    profile: dict[str, Any]
    dry_run: bool
    changes: list[ChangeRecord] = field(default_factory=list)
    restarted_services: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "profile_name": self.profile["meta"]["profile_name"],
            "dry_run": self.dry_run,
            "changes": [
                {
                    "subsystem": c.subsystem,
                    "path": c.path,
                    "action": c.action,
                    "detail": c.detail,
                    "diff": c.diff,
                }
                for c in self.changes
            ],
            "restarted_services": list(self.restarted_services),
            "warnings": list(self.warnings),
        }


def apply_profile(
    profile: dict[str, Any],
    *,
    root: str | Path = "/",
    user_home: str | Path | None = None,
    dry_run: bool = False,
    no_restart: bool = False,
    only: list[str] | None = None,
) -> ApplyResult:
    """Validate and propagate an in-memory Ordnancefile dictionary."""
    validated = validate_profile(profile)
    ctx = ApplyContext(
        root=Path(root),
        user_home=Path(user_home) if user_home is not None else Path.home(),
        dry_run=dry_run,
        no_restart=no_restart,
    )

    # Always persist canonical state to /etc/ordnance/Ordnancefile (mode 0600 to protect secrets)
    canonical_toml = dumps_ordnancefile(validated, redact_keys=False)
    ctx.write_text(
        ctx.resolve_sys_path(ACTIVE_PROFILE_SYS_PATH),
        canonical_toml,
        subsystem="core",
        mode=0o600,
    )

    selected = list(PROPAGATORS.keys()) if not only else only
    for name in selected:
        if name not in PROPAGATORS:
            raise ValueError(
                f"Unknown subsystem '{name}'. Valid options: {', '.join(PROPAGATORS.keys())}"
            )
        PROPAGATORS[name](validated, ctx)

    restarted = ctx.execute_service_restarts()
    return ApplyResult(
        profile=validated,
        dry_run=dry_run,
        changes=ctx.changes,
        restarted_services=restarted,
        warnings=ctx.warnings,
    )


def apply_ordnancefile(
    path: str | Path,
    *,
    root: str | Path = "/",
    user_home: str | Path | None = None,
    dry_run: bool = False,
    no_restart: bool = False,
    only: list[str] | None = None,
) -> ApplyResult:
    """Load, validate, and apply an Ordnancefile from disk."""
    profile = load_ordnancefile(path)
    return apply_profile(
        profile,
        root=root,
        user_home=user_home,
        dry_run=dry_run,
        no_restart=no_restart,
        only=only,
    )


def _parse_kv_file(path: Path) -> dict[str, str]:
    result: dict[str, str] = {}
    if not path.is_file():
        return result
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        result[k.strip()] = v.strip().strip('"').strip("'")
    return result


def export_live_profile(
    *,
    root: str | Path = "/",
    user_home: str | Path | None = None,
) -> dict[str, Any]:
    """Inspect current live machine state and construct a validated Ordnancefile dict."""
    root_path = Path(root)
    home_path = Path(user_home) if user_home is not None else Path.home()

    def sys_path(abs_p: str) -> Path:
        return root_path / abs_p.lstrip("/")

    # 1. Start from canonical /etc/ordnance/Ordnancefile if present, else defaults
    active_file = sys_path(ACTIVE_PROFILE_SYS_PATH)
    if active_file.is_file():
        profile = load_ordnancefile(active_file, strict_unknown=False)
    else:
        profile = copy.deepcopy(DEFAULT_PROFILE)

    # 2. Overlay live EMCON / Power / Night-Vision state files
    emcon_state = sys_path("/var/lib/ordnance/emcon.state")
    if emcon_state.is_file():
        val = emcon_state.read_text(encoding="utf-8").strip()
        if val in ("normal", "receive-only", "silent"):
            profile["emcon"]["mode"] = val
            if val == "silent":
                profile["emcon"]["kill_wifi"] = True
                profile["emcon"]["kill_bluetooth"] = True
                profile["emcon"]["inhibit_rf_tx"] = True
            elif val == "receive-only":
                profile["emcon"]["kill_wifi"] = True
                profile["emcon"]["kill_bluetooth"] = True
                profile["emcon"]["inhibit_rf_tx"] = True

    power_state = sys_path("/var/lib/ordnance/power.state")
    if power_state.is_file():
        val = power_state.read_text(encoding="utf-8").strip()
        if val in ("performance", "balanced", "survival"):
            profile["emcon"]["power_profile"] = val

    nv_state = sys_path("/var/lib/ordnance/nightvision.state")
    if nv_state.is_file():
        val = nv_state.read_text(encoding="utf-8").strip()
        if val in ("on", "off"):
            profile["emcon"]["night_vision"] = val == "on"

    # 3. Overlay live /etc/default/gpsd
    gpsd_kv = _parse_kv_file(sys_path("/etc/default/gpsd"))
    if gpsd_kv:
        if "START_DAEMON" in gpsd_kv:
            profile["hardware"]["gps"]["enabled"] = gpsd_kv["START_DAEMON"].lower() == "true"
        if "DEVICES" in gpsd_kv and gpsd_kv["DEVICES"]:
            devs = gpsd_kv["DEVICES"].split()
            profile["hardware"]["gps"]["device"] = devs[0]
            if len(devs) > 1:
                profile["hardware"]["gps"]["pps_device"] = devs[1]
        if "GPSD_OPTIONS" in gpsd_kv:
            profile["hardware"]["gps"]["listen_network"] = "-G" in gpsd_kv["GPSD_OPTIONS"].split()
        if "ORDNANCE_GPS_BAUD" in gpsd_kv and gpsd_kv["ORDNANCE_GPS_BAUD"].isdigit():
            profile["hardware"]["gps"]["baud_rate"] = int(gpsd_kv["ORDNANCE_GPS_BAUD"])

    # 4. Overlay live /etc/default/ordnance-rigctld
    rig_kv = _parse_kv_file(sys_path("/etc/default/ordnance-rigctld"))
    if rig_kv:
        if "RIG_MODEL" in rig_kv and rig_kv["RIG_MODEL"].isdigit():
            profile["hardware"]["radio"]["rig_model_id"] = int(rig_kv["RIG_MODEL"])
        if "RIG_DEVICE" in rig_kv and rig_kv["RIG_DEVICE"]:
            profile["hardware"]["radio"]["rig_device"] = rig_kv["RIG_DEVICE"]
        if "RIG_BAUD" in rig_kv and rig_kv["RIG_BAUD"].isdigit():
            profile["hardware"]["radio"]["rig_baud"] = int(rig_kv["RIG_BAUD"])
        if "RIGCTLD_PORT" in rig_kv and rig_kv["RIGCTLD_PORT"].isdigit():
            profile["hardware"]["radio"]["rigctld_port"] = int(rig_kv["RIGCTLD_PORT"])

    # 5. Overlay live KiloCW config if modified directly
    kilocw_file = home_path / ".config/kilocw/config.toml"
    if kilocw_file.is_file():
        try:
            kc = tomllib.loads(kilocw_file.read_text(encoding="utf-8"))
            st = kc.get("station", {})
            if isinstance(st.get("callsign"), str) and st["callsign"]:
                profile["identity"]["callsign"] = st["callsign"]
            if isinstance(st.get("grid_square"), str) and st["grid_square"]:
                profile["identity"]["grid_square"] = st["grid_square"]
            kr = kc.get("keyer", {})
            if isinstance(kr.get("device"), str) and kr["device"]:
                profile["hardware"]["radio"]["keyer_device"] = kr["device"]
            if isinstance(kr.get("wpm"), int):
                profile["hardware"]["radio"]["keyer_wpm"] = kr["wpm"]
        except (tomllib.TOMLDecodeError, OSError):
            pass

    # 6. Overlay Direwolf MYCALL / ADEVICE if present
    dw_file = sys_path("/etc/ordnance/direwolf.conf")
    if dw_file.is_file():
        for line in dw_file.read_text(encoding="utf-8", errors="ignore").splitlines():
            m = re.match(r"^\s*MYCALL\s+([A-Z0-9/-]+?)(?:-(\d+))?\s*$", line)
            if m:
                profile["identity"]["callsign"] = m.group(1)
                if m.group(2):
                    profile["identity"]["ssid"] = int(m.group(2))
            m_ad = re.match(r"^\s*ADEVICE\s+(\S+)\s+(\S+)\s*$", line)
            if m_ad:
                profile["hardware"]["radio"]["audio_input"] = m_ad.group(1)
                profile["hardware"]["radio"]["audio_output"] = m_ad.group(2)

    # 7. Overlay live kiwix-serve.env and offline.conf
    kiwix_kv = _parse_kv_file(sys_path("/etc/ordnance/kiwix-serve.env"))
    if kiwix_kv:
        if "KIWIX_ENABLED" in kiwix_kv:
            profile["offline"]["kiwix_enabled"] = kiwix_kv["KIWIX_ENABLED"].lower() == "true"
        if "SERVE_KIWIX_ON_LAN" in kiwix_kv:
            profile["offline"]["serve_kiwix_on_lan"] = kiwix_kv["SERVE_KIWIX_ON_LAN"].lower() == "true"
        if "KIWIX_PORT" in kiwix_kv and kiwix_kv["KIWIX_PORT"].isdigit():
            profile["offline"]["kiwix_port"] = int(kiwix_kv["KIWIX_PORT"])
        if "KIWIX_ZIM_DIR" in kiwix_kv and kiwix_kv["KIWIX_ZIM_DIR"]:
            profile["offline"]["zim_dir"] = kiwix_kv["KIWIX_ZIM_DIR"]

    offline_kv = _parse_kv_file(sys_path("/etc/ordnance/offline.conf"))
    if offline_kv:
        if "REQUIRED_PACKS" in offline_kv:
            profile["offline"]["required_packs"] = [
                p for p in offline_kv["REQUIRED_PACKS"].split() if p
            ]
        if "OSM_FORMAT" in offline_kv and offline_kv["OSM_FORMAT"] in ("pmtiles", "mbtiles"):
            profile["offline"]["osm_format"] = offline_kv["OSM_FORMAT"]
        if "TIER2_ARCHIVE_DIR" in offline_kv and offline_kv["TIER2_ARCHIVE_DIR"]:
            profile["offline"]["tier2_archive_dir"] = offline_kv["TIER2_ARCHIVE_DIR"]

    return validate_profile(profile)
