/*==========================================
 * @author: John S. Durham
 * @date: 2026-12-10
 * @file: releases.js
 * @description: Zero-tracker vanilla JavaScript release asset resolver and clipboard helper for the OrdnanceOS GitHub Pages portal. Queries the GitHub Releases API (including pre-releases) to bind live browser_download_url links, version tags, and file sizes, with graceful fallback to Releases, source archives, and local build instructions when binary spins are pending.
 * @andMore: Loaded exclusively by site/index.html. Performs at most one anonymous, credential-free GET request to https://api.github.com/repos/kilodelta8/OrdnanceOS/releases with zero cookies, analytics, or third-party CDNs. Exports resolveOrdnanceReleases and formatBytes when imported in Node.js for automated verification. Licensed under GNU GPLv3.
 *==========================================*/

(function (root) {
  'use strict';

  /** @brief Canonical GitHub repository coordinates and fallback URLs. */
  var REPO_OWNER = 'kilodelta8';
  var REPO_NAME = 'OrdnanceOS';
  var REPO_URL = 'https://github.com/' + REPO_OWNER + '/' + REPO_NAME;
  var RELEASES_PAGE_URL = REPO_URL + '/releases';
  var ACTIONS_URL = REPO_URL + '/actions';
  var RELEASES_API_URL =
    'https://api.github.com/repos/' + REPO_OWNER + '/' + REPO_NAME + '/releases?per_page=10';
  var DEFAULT_TAR_URL = REPO_URL + '/archive/refs/heads/main.tar.gz';
  var DEFAULT_ZIP_URL = REPO_URL + '/archive/refs/heads/main.zip';

  /** @brief Canonical spin binary asset filenames produced by release-spins.yml. */
  var SPIN_ASSET_NAMES = [
    'ordnanceos-gnome-amd64.iso',
    'ordnanceos-mate-amd64.iso',
    'ordnanceos-pi5-arm64.img.xz'
  ];

  /** @brief Default button labels keyed by canonical asset filename. */
  var DEFAULT_LABELS = {
    'ordnanceos-gnome-amd64.iso': 'Download GNOME ISO',
    'ordnanceos-mate-amd64.iso': 'Download MATE ISO',
    'ordnanceos-pi5-arm64.img.xz': 'Download Pi 5 Image (.img.xz)',
    'SHA256SUMS.txt': 'Download SHA256SUMS.txt'
  };

  /**
   * @brief Format a byte count as a human-readable IEC/decimal size string.
   * @param {number} bytes Non-negative asset size in bytes.
   * @return {string} Formatted string (e.g., "1.42 GB", "890 MB", "4.2 KB") or empty string if invalid.
   */
  function formatBytes(bytes) {
    if (typeof bytes !== 'number' || !isFinite(bytes) || bytes <= 0) {
      return '';
    }
    var units = ['B', 'KB', 'MB', 'GB', 'TB'];
    var idx = 0;
    var val = bytes;
    while (val >= 1024 && idx < units.length - 1) {
      val /= 1024;
      idx += 1;
    }
    var decimals = idx >= 3 ? 2 : idx >= 2 ? 1 : 0;
    return val.toFixed(decimals) + ' ' + units[idx];
  }

  /**
   * @brief Find an asset by exact filename or split `.part-aa` fallback inside a GitHub release object.
   * @param {Array<Object>} assets GitHub release `assets` array.
   * @param {string} targetName Canonical filename (e.g., `ordnanceos-gnome-amd64.iso`).
   * @return {Object|null} Normalized `{name, url, size, sizeText, isSplit}` descriptor or `null`.
   */
  function findAsset(assets, targetName) {
    if (!Array.isArray(assets)) {
      return null;
    }
    var exact = null;
    var splitParts = [];
    for (var i = 0; i < assets.length; i += 1) {
      var a = assets[i];
      if (!a || typeof a.name !== 'string' || typeof a.browser_download_url !== 'string') {
        continue;
      }
      if (a.name === targetName) {
        exact = a;
        break;
      }
      if (a.name.indexOf(targetName + '.part-') === 0) {
        splitParts.push(a);
      }
    }
    if (exact) {
      return {
        name: exact.name,
        url: exact.browser_download_url,
        size: exact.size || 0,
        sizeText: formatBytes(exact.size || 0),
        isSplit: false
      };
    }
    if (splitParts.length > 0) {
      splitParts.sort(function (x, y) {
        return x.name < y.name ? -1 : x.name > y.name ? 1 : 0;
      });
      var totalSize = splitParts.reduce(function (acc, item) {
        return acc + (item.size || 0);
      }, 0);
      return {
        name: targetName,
        url: null,
        size: totalSize,
        sizeText: formatBytes(totalSize),
        isSplit: true,
        partsCount: splitParts.length
      };
    }
    return null;
  }

  /**
   * @brief Count how many canonical spin binaries exist in a GitHub release object.
   * @param {Object} rel GitHub release JSON object.
   * @return {number} Count of matching spin assets (0..3).
   */
  function countSpinBinaries(rel) {
    var count = 0;
    for (var i = 0; i < SPIN_ASSET_NAMES.length; i += 1) {
      if (findAsset(rel && rel.assets, SPIN_ASSET_NAMES[i])) {
        count += 1;
      }
    }
    return count;
  }

  /**
   * @brief Resolve the best active release and asset map from a GitHub Releases API array.
   * @param {Array<Object>} releases Parsed JSON array from `/repos/kilodelta8/OrdnanceOS/releases`.
   * @return {Object} Normalized resolution object with `status` (`"live"` | `"partial"` | `"pending"`),
   *                  `releaseTag`, `isPrerelease`, `publishedAt`, `releasesPageUrl`, `sourceTarUrl`,
   *                  `sourceZipUrl`, `assets` map, and `debAssets` array.
   * @note Covers both stable releases and pre-releases (e.g., `v0.0.1-alpha`) so `/releases/latest`
   *       omissions never strand operators on a 404 link.
   */
  function resolveOrdnanceReleases(releases) {
    var published = Array.isArray(releases)
      ? releases.filter(function (r) {
          return r && !r.draft;
        })
      : [];

    var chosen = null;
    var i;
    // Priority 1: newest stable (non-prerelease) release with at least one binary spin image
    for (i = 0; i < published.length; i += 1) {
      if (!published[i].prerelease && countSpinBinaries(published[i]) > 0) {
        chosen = published[i];
        break;
      }
    }
    // Priority 2: newest pre-release (e.g., v0.0.1-alpha) with at least one binary spin image
    if (!chosen) {
      for (i = 0; i < published.length; i += 1) {
        if (countSpinBinaries(published[i]) > 0) {
          chosen = published[i];
          break;
        }
      }
    }
    // Priority 3: newest published release even if binary spin images are still building
    if (!chosen && published.length > 0) {
      chosen = published[0];
    }

    if (!chosen) {
      return {
        status: 'pending',
        hasBinarySpins: false,
        spinCount: 0,
        releaseTag: null,
        isPrerelease: false,
        publishedAt: null,
        releasesPageUrl: RELEASES_PAGE_URL,
        actionsUrl: ACTIONS_URL,
        sourceTarUrl: DEFAULT_TAR_URL,
        sourceZipUrl: DEFAULT_ZIP_URL,
        assets: {},
        debAssets: []
      };
    }

    var targetAssets = SPIN_ASSET_NAMES.concat(['SHA256SUMS.txt']);
    var assetMap = {};
    var spinCount = 0;
    for (i = 0; i < targetAssets.length; i += 1) {
      var name = targetAssets[i];
      var found = findAsset(chosen.assets, name);
      if (found) {
        if (found.isSplit) {
          found.url = chosen.html_url || RELEASES_PAGE_URL;
        }
        assetMap[name] = found;
        if (SPIN_ASSET_NAMES.indexOf(name) !== -1) {
          spinCount += 1;
        }
      }
    }

    var debAssets = Array.isArray(chosen.assets)
      ? chosen.assets
          .filter(function (a) {
            return a && typeof a.name === 'string' && a.name.slice(-4) === '.deb';
          })
          .map(function (a) {
            return {
              name: a.name,
              url: a.browser_download_url,
              size: a.size || 0,
              sizeText: formatBytes(a.size || 0)
            };
          })
      : [];

    var status = spinCount === SPIN_ASSET_NAMES.length ? 'live' : spinCount > 0 ? 'partial' : 'pending';
    return {
      status: status,
      hasBinarySpins: spinCount > 0,
      spinCount: spinCount,
      releaseTag: chosen.tag_name || null,
      isPrerelease: Boolean(chosen.prerelease),
      publishedAt: chosen.published_at || null,
      releasesPageUrl: chosen.html_url || RELEASES_PAGE_URL,
      actionsUrl: ACTIONS_URL,
      sourceTarUrl: chosen.tarball_url || DEFAULT_TAR_URL,
      sourceZipUrl: chosen.zipball_url || DEFAULT_ZIP_URL,
      assets: assetMap,
      debAssets: debAssets
    };
  }

  /**
   * @brief Apply a resolved release descriptor to all download buttons, badges, and fallback panels in the DOM.
   * @param {Object} resolved Return value from `resolveOrdnanceReleases()`.
   * @param {boolean} apiError True if the GitHub Releases API request failed (offline/rate-limited).
   */
  function applyResolutionToDom(resolved, apiError) {
    if (typeof document === 'undefined') {
      return;
    }

    var banner = document.getElementById('release-status-banner');
    var badge = document.getElementById('release-status-badge');
    var detail = document.getElementById('release-status-detail');
    var fallbackPanel = document.getElementById('pending-fallback-panel');
    var heroReleaseBtn = document.getElementById('hero-releases-btn');
    var tarLink = document.getElementById('source-tar-link');
    var zipLink = document.getElementById('source-zip-link');

    if (heroReleaseBtn) {
      heroReleaseBtn.setAttribute('href', resolved.releasesPageUrl);
      if (resolved.releaseTag) {
        heroReleaseBtn.textContent = 'GitHub Releases (' + resolved.releaseTag + ')';
      }
    }
    if (tarLink) {
      tarLink.setAttribute('href', resolved.sourceTarUrl);
    }
    if (zipLink) {
      zipLink.setAttribute('href', resolved.sourceZipUrl);
    }

    var tagLabel = resolved.releaseTag
      ? resolved.releaseTag + (resolved.isPrerelease ? ' (Pre-release)' : '')
      : '';

    if (banner && badge && detail) {
      banner.classList.remove('status-live', 'status-pending');
      if (resolved.status === 'live') {
        banner.classList.add('status-live');
        badge.textContent = 'Release ' + tagLabel + ' Live — Verified Spin Images Ready';
        var dateSuffix = resolved.publishedAt ? ' • Published ' + resolved.publishedAt.slice(0, 10) : '';
        detail.textContent =
          'Direct download links below are bound to GitHub Release ' + tagLabel + dateSuffix + '.';
      } else if (resolved.status === 'partial') {
        banner.classList.add('status-pending');
        badge.textContent = 'Release ' + tagLabel + ' Partial — Remaining Spin Builds Pending';
        detail.textContent =
          'Available spin images are linked directly below; pending spins fall back to GitHub Releases & local builds.';
      } else {
        banner.classList.add('status-pending');
        badge.textContent = 'Spin ISO/IMG build pending — source & .deb packages available now';
        detail.textContent = apiError
          ? 'Could not reach the GitHub Releases API (offline or rate-limited). Use GitHub Releases, source archives, or .deb / local build commands below.'
          : 'Binary spin images are not yet attached to a GitHub Release. Download source archives, install .deb packages on Ubuntu/Pi OS, or build locally below.';
      }
    }

    if (fallbackPanel) {
      fallbackPanel.hidden = resolved.status === 'live';
    }

    // Wire every spin & checksum download button safely (never leaving a 404 link)
    var buttons = document.querySelectorAll('[data-asset]');
    for (var i = 0; i < buttons.length; i += 1) {
      var btn = buttons[i];
      var assetName = btn.getAttribute('data-asset');
      var asset = resolved.assets[assetName];
      var metaEl = document.querySelector('[data-asset-meta="' + assetName + '"]');

      if (asset && asset.url) {
        btn.setAttribute('href', asset.url);
        var baseLabel = DEFAULT_LABELS[assetName] || 'Download ' + assetName;
        if (asset.isSplit) {
          btn.textContent = baseLabel + ' (' + asset.partsCount + ' parts on Releases)';
        } else if (asset.sizeText) {
          btn.textContent = baseLabel + ' (' + asset.sizeText + ')';
        } else {
          btn.textContent = baseLabel;
        }
        if (metaEl) {
          metaEl.textContent =
            tagLabel + (asset.sizeText ? ' • ' + asset.sizeText : '') + (asset.isSplit ? ' • Split archive' : '');
          metaEl.hidden = false;
        }
      } else {
        btn.setAttribute('href', resolved.releasesPageUrl);
        if (assetName === 'SHA256SUMS.txt') {
          btn.textContent = 'View Releases & Checksums';
        } else {
          btn.textContent = 'View Releases & Build Artifacts';
        }
        if (metaEl) {
          metaEl.textContent = 'Build pending — view Releases or build locally below';
          metaEl.hidden = false;
        }
      }
    }
  }

  /**
   * @brief Bind client-side clipboard copy handlers to all `.copy-btn` elements.
   * @note Operates strictly via `navigator.clipboard` with zero network requests.
   */
  function initCopyButtons() {
    if (typeof document === 'undefined') {
      return;
    }
    var copyBtns = document.querySelectorAll('.copy-btn');
    for (var i = 0; i < copyBtns.length; i += 1) {
      (function (btn) {
        btn.addEventListener('click', function () {
          var el = document.getElementById(btn.getAttribute('data-copy'));
          if (!el || !navigator.clipboard) {
            return;
          }
          navigator.clipboard.writeText(el.textContent).then(function () {
            var orig = btn.textContent;
            btn.textContent = 'Copied';
            setTimeout(function () {
              btn.textContent = orig;
            }, 1400);
          });
        });
      })(copyBtns[i]);
    }
  }

  /**
   * @brief Query the GitHub Releases API asynchronously on page load and hydrate download buttons.
   * @note Uses `credentials: "omit"` and `cache: "no-store"` to enforce zero-tracking behavior and fresh status.
   */
  function hydrateReleaseDownloads() {
    initCopyButtons();
    if (typeof fetch !== 'function') {
      applyResolutionToDom(resolveOrdnanceReleases([]), true);
      return;
    }
    fetch(RELEASES_API_URL, {
      method: 'GET',
      credentials: 'omit',
      cache: 'no-store',
      headers: { Accept: 'application/vnd.github+json' }
    })
      .then(function (resp) {
        if (!resp.ok) {
          throw new Error('GitHub Releases API HTTP ' + resp.status);
        }
        return resp.json();
      })
      .then(function (releases) {
        applyResolutionToDom(resolveOrdnanceReleases(releases), false);
      })
      .catch(function () {
        applyResolutionToDom(resolveOrdnanceReleases([]), true);
      });
  }

  if (typeof module !== 'undefined' && module.exports) {
    module.exports = {
      resolveOrdnanceReleases: resolveOrdnanceReleases,
      formatBytes: formatBytes,
      RELEASES_API_URL: RELEASES_API_URL,
      SPIN_ASSET_NAMES: SPIN_ASSET_NAMES
    };
  } else {
    root.OrdnanceReleases = {
      resolveOrdnanceReleases: resolveOrdnanceReleases,
      formatBytes: formatBytes
    };
    if (typeof document !== 'undefined') {
      if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', hydrateReleaseDownloads);
      } else {
        hydrateReleaseDownloads();
      }
    }
  }
})(typeof globalThis !== 'undefined' ? globalThis : this);
