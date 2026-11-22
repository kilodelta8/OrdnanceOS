# OrdnanceOS

**A reproducible, power-cut-resilient, Debian-based survival Linux distribution for off-grid tactical communications, local ATAK servers, and offline knowledge/AI.**

OrdnanceOS is the dedicated operating system for the **OrdnanceMesh** ecosystem. It builds from a single shared provisioning stack into two flashable targets:
- **ARM64 (`OrdnanceOS-arm64`)**: Minimal, headless image for **Raspberry Pi 5** solar/EMP-hardened ammo-can relays (*OrdnanceBox*).
- **x86_64 (`OrdnanceOS-x86_64`)**: Bootable hybrid ISO for base-station mini-PCs, laptops, and GPU workstations running full offline AI models.

---

## Core Capabilities

- **Zero-Cloud Air-Gapped Operation:** Boots and runs 100% offline with local DNS/DHCP (`10.88.0.1/24`), serving `bridge.ordnance.local`, `tak.ordnance.local`, and `nomad.ordnance.local` to connected EUDs and laptops.
- **Meshtastic + MeshCore Dual-Radio Bridge:** Integrates pinned releases from the **OrdnanceMesh** repository ([AMMB](https://github.com/AkitaEngineering/Akita-Meshtastic-Meshcore-Bridge) or [MESH-API](https://github.com/mr-tbot/mesh-api)) with deterministic `udev` USB serial mapping (`/dev/ordnance-meshtastic`, `/dev/ordnance-meshcore`) and automatic USB watchdog recovery.
- **Local ATAK Infrastructure:** Pre-stages [OpenTAKServer](https://github.com/brian7704/OpenTAKServer) (Python 3.10+, RabbitMQ, OpenSSL, nginx, optional MediaMTX) with first-boot unique CA certificate generation and offline MBTiles map hosting.
- **Offline Knowledge & Local AI ([Project NOMAD](https://github.com/crosstalk-solutions/project-nomad)):** Pre-installs Docker Engine and the Project NOMAD Command Center (Wikipedia, medical/survival references, offline maps, Khan Academy/Kolibri, and optional Ollama local LLMs) synced cleanly onto `/data`.
- **Automatic Starlink Mini Failover:** Opportunistic WAN routing over Ethernet/USB-Ethernet—federates TAK, bridges remote MQTT, and refreshes offline archives while connected, then drops cleanly to air-gapped LAN/LoRa/MANET mode with zero timeouts when unplugged.
- **Power-Cut-Safe OverlayFS Storage:** Read-only root filesystem (`overlayroot`) paired with a dedicated `/data` persistence partition so abrupt battery disconnects never corrupt the OS.
- **Field RF & SDR Toolkit:** Ships ready for emergency RF work with `direwolf`, `pat` (Winlink), `rtl-sdr`, `multimon-ng`, `meshtastic` CLI, and `meshcore-cli`.

---

## Repository Structure

```text
OrdnanceOS/
├── README.md                          # You are here
├── Makefile                           # `make arm64` | `make x86_64` | `make verify`
├── versions.env                       # Pinned OrdnanceMesh, NOMAD, OTS, and container digests
├── common/                            # Shared provisioning stages (ARM64 + x86_64)
│   ├── 01-base-hardening/             # UFW firewall, SSH keys, static LAN, dnsmasq, Starlink failover
│   ├── 02-mesh-bridge/                # AMMB / MESH-API install, udev serial rules, USB watchdog
│   ├── 03-opentakserver/              # OpenTAKServer, RabbitMQ, first-boot CA cert generator
│   ├── 04-project-nomad/              # Docker Engine, NOMAD Compose stack, `nomad-sync` CLI
│   ├── 05-radio-tools/                # Direwolf, Pat/Winlink, rtl-sdr, meshtastic & meshcore CLIs
│   └── 06-overlayfs-persistence/      # Read-only rootfs, /data bind-mounts, `ordnance-rw`/`ro`
├── arm64-rpi5/                        # RPi-Distro/pi-gen (arm64 branch) builder
│   ├── config                         # IMG_NAME=OrdnanceOS-arm64, Debian Bookworm/Trixie target
│   └── stage-ordnance/                # Invokes common/01..06 inside pi-gen chroot
├── x86_64-base/                       # Debian live-build config for base-station PCs
│   ├── auto/config                    # Debian Stable + optional NVIDIA/AMD ROCm GPU drivers
│   └── config/hooks/live/             # Invokes common/01..06 + Ollama GPU runtime setup
├── scripts/                           # Helper tools (`ordnance-rw`, `ordnance-ro`, `nomad-sync`, clone)
└── docs/                              # Architecture notes, flashing guide, cold-spare SOP
```

---

## Build Pipeline Stages

1. **`01-base-hardening`** — Starts from minimal 64-bit Debian / Raspberry Pi OS Lite. Locks down UFW, enforces SSH key auth, configures static LAN (`10.88.0.1/24`) + `dnsmasq` offline DNS/DHCP, and sets `systemd-networkd` route metrics for seamless Starlink WAN failover.
2. **`02-mesh-bridge`** — Installs the pinned **OrdnanceMesh** bridge stack inside an isolated Python venv/container, deploys persistent `udev` rules by USB serial number so reboots never swap `/dev/ttyUSB0` and `/dev/ttyUSB1`, and enables the USB serial watchdog service.
3. **`03-opentakserver`** — Installs OpenTAKServer via its Debian/Raspberry Pi installer and configures a one-shot first-boot service so every freshly flashed unit generates unique TLS/CA certificates locally.
4. **`04-project-nomad`** — Installs Docker Engine and pre-pulls Project NOMAD container images without bloating the base OS image. Large knowledge packs (Wikipedia ZIMs, offline maps, Ollama models) live on `/data/nomad` and are populated via `ordnance-nomad-sync` while online or cloned from a pre-seeded SSD.
5. **`05-radio-tools`** — Pre-installs core amateur radio, APRS, Winlink, SDR, and LoRa CLI utilities for field diagnostics and emergency comms.
6. **`06-overlayfs-persistence`** — Applies the 3-partition read-only root + `/data` bind-mount layout and installs the `ordnance-rw` / `ordnance-ro` maintenance scripts.

---

## Power-Cut-Safe Storage Architecture

Enabling `overlayfs` naively across the entire drive causes TAK certificates, bridge logs, and Project NOMAD archives to vanish on reboot or exhaust RAM. OrdnanceOS enforces a strict 3-partition layout:

| Partition | Mount | Filesystem & Mode | Purpose |
| :--- | :--- | :--- | :--- |
| **p1 (512 MB)** | `/boot/firmware` | FAT32, **read-only** | Kernel, RPi 5 device tree, `config.txt`, `cmdline.txt` |
| **p2 (12–16 GB)** | `/` | ext4 **read-only lower** + `tmpfs` upper (`overlayroot`) | OS binaries, Python venvs, bridge code, OpenTAKServer, systemd units |
| **p3 (Remaining NVMe/SD)** | `/data` | ext4 (`noatime,commit=30,data=ordered`) | Persistent bind-mounts: `/data/ordnancemesh`, `/data/opentakserver`, `/data/docker`, `/data/nomad` |

### Maintenance & Cold-Spare Workflow
- **Intentional OS updates:** Run `sudo ordnance-rw` to remount the lower root writable, apply updates, then run `sudo ordnance-ro` to re-lock and reboot cleanly.
- **EMP Cold-Spare Cloning:** Because `p1` and `p2` are immutable, golden backup NVMe/SD cards for unpenetrated Faraday cold-spare ammo cans can be flashed identically with `bmaptool`, and `/data` synced incrementally via `rsync`.

---

## Local Offline Endpoints

Once booted, devices connected to the OrdnanceOS LAN or Wi-Fi hotspot resolve these services with zero internet access:

| Service | Local Hostname | Purpose |
| :--- | :--- | :--- |
| **Mesh Bridge & Telemetry** | `http://bridge.ordnance.local` | Meshtastic ↔ MeshCore bridge status, channel map, solar/battery metrics |
| **ATAK Server** | `https://tak.ordnance.local` | OpenTAKServer WebUI, client certificate enrollment, offline map tiles |
| **Knowledge & AI Portal** | `http://nomad.ordnance.local` | Project NOMAD Command Center (Wikipedia, medical/survival docs, maps, AI) |

---

## Building From Source

Requires a Linux build host (Debian/Ubuntu recommended) with Docker and `qemu-user-static` (`binfmt_misc`) installed.

```bash
# 1. Clone OrdnanceOS
git clone https://github.com/<your-org>/OrdnanceOS.git
cd OrdnanceOS

# 2. Review pinned upstream versions
cat versions.env

# 3. Build ARM64 Raspberry Pi 5 image (uses RPi-Distro/pi-gen in Docker)
make arm64
# Output: dist/OrdnanceOS-arm64-<version>.img.xz (+ .sha256)

# 4. Build x86_64 base-station ISO (uses Debian live-build in Docker)
make x86_64
# Output: dist/OrdnanceOS-x86_64-<version>.iso (+ .sha256)
```

---

## Release Validation Gates

Every tagged OrdnanceOS release must pass four field-readiness checks before publishing:

1. **Air-Gapped Boot Check:** Freshly flashed image boots with zero network cables attached and zero outbound DNS/HTTP errors.
2. **90-Second Service Health:** `ordnance-bridge`, `opentakserver`, `dnsmasq`, and `project-nomad` all report `active (running)` within 90 seconds of cold boot.
3. **10× Hard Power-Cut Drill:** Abruptly cutting power 10 consecutive times under active dual-mesh bridge traffic leaves `/` uncorrupted and `/data` intact on reboot.
4. **Starlink Failover Drill:** Unplugging Starlink Mini mid-session keeps local ATAK, Meshtastic–MeshCore bridging, and Project NOMAD 100% operational within 5 seconds.

---

## Sister Repository & Upstream Projects

- **OrdnanceMesh** — Hardware CAD/BOMs, dual-radio bridge configs, ATAK packages, and iOS/Android companion apps *(sister repo)*
- [RPi-Distro/pi-gen](https://github.com/RPi-Distro/pi-gen) — Official Raspberry Pi OS image builder (`arm64` branch)
- [Project NOMAD](https://github.com/crosstalk-solutions/project-nomad) — Offline knowledge, maps, education & local AI server
- [OpenTAKServer](https://github.com/brian7704/OpenTAKServer) — Open-source TAK server for ARM64 & x86_64
- [Akita Meshtastic-MeshCore Bridge (AMMB)](https://github.com/AkitaEngineering/Akita-Meshtastic-Meshcore-Bridge) — Bidirectional Meshtastic ↔ MeshCore serial/MQTT bridge
- [MESH-API](https://github.com/mr-tbot/mesh-api) — Multi-radio Meshtastic + MeshCore router & AI bridge
