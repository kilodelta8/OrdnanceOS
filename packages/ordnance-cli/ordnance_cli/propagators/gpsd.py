#==========================================
# @author: John S. Durham
# @date: 2026-12-09
# @file: gpsd.py
# @description: Propagator for gpsd (/etc/default/gpsd) and offline chrony GPS/PPS clock synchronization.
# @andMore: OrdnanceOS (packages/ordnance-cli/ordnance_cli/propagators/gpsd.py); enables air-gapped stratum-1/2 time discipline via GPS SHM 0 + optional PPS refclock so FT8/JS8Call/TAK timestamps remain accurate without internet NTP; GPL-3.0-or-later.
#==========================================

"""
@brief Propagator for `gpsd` (`/etc/default/gpsd`) and offline `chrony` GPS/PPS clock sync.
@note GPS reception is receive-only (passive RF) and remains permitted across EMCON modes
      so operators retain offline positioning and stratum-1/2 time discipline for digital
      weak-signal modes (FT8, JS8Call, Winlink) and CoT timestamps.
@warning Only queues `gpsd.service` and `chrony.service` restarts when the generated file
         actually changed (`create` or `update`) and the feature is enabled.
"""

from __future__ import annotations

from typing import Any

from .base import ApplyContext, shell_quote


def propagate_gpsd(profile: dict[str, Any], ctx: ApplyContext) -> None:
    """
    @brief Render `/etc/default/gpsd` and `/etc/chrony/conf.d/ordnance-gps.conf`.
    @param profile Validated Ordnancefile v1 dictionary containing `[hardware.gps]`.
    @param ctx Shared `ApplyContext` managing atomic writes and deferred service restarts.
    @return `None`.
    @note Always passes `-n` to `gpsd` so GPS polling begins immediately at boot (required
          for `chrony` SHM 0 synchronization before any client connects). Adds `-G` only
          when `hardware.gps.listen_network` is explicitly `True`.
    """
    gps = profile["hardware"]["gps"]
    devices_list = []
    if gps["enabled"] and gps["device"]:
        devices_list.append(gps["device"])
    if gps["enabled"] and gps["pps_device"]:
        devices_list.append(gps["pps_device"])

    # @note `-n` forces gpsd to poll immediately without waiting for client connections.
    options = ["-n"]
    if gps["listen_network"]:
        options.append("-G")

    content = "\n".join(
        [
            "# Managed by OrdnanceOS (ordnance-apply)",
            f"START_DAEMON={shell_quote('true' if gps['enabled'] else 'false')}",
            f"USBAUTO={shell_quote('true' if gps['enabled'] else 'false')}",
            f"DEVICES={shell_quote(' '.join(devices_list))}",
            f"GPSD_OPTIONS={shell_quote(' '.join(options))}",
            f"ORDNANCE_GPS_BAUD={gps['baud_rate']}",
            "",
        ]
    )

    target = ctx.resolve_sys_path("/etc/default/gpsd")
    action = ctx.write_text(target, content, subsystem="gpsd", mode=0o644)
    if gps["enabled"] and action in ("create", "update"):
        ctx.queue_service_restart("gpsd.service")

    # @brief Render offline chrony GPS SHM 0 + optional PPS refclock drop-in.
    chrony_lines = [
        "# Managed by OrdnanceOS (ordnance-apply) — Offline GPS/PPS clock synchronization",
    ]
    if gps["enabled"] and gps["chrony_gps_sync"]:
        chrony_lines.append("refclock SHM 0 refid GPS precision 1e-1 offset 0.1 delay 0.2")
        if gps["pps_device"]:
            chrony_lines.append(
                f"refclock PPS {gps['pps_device']} refid PPS lock GPS precision 1e-7 prefer"
            )
    else:
        chrony_lines.append("# Offline GPS chrony sync disabled by active Ordnancefile")
    chrony_lines.append("")

    chrony_target = ctx.resolve_sys_path("/etc/chrony/conf.d/ordnance-gps.conf")
    c_action = ctx.write_text(
        chrony_target, "\n".join(chrony_lines), subsystem="chrony", mode=0o644
    )
    if gps["enabled"] and gps["chrony_gps_sync"] and c_action in ("create", "update"):
        ctx.queue_service_restart("chrony.service")
