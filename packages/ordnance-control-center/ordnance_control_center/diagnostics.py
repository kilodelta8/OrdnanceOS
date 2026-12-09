#==========================================
# @author: John S. Durham
# @date: 2026-12-09
# @file: diagnostics.py
# @description: Offline station telemetry probes, Maidenhead grid locator conversion, Meshtastic QR generator, and CW keyer hardware checks for OrdnanceOS Control Center.
# @andMore: Package ordnance-control-center (repo kilodelta8/OrdnanceOS); queries local gpsd (127.0.0.1:2947), chronyc, sysfs battery state, and systemd core daemons with zero internet dependency; GPLv3.
#==========================================
"""Live diagnostics, Maidenhead calculation, QR generation, and hardware probes for Control Center.

@brief Provides pure-local hardware and service inspection helpers used across the
       Dashboard, Identity, Radio & Audio, Mesh & TAK, and GPS & Time tabs.
@note All network/socket probes strictly target local loopback services (`gpsd` on
      `127.0.0.1:2947`, `chronyc`, `systemctl`, `qrencode`) with short timeouts so
      the UI remains responsive offline and on non-systemd development hosts.
"""

from __future__ import annotations

import base64
import json
import math
import os
import socket
import subprocess
from pathlib import Path
from typing import Any

## Canonical tuple of OrdnanceOS core tactical systemd units monitored on the Dashboard tab.
CORE_DAEMONS: tuple[str, ...] = (
    "gpsd.service",
    "chrony.service",
    "rigctld.service",
    "direwolf.service",
    "meshtasticd.service",
    "ordnance-mesh-bridge.service",
    "rnsd.service",
    "opentakserver.service",
    "ordnance-cot-bridge.service",
    "kiwix-serve.service",
)


