#==========================================
# @author: John S. Durham
# @date: 2026-12-09
# @file: bus_adapter.py
# @description: OrdnanceBus ZeroMQ IPC adapter, offline Kiwix doctrine launcher, and two-step guarded cryptographic panic trigger for OrdnanceOS Control Center.
# @andMore: Package ordnance-control-center (repo kilodelta8/OrdnanceOS); connects to /run/ordnance/{ctl.sock,egress.sock} (paired with ordnanced ingress.sock broker), subscribes to ordnance.rf.decoded and ordnance.mesh.rx, defaults panic execution to --dry-run; offline-first, GPLv3.
#==========================================
"""OrdnanceBus, Doctrine Launcher, and Guarded Panic adapters for ordnance-control-center.

@brief Bridges the Control Center UI/controller to `ordnanced` ZeroMQ IPC sockets
       (`/run/ordnance/ctl.sock` REQ/REP RPC and `/run/ordnance/egress.sock` PUB/SUB
       broker egress paired with `ingress.sock`), local offline Kiwix doctrine on
       `http://127.0.0.1:8088`, and the guarded `ordnance-panic` workflow.
@note Gracefully degrades to local file/staged fallbacks when `pyzmq` or `ordnanced`
      is unavailable (e.g., during headless development or unit tests).
@warning Live cryptographic erasure (`--confirm-erase`) destroys LUKS2 keyslots
         irreversibly; `execute_panic()` defaults to `dry_run=True` and enforces
         both Step 1 arming (`PANIC_ARM`) and exact `'ERASE'` confirmation.
"""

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

## Default Unix domain socket directory hosting `ingress.sock`, `egress.sock`, and `ctl.sock`.
DEFAULT_IPC_DIR = "/run/ordnance"

## Loopback-only HTTP endpoint served locally by `ordnance-kiwix.service` (zero external network).
DEFAULT_DOCTRINE_URL = "http://127.0.0.1:8088"

## Bounded ZeroMQ send/receive high-water mark preventing unbounded memory growth under RF burst load.
DEFAULT_HWM = 1000


