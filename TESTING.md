> [!CAUTION]
> **WARNING — ALPHA SOFTWARE / USE AT YOUR OWN RISK**
>
> This software is a work in progress therefor there is currently no guarantee and you install/use it at your own risk.

# OrdnanceOS `v1.0.0-Alpha` Testing Guide

Thank you for helping field-test **OrdnanceOS `v1.0.0-Alpha`**. Every bug report, hardware note, and failure log directly hardens the OS before general field use.

## Master Testing Document

Download the official fillable testing checklist and report template before starting your run:

- **[OrdnanceOS v1.0.0-Alpha Master Testing Document.docx](docs/OrdnanceOS-v1.0.0-Alpha-Master-Testing-Document.docx)**

---

## What We Are Looking For in Testers

- **Real-world hardware & VM coverage:** Bare-metal `x86_64` laptops/workstations, virtual machines (QEMU/KVM, VirtualBox, Proxmox, VMware), and **Raspberry Pi 5 ARM64** hardware across all three spins:
  - `ordnanceos-gnome-amd64.iso` (Ubuntu 24.04 LTS + GNOME)
  - `ordnanceos-mate-amd64.iso` (Ubuntu 24.04 LTS + MATE)
  - `ordnanceos-pi5-arm64.img.xz` (Raspberry Pi OS Bookworm ARM64)
- **Honest, reproducible defect reports:** Crashes, kernel panics, UI freezes, broken launchers, missing packages or dependencies, permission errors, and USB/serial device mismatches—along with exact reproduction steps and logs.
- **Verification of core guarantees:**
  - Offline-first operation with zero external network dependencies.
  - Zero telemetry and zero unsolicited outbound traffic.
  - Power-cut resilience and clean boot recovery.
  - EMCON enforcement across **`GREEN`**, **`YELLOW`**, and **`RED`** states.
  - Strict **AI opt-out default**: `llvm` and `llvm-*` packages must **never** be installed by default, and may only be installed on a confirmed OrdnanceOS system when the operator has explicitly opted in to AI features (`/etc/ordnance/ai-features.conf`).
- **RF & peripheral compatibility notes:** Transceivers, USB soundcards, CAT serial cables, CW keyers, TNCs, SDR dongles, GPS receivers, and LoRa/mesh nodes (manufacturer, model, USB VID:PID, and working/failing behavior).

---

## Full Testing Scope (End-to-End)

Work through the seven phases below in order and record results in [OrdnanceOS v1.0.0-Alpha Master Testing Document.docx](docs/OrdnanceOS-v1.0.0-Alpha-Master-Testing-Document.docx).

