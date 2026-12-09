#==========================================
# @author: John S. Durham
# @date: 2026-12-09
# @file: radio.py
# @description: Propagator for amateur/tactical RF applications (fldigi, Direwolf, KiloCW, and Hamlib rigctld).
# @andMore: OrdnanceOS (packages/ordnance-cli/ordnance_cli/propagators/radio.py); enforces EMCON TX-inhibition by commenting Direwolf PTT/TBEACON lines and suppressing direwolf/rigctld service restarts when emcon.mode != "normal" or inhibit_rf_tx=true; GPL-3.0-or-later.
#==========================================

"""
@brief Propagator for RF / Radio apps: `fldigi`, `Direwolf`, `KiloCW`, and Hamlib `rigctld`.
@note Materializes both per-user operator profiles (`~/.fldigi/ordnance-profile.xml`,
      `~/.config/kilocw/config.toml`) and system daemon configurations
      (`/etc/ordnance/direwolf.conf`, `/etc/default/ordnance-rigctld`).
@warning EMCON TX-inhibition invariant: when `emcon.inhibit_rf_tx` is `True` OR
         `emcon.mode != "normal"`, Direwolf PTT lines are commented out, `TBEACON`
         APRS transmissions are suppressed, and neither `direwolf.service` nor
         `rigctld.service` is queued for restart.
"""

from __future__ import annotations

from xml.sax.saxutils import escape as xml_escape
from typing import Any

from .base import ApplyContext, shell_quote


def _build_fldigi_xml(ident: dict[str, Any], radio: dict[str, Any]) -> str:
    """
    @brief Render XML-escaped `~/.fldigi/ordnance-profile.xml` station & Hamlib defaults.
    @param ident Normalized `[identity]` table providing callsign, operator name, locator, and QTH.
    @param radio Validated `[hardware.radio]` table providing PortAudio devices and CAT settings.
    @return UTF-8 XML document string for `fldigi`.
    @note Uses `xml.sax.saxutils.escape` on all free-form strings so punctuation in operator
          names, QTHs, or ALSA/PortAudio device names never corrupts XML structure.
    """
    callsign = xml_escape(ident["callsign"])
    op_name = xml_escape(ident["operator_name"])
    locator = xml_escape(ident["grid_square"])
    qth = xml_escape(ident["qth"])
    audio_in = xml_escape(radio["audio_input"])
    audio_out = xml_escape(radio["audio_output"])
    rig_port = radio["rigctld_port"]

    return "\n".join(
        [
            '<?xml version="1.0" encoding="UTF-8"?>',
            "<!-- Managed by OrdnanceOS (ordnance-apply) -->",
            "<FLDIGI_DEFS>",
            f"  <MYCALL>{callsign}</MYCALL>",
            f"  <MYNAME>{op_name}</MYNAME>",
            f"  <MYLOC>{locator}</MYLOC>",
            f"  <MYQTH>{qth}</MYQTH>",
            f"  <MYANTENNA>Field Portable</MYANTENNA>",
            f"  <PORTAUDIO_CAPTURE>{audio_in}</PORTAUDIO_CAPTURE>",
            f"  <PORTAUDIO_PLAYBACK>{audio_out}</PORTAUDIO_PLAYBACK>",
            f"  <HAMLIB_RIGMODEL>{radio['rig_model_id']}</HAMLIB_RIGMODEL>",
            f"  <HAMLIB_DEVICE>{xml_escape(radio['rig_device'])}</HAMLIB_DEVICE>",
            f"  <HAMLIB_BAUD>{radio['rig_baud']}</HAMLIB_BAUD>",
            f"  <RIGCTLD_HOST>127.0.0.1</RIGCTLD_HOST>",
            f"  <RIGCTLD_PORT>{rig_port}</RIGCTLD_PORT>",
            "</FLDIGI_DEFS>",
            "",
        ]
    )


def _build_direwolf_conf(ident: dict[str, Any], radio: dict[str, Any], emcon: dict[str, Any]) -> str:
    """
    @brief Render `/etc/ordnance/direwolf.conf` for APRS/AX.25 packet soundmodem operation.
    @param ident Normalized `[identity]` table providing callsign, SSID (`0..15`), and grid.
    @param radio Validated `[hardware.radio]` table providing audio devices, PTT, and APRS config.
    @param emcon Validated `[emcon]` table governing RF TX-inhibition.
    @return Direwolf configuration text.
    @warning When `tx_inhibited` is `True` (`emcon.inhibit_rf_tx` or `emcon.mode != "normal"`),
             the `PTT` directive is commented out and `TBEACON` is omitted in favor of an
             explicit `# APRS beaconing disabled (EMCON active)` marker.
    """
    call_with_ssid = (
        f"{ident['callsign']}-{ident['ssid']}" if ident["ssid"] > 0 else ident["callsign"]
    )
    ptt_map = {
        "cat": f"PTT RIG {radio['rig_model_id']} {radio['rig_device']} {radio['rig_baud']}",
        "rts": f"PTT {radio['rig_device']} RTS",
        "dtr": f"PTT {radio['rig_device']} DTR",
        "vox": "# PTT handled via VOX",
        "gpio": "# PTT handled via GPIO (configure pin in local override)",
    }
    ptt_line = ptt_map.get(radio["ptt_method"], "# PTT unconfigured")
    tx_inhibited = emcon["inhibit_rf_tx"] or emcon["mode"] != "normal"

    lines = [
        "# Managed by OrdnanceOS (ordnance-apply)",
        f"# Station: {call_with_ssid} | Grid: {ident['grid_square']} | Freq: {radio['aprs_frequency_mhz']} MHz",
        "",
        f"ADEVICE {radio['audio_input']} {radio['audio_output']}",
        "CHANNEL 0",
        f"MYCALL {call_with_ssid}",
        "MODEM 1200",
        "AGWPORT 8000",
        "KISSPORT 8001",
        f"# {ptt_line}" if tx_inhibited else ptt_line,
        "",
    ]

    if radio["aprs_enabled"] and not tx_inhibited:
        comment = f"[{ident['grid_square']}] {radio['aprs_beacon_comment']}".strip()
        lines.append(
            f'TBEACON DELAY=1:00 EVERY=15:00 SYMBOL="/[" VIA=WIDE1-1,WIDE2-1 COMMENT="{comment}"'
        )
    else:
        reason = "EMCON active" if tx_inhibited else "aprs_enabled = false"
        lines.append(f"# APRS beaconing disabled ({reason})")
    lines.append("")
    return "\n".join(lines)


