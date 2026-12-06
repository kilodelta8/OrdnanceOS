# Building OrdnanceOS (`BUILDING.md`)

OrdnanceOS builds five shared Debian packages (`ordnance-core`, `ordnance-cli`, `ordnance-packs`, `ordnance-control-center`, `ordnance-comms-meta`) and assembles three hardware/desktop spins from this monorepo.

---

## 1. Local Development & Testing (macOS or Linux)

Requires Python 3.11+ (zero external Python dependencies for `ordnance-cli`).

```bash
# Run ordnance-cli and Control Center headless tests
make test

# Dry-run validate all starter Ordnancefile profiles in profiles/
make validate-profiles
```

---

## 2. Building `.deb` Packages (Debian / Ubuntu Build Host)

Install Debian packaging prerequisites:

```bash
sudo apt-get update
sudo apt-get install -y debhelper dh-python python3-all python3-setuptools dpkg-dev devscripts
```

Build all five packages into `dist/debs/`:

```bash
make deb-packages
```

---

## 3. Building Ubuntu 24.04 LTS (`noble`) Live ISOs (GNOME & MATE Spins, `x86_64`)

Install `live-build` on an Ubuntu/Debian `x86_64` host:

```bash
sudo apt-get install -y live-build debootstrap squashfs-tools zstd xorriso curl
```

Build packages first, then build your target spin:

```bash
make deb-packages
make build-gnome   # Output: dist/OrdnanceOS-<ver>-gnome-x86_64.iso (+ .sha256)
make build-mate    # Output: dist/OrdnanceOS-<ver>-mate-x86_64.iso (+ .sha256)
```

---

## 4. Building Raspberry Pi OS (`bookworm`, ARM64) Image (`pi-gen`)

Requires Docker and `qemu-user-static` (`binfmt_misc`) on a Linux build host:

```bash
sudo apt-get install -y docker.io qemu-user-static binfmt-support xz-utils
make deb-packages
make build-pi      # Output: dist/OrdnanceOS-<ver>-pi-arm64.img.xz (+ .sha256)
```

---

## 5. Automated CI/CD Pipelines (GitHub Actions on `ubuntu-24.04`)

| Workflow | Trigger | Outputs |
| :--- | :--- | :--- |
| `.github/workflows/build-packages.yml` | Push to `main` (`packages/**`), `v*` tags, manual dispatch | Builds `.deb` packages via `dpkg-buildpackage -us -uc -b`, indexes `amd64`/`arm64` via `apt-ftparchive`, signs `Release`/`InRelease` (`GPG_PRIVATE_KEY` + `GPG_PASSPHRASE`), exports `ordnance.gpg`, and deploys to `gh-pages` via `peaceiris/actions-gh-pages@v4` |
| `.github/workflows/build-ubuntu-iso.yml` | `v*` tags, manual dispatch (`all`, `gnome`, `mate`) | Reclaims runner disk space (`jlumbroso/free-disk-space@main`), injects `https://kilodelta8.github.io/OrdnanceOS` + `ordnance.gpg` into `live-build`, builds `iso-hybrid` with `zstd` SquashFS, generates `.sha256`, splits ISOs > 1.9 GB (`split -b 1900M`), attaches to Releases on `v*` tags or uploads 3-day artifacts on manual runs |
| `.github/workflows/build-pi-image.yml` | `v*` tags, manual dispatch | Reclaims runner disk space (`jlumbroso/free-disk-space@main`), enables `multiarch/qemu-user-static`, clones `pi-gen` (`arm64`), injects `stage-ordnance`, skips `stage2`/`stage4`/`stage5` exports, runs `./build-docker.sh` with `xz` level-9 compression, generates `.sha256`, and attaches `OrdnanceOS-<version>-pi-arm64.img.xz` to Releases on `v*` tags (or 3-day artifacts on manual runs) |

### Repository Secrets for GPG-Signed APT Releases
Configure these secrets in GitHub Settings → Secrets and variables → Actions to sign `Release.gpg` and `InRelease` and export `ordnance.gpg` to `gh-pages`:
- `GPG_PRIVATE_KEY` — ASCII-armored GPG private key for the OrdnanceOS APT signing key
- `GPG_PASSPHRASE` — Passphrase for the signing key (empty string if passwordless)
