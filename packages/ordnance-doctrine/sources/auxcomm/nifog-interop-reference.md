# CISA AUXCOMM & NIFOG Interoperability Reference

## National Interoperability Field Operations Guide (NIFOG) Simplex Channels
Common VHF/UHF analog FM narrowband (12.5 kHz) calling and tactical channels (authorized public-safety/interop use under COML direction):
- **VCALL10:** `155.7525 MHz` (CSQ RX / 156.7 Hz TX) — VHF National Calling
- **VTAC11:** `151.1375 MHz` (156.7 Hz) — VHF Tactical 1
- **VTAC12:** `154.4525 MHz` (156.7 Hz) — VHF Tactical 2
- **VTAC13:** `158.7375 MHz` (156.7 Hz) — VHF Tactical 3
- **VTAC14:** `159.4725 MHz` (156.7 Hz) — VHF Tactical 4
- **UCALL40:** `453.2125 MHz` (156.7 Hz) — UHF National Calling
- **UTAC41:** `453.4625 MHz` (156.7 Hz) — UHF Tactical 1
- **UTAC42:** `453.7125 MHz` (156.7 Hz) — UHF Tactical 2
- **UTAC43:** `453.8625 MHz` (156.7 Hz) — UHF Tactical 3

## AUXCOMM Operational Discipline
- Operate strictly inside the Logistics Section under the Communications Unit Leader (COML).
- Never self-deploy; check in via ICS-211 and maintain an ICS-214 Activity Log.
- Verify offline Winlink P2P (`pat`), JS8Call, and `fldigi` NBEMS forms (`ICS-213`, `SitRep`) before grid-down events.
- Enforce EMCON posture (`ordnance-ctl emcon rx_only` or `silent`) whenever directed by COML/IC.
