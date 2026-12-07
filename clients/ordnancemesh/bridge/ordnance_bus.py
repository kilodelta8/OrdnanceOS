"""OrdnanceMesh Python client for OrdnanceBus (ZeroMQ UDS).

Connects:
  - PUB -> ipc:///run/ordnance/ingress.sock (publishes ordnance.mesh.rx / ordnance.mesh.tx)
  - SUB -> ipc:///run/ordnance/egress.sock  (subscribes to ordnance.rf.decoded & ordnance.sys.emcon)
  - REQ -> ipc:///run/ordnance/ctl.sock     (queries GET_EMCON / STATUS)
"""

from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable
from xml.sax.saxutils import escape as xml_escape

try:
    import zmq  # type: ignore
except ImportError:  # pragma: no cover
    zmq = None

SCHEMA_VERSION = 1
DEFAULT_HWM = 1000
DEFAULT_IPC_DIR = "/run/ordnance"


@dataclass(frozen=True)
class MeshPacket:
    transport: str  # "meshtastic" | "meshcore" | "reticulum"
    channel: int
    from_id: str
    to_id: str
    cot_uid: str
    lat: float | None
    lon: float | None
    text: str

    def to_data(self) -> dict[str, Any]:
        return {
            "transport": self.transport,
            "channel": self.channel,
            "from_id": self.from_id,
            "to_id": self.to_id,
            "cot_uid": self.cot_uid,
            "lat": self.lat,
            "lon": self.lon,
            "text": self.text,
        }


def make_envelope(src: str, topic: str, data: dict[str, Any]) -> dict[str, Any]:
    return {
        "v": SCHEMA_VERSION,
        "ts": int(time.time()),
        "src": src,
        "topic": topic,
        "data": data,
    }


def maidenhead_to_latlon(grid: str) -> tuple[float, float] | None:
    """Convert a 4- or 6-character Maidenhead grid square to approximate center (lat, lon)."""
    g = grid.strip()
    if len(g) < 4:
        return None
    f_lon = ord(g[0].upper()) - ord("A")
    f_lat = ord(g[1].upper()) - ord("A")
    if not (0 <= f_lon <= 17 and 0 <= f_lat <= 17):
        return None
    if not (g[2].isdigit() and g[3].isdigit()):
        return None
    lon = -180.0 + f_lon * 20.0 + int(g[2]) * 2.0
    lat = -90.0 + f_lat * 10.0 + int(g[3]) * 1.0
    if len(g) >= 6 and g[4].isalpha() and g[5].isalpha():
        s_lon = ord(g[4].lower()) - ord("a")
        s_lat = ord(g[5].lower()) - ord("a")
        if 0 <= s_lon <= 23 and 0 <= s_lat <= 23:
            lon += (s_lon + 0.5) * (2.0 / 24.0)
            lat += (s_lat + 0.5) * (1.0 / 24.0)
            return round(lat, 5), round(lon, 5)
    return round(lat + 0.5, 5), round(lon + 1.0, 5)


def build_cw_spot_cot(rf_data: dict[str, Any], *, stale_minutes: int = 15) -> str:
    """Convert an ordnance.rf.decoded payload into an OpenTAKServer CoT XML marker."""
    now = datetime.now(timezone.utc)
    stale = now + timedelta(minutes=stale_minutes)
    fmt = "%Y-%m-%dT%H:%M:%SZ"

    callsign = str(rf_data.get("callsign", "UNKNOWN")).strip() or "UNKNOWN"
    grid = str(rf_data.get("grid", "")).strip()
    coords = maidenhead_to_latlon(grid) or (0.0, 0.0)
    freq_mhz = float(rf_data.get("freq_hz", 0)) / 1_000_000.0
    mode = str(rf_data.get("mode", "CW"))
    text = str(rf_data.get("text", ""))
    uid = f"ORDNANCE-RF-{callsign}-{int(now.timestamp())}"
    remarks = f"{mode} {freq_mhz:.4f} MHz | Grid {grid or 'N/A'} | {text}".strip()

    return (
        f'<event version="2.0" uid="{xml_escape(uid)}" type="a-u-G-U-C" '
        f'how="h-e" time="{now.strftime(fmt)}" start="{now.strftime(fmt)}" '
        f'stale="{stale.strftime(fmt)}">'
        f'<point lat="{coords[0]}" lon="{coords[1]}" hae="0.0" ce="5000.0" le="9999999.0"/>'
        f'<detail><contact callsign="{xml_escape(callsign)}"/>'
        f"<remarks>{xml_escape(remarks)}</remarks></detail></event>"
    )