### 1. Download, Integrity Verification, Flashing & Installation
- Download your target spin image and `SHA256SUMS.txt` from [GitHub Releases](https://github.com/kilodelta8/OrdnanceOS/releases).
- For **Raspberry Pi 5**, verify `ordnanceos-pi5-arm64.img.xz` against `SHA256SUMS.txt` and flash directly with Raspberry Pi Imager or `xzcat | sudo dd`.
- For **GNOME** and **MATE** (`amd64`), follow the 2-part split ISO steps below before flashing.
- Flash to USB/SD/NVMe media (or attach to a VM) and verify BIOS/UEFI or Raspberry Pi 5 boot.
- Test full-disk **LUKS2** encryption setup and passphrase unlock.
- Apply and validate `operator.toml` and the starter `Ordnancefile` profiles (`base-station-archive`, `emcon-silent`, `field-portable`, `pi-headless-relay`).

#### Installing from a 2-Part Split ISO (GNOME / MATE)
Because GitHub Releases caps single files at 2.0 GB, x86_64 ISOs are published as `.part-aa` and `.part-ab`. The commands below use **GNOME**; substitute `mate` for `gnome` when installing **MATE**:

1. **Download Both Parts:** Download `ordnanceos-gnome-amd64.iso.part-aa`, `ordnanceos-gnome-amd64.iso.part-ab`, and `SHA256SUMS.txt` into the same folder.
2. **Reassemble the `.iso`:**
   - **Linux / macOS:**
     ```bash
     cat ordnanceos-gnome-amd64.iso.part-* > ordnanceos-gnome-amd64.iso
     ```
   - **Windows (Command Prompt `cmd.exe`, not PowerShell):**
     ```cmd
     copy /b ordnanceos-gnome-amd64.iso.part-aa + ordnanceos-gnome-amd64.iso.part-ab ordnanceos-gnome-amd64.iso
     ```
3. **Verify the Checksum:**
   - **Linux:**
     ```bash
     sha256sum -c --ignore-missing SHA256SUMS.txt
     ```
   - **macOS:**
     ```bash
     shasum -a 256 ordnanceos-gnome-amd64.iso
     ```
   - **Windows (`cmd.exe`):**
     ```cmd
     certutil -hashfile ordnanceos-gnome-amd64.iso SHA256
     ```
4. **Flash to USB & Boot:** Flash the reassembled `.iso` (**not** the `.part-*` files) with **BalenaEtcher**, **Rufus (DD Image mode)**, **Ventoy**, or Linux `dd`:
   ```bash
   sudo dd if=ordnanceos-gnome-amd64.iso of=/dev/sdX bs=4M status=progress oflag=sync
   ```

### 2. First Boot, Core Daemons, Permissions & Power-Cut Resilience
- Verify boot splash, login/desktop presentation, and first-boot stability.
- Confirm **`ordnanced`** (`OrdnanceBus` ZeroMQ Unix Domain Socket IPC daemon) is running cleanly (`systemctl status ordnanced` and `ordnance-ctl status`).
- Verify strict filesystem permissions:
  - `/etc/ordnance/operator.toml` is owned by `root:ordnance` with mode `0640` (contains no private keys or passwords).
  - `/etc/ordnance/keys/` is owned by `ordnanced:ordnance` with mode `0600`.
- Verify zero-telemetry posture (no `ubuntu-report`, `apport`, `whoopsie`, or unsolicited outbound connections on idle).
- Confirm the **AI opt-out guardrail**: verify `llvm` is not installed by default and `ordnance-install-llvm status` reports `ai_opt_in=false` and `llvm_allowed=false`.
- Verify hardware detection (Wi-Fi/Ethernet, audio, Bluetooth, display scaling, battery telemetry, and USB hubs).
- *(Optional, dedicated test hardware/VM only)* Test hard power-cut recovery and verify rootfs/daemon state comes back cleanly.

### 3. General Desktop Use, Theme Readability & Profile Switching
- Test everyday desktop responsiveness, window management, file manager, terminal, and display clarity under the tactical olive drab (`#556B2F`) and matte black (`#000000`) theme profiles.
- Test peripherals (external monitors, USB drives, audio headsets, keyboards/mice) and suspend/wake cycles.
- Test **`ordnance-packs`** (Tier 0 detection, Tier 1 install or offline USB import, SHA-256 verification) and switching between `Ordnancefile` profiles via `ordnance-apply --dry-run` and `ordnance-apply`.

### 4. Security & EMCON Enforcement (`ordnance-security`)
- Test all EMCON levels (**`GREEN`** / normal, **`YELLOW`** / RX-only TX-inhibit, **`RED`** / silent blackout with `rfkill` and red-light night mode).
- Confirm `rfkill list`, active `ufw`/firewall rules, and `/run/ordnance/emcon.state` reflect each state transition accurately.
- Reboot while in a restricted EMCON state and verify EMCON persistence across reboots (`ordnance-emcon-restore.service`).

### 5. Radio, RF & Tactical Communications
- Attach available USB serial/radio hardware and verify persistent `/dev/ordnance-*` udev symlinks (`/dev/ordnance-rig`, `/dev/ordnance-keyer`, `/dev/ordnance-mesh`, `/dev/ordnance-gps`).
- Verify ALSA/PipeWire audio routing and soundcard isolation for digital modes.
- Test integrated communications stack components:
  - **`OrdnanceComms`** (PACE routing / EMCON lockout behavior)
  - **`OrdnanceMesh`** (Meshtastic/MeshCore serial binding and TAK CoT bridging)
  - **`KiloCW`** (CW keyer/decoder and `ordnance.rf.decoded` bus publishing)
  - **`StarTrack`** (azimuth/elevation tracking integration where applicable)
  - **AX.25 / Direwolf** packet readiness and Hamlib `rigctld` CAT control.

### 6. Installed Applications & Offline Knowledge
- Launch and test **`ordnance-control-center`** across all 7 tabs (Dashboard, Identity, Radio & Audio, Mesh & TAK, GPS & Time, Offline Data, Profiles).
- Test **`ordnance-cli`** (`ordnance-apply --dry-run --diff`, `ordnance-apply`, `ordnance-export --redact-keys`).
- Verify **`OrdnanceDoctrine`** via `ordnance-kiwix.service` on `http://127.0.0.1:8088` works completely offline with zero external requests.
- Test offline maps/GPS (`gpsd` + `chrony`), **`Pat`** (Winlink), **`CHIRP`**, **`SDR++`** / **`SatDump`**, and core system utilities.

### 7. Clean Reboot, Shutdown Persistence & Self-Destruct / Panic Procedure
- Perform normal reboots and full power-offs; confirm operator profile, EMCON state, udev bindings, and offline packs persist cleanly.
- **Self-Destruct / Panic Procedure (`ordnance-panic`):**
  > [!WARNING]
  > **RUN THIS TEST LAST — DESTRUCTIVE OPERATION.**
  > Only execute live cryptographic erasure (`ordnance-panic --confirm-erase` or duress passphrase) on a **dedicated test machine, throwaway VM, or disposable scratch drive**. Live erasure destroys LUKS2 keyslots immediately and renders all data on the target volume permanently unrecoverable. Always verify `ordnance-panic --dry-run` first.

---

## How to Submit a Completed Report

1. Download and fill out **[OrdnanceOS v1.0.0-Alpha Master Testing Document.docx](docs/OrdnanceOS-v1.0.0-Alpha-Master-Testing-Document.docx)** completely:
   - Include **Date**, **Name**, **Email**, optional **Callsign**, and full **hardware / VM specifications**.
   - Mark all tested checkboxes, fill in section notes, and paste full error logs (such as `journalctl -p err -b`, `dmesg`, or `ordnance-ctl status` output) at the end of the document.
2. Copy and paste the **entire completed document** directly into the body of an email and send it to:
   - **To:** `kilo.kilo.delta8@gmail.com`
   - **Subject:** `OrdnanceOS v1.0.0-Alpha Test Report - [Your Name] - [Spin/Hardware]`

Example subject: `OrdnanceOS v1.0.0-Alpha Test Report - Jane Doe - MATE / ThinkPad T480`