def format_ticker_line(topic: str, envelope: dict[str, Any]) -> str:
    """Format an `ordnance.rf.decoded` or `ordnance.mesh.rx` envelope for the Live Bus Ticker.

    @brief Renders structured OrdnanceBus JSON event envelopes into concise single-line
           monospace entries for the Dashboard Live Bus Ticker widget.
    @param topic Dot-delimited OrdnanceBus topic string (e.g., `ordnance.rf.decoded`,
           `ordnance.mesh.rx`).
    @param envelope Decoded OrdnanceBus JSON envelope containing `ts` and `data` fields.
    @return Human-readable ticker string prefixed with the envelope timestamp.
    """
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
    """Thin UI adapter connecting ordnance-control-center to ordnanced, Kiwix, and ordnance-panic.

    @brief Encapsulates synchronous `ctl.sock` control RPCs (`GET_EMCON`, `SET_EMCON`,
           `PANIC_ARM`), background `egress.sock` subscription for the Live Bus Ticker
           (`ordnance.rf.decoded` and `ordnance.mesh.rx`, published via `ingress.sock`
           into `ordnanced`), offline Kiwix browser launch, and two-step guarded panic
           execution.
    @note Thread-safe ring buffer (`_ticker_lock` + bounded `deque`) isolates the
          background ZeroMQ subscriber thread from GTK main-thread reads.
    """

    def __init__(
        self,
        *,
        ipc_dir: str | Path = DEFAULT_IPC_DIR,
        doctrine_url: str = DEFAULT_DOCTRINE_URL,
        panic_binary: str | Path | None = None,
        max_ticker_items: int = 100,
    ) -> None:
        """Initialize the OrdnanceBus IPC, doctrine, and panic adapter.

        @brief Stores socket/URL paths, resolves `ordnance-panic`, and initializes the
               bounded ticker buffer and unarmed panic latch.
        @param ipc_dir Directory containing `ctl.sock`, `egress.sock`, and `ingress.sock`.
        @param doctrine_url Local Kiwix URL (defaults to `http://127.0.0.1:8088`).
        @param panic_binary Optional explicit path to `ordnance-panic` executable/script.
        @param max_ticker_items Maximum number of recent bus ticker lines retained in RAM.
        """
        self.ipc_dir = Path(ipc_dir)
        self.doctrine_url = doctrine_url
        self.panic_binary = str(panic_binary) if panic_binary else self._find_panic_binary()
        self._ticker: deque[str] = deque(maxlen=max_ticker_items)
        self._ticker_lock = threading.Lock()
        self._running = False
        self._sub_thread: threading.Thread | None = None
        self._panic_armed = False

    def _find_panic_binary(self) -> str:
        """Resolve the `ordnance-panic` binary from PATH or the local monorepo checkout.

        @brief Prefers an installed system binary (`/usr/sbin/ordnance-panic`) and falls
               back to `packages/ordnance-security/src/ordnance-panic.sh` for dev/test runs.
        @return Filesystem path string to the panic script or binary.
        """
        installed = shutil.which("ordnance-panic")
        if installed:
            return installed
        repo_script = (
            Path(__file__).resolve().parents[3]
            / "packages/ordnance-security/src/ordnance-panic.sh"
        )
        return str(repo_script)

    def _endpoint(self, sock: str) -> str:
        """Construct a ZeroMQ `ipc://` transport URI for a socket inside `ipc_dir`.

        @param sock Socket filename (e.g., `ctl.sock`, `egress.sock`, `ingress.sock`).
        @return Formatted `ipc://<ipc_dir>/<sock>` endpoint string.
        """
        return f"ipc://{self.ipc_dir / sock}"

    def ctl_rpc(self, request: dict[str, Any], *, timeout_ms: int = 1500) -> dict[str, Any] | None:
        """Send a synchronous JSON RPC to `ordnanced` `ctl.sock` via pyzmq (if installed).

        @brief Opens a bounded, short-timeout `zmq.REQ` socket to `ctl.sock`, transmits a
               single JSON command, and returns the parsed JSON reply.
        @param request JSON-serializable command dict (e.g., `GET_EMCON`, `SET_EMCON`, `PANIC_ARM`).
        @param timeout_ms Send/receive timeout in milliseconds to prevent UI stalls.
        @return Parsed JSON response dict from `ordnanced`, or `None` if unavailable/timed out.
        @note Applies `DEFAULT_HWM` and `LINGER=100` so closed sockets never hang shutdown.
        """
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
        """Query the active system EMCON state from `ordnanced` or its persisted state file.

        @brief Attempts `GET_EMCON` over `ctl.sock`, falls back to reading `<ipc_dir>/emcon.state`,
               and finally returns a safe `NORMAL` offline-fallback descriptor.
        @return Dict containing `ok`, `level`, `rfkill_active`, `tx_lock`, and `red_light` fields.
        """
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
        """Call `ordnanced` `ctl.sock` (`SET_EMCON`); returns state dict including `activate_red_light`.

        @brief Normalizes UI pill labels (`NORMAL`, `RX-ONLY`/`RECEIVE_ONLY`, `BLACKOUT`/`SILENT`)
               into OrdnanceBus EMCON levels, sends `SET_EMCON` via `ctl.sock` (falling back to
               `ordnance-ctl` CLI or local staged state), and flags automatic Red-Light Night Vision
               activation when transitioning to `SILENT`.
        @param level Target EMCON posture string (`NORMAL`, `RX-ONLY`, `BLACKOUT`, `SILENT`, etc.).
        @param reason Audit trail reason string forwarded to `ordnanced`.
        @return State dictionary with `level`, `rfkill_active`, `tx_lock`, `red_light`, and
                boolean `activate_red_light` (True iff effective level is `SILENT`).
        """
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
        """Format and prepend an OrdnanceBus event envelope into the thread-safe ticker ring buffer.

        @brief Used both by the live `egress.sock` subscriber thread and headless unit tests
               to inject decoded RF/mesh events into the Dashboard ticker.
        @param topic Event topic (`ordnance.rf.decoded` or `ordnance.mesh.rx`).
        @param envelope Parsed JSON envelope payload.
        @return The formatted single-line ticker string that was stored.
        """
        line = format_ticker_line(topic, envelope)
        with self._ticker_lock:
            self._ticker.appendleft(line)
        return line

    def recent_ticker_lines(self, limit: int = 25) -> list[str]:
        """Return the most recent formatted Live Bus Ticker lines (newest first).

        @param limit Maximum number of ticker lines to return.
        @return List of up to `limit` formatted ticker strings.
        """
        with self._ticker_lock:
            return list(self._ticker)[:limit]

    def start_ticker(self, on_event: Callable[[str], None] | None = None) -> bool:
        """Start the background ZeroMQ subscriber thread listening on `egress.sock`.

        @brief Subscribes to `ordnance.rf.decoded` and `ordnance.mesh.rx` topics broadcast
               by `ordnanced` (relayed from producers publishing to `ingress.sock`).
        @param on_event Optional callback invoked with each formatted ticker line on receipt.
        @return `True` if the daemon thread was started, `False` if `pyzmq` is missing or
                the subscriber is already running.
        @note Uses a 200ms `zmq.Poller` loop so `stop_ticker()` terminates cleanly.
        """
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
        """Signal the background `egress.sock` subscriber thread to stop and join it.

        @brief Clears the `_running` flag and waits up to 1.0 second for clean socket teardown.
        """
        self._running = False
        if self._sub_thread and self._sub_thread.is_alive():
            self._sub_thread.join(timeout=1.0)

    # -----------------------------------------------------------------------
    # Offline Kiwix Doctrine Launcher
    # -----------------------------------------------------------------------
    def launch_doctrine(self, *, dry_run: bool = False) -> tuple[bool, str]:
        """Open the local offline Kiwix Field Doctrine portal in the operator's browser.

        @brief Launches `self.doctrine_url` (`http://127.0.0.1:8088` by default) via
               `xdg-open`, `open`, or Python's `webbrowser` module.
        @param dry_run When `True`, returns the planned URL without spawning a browser process.
        @return Tuple `(ok, status_message)` indicating whether launch succeeded.
        @note Connects strictly to loopback `127.0.0.1:8088`; zero internet access required.
        """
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
        """Return whether Step 1 of the two-step guarded panic workflow is currently armed.

        @return `True` if `arm_panic(True)` has been called and not yet consumed/cancelled.
        """
        return self._panic_armed

    def arm_panic(self, armed: bool = True) -> dict[str, Any]:
        """Step 1 of the guarded panic workflow: arm or disarm the panic latch.

        @brief Updates the local `_panic_armed` latch and notifies `ordnanced` via
               `PANIC_ARM` RPC on `ctl.sock` if connected.
        @param armed `True` to arm Step 1, `False` to cancel/disarm.
        @return RPC response dict from `ordnanced`, or local status dict if offline.
        """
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
        """Step 2 of the guarded panic workflow. Requires step-1 arming + `'ERASE'` phrase.

        @brief Validates that Step 1 arming is active and `confirmation_phrase` exactly
               matches `'ERASE'`, then invokes `ordnance-panic` with either `--dry-run`
               (safe default) or `--confirm-erase` (live LUKS2 keyslot erasure).
        @param confirmation_phrase Operator-typed confirmation phrase; must equal `'ERASE'`.
        @param device Optional target LUKS2 block device path forwarded via `--device`.
        @param dry_run Safety default `True`; passes `--dry-run` so no disk is wiped unless
               explicitly disabled by the operator.
        @return Result dict containing `ok`, `dry_run`, `returncode`, `stdout`, and `stderr`.
        @warning Setting `dry_run=False` executes `ordnance-panic --confirm-erase`, which
                 destroys LUKS2 header keyslots via `cryptsetup luksErase` and triggers
                 immediate kernel sysrq poweroff.
        """
        if not self._panic_armed:
            raise PermissionError("Panic trigger is not armed (complete Step 1 first).")
        if confirmation_phrase.strip() != "ERASE":
            raise ValueError("Confirmation phrase must exactly match 'ERASE'.")

        cmd = [self.panic_binary, "--ipc-dir", str(self.ipc_dir)]
        if device:
            cmd.extend(["--device", device])
        cmd.append("--dry-run" if dry_run else "--confirm-erase")

        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
        # Always reset the arm latch after execution so repeated calls require re-arming.
        self._panic_armed = False
        return {
            "ok": proc.returncode == 0,
            "dry_run": dry_run,
            "returncode": proc.returncode,
            "stdout": proc.stdout,
            "stderr": proc.stderr,
        }
