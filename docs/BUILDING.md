# Building OrdnanceOS (`BUILDING.md`)

OrdnanceOS builds seven shared Debian packages (`ordnance-core`, `ordnance-cli`, `ordnance-packs`, `ordnance-doctrine`, `ordnance-security`, `ordnance-control-center`, `ordnance-comms-meta`) and integrates five standalone sister repositories (`kilodelta8/OrdnanceMesh`, `kilodelta8/OrdnanceComms`, `kilodelta8/OrdnanceDoctrine`, `kilodelta8/KiloCW`, `kilodelta8/aegis-hf`) pinned in [`ecosystem.env`](../ecosystem.env).

---

## 1. Local Development & Testing (macOS or Linux)

Requires Python 3.11+ (zero external Python dependencies for `ordnance-cli`).

```bash
# Run ordnance-cli, ordnance-packs, Control Center & OrdnanceMesh tests
make test

# Run full end-to-end ecosystem verification suite (OrdnanceBus, Doctrine, Panic)
make verify

# Sync pinned sister repositories (OrdnanceMesh, OrdnanceComms, OrdnanceDoctrine, KiloCW, aegis-hf) into vendor/
make sync-ecosystem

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

Build all seven packages into `dist/debs/`:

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
make iso-gnome     # Output: dist/ordnanceos-gnome-amd64.iso (+ .sha256)
make iso-mate      # Output: dist/ordnanceos-mate-amd64.iso (+ .sha256)
```

---

## 4. Building Raspberry Pi OS (`bookworm`, ARM64) Image (`pi-gen`)

Requires Docker and `qemu-user-static` (`binfmt_misc`) on a Linux build host:

```bash
sudo apt-get install -y docker.io qemu-user-static binfmt-support xz-utils
make deb-packages
make img-pi5       # Output: dist/ordnanceos-pi5-arm64.img.xz (+ .sha256)
```

---

## 4.5 Building Local Doxygen API Documentation

Install `doxygen` and `graphviz` to generate the HTML API reference into `docs/doxygen/html/` (gitignored):

```bash
sudo apt-get install -y doxygen graphviz
doxygen Doxyfile
```

---

## 5. Automated CI/CD Pipelines (GitHub Actions on `ubuntu-24.04`)

| Workflow | Trigger | Outputs |
| :--- | :--- | :--- |
| `.github/workflows/build-packages.yml` | Push to `main` (`packages/**`), `v*` tags, manual dispatch | Builds `.deb` packages via `dpkg-buildpackage -us -uc -b`, indexes `amd64`/`arm64` via `apt-ftparchive`, signs `Release`/`InRelease` (`GPG_PRIVATE_KEY` + `GPG_PASSPHRASE`), exports `ordnance.gpg`, and deploys to `gh-pages` via `peaceiris/actions-gh-pages@v4` |
| `.github/workflows/build-ubuntu-iso.yml` | `v*` tags, manual dispatch (`all`, `gnome`, `mate`) | Reclaims runner disk space (`jlumbroso/free-disk-space@main`), injects `https://kilodelta8.github.io/OrdnanceOS` + `ordnance.gpg` into `live-build`, builds `iso-hybrid` with `zstd` SquashFS, generates `.sha256`, splits ISOs > 1.9 GB (`split -b 1900M`), attaches to Releases on `v*` tags or uploads 3-day artifacts on manual runs |
| `.github/workflows/build-pi-image.yml` | `v*` tags, manual dispatch | Reclaims runner disk space (`jlumbroso/free-disk-space@main`), enables `multiarch/qemu-user-static`, clones `pi-gen` (`arm64`), injects `stage-ordnance`, skips `stage2`/`stage4`/`stage5` exports, runs `./build-docker.sh` with `xz` level-9 compression, generates `.sha256`, and attaches `OrdnanceOS-<version>-pi-arm64.img.xz` to Releases on `v*` tags (or 3-day artifacts on manual runs) |

---

## 6. One-Time GitHub Repository Setup (GPG APT Signing, Pages & Release Order)

Before tagging your first OrdnanceOS release on `kilodelta8/OrdnanceOS`, perform these four one-time steps:

### Step 1: Generate the RSA 4096 `OrdnanceOS Release Key` Locally
```bash
gpg --full-generate-key
# Select: (1) RSA and RSA
# Keysize: 4096
# Expiration: 0 (or your preferred rotation window)
# Real name: OrdnanceOS Release Key
# Email: maintainers@ordnanceos.org
# Set a strong passphrase (you will store it in GPG_PASSPHRASE)
```

### Step 2: Export the Armored Private Key & Configure GitHub Repository Secrets
```bash
gpg --armor --export-secret-keys "OrdnanceOS Release Key" > ordnance-release-private.asc
```

In GitHub (**Settings → Secrets and variables → Actions → New repository secret**), add:
- **`GPG_PRIVATE_KEY`** — Full contents of `ordnance-release-private.asc` (including `-----BEGIN PGP PRIVATE KEY BLOCK-----` through `-----END PGP PRIVATE KEY BLOCK-----`)
- **`GPG_PASSPHRASE`** — Passphrase used when creating `OrdnanceOS Release Key`

Delete the temporary exported file from your local disk after storing it safely in your offline backup vault:
```bash
shred -u ordnance-release-private.asc || rm -P ordnance-release-private.asc
```

### Step 3: Enable GitHub Pages on the `gh-pages` Branch
1. Trigger **Actions → Build Packages & Publish APT Repo → Run workflow** once (or push a change under `packages/**`) so `peaceiris/actions-gh-pages@v4` creates and populates the `gh-pages` branch with `dists/stable/InRelease`, `Release.gpg`, and `ordnance.gpg`.
2. Open **Settings → Pages**:
   - **Source:** `Deploy from a branch`
   - **Branch:** `gh-pages` / `/ (root)`
3. Verify the signed APT keyring is live at:
   `https://kilodelta8.github.io/OrdnanceOS/ordnance.gpg`

### Step 4: Release Order (Packages First, Then `v*` Tag)
1. Check that **`build-packages.yml`** has completed cleanly on `main` and published the latest `.deb` packages and `ordnance.gpg` to `gh-pages`.
2. Create and push a semantic version tag to trigger full ISO (`gnome` & `mate`) and Raspberry Pi (`arm64`) builds and attach artifacts to GitHub Releases:
   ```bash
   git tag -a v0.1.0 -m "OrdnanceOS v0.1.0"
   git push origin v0.1.0
   ```
