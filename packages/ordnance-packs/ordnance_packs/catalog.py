#==========================================
# @author: John S. Durham
# @date: 2026-12-09
# @file: catalog.py
# @description: Built-in Tier 0/1/2 offline knowledge & map pack catalog plus local TOML override loader.
# @andMore: OrdnanceOS (packages/ordnance-packs/ordnance_packs/catalog.py); defines immutable PackDefinition metadata across Tier 0 baked-in references, Tier 1 portable ZIM/PMTiles field packs, and Tier 2 base-station SSD/NVMe archives, with air-gapped override support at /etc/ordnance/packs-catalog.toml; GPL-3.0-or-later.
#==========================================

"""
@brief Built-in tiered catalog for OrdnanceOS offline knowledge and map packs (Tiers 0, 1, 2).
@note Tier hierarchy:
      - Tier 0: Baked-in lightweight survival & radio references (`/usr/share/ordnance/tier0`).
      - Tier 1: Selectable 0.25–7 GB field ZIM & regional PMTiles packs for laptops/Pi SD cards.
      - Tier 2: 38–105+ GB base-station archives staged on external SSD/NVMe (`/mnt/ordnance-archive`).
@note Local operators and air-gapped teams can override URLs, add SHA-256 digests, or define
      custom mission packs in `/etc/ordnance/packs-catalog.toml` using `[[packs]]` tables.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class PackDefinition:
    """
    @brief Immutable catalog descriptor for a single OrdnanceOS offline data pack.
    @param id Unique slug identifier (e.g. `tier0-core`, `wikimed-en`, `osm-us-regional-pmtiles`).
    @param name Human-readable display title shown in CLI tables and installers.
    @param tier Storage tier: `0` (baked-in core), `1` (portable field), or `2` (base-station SSD/NVMe).
    @param kind Archive format: `"reference"`, `"zim"`, `"pmtiles"`, `"mbtiles"`, or `"archive"`.
    @param size_mb Approximate installed footprint in megabytes for capacity planning.
    @param filename Canonical on-disk archive filename (used for USB import auto-matching).
    @param url Upstream HTTP/HTTPS or local `file://` mirror URL (empty for Tier 0).
    @param description Concise summary of pack contents and intended field use.
    @param sha256 Optional expected 64-char lowercase hex SHA-256 digest verified on install/import.
    @param tags Search/categorization keywords (e.g. `("medical", "kiwix", "zim")`).
    """

    id: str
    name: str
    tier: int  # 0 (baked-in core), 1 (selectable field pack), 2 (base-station SSD/NVMe archive)
    kind: str  # "reference" | "zim" | "pmtiles" | "mbtiles" | "archive"
    size_mb: int
    filename: str
    url: str
    description: str
    sha256: str = ""
    tags: tuple[str, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict[str, Any]:
        """
        @brief Serialize this `PackDefinition` into a JSON-compatible dictionary.
        @return Dictionary containing all pack metadata with `tags` converted to a `list`.
        """
        return {
            "id": self.id,
            "name": self.name,
            "tier": self.tier,
            "kind": self.kind,
            "size_mb": self.size_mb,
            "filename": self.filename,
            "url": self.url,
            "sha256": self.sha256,
            "description": self.description,
            "tags": list(self.tags),
        }


# @brief Built-in immutable catalog covering Tier 0, Tier 1, and Tier 2 offline packs.
DEFAULT_CATALOG: tuple[PackDefinition, ...] = (
    # -----------------------------------------------------------------------
    # Tier 0: Baked-In Core (~150-300 MB total when full text refs staged)
    # -----------------------------------------------------------------------
    PackDefinition(
        id="tier0-core",
        name="OrdnanceOS Core Survival & Radio Reference",
        tier=0,
        kind="reference",
        size_mb=180,
        filename="tier0",
        url="",
        description=(
            "Pre-loaded text references: FM 21-76 Survival Manual, Where There Is No Doctor, "
            "ARRL/FCC band plans, NOAA/GMRS/MURS/HF emergency frequency tables, and OrdnanceOS Field Manual."
        ),
        tags=("survival", "medical", "radio", "baked-in"),
    ),
    # -----------------------------------------------------------------------
    # Tier 1: Selectable Field Packs (2-15 GB, downloadable & USB-importable)
    # -----------------------------------------------------------------------
    PackDefinition(
        id="ordnance-doctrine",
        name="OrdnanceOS Field Doctrine (kilodelta8/OrdnanceDoctrine ZIM)",
        tier=1,
        kind="zim",
        size_mb=250,
        filename="ordnance-doctrine.zim",
        url="https://github.com/kilodelta8/OrdnanceDoctrine/releases/latest/download/ordnance-doctrine.zim",
        description="Compiled FEMA ICS/NIMS, CISA AUXCOMM/NIFOG, public-release U.S. Army FMs, and Civil Defense ZIM from kilodelta8/OrdnanceDoctrine.",
        tags=("doctrine", "fema", "auxcomm", "kiwix", "zim"),
    ),
    PackDefinition(
        id="wikimed-en",
        name="WikiMed Medical Encyclopedia (Kiwix ZIM)",
        tier=1,
        kind="zim",
        size_mb=1900,
        filename="wikipedia_en_medicine_maxi.zim",
        url="https://download.kiwix.org/zim/wikipedia/wikipedia_en_medicine_maxi.zim",
        description="Offline medical encyclopedia with clinical articles and diagrams for austere field care.",
        tags=("medical", "kiwix", "zim"),
    ),
    PackDefinition(
        id="appropedia-en",
        name="Appropedia Off-Grid & Appropriate Tech (Kiwix ZIM)",
        tier=1,
        kind="zim",
        size_mb=1400,
        filename="appropedia_en_all_maxi.zim",
        url="https://download.kiwix.org/zim/other/appropedia_en_all_maxi.zim",
        description="Water purification, solar/micro-hydro power, agriculture, shelter, and DIY engineering guides.",
        tags=("survival", "engineering", "kiwix", "zim"),
    ),
    PackDefinition(
        id="ifixit-en",
        name="iFixit Repair Guides (Kiwix ZIM)",
        tier=1,
        kind="zim",
        size_mb=3200,
        filename="ifixit_en_all.zim",
        url="https://download.kiwix.org/zim/ifixit/ifixit_en_all.zim",
        description="Step-by-step electronics, radio, power supply, and hardware repair manuals.",
        tags=("repair", "hardware", "kiwix", "zim"),
    ),
    PackDefinition(
        id="wikipedia-top100k-en",
        name="Wikipedia English Top 100k Articles (Kiwix ZIM)",
        tier=1,
        kind="zim",
        size_mb=6800,
        filename="wikipedia_en_top_maxi.zim",
        url="https://download.kiwix.org/zim/wikipedia/wikipedia_en_top_maxi.zim",
        description="Top 100,000 English Wikipedia articles with images sized for portable laptops and Pi SD cards.",
        tags=("encyclopedia", "kiwix", "zim"),
    ),
    PackDefinition(
        id="osm-us-regional-pmtiles",
        name="Regional OpenStreetMap Vector Tiles (PMTiles)",
        tier=1,
        kind="pmtiles",
        size_mb=2400,
        filename="ordnance-region.pmtiles",
        url="https://build.protomaps.com/ordnance-region.pmtiles",
        description="Offline regional OpenStreetMap vector basemap in PMTiles format for GPSD navigation & TAK.",
        tags=("maps", "osm", "navigation", "pmtiles"),
    ),
    # -----------------------------------------------------------------------
    # Tier 2: Base Station Archive (50-200 GB+, external SSD/NVMe profiles)
    # -----------------------------------------------------------------------
    PackDefinition(
        id="wikipedia-full-en",
        name="Wikipedia English Complete with Images (Kiwix ZIM)",
        tier=2,
        kind="zim",
        size_mb=105000,
        filename="wikipedia_en_all_maxi.zim",
        url="https://download.kiwix.org/zim/wikipedia/wikipedia_en_all_maxi.zim",
        description="Complete English Wikipedia archive with full-resolution images for base-station SSD/NVMe storage.",
        tags=("encyclopedia", "kiwix", "zim", "base-station"),
    ),
    PackDefinition(
        id="osm-north-america-pmtiles",
        name="North America Continental OSM Vector Tiles (PMTiles)",
        tier=2,
        kind="pmtiles",
        size_mb=38000,
        filename="north-america.pmtiles",
        url="https://build.protomaps.com/north-america.pmtiles",
        description="Full continental OpenStreetMap vector tile archive for base stations and mobile command vehicles.",
        tags=("maps", "osm", "pmtiles", "base-station"),
    ),
    PackDefinition(
        id="usgs-noaa-topo-archive",
        name="USGS Topographic & NOAA Chart Archive (MBTiles)",
        tier=2,
        kind="mbtiles",
        size_mb=62000,
        filename="usgs-noaa-topo.mbtiles",
        url="https://archive.ordnanceos.org/tier2/usgs-noaa-topo.mbtiles",
        description="High-resolution USGS topographic quads and NOAA maritime/aviation charts for external NVMe.",
        tags=("maps", "topo", "mbtiles", "base-station"),
    ),
)


def load_catalog_overrides(override_path: Path) -> list[PackDefinition]:
    """
    @brief Load optional custom or mirrored pack definitions from a local TOML override file.
    @param override_path Path to `/etc/ordnance/packs-catalog.toml` (under active root).
    @return List of parsed `PackDefinition` instances; returns an empty list if absent.
    @note Expects an array-of-tables `[[packs]]` with required keys `id`, `name`, `tier`,
          `kind`, and `filename`, plus optional `size_mb`, `url`, `description`, `sha256`,
          and `tags`.
    @warning Raises `tomllib.TOMLDecodeError` or `KeyError` if a present override file is
             malformed or omits required keys, preventing silent misconfiguration of mirrors.
    """
    if not override_path.is_file():
        return []
    raw = tomllib.loads(override_path.read_text(encoding="utf-8"))
    packs: list[PackDefinition] = []
    for entry in raw.get("packs", []):
        packs.append(
            PackDefinition(
                id=str(entry["id"]),
                name=str(entry["name"]),
                tier=int(entry["tier"]),
                kind=str(entry["kind"]),
                size_mb=int(entry.get("size_mb", 0)),
                filename=str(entry["filename"]),
                url=str(entry.get("url", "")),
                description=str(entry.get("description", "")),
                sha256=str(entry.get("sha256", "")),
                tags=tuple(entry.get("tags", [])),
            )
        )
    return packs


def get_catalog(*, root: Path = Path("/")) -> dict[str, PackDefinition]:
    """
    @brief Return the merged pack catalog keyed by pack ID.
    @param root Filesystem root prefix used to locate `/etc/ordnance/packs-catalog.toml`.
    @return Dictionary mapping `pack_id -> PackDefinition`, where entries in the local
            override file replace built-in entries sharing the same ID.
    """
    catalog = {p.id: p for p in DEFAULT_CATALOG}
    override_file = root / "etc/ordnance/packs-catalog.toml"
    for custom in load_catalog_overrides(override_file):
        catalog[custom.id] = custom
    return catalog


def get_pack_definition(pack_id: str, *, root: Path = Path("/")) -> PackDefinition | None:
    """
    @brief Look up a single `PackDefinition` by ID in the merged catalog.
    @param pack_id Pack identifier to search for.
    @param root Alternate filesystem root prefix for catalog override resolution.
    @return Matching `PackDefinition`, or `None` if `pack_id` is not registered in the catalog.
    """
    return get_catalog(root=root).get(pack_id)
