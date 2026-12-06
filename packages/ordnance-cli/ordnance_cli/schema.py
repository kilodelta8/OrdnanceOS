"""Schema validation, defaults, and secret redaction for Ordnancefile v1 (TOML)."""

from __future__ import annotations

import copy
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1

CALLSIGN_RE = re.compile(r"^[A-Z0-9][A-Z0-9/-]{1,15}$")
GRID_SQUARE_RE = re.compile(r"^[A-R]{2}[0-9]{2}([A-X]{2}([0-9]{2})?)?$", re.IGNORECASE)
USB_HEX_RE = re.compile(r"^[0-9A-Fa-f]{4}$")

VALID_SPINS = {"gnome", "mate", "pi", "any"}
VALID_EMCON_MODES = {"normal", "receive-only", "silent"}
VALID_POWER_PROFILES = {"performance", "balanced", "survival"}
VALID_PTT_METHODS = {"cat", "rts", "dtr", "vox", "gpio"}
VALID_OSM_FORMATS = {"pmtiles", "mbtiles"}
VALID_MESHTASTIC_REGIONS = {
    "UNSET",
    "US",
    "EU_433",
    "EU_868",
    "CN",
    "JP",
    "ANZ",
    "KR",
    "TW",
    "RU",
    "IN",
    "NZ_865",
    "TH",
    "LORA_24",
    "UA_433",
    "UA_868",
}
VALID_MESHTASTIC_PRESETS = {
    "LONG_FAST",
    "LONG_SLOW",
    "LONG_MODERATE",
    "MEDIUM_FAST",
    "MEDIUM_SLOW",
    "SHORT_FAST",
    "SHORT_SLOW",
    "SHORT_TURBO",
}
VALID_MESHTASTIC_ROLES = {
    "CLIENT",
    "CLIENT_MUTE",
    "ROUTER",
    "ROUTER_CLIENT",
    "REPEATER",
    "TRACKER",
    "TAK",
    "TAK_TRACKER",
}
VALID_TAK_MODES = {"local", "client", "federated"}
VALID_TAK_COLORS = {
    "Cyan",
    "Blue",
    "Green",
    "Yellow",
    "Orange",
    "Red",
    "Purple",
    "White",
    "Magenta",
    "Dark Blue",
    "Dark Green",
    "Maroon",
    "Teal",
    "Brown",
}
VALID_TAK_ROLES = {
    "Team Member",
    "Team Lead",
    "HQ",
    "Sniper",
    "Medic",
    "Forward Observer",
    "RTO",
    "K9",
}

# Dotted paths that contain cryptographic keys, PSKs, or credentials
SECRET_PATHS: tuple[tuple[str, ...], ...] = (
    ("identity", "winlink_password"),
    ("mesh", "meshtastic", "channel_psk"),
    ("mesh", "meshtastic", "meshcore_channel_key"),
    ("mesh", "reticulum", "identity_key"),
    ("tak", "api_token"),
    ("tak", "enrollment_password"),
    ("tak", "ca_passphrase"),
)