class OrdnanceMeshBusClient:
    """ZeroMQ UDS client bridging OrdnanceBus <-> Meshtastic/MeshCore/OpenTAKServer."""

    def __init__(
        self,
        *,
        ipc_dir: str | Path = DEFAULT_IPC_DIR,
        src_name: str = "ordnancemesh",
        forward_rf_to_mesh: bool = True,
        forward_rf_to_cot: bool = True,
        on_forward_mesh: Callable[[str], None] | None = None,
        on_forward_cot: Callable[[str], None] | None = None,
        on_emcon_change: Callable[[str, bool], None] | None = None,
    ) -> None:
        self.ipc_dir = Path(ipc_dir)
        self.src_name = src_name
        self.forward_rf_to_mesh = forward_rf_to_mesh
        self.forward_rf_to_cot = forward_rf_to_cot
        self.on_forward_mesh = on_forward_mesh
        self.on_forward_cot = on_forward_cot
        self.on_emcon_change = on_emcon_change

        self._lock = threading.Lock()
        self._tx_locked = False
        self._emcon_level = "NORMAL"
        self._running = False
        self._ctx: Any = None
        self._pub: Any = None
        self._sub_thread: threading.Thread | None = None

    @property
    def tx_locked(self) -> bool:
        with self._lock:
            return self._tx_locked

    @property
    def emcon_level(self) -> str:
        with self._lock:
            return self._emcon_level

    def _endpoint(self, sock_name: str) -> str:
        return f"ipc://{self.ipc_dir / sock_name}"

    def _apply_emcon(self, level: str) -> None:
        norm = level.strip().upper().replace("-", "_")
        locked = norm in ("RX_ONLY", "RECEIVE_ONLY", "SILENT", "BLACKOUT")
        with self._lock:
            self._emcon_level = norm
            self._tx_locked = locked
        if self.on_emcon_change:
            self.on_emcon_change(norm, locked)

    def sync_initial_emcon(self) -> str:
        state_file = self.ipc_dir / "emcon.state"
        if state_file.is_file():
            try:
                data = json.loads(state_file.read_text(encoding="utf-8"))
                self._apply_emcon(str(data.get("level", "NORMAL")))
                return self.emcon_level
            except (OSError, json.JSONDecodeError):
                pass
        reply = self.ctl_rpc({"cmd": "GET_EMCON"})
        if reply and reply.get("ok"):
            self._apply_emcon(str(reply.get("level", "NORMAL")))
        return self.emcon_level

    def ctl_rpc(self, request: dict[str, Any], *, timeout_ms: int = 2000) -> dict[str, Any] | None:
        if zmq is None:
            return None
        ctx = self._ctx or zmq.Context.instance()
        sock = ctx.socket(zmq.REQ)
        sock.setsockopt(zmq.SNDHWM, DEFAULT_HWM)
        sock.setsockopt(zmq.RCVHWM, DEFAULT_HWM)
        sock.setsockopt(zmq.LINGER, 100)
        sock.setsockopt(zmq.RCVTIMEO, timeout_ms)
        sock.setsockopt(zmq.SNDTIMEO, timeout_ms)
        try:
            sock.connect(self._endpoint("ctl.sock"))
            sock.send_string(json.dumps(request))
            return json.loads(sock.recv_string())
        except Exception:
            return None
        finally:
            sock.close()

    def start(self) -> None:
        if zmq is None:
            raise RuntimeError("pyzmq is required to connect to OrdnanceBus")
        if self._running:
            return
        self._ctx = zmq.Context()
        self.sync_initial_emcon()

        self._pub = self._ctx.socket(zmq.PUB)
        self._pub.setsockopt(zmq.SNDHWM, DEFAULT_HWM)
        self._pub.setsockopt(zmq.RCVHWM, DEFAULT_HWM)
        self._pub.setsockopt(zmq.LINGER, 100)
        self._pub.connect(self._endpoint("ingress.sock"))

        self._running = True
        self._sub_thread = threading.Thread(target=self._sub_loop, name="ordnancemesh-bus", daemon=True)
        self._sub_thread.start()

    def stop(self) -> None:
        self._running = False
        if self._sub_thread and self._sub_thread.is_alive():
            self._sub_thread.join(timeout=1.5)
        if self._pub is not None:
            self._pub.close()
            self._pub = None
        if self._ctx is not None:
            self._ctx.term()
            self._ctx = None

    def publish_mesh_rx(self, packet: MeshPacket) -> bool:
        return self._publish("ordnance.mesh.rx", packet.to_data())

    def publish_mesh_tx(self, packet: MeshPacket) -> bool:
        if self.tx_locked:
            return False
        return self._publish("ordnance.mesh.tx", packet.to_data())

    def _publish(self, topic: str, data: dict[str, Any]) -> bool:
        if self._pub is None or zmq is None:
            return False
        env = json.dumps(make_envelope(self.src_name, topic, data))
        try:
            self._pub.send_multipart([topic.encode("utf-8"), env.encode("utf-8")], flags=zmq.NOBLOCK)
            return True
        except Exception:
            return False

    def handle_bus_event(self, topic: str, envelope: dict[str, Any]) -> None:
        """Process a single decoded OrdnanceBus event (directly testable without live sockets)."""
        data = envelope.get("data")
        if not isinstance(data, dict):
            return

        if topic.startswith("ordnance.sys.emcon"):
            self._apply_emcon(str(data.get("level", "NORMAL")))
            return

        if topic.startswith("ordnance.rf.decoded"):
            # Strictly obey EMCON TX lock — never forward LoRa or CoT beacons when locked
            if self.tx_locked:
                return
            callsign = str(data.get("callsign", "UNKNOWN"))
            mode = str(data.get("mode", "CW"))
            freq_mhz = float(data.get("freq_hz", 0)) / 1_000_000.0
            grid = str(data.get("grid", ""))
            text = str(data.get("text", ""))
            summary = f"[{mode} {freq_mhz:.4f}MHz] {callsign} ({grid}): {text}".strip()

            if self.forward_rf_to_mesh and self.on_forward_mesh:
                self.on_forward_mesh(summary)
            if self.forward_rf_to_cot and self.on_forward_cot:
                self.on_forward_cot(build_cw_spot_cot(data))

    def _sub_loop(self) -> None:
        assert zmq is not None and self._ctx is not None
        sub = self._ctx.socket(zmq.SUB)
        sub.setsockopt(zmq.SNDHWM, DEFAULT_HWM)
        sub.setsockopt(zmq.RCVHWM, DEFAULT_HWM)
        sub.setsockopt(zmq.LINGER, 100)
        sub.setsockopt(zmq.SUBSCRIBE, b"ordnance.rf.decoded")
        sub.setsockopt(zmq.SUBSCRIBE, b"ordnance.sys.emcon")
        sub.connect(self._endpoint("egress.sock"))

        poller = zmq.Poller()
        poller.register(sub, zmq.POLLIN)
        try:
            while self._running:
                events = dict(poller.poll(150))
                if sub in events:
                    frames = sub.recv_multipart()
                    if len(frames) >= 2:
                        topic = frames[0].decode("utf-8", errors="ignore")
                        try:
                            env = json.loads(frames[1].decode("utf-8"))
                        except json.JSONDecodeError:
                            continue
                        self.handle_bus_event(topic, env)
        finally:
            sub.close()
