"""OrdnanceBus, Doctrine Launcher, and Guarded Panic adapters for ordnance-control-center."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
import webbrowser
from collections import deque
from pathlib import Path
from typing import Any, Callable

try:
    import zmq  # type: ignore
except ImportError:  # pragma: no cover
    zmq = None

DEFAULT_IPC_DIR = "/run/ordnance"
DEFAULT_DOCTRINE_URL = "http://127.0.0.1:8088"
DEFAULT_HWM = 1000


def format_ticker_line(topic: str, envelope: dict[str, Any]) -> str:
    """Format an ordnance.rf.decoded or ordnance.mesh.rx envelope for the Live Bus Ticker."""
    data = envelope.get("data", {}) if isinstance(envelope, dict) else {}
    ts = envelope.get("ts", "")
    if topic == "ordnance.rf.decoded":
        mode = data.get("mode", "CW")
        callsign = data.get("callsign", "?")
        grid = data.get("grid", "")
        freq_mhz = float(data.get("freq_hz", 0)) / 1_000_000.0
        text = data.get("text", "")
        return f"[{ts}] RF/{mode} {freq_mhz:.4f}MHz {callsign} ({grid}): {text}".strip()
    if topic == "ordnance.mesh.rx":
        transport = data.get("transport", "mesh")
        from_id = data.get("from_id", "?")
        text = data.get("text", "")
        return f"[{ts}] MESH/{transport} {from_id}: {text}".strip()
    return f"[{ts}] {topic}: {json.dumps(data)}"


class OrdnanceBusAdapter:
    """Thin UI adapter connecting ordnance-control-center to ordnanced, Kiwix, and ordnance-panic."""

    def __init__(
        self,
        *,
        ipc_dir: str | Path = DEFAULT_IPC_DIR,
        doctrine_url: str = DEFAULT_DOCTRINE_URL,
        panic_binary: str | Path | None = None,
        max_ticker_items: int = 100,
    ) -> None:
        self.ipc_dir = Path(ipc_dir)
        self.doctrine_url = doctrine_url
        self.panic_binary = str(panic_binary) if panic_binary else self._find_panic_binary()
        self._ticker: deque[str] = deque(maxlen=max_ticker_items)
        self._ticker_lock = threading.Lock()
        self._running = False
        self._sub_thread: threading.Thread | None = None
        self._panic_armed = False

    def _find_panic_binary(self) -> str:
        installed = shutil.which("ordnance-panic")
        if installed:
            return installed
        repo_script = (
            Path(__file__).resolve().parents[3]
            / "packages/ordnance-security/src/ordnance-panic.sh"
        )
        return str(repo_script)

    def _endpoint(self, sock: str) -> str:
        return f"ipc://{self.ipc_dir / sock}"

    def ctl_rpc(self, request: dict[str, Any], *, timeout_ms: int = 1500) -> dict[str, Any] | None:
        """Send a synchronous JSON RPC to ordnanced ctl.sock via pyzmq (if installed)."""
        ctl_path = self.ipc_dir / "ctl.sock"
        if zmq is None or not ctl_path.exists():
            return None
        ctx = zmq.Context.instance()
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

    def get_emcon(self) -> dict[str, Any]:
        reply = self.ctl_rpc({"cmd": "GET_EMCON"})
        if reply and reply.get("ok"):
            return reply
        state_file = self.ipc_dir / "emcon.state"
        if state_file.is_file():
            try:
                data = json.loads(state_file.read_text(encoding="utf-8"))
                data["ok"] = True
                return data
            except (OSError, json.JSONDecodeError):
                pass
        return {
            "ok": False,
            "level": "NORMAL",
            "rfkill_active": False,
            "tx_lock": False,
            "red_light": False,
            "source": "offline-fallback",
        }

    def set_emcon(self, level: str, *, reason: str = "control-center") -> dict[str, Any]:
        """Call ordnanced ctl.sock (SET_EMCON); returns state dict including activate_red_light."""
        norm = level.strip().upper().replace("-", "_")
        if norm in ("RECEIVE_ONLY",):
            norm = "RX_ONLY"
        elif norm in ("BLACKOUT",):
            norm = "SILENT"

        reply = self.ctl_rpc({"cmd": "SET_EMCON", "level": norm, "reason": reason})
        if reply is None and shutil.which("ordnance-ctl") and (self.ipc_dir / "ctl.sock").exists():
            try:
                proc = subprocess.run(
                    [
                        "ordnance-ctl",
                        "--ipc-dir",
                        str(self.ipc_dir),
                        "emcon",
                        norm.lower(),
                        "--reason",
                        reason,
                    ],
                    capture_output=True,
                    text=True,
                    timeout=4,
                )
                if proc.returncode == 0 and proc.stdout.strip():
                    reply = json.loads(proc.stdout)
            except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError):
                reply = None

        if reply is None:
            reply = {
                "ok": False,
                "level": norm,
                "rfkill_active": norm in ("RX_ONLY", "SILENT"),
                "tx_lock": norm in ("RX_ONLY", "SILENT"),
                "audio_muted": norm == "SILENT",
                "red_light": norm == "SILENT",
                "reason": reason,
                "source": "staged-local",
            }
        reply["activate_red_light"] = (reply.get("level") == "SILENT")
        return reply

    # -----------------------------------------------------------------------
    # Live Bus Ticker (ordnance.rf.decoded & ordnance.mesh.rx)
    # -----------------------------------------------------------------------
    def ingest_event(self, topic: str, envelope: dict[str, Any]) -> str:
        line = format_ticker_line(topic, envelope)
        with self._ticker_lock:
            self._ticker.appendleft(line)
        return line

    def recent_ticker_lines(self, limit: int = 25) -> list[str]:
        with self._ticker_lock:
            return list(self._ticker)[:limit]

    def start_ticker(self, on_event: Callable[[str], None] | None = None) -> bool:
        if zmq is None or self._running:
            return False
        self._running = True

        def _loop() -> None:
            assert zmq is not None
            ctx = zmq.Context.instance()
            sub = ctx.socket(zmq.SUB)
            sub.setsockopt(zmq.SNDHWM, DEFAULT_HWM)
            sub.setsockopt(zmq.RCVHWM, DEFAULT_HWM)
            sub.setsockopt(zmq.LINGER, 100)
            sub.setsockopt(zmq.SUBSCRIBE, b"ordnance.rf.decoded")
            sub.setsockopt(zmq.SUBSCRIBE, b"ordnance.mesh.rx")
            sub.connect(self._endpoint("egress.sock"))
            poller = zmq.Poller()
            poller.register(sub, zmq.POLLIN)
            try:
                while self._running:
                    events = dict(poller.poll(200))
                    if sub in events:
                        frames = sub.recv_multipart()
                        if len(frames) >= 2:
                            topic = frames[0].decode("utf-8", errors="ignore")
                            try:
                                env = json.loads(frames[1].decode("utf-8"))
                            except json.JSONDecodeError:
                                continue
                            line = self.ingest_event(topic, env)
                            if on_event:
                                on_event(line)
            finally:
                sub.close()

        self._sub_thread = threading.Thread(target=_loop, name="ordnance-cc-ticker", daemon=True)
        self._sub_thread.start()
        return True

    def stop_ticker(self) -> None:
        self._running = False
        if self._sub_thread and self._sub_thread.is_alive():
            self._sub_thread.join(timeout=1.0)

    # -----------------------------------------------------------------------
    # Offline Kiwix Doctrine Launcher
    # -----------------------------------------------------------------------
    def launch_doctrine(self, *, dry_run: bool = False) -> tuple[bool, str]:
        if dry_run:
            return True, f"Would open {self.doctrine_url}"
        for opener in ("xdg-open", "open"):
            bin_path = shutil.which(opener)
            if bin_path:
                try:
                    subprocess.Popen([bin_path, self.doctrine_url])
                    return True, f"Opened {self.doctrine_url} via {opener}"
                except OSError:
                    pass
        try:
            webbrowser.open(self.doctrine_url)
            return True, f"Opened {self.doctrine_url}"
        except Exception as exc:
            return False, f"Unable to open {self.doctrine_url}: {exc}"

    # -----------------------------------------------------------------------
    # Two-Step Guarded Cryptographic Panic Trigger
    # -----------------------------------------------------------------------
    @property
    def panic_armed(self) -> bool:
        return self._panic_armed

    def arm_panic(self, armed: bool = True) -> dict[str, Any]:
        self._panic_armed = armed
        reply = self.ctl_rpc({"cmd": "PANIC_ARM", "armed": armed})
        return reply or {"ok": True, "panic_armed": self._panic_armed}

    def execute_panic(
        self,
        *,
        confirmation_phrase: str,
        device: str = "",
        dry_run: bool = True,
    ) -> dict[str, Any]:
        """Step 2 of the guarded panic workflow. Requires step-1 arming + 'ERASE' phrase."""
        if not self._panic_armed:
            raise PermissionError("Panic trigger is not armed (complete Step 1 first).")
        if confirmation_phrase.strip() != "ERASE":
            raise ValueError("Confirmation phrase must exactly match 'ERASE'.")

        cmd = [self.panic_binary, "--ipc-dir", str(self.ipc_dir)]
        if device:
            cmd.extend(["--device", device])
        cmd.append("--dry-run" if dry_run else "--confirm-erase")

        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
        self._panic_armed = False
        return {
            "ok": proc.returncode == 0,
            "dry_run": dry_run,
            "returncode": proc.returncode,
            "stdout": proc.stdout,
            "stderr": proc.stderr,
        }
