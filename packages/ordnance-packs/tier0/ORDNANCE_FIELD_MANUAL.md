# OrdnanceOS Field Manual (Tier 0 Core Reference)

## 1. Quick Commands
- **Apply a Field Profile:** `sudo ordnance-apply /etc/ordnance/profiles/field-portable.Ordnancefile`
- **Preview Profile Changes:** `ordnance-apply --dry-run <profile.Ordnancefile>`
- **Export Profile Safely:** `ordnance-export --redact-keys -o station.Ordnancefile`
- **Toggle Radio Silence (EMCON):** `sudo ordnance-emcon toggle` (`enable --level silent|receive-only`, `disable`, `status`)
- **Survival Power Mode:** `sudo ordnance-power set survival`
- **Red-Light Night Vision:** `ordnance-nightvision toggle`
- **Manage Offline Packs:** `ordnance-packs list`, `ordnance-packs import /media/usb`, `ordnance-packs verify`
- **Inspect Persistent Hardware Ports:** `ordnance-udev-helper`

## 2. Persistent Device Symlinks
| Symlink | Function |
| :--- | :--- |
| `/dev/ordnance-rig` | Primary transceiver CAT control |
| `/dev/ordnance-keyer` | CW keyer (KiloCW / WinKeyer / Pico) |
| `/dev/ordnance-mesh` | Meshtastic / MeshCore / RNode LoRa radio |
| `/dev/ordnance-gps` | USB GPS receiver (`gpsd`) |

## 3. Tiered Offline Knowledge
- **Tier 0 (Baked-In):** `/usr/share/ordnance/tier0` — Survival/medical text references, ARRL/FCC band plans, emergency/NOAA/GMRS/HF frequency tables, and this Field Manual.
- **Tier 1 (Field Packs, 2–15 GB):** `/var/lib/ordnance/offline/{zim,maps}` — Kiwix ZIMs (WikiMed, Appropedia, iFixit, Wikipedia Top 100k) and regional OSM PMTiles/MBTiles.
- **Tier 2 (Base Station Archive, 50–200 GB+):** `/mnt/ordnance-archive` — Full Wikipedia with images, continental OSM, and USGS/NOAA topo archives on external SSD/NVMe.

## 4. Field Emergency Checklist
1. Verify battery reserve and set `ordnance-power set survival` if off-grid > 24h.
2. Confirm GPS fix (`cgps -s`) and accurate system clock (`chronyc tracking`).
3. Confirm EMCON posture before keying any transmitter (`ordnance-emcon status`).
4. Check local NOAA/EAS frequency (`162.400–162.550 MHz`) and regional calling frequencies.