DEFAULT_PROFILE: dict[str, Any] = {
    "meta": {
        "schema_version": 1,
        "profile_name": "default-field",
        "description": "OrdnanceOS default off-grid field profile",
        "author": "OrdnanceOS",
        "target_spin": "any",
    },
    "identity": {
        "callsign": "N0CALL",
        "operator_name": "Field Operator",
        "team_name": "",
        "dmr_id": 0,
        "grid_square": "EM79",
        "qth": "",
        "ssid": 0,
        "itu_zone": 8,
        "cq_zone": 4,
        "winlink_password": "",
    },
    "emcon": {
        "mode": "normal",
        "kill_wifi": False,
        "kill_bluetooth": False,
        "inhibit_rf_tx": False,
        "power_profile": "balanced",
        "night_vision": False,
        "night_vision_intensity": 0.7,
    },
    "hardware": {
        "gps": {
            "enabled": True,
            "device": "/dev/ordnance-gps",
            "baud_rate": 9600,
            "usb_serial": "",
            "pps_device": "",
            "listen_network": False,
            "chrony_gps_sync": True,
        },
        "radio": {
            "enabled": True,
            "rig_model_id": 1,
            "rig_device": "/dev/ordnance-rig",
            "rig_baud": 19200,
            "rig_usb_serial": "",
            "keyer_device": "/dev/ordnance-keyer",
            "keyer_usb_serial": "",
            "keyer_wpm": 20,
            "audio_input": "default",
            "audio_output": "default",
            "audio_isolate_pipewire": False,
            "ptt_method": "cat",
            "rigctld_port": 4532,
            "aprs_enabled": False,
            "aprs_frequency_mhz": 144.39,
            "aprs_beacon_comment": "OrdnanceOS Field Station",
        },
    },
    "mesh": {
        "meshtastic": {
            "enabled": True,
            "device": "/dev/ordnance-mesh",
            "usb_serial": "",
            "region": "US",
            "modem_preset": "LONG_FAST",
            "role": "CLIENT",
            "channel_name": "Ordnance",
            "channel_psk": "AQ==",
            "hop_limit": 3,
            "meshcore_enabled": False,
            "meshcore_device": "/dev/ordnance-meshcore",
            "meshcore_channel_key": "",
            "bridge_enabled": False,
        },
        "reticulum": {
            "enabled": False,
            "enable_transport": False,
            "share_instance": True,
            "rnode_device": "",
            "rnode_frequency_hz": 906875000,
            "rnode_bandwidth_hz": 250000,
            "rnode_txpower_dbm": 17,
            "rnode_spreading_factor": 8,
            "rnode_coding_rate": 5,
            "tcp_interfaces": [],
            "identity_key": "",
        },
    },
    "tak": {
        "enabled": False,
        "server_mode": "local",
        "host": "127.0.0.1",
        "cot_port": 8087,
        "tls_port": 8089,
        "webui_port": 8081,
        "callsign_prefix": "ORD",
        "team_color": "Cyan",
        "role": "Team Member",
        "cot_bridge_enabled": True,
        "api_token": "",
        "enrollment_password": "",
        "ca_passphrase": "",
    },
    "offline": {
        "kiwix_enabled": True,
        "kiwix_port": 8088,
        "serve_kiwix_on_lan": False,
        "required_packs": ["tier0-core"],
        "zim_dir": "/var/lib/ordnance/offline/zim",
        "zim_files": [],
        "osm_tiles_dir": "/var/lib/ordnance/offline/maps",
        "osm_format": "pmtiles",
        "maps_port": 8090,
        "tier2_archive_dir": "/mnt/ordnance-archive",
        "eas_monitor_enabled": False,
        "eas_frequency_mhz": 162.55,
        "hf_schedules_path": "/var/lib/ordnance/offline/hf-schedules.json",
    },
}


@dataclass(frozen=True)
class ValidationIssue:
    path: str
    message: str

    def __str__(self) -> str:
        return f"{self.path}: {self.message}"


class ValidationError(ValueError):
    """Raised when an Ordnancefile fails v1 schema validation."""

    def __init__(self, issues: list[ValidationIssue]):
        self.issues = issues
        summary = "\n".join(f"  - {issue}" for issue in issues)
        super().__init__(f"Ordnancefile validation failed ({len(issues)} error(s)):\n{summary}")


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    result = copy.deepcopy(base)
    for key, val in override.items():
        if isinstance(val, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], val)
        else:
            result[key] = copy.deepcopy(val)
    return result


def deep_merge_defaults(raw: dict[str, Any]) -> dict[str, Any]:
    """Return a full profile dictionary with DEFAULT_PROFILE values filled in."""
    return _deep_merge(DEFAULT_PROFILE, raw)


def _check_unknown_keys(
    data: dict[str, Any], allowed: set[str], prefix: str, issues: list[ValidationIssue]
) -> None:
    for key in data:
        if key not in allowed:
            path = f"{prefix}.{key}" if prefix else key
            issues.append(ValidationIssue(path, "unknown key not permitted in Ordnancefile v1"))


def _expect_type(
    val: Any, expected: type | tuple[type, ...], path: str, issues: list[ValidationIssue]
) -> bool:
    # In Python, bool is a subclass of int; handle explicitly.
    if expected is int or (isinstance(expected, tuple) and int in expected and bool not in expected):
        if isinstance(val, bool):
            issues.append(ValidationIssue(path, "expected integer, got boolean"))
            return False
    if not isinstance(val, expected):
        expected_name = (
            expected.__name__
            if isinstance(expected, type)
            else "/".join(t.__name__ for t in expected)
        )
        issues.append(ValidationIssue(path, f"expected {expected_name}, got {type(val).__name__}"))
        return False
    return True