def _build_kilocw_toml(ident: dict[str, Any], radio: dict[str, Any]) -> str:
    """
    @brief Render `~/.config/kilocw/config.toml` for the KiloCW Morse keyer application.
    @param ident Normalized `[identity]` table providing callsign, operator name, and grid.
    @param radio Validated `[hardware.radio]` table providing keyer device, WPM, and CAT rig config.
    @return TOML configuration text for KiloCW.
    """
    return "\n".join(
        [
            "# Managed by OrdnanceOS (ordnance-apply)",
            "[station]",
            f'callsign = "{ident["callsign"]}"',
            f'operator_name = "{ident["operator_name"]}"',
            f'grid_square = "{ident["grid_square"]}"',
            "",
            "[keyer]",
            f'device = "{radio["keyer_device"]}"',
            f"wpm = {radio['keyer_wpm']}",
            "",
            "[rig]",
            f"model_id = {radio['rig_model_id']}",
            f'device = "{radio["rig_device"]}"',
            f"baud_rate = {radio['rig_baud']}",
            f"rigctld_port = {radio['rigctld_port']}",
            "",
        ]
    )


def _build_rigctld_env(radio: dict[str, Any]) -> str:
    """
    @brief Render `/etc/default/ordnance-rigctld` shell environment variables for Hamlib `rigctld`.
    @param radio Validated `[hardware.radio]` table providing rig model, serial device, baud, and TCP port.
    @return Environment file text sourced by `rigctld.service`.
    """
    return "\n".join(
        [
            "# Managed by OrdnanceOS (ordnance-apply)",
            f"ORDNANCE_RIG_ENABLED={shell_quote('true' if radio['enabled'] else 'false')}",
            f"RIG_MODEL={radio['rig_model_id']}",
            f"RIG_DEVICE={shell_quote(radio['rig_device'])}",
            f"RIG_BAUD={radio['rig_baud']}",
            f"RIGCTLD_PORT={radio['rigctld_port']}",
            "",
        ]
    )


def propagate_radio(profile: dict[str, Any], ctx: ApplyContext) -> None:
    """
    @brief Propagate RF/radio configuration files and queue transmit-safe daemon restarts.
    @param profile Validated Ordnancefile v1 dictionary.
    @param ctx Shared `ApplyContext` handling atomic writes and service restart queuing.
    @return `None`.
    @note Queues `direwolf.service` and `rigctld.service` restarts only when enabled,
          when `emcon.mode == "normal"` and `not emcon.inhibit_rf_tx`, and when the
          corresponding config file was created or updated.
    """
    ident = profile["identity"]
    radio = profile["hardware"]["radio"]
    emcon = profile["emcon"]

    # @brief 1. Per-user fldigi station & Hamlib profile XML.
    fldigi_path = ctx.resolve_user_path(".fldigi/ordnance-profile.xml")
    ctx.write_text(fldigi_path, _build_fldigi_xml(ident, radio), subsystem="fldigi", mode=0o644)

    # @brief 2. System Direwolf APRS/Packet configuration (EMCON TX-gated).
    direwolf_path = ctx.resolve_sys_path("/etc/ordnance/direwolf.conf")
    dw_action = ctx.write_text(
        direwolf_path, _build_direwolf_conf(ident, radio, emcon), subsystem="direwolf", mode=0o644
    )
    if radio["aprs_enabled"] and emcon["mode"] == "normal" and not emcon["inhibit_rf_tx"]:
        if dw_action in ("create", "update"):
            ctx.queue_service_restart("direwolf.service")

    # @brief 3. Per-user KiloCW keyer configuration.
    kilocw_path = ctx.resolve_user_path(".config/kilocw/config.toml")
    ctx.write_text(kilocw_path, _build_kilocw_toml(ident, radio), subsystem="kilocw", mode=0o644)

    # @brief 4. System Hamlib rigctld environment (EMCON TX-gated restart).
    rigctld_path = ctx.resolve_sys_path("/etc/default/ordnance-rigctld")
    rig_action = ctx.write_text(rigctld_path, _build_rigctld_env(radio), subsystem="rigctld", mode=0o644)
    if radio["enabled"] and emcon["mode"] == "normal" and not emcon["inhibit_rf_tx"]:
        if rig_action in ("create", "update"):
            ctx.queue_service_restart("rigctld.service")
