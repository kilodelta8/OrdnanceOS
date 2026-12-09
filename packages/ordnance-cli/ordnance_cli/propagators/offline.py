#==========================================
# @author: John S. Durham
# @date: 2026-12-09
# @file: offline.py
# @description: Propagator for offline knowledge (kiwix-serve), required Tier 0/1/2 packs, OSM vector tiles, and EAS monitoring.
# @andMore: OrdnanceOS (packages/ordnance-cli/ordnance_cli/propagators/offline.py); clamps kiwix-serve bind address to 127.0.0.1 under EMCON silent/receive-only even if serve_kiwix_on_lan=true, and audits /var/lib/ordnance/packs/installed.json for missing required packs; GPL-3.0-or-later.
#==========================================

"""
@brief Propagator for offline knowledge (`kiwix-serve`), `ordnance-packs` requirements,
       OSM vector tiles, and NOAA Weather Radio / EAS monitoring.
@note Writes `/etc/ordnance/kiwix-serve.env` and `/etc/ordnance/offline.conf`, then
      audits `/var/lib/ordnance/packs/installed.json` and `/usr/share/ordnance/tier0`
      to warn operators about any missing offline packs declared in `offline.required_packs`.
@warning EMCON LAN-isolation invariant: during `silent` or `receive-only` EMCON modes,
         `KIWIX_BIND_ADDRESS` is forced to `127.0.0.1` regardless of `serve_kiwix_on_lan`
         so the station never exposes a network listener while silent.
"""

from __future__ import annotations

import json
from typing import Any

from .base import ApplyContext, shell_quote


def _check_required_packs(required_packs: list[str], ctx: ApplyContext) -> list[str]:
    """
    @brief Return any required pack IDs not yet installed beneath `ctx.root`.
    @param required_packs List of pack IDs declared in `offline.required_packs`.
    @param ctx Active `ApplyContext` used to resolve system registry and Tier 0 paths.
    @return Ordered list of missing pack IDs (empty list when all requirements are satisfied).
    @note Automatically treats `"tier0-core"` as installed whenever `/usr/share/ordnance/tier0`
          exists as a directory under `ctx.root`, and tolerates missing or corrupt
          `/var/lib/ordnance/packs/installed.json` files without raising.
    """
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
    """
    @brief Write offline knowledge/map/EAS configs, queue restarts, and audit required packs.
    @param profile Validated Ordnancefile v1 dictionary containing `[offline]` and `[emcon]`.
    @param ctx Shared `ApplyContext` for atomic writes, service queuing, and warning emission.
    @return `None`.
    @note Emits actionable non-fatal warnings in `ctx.warnings` when required offline packs
          are missing rather than aborting profile propagation, allowing air-gapped hosts
          to finish configuration and import packs via USB afterwards.
    """
    off = profile["offline"]
    emcon = profile["emcon"]

    # @warning During EMCON silent/receive-only, restrict kiwix-serve to localhost even if LAN serving is requested.
    lan_allowed = off["serve_kiwix_on_lan"] and emcon["mode"] == "normal"
    bind_addr = "0.0.0.0" if lan_allowed else "127.0.0.1"

    zim_list = " ".join(off["zim_files"])
    req_packs = " ".join(off["required_packs"])

    # @brief Write systemd EnvironmentFile consumed by kiwix-serve.service.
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

    # @brief Write general offline map, Tier 2 archive, and EAS monitor configuration.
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

    # @brief Audit offline pack readiness and surface USB/online remediation hint if incomplete.
    missing = _check_required_packs(off["required_packs"], ctx)
    if missing:
        ctx.warnings.append(
            "offline: missing required pack(s): "
            + ", ".join(missing)
            + " (run `ordnance-packs install ...` or `ordnance-packs import <usb-path>`)"
        )
