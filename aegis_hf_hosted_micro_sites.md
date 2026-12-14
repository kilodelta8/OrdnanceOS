# AEGIS-HF Hosted Micro-Sites

**Zero-Internet HF Web Hosting, Digital QSL Exchange, Pure-HF Browser Mode, and OrdnanceOS Integration Guide**

---

## 1. What Are AEGIS-HF Hosted Micro-Sites?

**AEGIS-HF Hosted Micro-Sites** let any radio station publish lightweight plain-text and Markdown pages directly over High Frequency (HF) radio—with **zero internet gateways**, zero cell towers, and zero cloud servers.

Instead of trying to force fragile TCP/IP web traffic over a noisy skywave path, the `aegisd` daemon treats HF as a **Delay-Tolerant Network (DTN)** with callsign-addressed micro-servers:

- **Address format:** `aegis://<CALLSIGN>/<path>` (for example, `aegis://W8XYZ/status`)
- **Single-burst delivery:** A request is ~32 bytes; the remote station replies with a `zstd`-compressed page in a single burst (a few hundred bytes—under 1 second at AEGIS-HF Tier 6+).
- **Adaptive propagation:** Ultra-short Tier 1 LQA beacons (decodable down to -28 dB SNR) advertise who is on the air, while Regime B bursts and one-way RaptorQ Fountain broadcasts move pages, bulletins, and QSLs cleanly through fades and static.

---

## 2. Quick-Start: Setting Up and Hosting Your Micro-Site

Hosting a micro-site in **OrdnanceOS** is as simple as putting Markdown files in a folder.

### Step 1: Verify Hardware Connections
- **HF Transceiver:** Connected to your OrdnanceOS machine via a USB audio/CAT interface (Digirig, SignaLink, or standalone AEGIS-Bridge TNC).
- **Rig Control (Hamlib):** Select your radio model and serial port in **OrdnanceOS Radio Settings** so `aegisd` can automatically tune bands and key the transmitter.
- **Station Identity:** Confirm your callsign and 4- or 6-character Maidenhead grid square in your OrdnanceOS operator profile.

### Step 2: Initialize and Start Your Micro-Site
Run the initialization command to create your local site folder, generate your Ed25519 station signing key, and populate starter pages:

```bash
aegisd --init --callsign W8XYZ --grid EN79
aegisd --serve /var/aegis/www
```

This creates three ready-to-edit files in `/var/aegis/www/`:
- `index.md` — Your station homepage
- `status.md` — Short live sitrep or operator status
- `qsl.md` — Your automated QSL guestbook and confirmation endpoint

### Step 3: Write Pages Using the Aegis Markup Profile (AMP)
Use clean, standard Markdown (headings, bullet lists, simple tables). Avoid external images, JavaScript, or heavy CSS—`aegisd` automatically compresses pages with a pre-trained HF dictionary before transmitting.

```markdown
# W8XYZ — Dayton Field Station
Status: QRV on 40m / 20m | Power: 25W Solar | Antenna: EFHW

## Quick Links
- [Live Status](aegis://W8XYZ/status)
- [Exchange QSL](aegis://W8XYZ/qsl)
- [Local Weather & Grid](aegis://W8XYZ/wx)
```

---

## 3. Reaching a Specific Micro-Site Over HF

When you request `aegis://K9ABC/status`, you do not need to guess which frequency they are using. Every listening `aegisd` node passively collects Tier 1 LQA beacons and builds a live local routing table of reachable stations, bands, and SNRs.

| Delivery Mode | When It Happens | What the Operator Sees |
| :--- | :--- | :--- |
| **1. Direct Burst** | Target station is in your live LQA table on an open band. | `aegisd` tunes your radio via Hamlib, sends a ~32-byte request, and displays the page in 1–3 seconds. |
| **2. Cached / Mirrored** | You or a nearby station already received the page via a Fountain broadcast or earlier fetch. | Page opens instantly from local cache with a timestamp badge and an optional **Refresh Over HF** button. |
| **3. DTN Dead-Drop** | Target station is currently out of propagation or in a skip zone. | Request enters your persistent spool. When bands shift—or a relay hears both stations—the page arrives automatically and notifies you. |

> **Delta Updates Save Airtime:** Revisiting a cached site sends a short hash of your copy. If nothing changed, the remote station replies with a 12-byte confirmation. If only a few lines changed, it sends just the compressed diff.

---

## 4. Exchanging QSLs via AEGIS-HF and Micro-Sites

AEGIS-HF makes QSL confirmations effortless and cryptographically verifiable—using **Ed25519 digital signatures** for authenticity with **zero payload encryption** (100% Part-97 compliant).

