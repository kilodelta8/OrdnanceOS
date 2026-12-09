<p align="center">
  <img src="assets/branding/ordnance-logo.svg" alt="OrdnanceOS — Preparedness, Survival, Comms" width="280" />
</p>

<p align="center">
  <strong>Work in Progress:</strong> OrdnanceOS is currently under active development and is not yet ready for production field deployment.
</p>

# OrdnanceOS

**An open-source (GPLv3), offline-first Linux distribution engineered specifically for Emergency Preparedness, Survival, and Off-Grid Communications.**

- **Official Website:** [https://kilodelta8.github.io/OrdnanceOS/](https://kilodelta8.github.io/OrdnanceOS/)
- **Repository:** `kilodelta8/OrdnanceOS`
- **License:** GNU General Public License v3.0 ([LICENSE](LICENSE))
- **Core Philosophy:** Intuitive, zero-telemetry, 100% functional without internet, capable of all-mode RF/mesh/satellite communications and local data exchange.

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
- **Radio / RF Modes:** KiloCW, `fldigi`, WSJT-X, JS8Call, Direwolf (APRS/Packet), Pat (Winlink), Hamlib (`rigctld`), SDR++ / GQRX.
- **Satellite & Broadcast:** SatDump (weather satellite decoding), EAS/SAME emergency alert monitoring, HF/shortwave broadcast schedules.
- **EMCON / Power Management:** Quick-toggle radio silence (`ordnance-emcon`), low-power survival profiles (`ordnance-power`), and red-light night vision mode (`ordnance-nightvision`).
- **OrdnanceOS Control Center:** Standalone 7-tab Python + GTK4 + Libadwaita settings app (compatible with GNOME, MATE, and Pi touchscreens) with persistent EMCON Status Pill (`NORMAL`/`RX-ONLY`/`BLACKOUT`), Red-Light Night Mode CSS toggle, Dashboard, Identity (DMR ID + GPS-to-Grid sync), Radio & Audio (visual USB serial mapper + CW keyer test), Mesh & TAK (Meshtastic QR generator), GPS & Time (`gpsd` + offline `chrony`), Offline Data (`ordnance-packs`), and Profiles (`--dry-run` diff preview & `--redact-keys` export).
- **Declarative Field Profiles (`Ordnancefile`):** Versioned TOML profiles applied via `ordnance-apply` and captured via `ordnance-export --redact-keys`.

---

## Repository Structure

```text
OrdnanceOS/
├── LICENSE                             # GPLv3
├── Makefile                            # Local test, verify, ecosystem sync, package & spin build targets
├── ecosystem.env                       # Pinned URLs & refs for sister repos (OrdnanceMesh/Comms/Doctrine/KiloCW)
├── scripts/
│   └── sync-ecosystem.sh               # Clones/updates pinned sister repos into .gitignored vendor/
├── assets/
│   └── branding/                       # Olive drab (#556B2F) SVG logos, 512px PNG & hicolor icon theme
├── clients/                            # Canonical OrdnanceBus client contracts for KiloCW & OrdnanceMesh
├── packages/                           # Custom .deb source packages
│   ├── ordnance-core/                  # ordnanced (OrdnanceBus), ordnance-ctl, udev, EMCON, Plymouth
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
│   ├── BUILDING.md                     # Building .deb packages, Ubuntu ISOs, and Pi images
│   └── ORDNANCEFILE_SPEC.md            # Complete v1 Ordnancefile TOML schema specification
└── .github/workflows/
    ├── build-packages.yml              # Build .deb packages, GPG-signed APT metadata (ordnance.gpg) -> gh-pages
    ├── build-ubuntu-iso.yml            # Matrix GNOME & MATE zstd ISOs (1.9 GB split guard) -> Releases / 3d artifacts
    └── build-pi-image.yml              # ARM64 pi-gen xz-9 .img.xz (multiarch/qemu) -> Releases / 3d artifacts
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

## Sister Repositories (`kilodelta8` Ecosystem)

OrdnanceOS acts as the OS distribution and integration layer for four standalone upstream repositories pinned in [`ecosystem.env`](ecosystem.env) and synced via `make sync-ecosystem` (`scripts/sync-ecosystem.sh` -> `.gitignored` `vendor/`):

| Repository | Integration into OrdnanceOS |
| :--- | :--- |
| [kilodelta8/OrdnanceMesh](https://github.com/kilodelta8/OrdnanceMesh) | Installed into `/opt/ordnance/venv`; connects to OrdnanceBus (`ordnance.mesh.rx`/`tx`, `ordnance.rf.decoded`, `ordnance.sys.emcon`) |
| [kilodelta8/OrdnanceComms](https://github.com/kilodelta8/OrdnanceComms) | Installed into `/opt/ordnance/venv` as part of the off-grid communications stack |
| [kilodelta8/OrdnanceDoctrine](https://github.com/kilodelta8/OrdnanceDoctrine) | Release `ordnance-doctrine.zim` fetched into `/var/lib/ordnance/zim/` (or compiled from source) and served by `ordnance-kiwix.service` on `127.0.0.1:8088` |
| [kilodelta8/KiloCW](https://github.com/kilodelta8/KiloCW) | Compiled with `-DENABLE_ORDNANCE_BUS=ON` to read `/etc/ordnance/operator.toml`, obey EMCON locks, and publish `ordnance.rf.decoded` |
