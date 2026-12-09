#==========================================
# @author: John S. Durham
# @date: 2026-12-09
# @file: emcon.py
# @description: Propagator for EMCON radio silence, power profiles, and red-shift night vision state.
# @andMore: OrdnanceOS (packages/ordnance-cli/ordnance_cli/propagators/emcon.py); atomically persists /etc/ordnance/emcon.conf and /var/lib/ordnance/*.state files, and invokes live ordnance-core helpers (ordnance-emcon, ordnance-power, ordnance-nightvision) only when applying against root '/'; GPL-3.0-or-later.
#==========================================

"""
@brief Propagator for EMCON radio silence, power profiles, and night vision mode.
@note Persists both declarative configuration (`/etc/ordnance/emcon.conf`) and live
      runtime state markers (`/var/lib/ordnance/{emcon,power,nightvision}.state`)
      so desktop HUDs, CLI status tools, and `ordnance-export` stay synchronized
      even in staged `--root` or headless environments.
@warning Live hardware helper binaries (`ordnance-emcon`, `ordnance-power`,
         `ordnance-nightvision`) are strictly skipped when `ctx.no_restart` is set,
         `ctx.dry_run` is set, or `ctx.root != "/"`.
"""

from __future__ import annotations

from typing import Any

from .base import ApplyContext, shell_quote


def propagate_emcon(profile: dict[str, Any], ctx: ApplyContext) -> None:
    """
    @brief Write EMCON/power/night-vision configs and optionally invoke live ordnance-core helpers.
    @param profile Validated Ordnancefile v1 dictionary containing the `[emcon]` section.
    @param ctx Shared `ApplyContext` providing atomic writes, dry-run gating, and helper execution.
    @return `None`.
    @note Under `emcon.mode == "normal"`, invokes `ordnance-emcon disable`; under
          `"receive-only"` or `"silent"`, invokes `ordnance-emcon enable --level <mode>`
          to apply rfkill/tx-inhibit policy on the live host.
    """
    emcon = profile["emcon"]

    # @brief Materialize declarative shell-sourceable EMCON configuration.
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

    # @note Persist state files directly so state stays accurate even in staged --root or headless environments.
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

    # @brief Invoke ordnance-core scripts only when applying directly against live root ('/').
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