### Method A: Via a Station's `/qsl` Micro-Site Endpoint
1. Open `aegis://<CALLSIGN>/qsl` in your browser or the OrdnanceOS Dashboard.
2. The form pre-fills your callsign, grid square, UTC timestamp, frequency, band, and measured SNR/Tier.
3. Add a short plain-text remark (e.g., `"599 copy on 40m solar QRP"`) and click **Send QSL Burst**.
4. The remote `aegisd` logs your report and replies with a signed **QSL Receipt** containing its measured SNR of your signal.

### Method B: Automatic Passive QSL Exchange
Set `auto_qsl = true` in `aegisd.conf` to exchange a compact 64-byte QSL record automatically on every completed micro-site fetch or two-way burst. Export your verified log anytime as a standard **ADIF (`.adi`)** file.

---

## 5. Turning On Pure-HF Mode in OrdnanceOS (Replacing Wi-Fi)

For off-grid operation, emergencies, or strict EMCON, switch OrdnanceOS from Wi-Fi to **Pure-HF Mode**:

1. Open the **OrdnanceOS Network Menu** in the top system bar.
2. Toggle **Pure-HF Mode** to **ON**. OrdnanceOS automatically:
   - Disables Wi-Fi and Bluetooth radios
   - Activates the Pure-HF firewall profile (blocking background OS internet chatter)
   - Starts the local `aegisd` HTTP proxy on `127.0.0.1:8080`
3. Open your standard web browser (Firefox, Chromium, or Brave) and go to `http://aegis.local`.
4. Use the **AEGIS-HF Dashboard** to view your live LQA Band Map, browse cached micro-sites, watch Fountain download progress bars, and manage your QSL log.

### Should We Build a Browser Extension?
**Yes—as an optional UX layer on top of the zero-install local proxy.**

- **Local Proxy (`http://aegis.local`) = Mandatory Foundation:** Works in *any* stock browser on any phone, tablet, or laptop with zero installation.
- **OrdnanceOS Browser Extension = Recommended UX Upgrade:**
  - Lets you type `aegis://W8XYZ/status` directly into the browser address bar
  - Shows a live **S-meter / Band / SNR** status badge in the toolbar
  - Blocks background web trackers from wasting HF airtime
  - Adds a 1-click **Queue for DTN Delivery** button when a band is closed

---

## 6. Integration Kinks & Operational Edge Cases

Bridging a desktop OS and web browser onto HF radio introduces real-world edge cases. Here are the known kinks and how OrdnanceOS handles them:

| Integration Kink | Why It Breaks on HF | OrdnanceOS Engineering Fix |
| :--- | :--- | :--- |
| **Browser Timeouts vs. HF Latency** | Browsers abort page loads after 30–60s; band-hopping or DTN relays can take minutes or hours. | `aegisd` replies immediately with an HTTP `202 Accepted` live-status page that auto-updates as symbols arrive or queues into the DTN spool. |
| **OS Background Chatter** | OSes constantly ping captive-portal checks, NTP, and update servers. | Pure-HF Mode enables a strict firewall rule: only `aegis.local`, `aegis://`, and approved mesh subnets reach `aegisd`; public-internet chatter is dropped silently. |
| **HTTPS-Only Warnings** | Modern browsers force HTTPS and warn on self-signed local certificates. | Serve the local UI on `http://127.0.0.1:8080` (a secure local context in all modern browsers) with an optional `aegis.local` alias—never fake public TLS certs. |
| **CAT & Audio Contention** | Other ham apps or desktop alert sounds grabbing the radio's serial port or soundcard. | Route all rig control through a shared `rigctld` daemon and isolate the radio's USB audio interface on a dedicated PipeWire sink. |
| **Hidden-Node Collisions** | Two stations in each other's skip zone transmitting to the same server simultaneously. | Combine Listen-Before-Talk (LBT), randomized slotted beacon timing, and short Tier 1 reservation frames before large transfers. |
| **Part-97 & Band-Plan Safety** | Unattended QSY outside digital sub-bands or accidental encryption on ham bands. | Hardcode regional digital sub-band frequency fences and lock payload encryption OFF when `AMATEUR_MODE = true` (keeping Ed25519 signing active). |

---

## 7. Quick Reference: Operator CLI Commands

| Command | Action |
| :--- | :--- |
| `aegisd --serve /var/aegis/www` | Starts the micro-site server, LQA beacon listener, and local browser proxy. |
| `aegis get aegis://W8XYZ/status` | Fetches a remote micro-site from the terminal (auto-tunes via Hamlib). |
| `aegis qsl W8XYZ "599 Dayton"` | Sends a signed digital QSL burst and logs the confirmation to ADIF. |
| `aegis lqa` | Prints the live local routing table of heard callsigns, bands, and SNRs. |
| `aegis spool` | Lists pending outbound DTN requests and mesh-bridge bundles waiting for propagation. |