<p align="center">
  <img src="assets/branding/ordnance-logo.svg" alt="OrdnanceOS — Preparedness, Survival, Comms" width="280" />
</p>

<p align="center">
  <strong>Work in Progress:</strong> OrdnanceOS is currently under active development and is not yet ready for production field deployment.
</p>

# OrdnanceOS

**An open-source (GPLv3), offline-first Linux distribution engineered specifically for Emergency Preparedness, Survival, and Off-Grid Communications.**

- **Official Website:** [https://kilodelta8.github.io/OrdnanceOS/](https://kilodelta8.github.io/OrdnanceOS/)
- **API Reference (Doxygen):** [https://kilodelta8.github.io/OrdnanceOS/api/](https://kilodelta8.github.io/OrdnanceOS/api/)
- **Repository:** `kilodelta8/OrdnanceOS`
- **License:** GNU General Public License v3.0 ([LICENSE](LICENSE))
- **Design Goals:** Straightforward setup, zero telemetry, full operation without internet access, and support for RF, mesh, satellite, and local data exchange.

---

## Target Spins & Shared Architecture

OrdnanceOS maintains a single shared Debian package stack (`ordnance-core`, `ordnance-cli`, `ordnance-packs`, `ordnance-doctrine`, `ordnance-security`, `ordnance-control-center`, `ordnance-comms-meta`) deployed across three hardware and desktop spins:

| Spin | Architecture | Base | Target Hardware & Role |
| :--- | :--- | :--- | :--- |
| **OrdnanceOS GNOME** | `x86_64` | Ubuntu 24.04 LTS (`noble`) + GNOME | Modern laptops, ruggedized tablets, and field workstations |
| **OrdnanceOS MATE** | `x86_64` | Ubuntu 24.04 LTS (`noble`) + MATE | Older, low-RAM, battery-efficient field laptops & netbooks |
| **OrdnanceOS Pi** | `arm64` | Raspberry Pi OS (`bookworm`, ARM64 via `pi-gen`) | Raspberry Pi 4/5 portable nodes, vehicle dashboards, headless mesh/TAK servers |

---

## Core Capabilities & Pre-Installed Stack

- **Offline Knowledge & Navigation:** Kiwix (`kiwix-serve` local web server with optional LAN serving), offline OpenStreetMap vector tiles (PMTiles/MBTiles), local `gpsd` integration, and tiered offline data packs (`ordnance-packs`: Tier 0 baked-in core references, Tier 1 downloadable/USB-importable ZIM & regional OSM packs, Tier 2 external SSD/NVMe base-station archives).
- **Mesh Networking:** Meshtastic, MeshCore, Reticulum (RNS), and OrdnanceMesh dual-radio bridge.
- **Tactical / Situational Awareness:** OpenTAKServer and Cursor-on-Target (CoT) bridging.
- **Radio / RF Modes:** AEGIS-HF (AFDM Delay-Doppler HF modem, -28 dB Survival Floor, `aegis://` sites), KiloCW, `fldigi`, WSJT-X, JS8Call, Direwolf (APRS/Packet), Pat (Winlink), Hamlib (`rigctld`), SDR++ / GQRX.
- **Satellite & Broadcast:** SatDump (weather satellite decoding), EAS/SAME emergency alert monitoring, HF/shortwave broadcast schedules.
- **EMCON / Power Management:** Quick-toggle radio silence (`ordnance-emcon`), low-power survival profiles (`ordnance-power`), and red-light night vision mode (`ordnance-nightvision`).
- **OrdnanceOS Control Center:** Standalone 7-tab Python + GTK4 + Libadwaita settings app (compatible with GNOME, MATE, and Pi touchscreens) with persistent EMCON Status Pill (`NORMAL`/`RX-ONLY`/`BLACKOUT`), Red-Light Night Mode CSS toggle, Dashboard, Identity (DMR ID + GPS-to-Grid sync), Radio & Audio (visual USB serial mapper + CW keyer test), Mesh & TAK (Meshtastic QR generator), GPS & Time (`gpsd` + offline `chrony`), Offline Data (`ordnance-packs`), and Profiles (`--dry-run` diff preview & `--redact-keys` export).
- **Declarative Field Profiles (`Ordnancefile`):** Versioned TOML profiles applied via `ordnance-apply` and captured via `ordnance-export --redact-keys`.

---

## Repository Structure

```text
OrdnanceOS/
├── Doxyfile                            # Doxygen configuration for HTML API reference (docs/doxygen/html)
├── LICENSE                             # GPLv3
├── Makefile                            # Local test, verify, ecosystem sync, package & spin build targets
├── ecosystem.env                       # Pinned URLs & refs for sister repos (OrdnanceMesh/Comms/Doctrine/KiloCW)
├── site/                               # Static zero-tracker GitHub Pages download portal & intro overlay
├── scripts/
│   └── sync-ecosystem.sh               # Clones/updates pinned sister repos into .gitignored vendor/
├── assets/
│   └── branding/                       # Olive drab (#556B2F) SVG logos, 512px PNG, wallpapers & hicolor icons
├── clients/                            # Canonical OrdnanceBus client contracts for KiloCW & OrdnanceMesh
├── packages/                           # Custom .deb source packages
│   ├── ordnance-core/                  # ordnanced (OrdnanceBus), ordnance-ctl, udev, EMCON, themes, Plymouth
│   ├── ordnance-cli/                   # ordnance-apply, ordnance-export, TOML v1 schema & propagators
│   ├── ordnance-packs/                 # Tier 0/1/2 offline ZIM/OSM pack downloader, verifier & USB importer
│   ├── ordnance-doctrine/              # Kiwix doctrine ZIM builder + hardened ordnance-kiwix.service
│   ├── ordnance-security/              # LUKS2 argon2id hardening, ordnance-panic & initramfs duress hook
│   ├── ordnance-control-center/        # 7-tab Python + GTK4 + Libadwaita Control Center app
│   └── ordnance-comms-meta/            # Curated RF, mesh, TAK, satellite, and offline knowledge metapackage
├── tests/
│   └── verify_all.sh                   # End-to-end OrdnanceBus, Doctrine, Panic & Python verification suite
├── builders/
│   ├── ubuntu/                         # live-build configs (common/, spin-gnome/, spin-mate/)
│   └── pi/                             # pi-gen custom stage-ordnance/ for ARM64 .img.xz images
├── profiles/                           # Starter & scenario Ordnancefile TOML templates
├── docs/
│   ├── BUILDING.md                     # Building .deb packages, Ubuntu ISOs, Pi images, and Doxygen API docs
│   ├── RELEASE.md                      # Release workflows, optional GPG secrets, and GitHub Pages setup
│   └── ORDNANCEFILE_SPEC.md            # Complete v1 Ordnancefile TOML schema specification
└── .github/workflows/
    ├── build-packages.yml              # Build .deb packages, GPG-signed APT metadata (ordnance.gpg) -> gh-pages
    ├── release-spins.yml               # Build all 3 spins + .debs + SHA256SUMS.txt -> GitHub Releases
    ├── build-ubuntu-iso.yml            # Matrix GNOME & MATE zstd ISOs (1.9 GB split guard)
    ├── build-pi-image.yml              # ARM64 pi-gen xz-9 .img.xz (multiarch/qemu)
    └── deploy-pages.yml                # Build Doxygen API docs + deploy static portal & /api/ to GitHub Pages
```

---

## Quick Start: Declarative Profiles (`Ordnancefile`)

```bash
# Preview changes without modifying system files or restarting services
ordnance-apply --dry-run profiles/field-portable.Ordnancefile

# Apply a field profile to the system
sudo ordnance-apply profiles/field-portable.Ordnancefile

# Export live machine configuration with secrets/PSK/passwords redacted for sharing
ordnance-export --redact-keys --output my-station.Ordnancefile

# List Tier 0/1/2 offline knowledge & map packs, import offline from USB, and verify checksums
ordnance-packs list
ordnance-packs import /media/operator/ORDNANCE_USB
ordnance-packs verify
```

See [docs/ORDNANCEFILE_SPEC.md](docs/ORDNANCEFILE_SPEC.md) for the full TOML specification and [docs/BUILDING.md](docs/BUILDING.md) for package and OS image build instructions.

---

## OrdnanceOS Ecosystem (`kilodelta8`)

OrdnanceOS acts as the OS distribution and integration layer for the `kilodelta8` ecosystem. Core runtime sister projects are pinned in [`ecosystem.env`](ecosystem.env) and synced via `make sync-ecosystem` (`scripts/sync-ecosystem.sh` -> `.gitignored` `vendor/`):

| Project | Portal & Repository | Role in the OrdnanceOS Ecosystem |
| :--- | :--- | :--- |
| **AEGIS-HF** | [Site](https://kilodelta8.github.io/aegis-hf/) · [Repo](https://github.com/kilodelta8/aegis-hf) | Offline-first HF digital communications stack (AFDM Delay-Doppler core, -28 dB CSS/4-GFSK Survival Floor, CA-Polar/QC-LDPC/RaptorQ FEC, pure-HF `aegis://` text sites, KISS TCP &amp; Winlink TCP daemon) staged via `ecosystem.env` and builder hooks |
| **StarTrack** | [Site](https://kilodelta8.github.io/StarTrack/) · [Repo](https://github.com/kilodelta8/StarTrack) | Dual-NEMA stepper azimuth/elevation VHF/UHF Yagi antenna rotator with satellite, ISS, lunar, and celestial tracking plus Doppler shift compensation |
| **KiloCW** | [Site](https://kilodelta8.github.io/KiloCW/) · [Repo](https://github.com/kilodelta8/KiloCW) | Cross-platform QRP CW Morse code DSP decoder, keyer, and transceiver utility compiled with `-DENABLE_ORDNANCE_BUS=ON` to read `/etc/ordnance/operator.toml`, obey EMCON locks, and publish `ordnance.rf.decoded` |
| **OrdnanceComms** | [Site](https://kilodelta8.github.io/OrdnanceComms/) · [Repo](https://github.com/kilodelta8/OrdnanceComms) | Multi-transport C++20 PACE router, brevity codec, and EMCON lockout engine across IP MANET, LoRa mesh, and HF CW |
| **OrdnanceDoctrine** | [Site](https://kilodelta8.github.io/OrdnanceDoctrine/) · [Repo](https://github.com/kilodelta8/OrdnanceDoctrine) | Offline Kiwix ZIM emergency preparedness, FEMA ICS/NIMS, field survival, and State Defense Force reference library served by `ordnance-kiwix.service` on `127.0.0.1:8088` |
| **OrdnanceMesh** | [Site](https://kilodelta8.github.io/OrdnanceMesh/) · [Repo](https://github.com/kilodelta8/OrdnanceMesh) | Dual-radio Meshtastic/MeshCore off-grid telemetry bridge, OpenTAKServer CoT gateway, and OrdnanceBus client (`ordnance.mesh.rx`/`tx`, `ordnance.rf.decoded`, `ordnance.sys.emcon`) |
