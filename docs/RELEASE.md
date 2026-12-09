# OrdnanceOS Release & Deployment Guide (`RELEASE.md`)

This document describes the GitHub Repository Secrets, automated release pipelines, GitHub Pages portal deployment, and verification steps for `kilodelta8/OrdnanceOS`.

---

## 1. Optional GitHub Repository Secrets (APT Signing)

Navigate to **GitHub → Settings → Secrets and variables → Actions** and optionally configure:

| Secret Name | Accepted Alias | Required? | Purpose |
| :--- | :--- | :---: | :--- |
| `GPG_PRIVATE_KEY` | `gpg_key` | Optional | ASCII-armored RSA 4096 private key used by `build-packages.yml` to sign `Release.gpg` & `InRelease` and export `ordnance.gpg` |
| `GPG_PASSPHRASE` | `gpg_passphrase` | Optional | Passphrase for the GPG signing key (leave unset if passwordless) |

> **Graceful Unsigned Fallback:** If neither `GPG_PRIVATE_KEY` nor `gpg_key` is configured in repository secrets, `build-packages.yml` logs a notice and publishes unsigned APT metadata cleanly so CI never fails on forks or new repos.

### Generating the Signing Key Locally
```bash
gpg --full-generate-key            # RSA 4096, Real name: OrdnanceOS Release Key
gpg --armor --export-secret-keys "OrdnanceOS Release Key" > ordnance-key.asc
# Paste ordnance-key.asc into GPG_PRIVATE_KEY, then securely delete:
shred -u ordnance-key.asc || rm -P ordnance-key.asc
```

---

## 2. Release Spins & Workflows

| Workflow | Trigger | Outputs |
| :--- | :--- | :--- |
| `.github/workflows/build-packages.yml` | Push to `main` (`packages/**`), `v*` tags, manual | Runs tests & `verify_all.sh`, builds all 7 `.deb` packages, verifies EmComm wallpaper in `ordnance-core`, publishes APT repo to `gh-pages` |
| `.github/workflows/release-spins.yml` | Push of `v*` tag, manual (`workflow_dispatch`) | Builds all 3 downloadable spins (`ordnanceos-gnome-amd64.iso`, `ordnanceos-mate-amd64.iso`, `ordnanceos-pi5-arm64.img.xz`), generates unified `SHA256SUMS.txt`, and publishes them to GitHub Releases |
| `.github/workflows/build-ubuntu-iso.yml` | Manual (`workflow_dispatch`: `all`/`gnome`/`mate`) | Builds individual Ubuntu ISO spin(s) as 3-day test artifacts |
| `.github/workflows/build-pi-image.yml` | Manual (`workflow_dispatch`) | Builds Raspberry Pi 5 ARM64 `.img.xz` as a 3-day test artifact |
| `.github/workflows/deploy-pages.yml` | Push to `main` (`site/**`), manual | Deploys the static `/site/` download portal via official GitHub Pages Actions (`actions/deploy-pages`) |

---

## 3. Cutting a Release (`v*` Tag or On-Demand `workflow_dispatch`)

### Option A — Push a Version Tag
1. Verify `build-packages.yml` is green on `main`.
2. Tag and push a semantic version tag:
   ```bash
   git tag -a v0.1.0 -m "OrdnanceOS v0.1.0"
   git push origin v0.1.0
   ```

### Option B — Trigger On Demand via GitHub Actions UI (`workflow_dispatch`)
1. Open **Actions → Release All OrdnanceOS Spins (GNOME, MATE, Pi 5 ARM64) → Run workflow**.
2. Set **`release_tag`** to the target tag (for example, `v0.0.1-alpha` or `v0.1.0`). Leave blank for an artifact-only dry run without creating a GitHub Release.
3. Keep **`prerelease`** set to **`false`** so GitHub marks the release as `latest` and `/releases/latest/download/<asset>` resolves without HTTP `404`. (Set `true` only if you want a pre-release badge; the GitHub Pages portal automatically resolves pre-releases too.)

Both options build and attach all downloadable assets to the GitHub Release:
- `ordnanceos-gnome-amd64.iso`
- `ordnanceos-mate-amd64.iso`
- `ordnanceos-pi5-arm64.img.xz`
- `ordnance-*.deb` (shared Debian packages for direct Ubuntu / Pi OS installation)
- `SHA256SUMS.txt`

---

## 4. Verifying Downloaded Release Images

```bash
sha256sum -c SHA256SUMS.txt --ignore-missing
```

---

## 5. GitHub Pages Setup (Download Portal)

In **GitHub → Settings → Pages**:
- Set **Source** to **GitHub Actions** to publish `/site/` automatically via `.github/workflows/deploy-pages.yml` on every push to `main` touching `site/**`.
- The download portal (`site/releases.js`) queries `https://api.github.com/repos/kilodelta8/OrdnanceOS/releases` client-side (zero trackers) to bind live `browser_download_url` links, active version tags, and file sizes—and falls back cleanly to Releases, source archives, and `.deb`/local-build instructions whenever binary spin assets are still building.
