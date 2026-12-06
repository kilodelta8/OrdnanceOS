"""Propagator for EMCON radio silence, power profiles, and night vision mode."""

from __future__ import annotations

from typing import Any

from .base import ApplyContext, shell_quote


def propagate_emcon(profile: dict[str, Any], ctx: ApplyContext) -> None:
    emcon = profile["emcon"]

    content = "\n".join(
        [
            "# Managed by OrdnanceOS (ordnance-apply)",
            f"EMCON_MODE={shell_quote(emcon['mode'])}",
            f"KILL_WIFI={shell_quote('true' if emcon['kill_wifi'] else 'false')}",
            f"KILL_BLUETOOTH={shell_quote('true' if emcon['kill_bluetooth'] else 'false')}",
            f"INHIBIT_RF_TX={shell_quote('true' if emcon['inhibit_rf_tx'] else 'false')}",
            f"POWER_PROFILE={shell_quote(emcon['power_profile'])}",
            f"NIGHT_VISION={shell_quote('true' if emcon['night_vision'] else 'false')}",
            f"NIGHT_VISION_INTENSITY={emcon['night_vision_intensity']}",
            "",
        ]
    )
    ctx.write_text(
        ctx.resolve_sys_path("/etc/ordnance/emcon.conf"), content, subsystem="emcon", mode=0o644
    )

    # Persist state files directly so state stays accurate even in staged --root or headless environments
    ctx.write_text(
        ctx.resolve_sys_path("/var/lib/ordnance/emcon.state"),
        f"{emcon['mode']}\n",
        subsystem="emcon",
        mode=0o644,
    )
    ctx.write_text(
        ctx.resolve_sys_path("/var/lib/ordnance/power.state"),
        f"{emcon['power_profile']}\n",
        subsystem="emcon",
        mode=0o644,
    )
    ctx.write_text(
        ctx.resolve_sys_path("/var/lib/ordnance/nightvision.state"),
        f"{'on' if emcon['night_vision'] else 'off'}\n",
        subsystem="emcon",
        mode=0o644,
    )

    if ctx.no_restart:
        return

    # Invoke ordnance-core scripts when applying live (root == '/')
    if str(ctx.root) == "/":
        if emcon["mode"] == "normal":
            ctx.run_helper(["ordnance-emcon", "disable"], subsystem="emcon")
        else:
            ctx.run_helper(["ordnance-emcon", "enable", "--level", emcon["mode"]], subsystem="emcon")
        ctx.run_helper(["ordnance-power", "set", emcon["power_profile"]], subsystem="emcon")
        nv_action = "on" if emcon["night_vision"] else "off"
        ctx.run_helper(
            [
                "ordnance-nightvision",
                nv_action,
                "--intensity",
                str(emcon["night_vision_intensity"]),
            ],
            subsystem="emcon",
        )
