# Cross-Repo OrdnanceBus Client Adapters

The applications below maintain their own independent upstream repositories under `kilodelta8` and are pulled into OrdnanceOS builds via [`ecosystem.env`](../ecosystem.env) and [`scripts/sync-ecosystem.sh`](../scripts/sync-ecosystem.sh):

| Upstream Repository | Local Reference Adapter | Purpose |
| :--- | :--- | :--- |
| [kilodelta8/KiloCW](https://github.com/kilodelta8/KiloCW) | `clients/kilocw/core/bus_client.{hpp,cpp}` | C++20 ZeroMQ UDS client gated behind `-DENABLE_ORDNANCE_BUS=ON` (`ordnance.rf.decoded` pub + `ordnance.sys.emcon` sub) |
| [kilodelta8/OrdnanceMesh](https://github.com/kilodelta8/OrdnanceMesh) | `clients/ordnancemesh/bridge/ordnance_bus.py` | Python `pyzmq` bridge (`ordnance.mesh.rx`/`tx` pub + `ordnance.rf.decoded` -> Mesh/CoT forwarder + EMCON TX halt) |
| [kilodelta8/OrdnanceComms](https://github.com/kilodelta8/OrdnanceComms) | Installed via `ecosystem.env` into `/opt/ordnance/venv` | Off-grid RF & digital communications suite consuming `/etc/ordnance/operator.toml` & OrdnanceBus |
| [kilodelta8/OrdnanceDoctrine](https://github.com/kilodelta8/OrdnanceDoctrine) | Integrated via `packages/ordnance-doctrine` & `ordnance-packs` | Offline Kiwix Field Doctrine sources & `ordnance-doctrine.zim` release archives served by `ordnance-kiwix.service` |

These files in `clients/` define the canonical OrdnanceBus v1 integration contract and are continuously verified by `tests/verify_all.sh` and CI so upstream sister repos stay wire-compatible with `ordnanced`.
