# Ordnancefile v1 Specification (`ORDNANCEFILE_SPEC.md`)

An **Ordnancefile** is a declarative, versioned TOML configuration file (parsed using Python's standard library `tomllib`) that defines the complete off-grid station state for an OrdnanceOS node—whether running the GNOME, MATE, or Raspberry Pi spin.

- Apply a profile: `sudo ordnance-apply <path/to/profile.Ordnancefile>`
- Preview without side effects: `ordnance-apply --dry-run <path/to/profile.Ordnancefile>`
- Capture current machine state: `ordnance-export --redact-keys -o station.Ordnancefile`

---

## Required Sections

Every valid v1 `Ordnancefile` MUST define `[meta]` and `[identity]`. All other sections are optional and automatically inherit defaults from `ordnance_cli.schema.DEFAULT_PROFILE`. Unknown keys are rejected to catch typos before field deployment.

---

## Section Reference

### 1. `[meta]`
| Key | Type | Required / Default | Description |
| :--- | :--- | :--- | :--- |
| `schema_version` | `int` | `1` (required) | Must equal `1` for v1 schema |
| `profile_name` | `string` | `"default-field"` | Non-empty profile identifier |
| `description` | `string` | `""` | Human-readable purpose |
| `author` | `string` | `"OrdnanceOS"` | Profile author or callsign |
| `target_spin` | `string` | `"any"` | One of `gnome`, `mate`, `pi`, `any` |

### 2. `[identity]`
| Key | Type | Default | Constraints |
| :--- | :--- | :--- | :--- |
| `callsign` | `string` | `"N0CALL"` | 2–16 chars (`A-Z`, `0-9`, `-`, `/`); normalized uppercase |
| `operator_name` | `string` | `"Field Operator"` | Operator display name |
| `team_name` | `string` | `""` | Tactical team or unit identifier |
| `dmr_id` | `int` | `0` | 7-digit RadioID / DMR ID (`0..16777215`, `0` = unset) |
| `grid_square` | `string` | `"EM79"` | Valid 4-, 6-, or 8-char Maidenhead locator (`AA00`, `AA00aa`, `AA00aa00`) |
| `qth` | `string` | `""` | Location label |
| `ssid` | `int` | `0` | APRS SSID (`0..15`) |
| `itu_zone` | `int` | `8` | ITU zone (`1..90`) |
| `cq_zone` | `int` | `4` | CQ zone (`1..40`) |
| `winlink_password` | `string` | `""` | **Sensitive** — redacted by `--redact-keys` |

### 3. `[emcon]`
| Key | Type | Default | Constraints |
| :--- | :--- | :--- | :--- |
| `mode` | `string` | `"normal"` | `normal`, `receive-only`, or `silent` |
| `kill_wifi` | `bool` | `false` | Block Wi-Fi via `rfkill` |
| `kill_bluetooth` | `bool` | `false` | Block Bluetooth via `rfkill` |
| `inhibit_rf_tx` | `bool` | `false` | Disable TX in Direwolf, Meshtastic, Reticulum, OpenTAKServer |
| `power_profile` | `string` | `"balanced"` | `performance`, `balanced`, or `survival` |
| `night_vision` | `bool` | `false` | Enable red-light night vision display filter |
| `night_vision_intensity` | `float` | `0.7` | Display brightness multiplier (`0.1..1.0`) |

### 4. `[hardware.gps]`
| Key | Type | Default | Notes |
| :--- | :--- | :--- | :--- |
| `enabled` | `bool` | `true` | Enables local `gpsd` |
| `device` | `string` | `"/dev/ordnance-gps"` | Persistent udev symlink or serial device |
| `baud_rate` | `int` | `9600` | Standard NMEA rate (`4800..230400`) |
| `usb_serial` | `string` | `""` | Optional USB serial number written to `98-ordnance-local.rules` |
| `pps_device` | `string` | `""` | Optional PPS device (e.g. `/dev/pps0`) |
| `listen_network` | `bool` | `false` | Pass `-G` to `gpsd` to serve LAN clients |
| `chrony_gps_sync` | `bool` | `true` | Configure offline `chrony` SHM/PPS refclock in `/etc/chrony/conf.d/ordnance-gps.conf` |

### 5. `[hardware.radio]`
| Key | Type | Default | Notes |
| :--- | :--- | :--- | :--- |
| `enabled` | `bool` | `true` | Enables radio/rigctld stack |
| `rig_model_id` | `int` | `1` | Hamlib rig model ID (e.g., `3085` for IC-705, `1` for dummy) |
| `rig_device` | `string` | `"/dev/ordnance-rig"` | Persistent udev CAT port |
| `rig_baud` | `int` | `19200` | Standard CAT baud rate (`1200..115200`) |
| `rig_usb_serial` | `string` | `""` | Optional USB serial pin for `/dev/ordnance-rig` |
| `keyer_device` | `string` | `"/dev/ordnance-keyer"` | Persistent udev CW keyer port |
| `keyer_usb_serial` | `string` | `""` | Optional USB serial pin for `/dev/ordnance-keyer` |
| `keyer_wpm` | `int` | `20` | KiloCW / keyer speed (`5..60` WPM) |
| `audio_input` | `string` | `"default"` | ALSA / PipeWire / PulseAudio capture device |
| `audio_output` | `string` | `"default"` | ALSA / PipeWire / PulseAudio playback device |
| `audio_isolate_pipewire` | `bool` | `false` | Isolate digital-mode RF soundcard from desktop notification audio |
| `ptt_method` | `string` | `"cat"` | `cat`, `rts`, `dtr`, `vox`, or `gpio` |
| `rigctld_port` | `int` | `4532` | TCP port for Hamlib `rigctld` (`1..65535`) |
| `aprs_enabled` | `bool` | `false` | Enables Direwolf APRS beaconing (unless EMCON active) |
| `aprs_frequency_mhz` | `float` | `144.39` | Frequency in MHz (`1.8..1300.0`) |
| `aprs_beacon_comment` | `string` | `"OrdnanceOS Field Station"` | APRS beacon comment text |

### 6. `[mesh.meshtastic]`
| Key | Type | Default | Notes |
| :--- | :--- | :--- | :--- |
| `enabled` | `bool` | `true` | Enables Meshtastic configuration |
| `device` | `string` | `"/dev/ordnance-mesh"` | Persistent udev LoRa serial port |
| `usb_serial` | `string` | `""` | Optional USB serial pin for `/dev/ordnance-mesh` |
| `region` | `string` | `"US"` | Meshtastic regulatory LoRa region (`US`, `EU_868`, `ANZ`, etc.) |
| `modem_preset` | `string` | `"LONG_FAST"` | `LONG_FAST`, `LONG_SLOW`, `MEDIUM_FAST`, `SHORT_FAST`, etc. |
| `role` | `string` | `"CLIENT"` | `CLIENT`, `CLIENT_MUTE`, `ROUTER`, `ROUTER_CLIENT`, `TAK`, etc. |
| `channel_name` | `string` | `"Ordnance"` | Primary channel name |
| `channel_psk` | `string` | `"AQ=="` | **Sensitive** — base64 PSK (redacted by `--redact-keys`) |
| `hop_limit` | `int` | `3` | Mesh hop limit (`1..7`) |
| `meshcore_enabled` | `bool` | `false` | Enables secondary MeshCore radio |
| `meshcore_device` | `string` | `"/dev/ordnance-meshcore"` | MeshCore serial device |
| `meshcore_channel_key` | `string` | `""` | **Sensitive** — redacted by `--redact-keys` |
| `bridge_enabled` | `bool` | `false` | Enables OrdnanceMesh dual-radio bridge |

### 7. `[mesh.reticulum]`
| Key | Type | Default | Notes |
| :--- | :--- | :--- | :--- |
| `enabled` | `bool` | `false` | Enables Reticulum (`rnsd`) |
| `enable_transport` | `bool` | `false` | Act as a Reticulum transport/relay node |
| `share_instance` | `bool` | `true` | Share local RNS instance across user apps |
| `rnode_device` | `string` | `""` | Serial path for RNode LoRa transceiver |
| `rnode_frequency_hz` | `int` | `906875000` | `137_000_000..1_020_000_000` Hz |
| `rnode_bandwidth_hz` | `int` | `250000` | `7800..500_000` Hz |
| `rnode_txpower_dbm` | `int` | `17` | `0..30` dBm |
| `rnode_spreading_factor` | `int` | `8` | `7..12` |
| `rnode_coding_rate` | `int` | `5` | `5..8` |
| `tcp_interfaces` | `list[str]` | `[]` | Optional `host:port` TCP peers |
| `identity_key` | `string` | `""` | **Sensitive** — redacted by `--redact-keys` |

### 8. `[tak]`
| Key | Type | Default | Notes |
| :--- | :--- | :--- | :--- |
| `enabled` | `bool` | `false` | Enables OpenTAKServer / TAK client configuration |
| `server_mode` | `string` | `"local"` | `local`, `client`, or `federated` |
| `host` | `string` | `"127.0.0.1"` | TAK server IP or local hostname |
| `cot_port` | `int` | `8087` | Plain CoT TCP port |
| `tls_port` | `int` | `8089` | TLS CoT port |
| `webui_port` | `int` | `8081` | OpenTAKServer WebUI port |
| `callsign_prefix` | `string` | `"ORD"` | Tactical prefix combined with operator callsign |
| `team_color` | `string` | `"Cyan"` | Standard ATAK team color |
| `role` | `string` | `"Team Member"` | Standard ATAK tactical role |
| `cot_bridge_enabled` | `bool` | `true` | Bridge Meshtastic/APRS telemetry into CoT |
| `api_token` | `string` | `""` | **Sensitive** — redacted by `--redact-keys` |
| `enrollment_password` | `string` | `""` | **Sensitive** — redacted by `--redact-keys` |
| `ca_passphrase` | `string` | `""` | **Sensitive** — redacted by `--redact-keys` |

### 9. `[offline]`
| Key | Type | Default | Notes |
| :--- | :--- | :--- | :--- |
| `kiwix_enabled` | `bool` | `true` | Enables local `kiwix-serve` ZIM web server |
| `kiwix_port` | `int` | `8088` | HTTP port for offline Wikipedia/medical/survival ZIMs |
| `serve_kiwix_on_lan` | `bool` | `false` | Bind `kiwix-serve` to `0.0.0.0` for LAN EUDs (forced to `127.0.0.1` during EMCON) |
| `required_packs` | `list[str]` | `["tier0-core"]` | Pack IDs managed by `ordnance-packs` (`wikimed-en`, `appropedia-en`, `ifixit-en`, `osm-us-regional-pmtiles`, etc.) |
| `zim_dir` | `string` | `"/var/lib/ordnance/offline/zim"` | Directory containing `.zim` archives |
| `zim_files` | `list[str]` | `[]` | Optional explicit `.zim` filenames |
| `osm_tiles_dir` | `string` | `"/var/lib/ordnance/offline/maps"` | Directory for offline OpenStreetMap vector tiles |
| `osm_format` | `string` | `"pmtiles"` | Vector tile container format (`pmtiles` or `mbtiles`) |
| `maps_port` | `int` | `8090` | Local tile server port |
| `tier2_archive_dir` | `string` | `"/mnt/ordnance-archive"` | External SSD/NVMe mount path for Tier 2 base-station archives |
| `eas_monitor_enabled` | `bool` | `false` | Enables NOAA Weather Radio / EAS-SAME SDR monitor |
| `eas_frequency_mhz` | `float` | `162.55` | NOAA frequency (`162.400..162.550` MHz) |
| `hf_schedules_path` | `string` | `"/var/lib/ordnance/offline/hf-schedules.json"` | Local shortwave/HF broadcast schedule database |

---

## Config Propagation Map

When `ordnance-apply` executes, it persists the canonical profile to `/etc/ordnance/Ordnancefile` (`0600`) and updates:

| Subsystem | Generated / Updated Files | Managed Services |
| :--- | :--- | :--- |
| `udev` | `/etc/udev/rules.d/98-ordnance-local.rules` | `udevadm` reload |
| `gpsd` | `/etc/default/gpsd`, `/etc/chrony/conf.d/ordnance-gps.conf` | `gpsd.service`, `chrony.service` |
| `fldigi` | `~/.fldigi/ordnance-profile.xml` | — |
| `direwolf` | `/etc/ordnance/direwolf.conf` | `direwolf.service` |
| `kilocw` | `~/.config/kilocw/config.toml` | — |
| `rigctld` | `/etc/default/ordnance-rigctld` | `rigctld.service` |
| `meshtastic` | `/etc/ordnance/meshtastic.yaml`, `/etc/ordnance/mesh-bridge.toml` | `meshtasticd.service`, `ordnance-mesh-bridge.service` |
| `reticulum` | `~/.reticulum/config` | `rnsd.service` |
| `tak` | `/etc/ordnance/opentakserver.yml`, `/etc/ordnance/cot-bridge.toml` | `opentakserver.service`, `ordnance-cot-bridge.service` |
| `offline` | `/etc/ordnance/kiwix-serve.env`, `/etc/ordnance/offline.conf` | `kiwix-serve.service`, `ordnance-eas-monitor.service` |
| `emcon` | `/etc/ordnance/emcon.conf`, `/var/lib/ordnance/{emcon,power,nightvision}.state` | `ordnance-emcon`, `ordnance-power`, `ordnance-nightvision` |
