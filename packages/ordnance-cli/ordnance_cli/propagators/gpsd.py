"""Propagator for gpsd (/etc/default/gpsd) and offline chrony GPS/PPS clock sync."""

from __future__ import annotations

from typing import Any

from .base import ApplyContext, shell_quote


def propagate_gpsd(profile: dict[str, Any], ctx: ApplyContext) -> None:
    gps = profile["hardware"]["gps"]
    devices_list = []
    if gps["enabled"] and gps["device"]:
        devices_list.append(gps["device"])
    if gps["enabled"] and gps["pps_device"]:
        devices_list.append(gps["pps_device"])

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

    # Offline chrony GPS/PPS refclock configuration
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