def _check_port(val: Any, path: str, issues: list[ValidationIssue]) -> None:
    if _expect_type(val, int, path, issues):
        if not (1 <= val <= 65535):
            issues.append(ValidationIssue(path, f"port must be between 1 and 65535 (got {val})"))


def _check_enum(val: Any, allowed: set[str], path: str, issues: list[ValidationIssue]) -> None:
    if _expect_type(val, str, path, issues):
        if val not in allowed:
            choices = ", ".join(sorted(allowed))
            issues.append(ValidationIssue(path, f"invalid value '{val}'; expected one of: {choices}"))


def validate_profile(raw: dict[str, Any], *, strict_unknown: bool = True) -> dict[str, Any]:
    """Validate a raw parsed Ordnancefile dict against the v1 schema.

    Returns a normalized profile dictionary with defaults filled in.
    Raises ValidationError if any schema rule is violated.
    """
    issues: list[ValidationIssue] = []

    if not isinstance(raw, dict):
        raise ValidationError([ValidationIssue("<root>", "TOML root must be a table/dict")])

    if strict_unknown:
        _check_unknown_keys(raw, set(DEFAULT_PROFILE.keys()), "", issues)

    # Ensure required top-level [meta] and [identity] exist in raw input
    if "meta" not in raw or not isinstance(raw.get("meta"), dict):
        issues.append(ValidationIssue("meta", "required [meta] section is missing"))
    if "identity" not in raw or not isinstance(raw.get("identity"), dict):
        issues.append(ValidationIssue("identity", "required [identity] section is missing"))

    # Validate unknown nested keys before merging defaults
    if strict_unknown:
        for top_key in ("meta", "identity", "emcon", "tak", "offline"):
            sec = raw.get(top_key)
            if isinstance(sec, dict):
                _check_unknown_keys(sec, set(DEFAULT_PROFILE[top_key].keys()), top_key, issues)
            elif sec is not None:
                issues.append(ValidationIssue(top_key, "must be a TOML table"))

        for group_key in ("hardware", "mesh"):
            group = raw.get(group_key)
            if isinstance(group, dict):
                _check_unknown_keys(group, set(DEFAULT_PROFILE[group_key].keys()), group_key, issues)
                for sub_key, sub_defaults in DEFAULT_PROFILE[group_key].items():
                    sub_sec = group.get(sub_key)
                    if isinstance(sub_sec, dict):
                        _check_unknown_keys(
                            sub_sec, set(sub_defaults.keys()), f"{group_key}.{sub_key}", issues
                        )
                    elif sub_sec is not None:
                        issues.append(ValidationIssue(f"{group_key}.{sub_key}", "must be a TOML table"))
            elif group is not None:
                issues.append(ValidationIssue(group_key, "must be a TOML table"))

    if issues:
        # Still continue validating merged values where sections were dicts
        pass

    merged = deep_merge_defaults({k: v for k, v in raw.items() if isinstance(v, dict)})

    # 1. [meta]
    meta = merged["meta"]
    if _expect_type(meta["schema_version"], int, "meta.schema_version", issues):
        if meta["schema_version"] != SCHEMA_VERSION:
            issues.append(
                ValidationIssue(
                    "meta.schema_version",
                    f"unsupported schema_version {meta['schema_version']} (expected {SCHEMA_VERSION})",
                )
            )
    for k in ("profile_name", "description", "author"):
        if _expect_type(meta[k], str, f"meta.{k}", issues) and k == "profile_name" and not meta[k].strip():
            issues.append(ValidationIssue("meta.profile_name", "must not be empty"))
    _check_enum(meta["target_spin"], VALID_SPINS, "meta.target_spin", issues)

    # 2. [identity]
    ident = merged["identity"]
    if _expect_type(ident["callsign"], str, "identity.callsign", issues):
        cs = ident["callsign"].strip().upper()
        if not CALLSIGN_RE.match(cs):
            issues.append(
                ValidationIssue(
                    "identity.callsign",
                    f"invalid callsign '{ident['callsign']}' (expected 2-16 alphanumeric/'-'/'/' characters)",
                )
            )
        else:
            ident["callsign"] = cs
    if _expect_type(ident["grid_square"], str, "identity.grid_square", issues):
        gs = ident["grid_square"].strip()
        if not GRID_SQUARE_RE.match(gs):
            issues.append(
                ValidationIssue(
                    "identity.grid_square",
                    f"invalid Maidenhead grid square '{gs}' (e.g. EM79, FN31pr, CN87tq12)",
                )
            )
        else:
            # Canonical Maidenhead casing: AA00aa00
            normalized_gs = gs[:2].upper() + gs[2:4]
            if len(gs) >= 6:
                normalized_gs += gs[4:6].lower()
            if len(gs) == 8:
                normalized_gs += gs[6:8]
            ident["grid_square"] = normalized_gs
    for k in ("operator_name", "team_name", "qth", "winlink_password"):
        _expect_type(ident[k], str, f"identity.{k}", issues)
    if _expect_type(ident["dmr_id"], int, "identity.dmr_id", issues):
        if not (0 <= ident["dmr_id"] <= 16777215):
            issues.append(ValidationIssue("identity.dmr_id", "DMR ID must be between 0 and 16777215"))
    if _expect_type(ident["ssid"], int, "identity.ssid", issues):
        if not (0 <= ident["ssid"] <= 15):
            issues.append(ValidationIssue("identity.ssid", "APRS SSID must be between 0 and 15"))
    if _expect_type(ident["itu_zone"], int, "identity.itu_zone", issues):
        if not (1 <= ident["itu_zone"] <= 90):
            issues.append(ValidationIssue("identity.itu_zone", "ITU zone must be between 1 and 90"))
    if _expect_type(ident["cq_zone"], int, "identity.cq_zone", issues):
        if not (1 <= ident["cq_zone"] <= 40):
            issues.append(ValidationIssue("identity.cq_zone", "CQ zone must be between 1 and 40"))

    # 3. [emcon]
    emcon = merged["emcon"]
    _check_enum(emcon["mode"], VALID_EMCON_MODES, "emcon.mode", issues)
    for k in ("kill_wifi", "kill_bluetooth", "inhibit_rf_tx", "night_vision"):
        _expect_type(emcon[k], bool, f"emcon.{k}", issues)
    _check_enum(emcon["power_profile"], VALID_POWER_PROFILES, "emcon.power_profile", issues)
    if _expect_type(emcon["night_vision_intensity"], (int, float), "emcon.night_vision_intensity", issues):
        val = float(emcon["night_vision_intensity"])
        if not (0.1 <= val <= 1.0):
            issues.append(
                ValidationIssue("emcon.night_vision_intensity", "must be between 0.1 and 1.0")
            )
        else:
            emcon["night_vision_intensity"] = round(val, 2)

    # 4. [hardware.gps]
    gps = merged["hardware"]["gps"]
    for k in ("enabled", "listen_network", "chrony_gps_sync"):
        _expect_type(gps[k], bool, f"hardware.gps.{k}", issues)
    for k in ("device", "usb_serial", "pps_device"):
        _expect_type(gps[k], str, f"hardware.gps.{k}", issues)
    if _expect_type(gps["baud_rate"], int, "hardware.gps.baud_rate", issues):
        if gps["baud_rate"] not in {4800, 9600, 19200, 38400, 57600, 115200, 230400}:
            issues.append(
                ValidationIssue(
                    "hardware.gps.baud_rate",
                    f"unsupported baud rate {gps['baud_rate']} (expected standard NMEA serial rate)",
                )
            )

    # 5. [hardware.radio]
    radio = merged["hardware"]["radio"]
    for k in ("enabled", "aprs_enabled", "audio_isolate_pipewire"):
        _expect_type(radio[k], bool, f"hardware.radio.{k}", issues)
    if _expect_type(radio["rig_model_id"], int, "hardware.radio.rig_model_id", issues):
        if radio["rig_model_id"] < 1:
            issues.append(ValidationIssue("hardware.radio.rig_model_id", "must be >= 1"))
    if _expect_type(radio["rig_baud"], int, "hardware.radio.rig_baud", issues):
        if radio["rig_baud"] not in {1200, 2400, 4800, 9600, 19200, 38400, 57600, 115200}:
            issues.append(ValidationIssue("hardware.radio.rig_baud", "must be a standard CAT baud rate"))
    if _expect_type(radio["keyer_wpm"], int, "hardware.radio.keyer_wpm", issues):
        if not (5 <= radio["keyer_wpm"] <= 60):
            issues.append(ValidationIssue("hardware.radio.keyer_wpm", "must be between 5 and 60 WPM"))
    for k in (
        "rig_device",
        "rig_usb_serial",
        "keyer_device",
        "keyer_usb_serial",
        "audio_input",
        "audio_output",
        "aprs_beacon_comment",
    ):
        _expect_type(radio[k], str, f"hardware.radio.{k}", issues)
    _check_enum(radio["ptt_method"], VALID_PTT_METHODS, "hardware.radio.ptt_method", issues)
    _check_port(radio["rigctld_port"], "hardware.radio.rigctld_port", issues)
    if _expect_type(radio["aprs_frequency_mhz"], (int, float), "hardware.radio.aprs_frequency_mhz", issues):
        freq = float(radio["aprs_frequency_mhz"])
        if not (1.8 <= freq <= 1300.0):
            issues.append(
                ValidationIssue("hardware.radio.aprs_frequency_mhz", "must be between 1.8 and 1300.0 MHz")
            )
        else:
            radio["aprs_frequency_mhz"] = freq

    # 6. [mesh.meshtastic]
    mesh_mt = merged["mesh"]["meshtastic"]
    for k in ("enabled", "meshcore_enabled", "bridge_enabled"):
        _expect_type(mesh_mt[k], bool, f"mesh.meshtastic.{k}", issues)
    for k in ("device", "usb_serial", "channel_name", "channel_psk", "meshcore_device", "meshcore_channel_key"):
        _expect_type(mesh_mt[k], str, f"mesh.meshtastic.{k}", issues)
    _check_enum(mesh_mt["region"], VALID_MESHTASTIC_REGIONS, "mesh.meshtastic.region", issues)
    _check_enum(mesh_mt["modem_preset"], VALID_MESHTASTIC_PRESETS, "mesh.meshtastic.modem_preset", issues)
    _check_enum(mesh_mt["role"], VALID_MESHTASTIC_ROLES, "mesh.meshtastic.role", issues)
    if _expect_type(mesh_mt["hop_limit"], int, "mesh.meshtastic.hop_limit", issues):
        if not (1 <= mesh_mt["hop_limit"] <= 7):
            issues.append(ValidationIssue("mesh.meshtastic.hop_limit", "must be between 1 and 7"))

    # 7. [mesh.reticulum]
    rns = merged["mesh"]["reticulum"]
    for k in ("enabled", "enable_transport", "share_instance"):
        _expect_type(rns[k], bool, f"mesh.reticulum.{k}", issues)
    for k in ("rnode_device", "identity_key"):
        _expect_type(rns[k], str, f"mesh.reticulum.{k}", issues)
    if _expect_type(rns["rnode_frequency_hz"], int, "mesh.reticulum.rnode_frequency_hz", issues):
        if not (137_000_000 <= rns["rnode_frequency_hz"] <= 1_020_000_000):
            issues.append(
                ValidationIssue(
                    "mesh.reticulum.rnode_frequency_hz",
                    "must be between 137 MHz and 1020 MHz",
                )
            )
    if _expect_type(rns["rnode_bandwidth_hz"], int, "mesh.reticulum.rnode_bandwidth_hz", issues):
        if not (7800 <= rns["rnode_bandwidth_hz"] <= 500_000):
            issues.append(
                ValidationIssue("mesh.reticulum.rnode_bandwidth_hz", "must be between 7800 and 500000 Hz")
            )
    if _expect_type(rns["rnode_txpower_dbm"], int, "mesh.reticulum.rnode_txpower_dbm", issues):
        if not (0 <= rns["rnode_txpower_dbm"] <= 30):
            issues.append(ValidationIssue("mesh.reticulum.rnode_txpower_dbm", "must be between 0 and 30 dBm"))
    if _expect_type(rns["rnode_spreading_factor"], int, "mesh.reticulum.rnode_spreading_factor", issues):
        if not (7 <= rns["rnode_spreading_factor"] <= 12):
            issues.append(ValidationIssue("mesh.reticulum.rnode_spreading_factor", "must be between 7 and 12"))
    if _expect_type(rns["rnode_coding_rate"], int, "mesh.reticulum.rnode_coding_rate", issues):
        if not (5 <= rns["rnode_coding_rate"] <= 8):
            issues.append(ValidationIssue("mesh.reticulum.rnode_coding_rate", "must be between 5 and 8"))
    if _expect_type(rns["tcp_interfaces"], list, "mesh.reticulum.tcp_interfaces", issues):
        for i, entry in enumerate(rns["tcp_interfaces"]):
            _expect_type(entry, str, f"mesh.reticulum.tcp_interfaces[{i}]", issues)

    # 8. [tak]
    tak = merged["tak"]
    for k in ("enabled", "cot_bridge_enabled"):
        _expect_type(tak[k], bool, f"tak.{k}", issues)
    _check_enum(tak["server_mode"], VALID_TAK_MODES, "tak.server_mode", issues)
    _check_enum(tak["team_color"], VALID_TAK_COLORS, "tak.team_color", issues)
    _check_enum(tak["role"], VALID_TAK_ROLES, "tak.role", issues)
    for k in ("host", "callsign_prefix", "api_token", "enrollment_password", "ca_passphrase"):
        _expect_type(tak[k], str, f"tak.{k}", issues)
    _check_port(tak["cot_port"], "tak.cot_port", issues)
    _check_port(tak["tls_port"], "tak.tls_port", issues)
    _check_port(tak["webui_port"], "tak.webui_port", issues)

    # 9. [offline]
    off = merged["offline"]
    for k in ("kiwix_enabled", "serve_kiwix_on_lan", "eas_monitor_enabled"):
        _expect_type(off[k], bool, f"offline.{k}", issues)
    _check_port(off["kiwix_port"], "offline.kiwix_port", issues)
    _check_port(off["maps_port"], "offline.maps_port", issues)
    _check_enum(off["osm_format"], VALID_OSM_FORMATS, "offline.osm_format", issues)
    for k in ("zim_dir", "osm_tiles_dir", "tier2_archive_dir", "hf_schedules_path"):
        _expect_type(off[k], str, f"offline.{k}", issues)
    if _expect_type(off["required_packs"], list, "offline.required_packs", issues):
        for i, pid in enumerate(off["required_packs"]):
            if _expect_type(pid, str, f"offline.required_packs[{i}]", issues) and not pid.strip():
                issues.append(ValidationIssue(f"offline.required_packs[{i}]", "pack ID must not be empty"))
    if _expect_type(off["zim_files"], list, "offline.zim_files", issues):
        for i, zf in enumerate(off["zim_files"]):
            _expect_type(zf, str, f"offline.zim_files[{i}]", issues)
    if _expect_type(off["eas_frequency_mhz"], (int, float), "offline.eas_frequency_mhz", issues):
        ef = float(off["eas_frequency_mhz"])
        if not (162.4 <= ef <= 162.55):
            issues.append(
                ValidationIssue(
                    "offline.eas_frequency_mhz",
                    "NOAA Weather Radio / EAS frequency must be between 162.400 and 162.550 MHz",
                )
            )
        else:
            off["eas_frequency_mhz"] = ef

    if issues:
        raise ValidationError(issues)

    return merged


def load_ordnancefile_text(text: str, *, strict_unknown: bool = True) -> dict[str, Any]:
    """Parse TOML text with stdlib tomllib and validate against v1 schema."""
    try:
        raw = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ValidationError([ValidationIssue("<toml>", f"syntax error: {exc}")]) from exc
    return validate_profile(raw, strict_unknown=strict_unknown)


def load_ordnancefile(path: str | Path, *, strict_unknown: bool = True) -> dict[str, Any]:
    """Read and validate an Ordnancefile from disk."""
    content = Path(path).read_text(encoding="utf-8")
    return load_ordnancefile_text(content, strict_unknown=strict_unknown)


def redact_profile(profile: dict[str, Any], placeholder: str = "REDACTED") -> dict[str, Any]:
    """Return a deep copy of profile with all non-empty sensitive fields redacted."""
    out = copy.deepcopy(profile)
    for key_path in SECRET_PATHS:
        node: Any = out
        for part in key_path[:-1]:
            if isinstance(node, dict) and part in node:
                node = node[part]
            else:
                node = None
                break
        leaf = key_path[-1]
        if isinstance(node, dict) and leaf in node and isinstance(node[leaf], str) and node[leaf]:
            node[leaf] = placeholder
    return out