def latlon_to_maidenhead(lat: float, lon: float, *, precision: int = 6) -> str:
    """Convert WGS84 latitude (-90..90) and longitude (-180..180) to Maidenhead locator.

    @brief Computes a 4-, 6-, or 8-character amateur radio Maidenhead grid square
           (Field + Square + optional Subsquare + Extended Square) from WGS84 degrees.
    @param lat Latitude in decimal degrees within `[-90.0, 90.0]`.
    @param lon Longitude in decimal degrees within `[-180.0, 180.0]`.
    @param precision Locator character length (`4`, `6`, or `8`; defaults to `6`).
    @return Formatted Maidenhead locator string (e.g., `'FN31pr'`).
    @warning Raises `ValueError` if coordinates are out of bounds or `precision` is unsupported.
    """
    if not (-90.0 <= lat <= 90.0) or not (-180.0 <= lon <= 180.0):
        raise ValueError(f"Coordinates out of range: lat={lat}, lon={lon}")
    if precision not in (4, 6, 8):
        raise ValueError("Maidenhead precision must be 4, 6, or 8")

    # Clamp north pole / antimeridian slightly inward so indices stay in-bounds
    adj_lon = min(lon + 180.0, 359.999999)
    adj_lat = min(lat + 90.0, 179.999999)

    field_lon = int(adj_lon // 20)
    field_lat = int(adj_lat // 10)
    rem_lon = adj_lon - field_lon * 20
    rem_lat = adj_lat - field_lat * 10

    sq_lon = int(rem_lon // 2)
    sq_lat = int(rem_lat // 1)
    rem_lon -= sq_lon * 2
    rem_lat -= sq_lat * 1

    grid = f"{chr(ord('A') + field_lon)}{chr(ord('A') + field_lat)}{sq_lon}{sq_lat}"
    if precision == 4:
        return grid

    sub_lon = int(rem_lon * 12)  # 2 degrees / 24 = 1/12 deg
    sub_lat = int(rem_lat * 24)  # 1 degree / 24
    rem_lon = rem_lon * 12 - sub_lon
    rem_lat = rem_lat * 24 - sub_lat
    grid += f"{chr(ord('a') + sub_lon)}{chr(ord('a') + sub_lat)}"
    if precision == 6:
        return grid

    ext_lon = int(rem_lon * 10)
    ext_lat = int(rem_lat * 10)
    return f"{grid}{ext_lon}{ext_lat}"


def query_gpsd_fix(host: str = "127.0.0.1", port: int = 2947, timeout: float = 1.0) -> dict[str, Any]:
    """Query local `gpsd` TCP JSON interface for current TPV/SKY fix.

    @brief Connects to loopback `gpsd`, sends `?WATCH={"enable":true,"json":true};`,
           and extracts position, altitude, UTC timestamp, satellite count, and
           derived 6-character Maidenhead grid square.
    @param host Loopback hostname or IP of `gpsd` (defaults to `'127.0.0.1'`).
    @param port TCP port of `gpsd` (defaults to `2947`).
    @param timeout Socket connect/read timeout in seconds.
    @return Status dictionary containing `connected`, `mode`, `mode_label`, `lat`, `lon`,
            `alt_m`, `grid_square`, `satellites_used`, `satellites_visible`, `time_utc`,
            and `error`.
    """
    status: dict[str, Any] = {
        "connected": False,
        "mode": 0,
        "mode_label": "NO FIX",
        "lat": None,
        "lon": None,
        "alt_m": None,
        "grid_square": "",
        "satellites_used": 0,
        "satellites_visible": 0,
        "time_utc": "",
        "error": "",
    }
    try:
        with socket.create_connection((host, port), timeout=timeout) as sock:
            sock.settimeout(timeout)
            sock.sendall(b'?WATCH={"enable":true,"json":true};\n')
            buf = b""
            for _ in range(12):
                chunk = sock.recv(4096)
                if not chunk:
                    break
                buf += chunk
                lines = buf.splitlines()
                for line in lines:
                    try:
                        msg = json.loads(line.decode("utf-8", errors="ignore"))
                    except json.JSONDecodeError:
                        continue
                    cls = msg.get("class")
                    if cls == "TPV":
                        status["connected"] = True
                        mode = int(msg.get("mode", 0))
                        status["mode"] = mode
                        status["mode_label"] = {0: "UNKNOWN", 1: "NO FIX", 2: "2D FIX", 3: "3D FIX"}.get(
                            mode, "NO FIX"
                        )
                        if "lat" in msg and "lon" in msg:
                            status["lat"] = float(msg["lat"])
                            status["lon"] = float(msg["lon"])
                            status["grid_square"] = latlon_to_maidenhead(status["lat"], status["lon"])
                        if "altMSL" in msg or "alt" in msg:
                            status["alt_m"] = float(msg.get("altMSL", msg.get("alt", 0.0)))
                        status["time_utc"] = str(msg.get("time", ""))
                    elif cls == "SKY":
                        status["connected"] = True
                        sats = msg.get("satellites", [])
                        status["satellites_visible"] = len(sats)
                        status["satellites_used"] = sum(1 for s in sats if s.get("used"))
                if status["lat"] is not None:
                    break
    except OSError as exc:
        status["error"] = f"gpsd unavailable ({exc})"
    return status


def query_chrony_status() -> dict[str, Any]:
    """Read offline chrony time-sync status via `chronyc tracking`.

    @brief Parses reference clock (e.g., GPS SHM/PPS), stratum, system time offset,
           and leap status needed for tight-timing digital RF modes (FT8/JS8Call).
    @return Dict containing `available`, `reference`, `stratum`, `system_time`,
            `leap_status`, and `raw` output text.
    """
    info: dict[str, Any] = {
        "available": False,
        "reference": "unsynced",
        "stratum": "unknown",
        "system_time": "",
        "leap_status": "unknown",
        "raw": "",
    }
    try:
        proc = subprocess.run(["chronyc", "tracking"], capture_output=True, text=True, timeout=3)
        if proc.returncode == 0:
            info["available"] = True
            info["raw"] = proc.stdout.strip()
            for line in proc.stdout.splitlines():
                if ":" not in line:
                    continue
                k, v = [p.strip() for p in line.split(":", 1)]
                if k == "Reference ID":
                    info["reference"] = v
                elif k == "Stratum":
                    info["stratum"] = v
                elif k == "System time":
                    info["system_time"] = v
                elif k == "Leap status":
                    info["leap_status"] = v
    except (OSError, subprocess.TimeoutExpired):
        info["raw"] = "chronyc not installed"
    return info


def query_power_status(*, root: Path = Path("/")) -> dict[str, Any]:
    """Inspect battery charge level and persisted OrdnanceOS power profile.

    @brief Reads `<root>/var/lib/ordnance/power.state` and queries Linux
           `/sys/class/power_supply/BAT*` nodes for portable field battery endurance.
    @param root Alternate root filesystem prefix for chroot/test environments.
    @return Dict with `power_profile`, `battery_percent` (`int | None`), and `battery_status`.
    """
    state_file = root / "var/lib/ordnance/power.state"
    profile = state_file.read_text(encoding="utf-8").strip() if state_file.is_file() else "balanced"

    battery_pct: int | None = None
    battery_state = "AC / Desktop"
    ps_dir = Path("/sys/class/power_supply")
    if ps_dir.is_dir():
        for bat in sorted(ps_dir.glob("BAT*")):
            cap = bat / "capacity"
            st = bat / "status"
            if cap.is_file():
                try:
                    battery_pct = int(cap.read_text(encoding="utf-8").strip())
                    battery_state = st.read_text(encoding="utf-8").strip() if st.is_file() else "Unknown"
                    break
                except ValueError:
                    pass

    return {
        "power_profile": profile,
        "battery_percent": battery_pct,
        "battery_status": battery_state,
    }


def query_daemon_health(daemons: tuple[str, ...] = CORE_DAEMONS) -> list[dict[str, str]]:
    """Query systemd active state for OrdnanceOS tactical daemons.

    @param daemons Tuple of systemd service unit names (defaults to `CORE_DAEMONS`).
    @return List of dicts with `service` and `state` (`active`, `inactive`, `no-systemd`, etc.).
    """
    results: list[dict[str, str]] = []
    for svc in daemons:
        state = "unavailable"
        try:
            proc = subprocess.run(
                ["systemctl", "is-active", svc],
                capture_output=True,
                text=True,
                timeout=2,
            )
            state = proc.stdout.strip() or ("active" if proc.returncode == 0 else "inactive")
        except OSError:
            state = "no-systemd"
        except subprocess.TimeoutExpired:
            state = "timeout"
        results.append({"service": svc, "state": state})
    return results


def build_meshtastic_qr_payload(
    *,
    channel_name: str,
    channel_psk: str,
    region: str,
    modem_preset: str,
) -> dict[str, str]:
    """Generate a shareable Meshtastic channel URI and UTF-8 QR code (via `qrencode` if installed).

    @brief Encodes channel parameters into a compact URL-safe base64 payload under the
           `https://meshtastic.org/e/#` scheme and renders an offline UTF-8 QR matrix
           using local `qrencode` (or a plain text fallback when `qrencode` is absent).
    @param channel_name Primary Meshtastic channel name.
    @param channel_psk Pre-shared channel encryption key.
    @param region LoRa regulatory region identifier (e.g., `US`, `EU_868`).
    @param modem_preset LoRa modem preset (e.g., `LONG_FAST`).
    @return Dict containing `uri` and `qr_text`.
    @note Runs 100% locally; never transmits channel PSKs over any network.
    """
    # Compact JSON-encoded channel descriptor wrapped in URL-safe base64 for field sharing
    descriptor = json.dumps(
        {
            "name": channel_name,
            "psk": channel_psk,
            "region": region,
            "preset": modem_preset,
        },
        separators=(",", ":"),
    ).encode("utf-8")
    token = base64.urlsafe_b64encode(descriptor).decode("ascii").rstrip("=")
    uri = f"https://meshtastic.org/e/#{token}"

    qr_ascii = ""
    try:
        proc = subprocess.run(
            ["qrencode", "-t", "UTF8", "-m", "1", uri],
            capture_output=True,
            text=True,
            timeout=4,
        )
        if proc.returncode == 0:
            qr_ascii = proc.stdout
    except (OSError, subprocess.TimeoutExpired):
        qr_ascii = (
            "[qrencode not installed — install `qrencode` for terminal/UI QR matrix]\n"
            f"Channel : {channel_name}\n"
            f"Region  : {region} / {modem_preset}\n"
            f"URI     : {uri}\n"
        )

    return {"uri": uri, "qr_text": qr_ascii}


def run_cw_keyer_test(device: str, wpm: int, callsign: str) -> dict[str, Any]:
    """Verify CW keyer device presence/permissions and report test transmission status.

    @brief Checks that the configured `/dev/ordnance-keyer` (or serial node) exists and
           is writable by the operator (e.g., via `dialout` group membership) without
           forcing an unintended RF transmission when hardware is absent.
    @param device Serial device or udev symlink path for KiloCW/WinKeyer.
    @param wpm Configured Morse keying speed in words per minute.
    @param callsign Operator callsign formatted into the standard `VVV DE <CALL> TEST` probe.
    @return Dict containing `ok`, `device`, `wpm`, `message`, and human-readable `detail`.
    """
    dev_path = Path(device)
    msg = f"VVV DE {callsign.upper()} TEST"
    if not dev_path.exists():
        return {
            "ok": False,
            "device": device,
            "wpm": wpm,
            "message": msg,
            "detail": f"Keyer device {device} not connected. Bind a USB serial port first.",
        }
    if not os.access(dev_path, os.W_OK):
        return {
            "ok": False,
            "device": device,
            "wpm": wpm,
            "message": msg,
            "detail": f"Keyer device {device} exists but is not writable (check `dialout` group).",
        }
    return {
        "ok": True,
        "device": device,
        "wpm": wpm,
        "message": msg,
        "detail": f"Keyer device {device} ready at {wpm} WPM ({msg}).",
    }
