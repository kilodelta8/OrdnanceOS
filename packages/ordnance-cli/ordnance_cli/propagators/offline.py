"""Propagator for offline knowledge (kiwix-serve), ordnance-packs requirements, OSM vector tiles, and EAS."""

from __future__ import annotations

import json
from typing import Any

from .base import ApplyContext, shell_quote


def _check_required_packs(required_packs: list[str], ctx: ApplyContext) -> list[str]:
    """Return any required pack IDs that are not yet installed under ctx.root."""
    registry_path = ctx.resolve_sys_path("/var/lib/ordnance/packs/installed.json")
    installed_ids: set[str] = set()
    if registry_path.is_file():
        try:
            data = json.loads(registry_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                installed_ids.update(data.keys())
        except (OSError, json.JSONDecodeError):
            pass

    if ctx.resolve_sys_path("/usr/share/ordnance/tier0").is_dir():
        installed_ids.add("tier0-core")

    return [pid for pid in required_packs if pid not in installed_ids]


def propagate_offline(profile: dict[str, Any], ctx: ApplyContext) -> None:
    off = profile["offline"]
    emcon = profile["emcon"]

    # During EMCON silent/receive-only, restrict kiwix-serve to localhost even if LAN serving is requested
    lan_allowed = off["serve_kiwix_on_lan"] and emcon["mode"] == "normal"
    bind_addr = "0.0.0.0" if lan_allowed else "127.0.0.1"

    zim_list = " ".join(off["zim_files"])
    req_packs = " ".join(off["required_packs"])

    kiwix_env = "\n".join(
        [
            "# Managed by OrdnanceOS (ordnance-apply)",
            f"KIWIX_ENABLED={shell_quote('true' if off['kiwix_enabled'] else 'false')}",
            f"KIWIX_PORT={off['kiwix_port']}",
            f"SERVE_KIWIX_ON_LAN={shell_quote('true' if off['serve_kiwix_on_lan'] else 'false')}",
            f"KIWIX_BIND_ADDRESS={shell_quote(bind_addr)}",
            f"KIWIX_ZIM_DIR={shell_quote(off['zim_dir'])}",
            f"KIWIX_ZIM_FILES={shell_quote(zim_list)}",
            "",
        ]
    )
    k_action = ctx.write_text(
        ctx.resolve_sys_path("/etc/ordnance/kiwix-serve.env"), kiwix_env, subsystem="offline", mode=0o644
    )
    if off["kiwix_enabled"] and k_action in ("create", "update"):
        ctx.queue_service_restart("kiwix-serve.service")

    offline_conf = "\n".join(
        [
            "# Managed by OrdnanceOS (ordnance-apply)",
            f"REQUIRED_PACKS={shell_quote(req_packs)}",
            f"OSM_TILES_DIR={shell_quote(off['osm_tiles_dir'])}",
            f"OSM_FORMAT={shell_quote(off['osm_format'])}",
            f"MAPS_PORT={off['maps_port']}",
            f"TIER2_ARCHIVE_DIR={shell_quote(off['tier2_archive_dir'])}",
            f"EAS_MONITOR_ENABLED={shell_quote('true' if off['eas_monitor_enabled'] else 'false')}",
            f"EAS_FREQUENCY_MHZ={off['eas_frequency_mhz']}",
            f"HF_SCHEDULES_PATH={shell_quote(off['hf_schedules_path'])}",
            "",
        ]
    )
    o_action = ctx.write_text(
        ctx.resolve_sys_path("/etc/ordnance/offline.conf"), offline_conf, subsystem="offline", mode=0o644
    )
    if off["eas_monitor_enabled"] and o_action in ("create", "update"):
        ctx.queue_service_restart("ordnance-eas-monitor.service")

    missing = _check_required_packs(off["required_packs"], ctx)
    if missing:
        ctx.warnings.append(
            "offline: missing required pack(s): "
            + ", ".join(missing)
            + " (run `ordnance-packs install ...` or `ordnance-packs import <usb-path>`)"
        )
