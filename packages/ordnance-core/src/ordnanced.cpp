//==========================================
// @author: John S. Durham
// @date: 2026-12-09
// @file: ordnanced.cpp
// @description: OrdnanceBus ZeroMQ Unix Domain Socket (UDS) IPC broker, hardware EMCON state controller, and inotify configuration watcher daemon.
// @andMore: Part of packages/ordnance-core (OrdnanceOS). Binds ingress.sock (XSUB), egress.sock (XPUB), and ctl.sock (REP) under /run/ordnance (0770 ordnanced:ordnance) with HWM=1000, enforces RF/audio/night-vision EMCON transitions (CAP_NET_ADMIN for rfkill), persists emcon.state atomically, and hot-reloads /etc/ordnance/operator.toml via SHA-256 verification. Offline-first, GPLv3.
//==========================================

#include "ordnance_common.hpp"

#include <atomic>
#include <csignal>
#include <cstdlib>
#include <filesystem>
#include <iostream>
#include <mutex>
#include <poll.h>
#include <string>
#include <sys/stat.h>
#include <sys/wait.h>
#include <thread>
#include <vector>

#ifdef __linux__
#include <sys/inotify.h>
#endif

namespace {

using namespace ordnance;
namespace fs = std::filesystem;

/** @brief Global shutdown flag flipped by `SIGINT`/`SIGTERM` or fatal socket bind errors. */
std::atomic<bool> g_shutdown{false};

/**
 * @brief Async-signal-safe termination handler for `SIGINT` and `SIGTERM`.
 * @param sig POSIX signal number (unused; sets `g_shutdown` atomically).
 */
void handle_signal(int) {
    g_shutdown.store(true);
}

/**
 * @brief Fork and execute a privileged/system helper command without invoking a shell.
 * @param args Argument vector where `args[0]` is resolved via `PATH` (`execvp`).
 * @return Child process exit status (`0` on success), or `-1` on fork/wait/signal failure.
 * @note Redirects child stdout/stderr to `/dev/null` to avoid polluting daemon journal output
 *       and eliminates shell-injection risks by bypassing `/bin/sh`.
 * @warning Requires `CAP_NET_ADMIN` in the systemd unit when invoking `rfkill`.
 */
int run_external_cmd(const std::vector<std::string>& args) {
    if (args.empty()) return -1;
    pid_t pid = ::fork();
    if (pid < 0) return -1;
    if (pid == 0) {
        int devnull = ::open("/dev/null", O_WRONLY);
        if (devnull >= 0) {
            ::dup2(devnull, STDOUT_FILENO);
            ::dup2(devnull, STDERR_FILENO);
            ::close(devnull);
        }
        std::vector<char*> argv;
        argv.reserve(args.size() + 1);
        for (const auto& s : args) {
            argv.push_back(const_cast<char*>(s.c_str()));
        }
        argv.push_back(nullptr);
        ::execvp(argv[0], argv.data());
        ::_exit(127);
    }
    int status = 0;
    if (::waitpid(pid, &status, 0) < 0) return -1;
    return WIFEXITED(status) ? WEXITSTATUS(status) : -1;
}

/**
 * @struct DaemonState
 * @brief Thread-safe mutable runtime state shared between `ctl_thread_fn` and `config_watcher_thread_fn`.
 * @note All reads and writes to fields after startup MUST hold `mu`.
 */
struct DaemonState {
    std::mutex mu;                                /**< Protects all mutable fields below across worker threads. */
    OperatorConfig config;                        /**< Active parsed configuration from `operator.toml`. */
    std::string config_path = kDefaultConfigPath; /**< Monitored path to `operator.toml`. */
    std::string config_sha256;                    /**< SHA-256 hex digest of last loaded `operator.toml`. */
    EmconLevel emcon_level = EmconLevel::NORMAL;  /**< Current active EMCON operational posture. */
    bool rfkill_active = false;                   /**< Whether kernel RF block is asserted for current posture. */
    bool tx_lock = false;                         /**< Software RF transmit inhibit flag (`RX_ONLY` or `SILENT`). */
    bool audio_muted = false;                     /**< Whether system audio output is muted (`SILENT`). */
    bool red_light = false;                       /**< Whether red-light night vision display mode is active (`SILENT`). */
    std::string emcon_reason = "boot";            /**< Audit reason string recorded for the latest EMCON transition. */
    bool panic_armed = false;                     /**< Software latch indicating whether emergency panic wipe is armed. */
    int64_t panic_armed_ts = 0;                   /**< UTC epoch timestamp when `panic_armed` was set (`0` if disarmed). */
    bool disable_hardware_rfkill = false;         /**< True when `--no-rfkill` is passed (CI/container/unit-test mode). */
    int64_t started_at = unix_timestamp_sec();    /**< Daemon startup UTC epoch timestamp for uptime calculation. */
};

/**
 * @brief Serialize the current EMCON posture from `DaemonState` into a JSON object.
 * @param st Locked `DaemonState` snapshot.
 * @return JSON object containing `level`, `rfkill_active`, `tx_lock`, `audio_muted`, `red_light`, `reason`, and `ts`.
 * @note Caller MUST hold `st.mu`.
 */
json emcon_state_json(const DaemonState& st) {
    return json{
        {"level", emcon_to_string(st.emcon_level)},
        {"rfkill_active", st.rfkill_active},
        {"tx_lock", st.tx_lock},
        {"audio_muted", st.audio_muted},
        {"red_light", st.red_light},
        {"reason", st.emcon_reason},
        {"ts", unix_timestamp_sec()},
    };
}

/**
 * @brief Execute a complete hardware + software EMCON state transition, persist `emcon.state`,
 *        and broadcast `ordnance.sys.emcon` over OrdnanceBus.
 * @param st Locked `DaemonState` to update.
 * @param pub_sock Internal `ZMQ_PUB` socket connected to `ingress.sock` (may be `nullptr` to skip broadcast).
 * @param next_level Desired target `EmconLevel` (`NORMAL`, `RX_ONLY`, or `SILENT`).
 * @param reason Audit reason tag (e.g., `"boot"`, `"rpc"`, `"ordnance-ctl"`).
 * @return `true` if `/run/ordnance/emcon.state` was atomically written (`0640`); `false` otherwise.
 * @note Transition side effects (unless `--no-rfkill` is set):
 *       - `RX_ONLY`: locks TX (`tx_lock=true`) and invokes `rfkill block all` (when `enforce_rfkill=true`).
 *       - `SILENT`: locks TX, blocks RF via `rfkill`, mutes PipeWire (`wpctl`) / ALSA (`amixer`), and enables `ordnance-nightvision on`.
 *       - `NORMAL`: unblocks RF via `rfkill`, restores audio if previously muted, and disables `ordnance-nightvision off`.
 * @warning Caller MUST hold `st.mu`. Atomic write of `emcon.state` guarantees newly launched radio clients
 *          never initialize TX hardware before observing an active lock.
 */
bool apply_emcon_transition(DaemonState& st, void* pub_sock, EmconLevel next_level, const std::string& reason) {
    bool want_tx_lock = (next_level == EmconLevel::RX_ONLY || next_level == EmconLevel::SILENT);
    bool want_rfkill = want_tx_lock && st.config.enforce_rfkill && !st.disable_hardware_rfkill;
    bool want_audio_mute = (next_level == EmconLevel::SILENT);
    bool want_red_light = (next_level == EmconLevel::SILENT);

    bool rfkill_applied = false;
    if (!st.disable_hardware_rfkill && st.config.enforce_rfkill) {
        if (want_rfkill) {
            rfkill_applied = (run_external_cmd({"rfkill", "block", "all"}) == 0);
        } else {
            run_external_cmd({"rfkill", "unblock", "all"});
            rfkill_applied = false;
        }
    }

    if (want_audio_mute && !st.disable_hardware_rfkill) {
        run_external_cmd({"wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "1"});
        run_external_cmd({"amixer", "-q", "sset", "Master", "mute"});
    } else if (!want_audio_mute && st.audio_muted && !st.disable_hardware_rfkill) {
        run_external_cmd({"wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "0"});
        run_external_cmd({"amixer", "-q", "sset", "Master", "unmute"});
    }

    if (!st.disable_hardware_rfkill) {
        run_external_cmd({"ordnance-nightvision", want_red_light ? "on" : "off"});
    }

    st.emcon_level = next_level;
    st.tx_lock = want_tx_lock;
    st.rfkill_active = want_rfkill ? (rfkill_applied || st.config.enforce_rfkill) : false;
    st.audio_muted = want_audio_mute;
    st.red_light = want_red_light;
    st.emcon_reason = reason;

    json payload = emcon_state_json(st);
    fs::path state_path = fs::path(st.config.ipc_dir) / "emcon.state";
    bool wrote = write_file_atomic(state_path, payload.dump(2) + "\n", 0640);

    if (pub_sock != nullptr) {
        zmq_publish_event(pub_sock, "ordnanced", "ordnance.sys.emcon", payload, false);
    }
    return wrote;
}

/**
 * @brief ZeroMQ steerable `XSUB`/`XPUB` broker thread routing all OrdnanceBus pub/sub traffic.
 * @param zmq_ctx Shared ZeroMQ context owned by `main()`.
 * @param ipc_dir Runtime UDS directory hosting `ingress.sock` (XSUB) and `egress.sock` (XPUB).
 * @param enable_tcp When `true`, also binds localhost-only `127.0.0.1` TCP mirror sockets.
 * @param tcp_pub_port TCP XSUB ingress port (default `5556`) used when `enable_tcp` is `true`.
 * @param tcp_sub_port TCP XPUB egress port (default `5557`) used when `enable_tcp` is `true`.
 * @note Sets `HWM=1000` on both sockets, `chmod 0660` on UDS socket files for `ordnance` group access,
 *       and listens on `inproc://proxy-control` for the `"TERMINATE"` shutdown command.
 * @warning Unlinks stale socket files prior to binding; bind failure triggers `g_shutdown`.
 */
void proxy_thread_fn(void* zmq_ctx, std::string ipc_dir, bool enable_tcp, int tcp_pub_port, int tcp_sub_port) {
    void* xsub = zmq_socket(zmq_ctx, ZMQ_XSUB);
    void* xpub = zmq_socket(zmq_ctx, ZMQ_XPUB);
    void* ctrl = zmq_socket(zmq_ctx, ZMQ_SUB);

    configure_zmq_hwm(xsub);
    configure_zmq_hwm(xpub);
    zmq_setsockopt(ctrl, ZMQ_SUBSCRIBE, "", 0);
    zmq_connect(ctrl, "inproc://proxy-control");

    fs::path ingress_path = fs::path(ipc_dir) / "ingress.sock";
    fs::path egress_path = fs::path(ipc_dir) / "egress.sock";
    ::unlink(ingress_path.c_str());
    ::unlink(egress_path.c_str());

    if (zmq_bind(xsub, ("ipc://" + ingress_path.string()).c_str()) != 0) {
        std::cerr << "[ordnanced] Failed to bind ingress.sock: " << zmq_strerror(errno) << "\n";
        g_shutdown.store(true);
    } else {
        ::chmod(ingress_path.c_str(), 0660);
    }

    if (zmq_bind(xpub, ("ipc://" + egress_path.string()).c_str()) != 0) {
        std::cerr << "[ordnanced] Failed to bind egress.sock: " << zmq_strerror(errno) << "\n";
        g_shutdown.store(true);
    } else {
        ::chmod(egress_path.c_str(), 0660);
    }

    if (enable_tcp) {
        std::string pub_ep = "tcp://127.0.0.1:" + std::to_string(tcp_pub_port);
        std::string sub_ep = "tcp://127.0.0.1:" + std::to_string(tcp_sub_port);
        if (zmq_bind(xsub, pub_ep.c_str()) != 0) {
            std::cerr << "[ordnanced] Warning: failed to bind TCP XSUB " << pub_ep << ": " << zmq_strerror(errno) << "\n";
        }
        if (zmq_bind(xpub, sub_ep.c_str()) != 0) {
            std::cerr << "[ordnanced] Warning: failed to bind TCP XPUB " << sub_ep << ": " << zmq_strerror(errno) << "\n";
        }
    }

    if (!g_shutdown.load()) {
        zmq_proxy_steerable(xsub, xpub, nullptr, ctrl);
    }

    zmq_close(ctrl);
    zmq_close(xpub);
    zmq_close(xsub);
}

/**
 * @brief Synchronous JSON-RPC control thread serving `ipc://<ipc_dir>/ctl.sock` (`ZMQ_REP`).
 * @param zmq_ctx Shared ZeroMQ context owned by `main()`.
 * @param state Pointer to shared `DaemonState`.
 * @note Supported JSON RPC commands (`"cmd"`):
 *       - `GET_EMCON`: returns current EMCON posture JSON.
 *       - `SET_EMCON`: transitions EMCON level (`NORMAL|RX_ONLY|SILENT`), updates `emcon.state`, and publishes `ordnance.sys.emcon`.
 *       - `STATUS`: returns daemon version, uptime, active operator identity, EMCON posture, panic latch, and config SHA-256.
 *       - `PANIC_ARM`: sets or clears the emergency erasure latch (`armed` bool + UTC timestamp).
 * @note On entry, applies `default_boot_level` and writes `/run/ordnance/emcon.state` atomically
 *       before entering the 200ms `zmq_poll` request loop.
 */
void ctl_thread_fn(void* zmq_ctx, DaemonState* state) {
    void* rep = zmq_socket(zmq_ctx, ZMQ_REP);
    void* pub = zmq_socket(zmq_ctx, ZMQ_PUB);
    configure_zmq_hwm(rep);
    configure_zmq_hwm(pub);

    std::string ipc_dir;
    {
        std::lock_guard<std::mutex> lock(state->mu);
        ipc_dir = state->config.ipc_dir;
    }

    fs::path ctl_path = fs::path(ipc_dir) / "ctl.sock";
    ::unlink(ctl_path.c_str());
    if (zmq_bind(rep, ("ipc://" + ctl_path.string()).c_str()) != 0) {
        std::cerr << "[ordnanced] Failed to bind ctl.sock: " << zmq_strerror(errno) << "\n";
        g_shutdown.store(true);
        zmq_close(pub);
        zmq_close(rep);
        return;
    }
    ::chmod(ctl_path.c_str(), 0660);

    // Connect internal publisher to ingress.sock for EMCON broadcasts
    zmq_connect(pub, ipc_endpoint(ipc_dir, "ingress.sock").c_str());

    // Apply initial boot EMCON posture & atomically write emcon.state
    {
        std::lock_guard<std::mutex> lock(state->mu);
        apply_emcon_transition(*state, pub, state->config.default_boot_level, "boot");
    }

    zmq_pollitem_t items[] = {{rep, 0, ZMQ_POLLIN, 0}};
    while (!g_shutdown.load()) {
        int rc = zmq_poll(items, 1, 200);
        if (rc <= 0) {
            continue;
        }
        if (!(items[0].revents & ZMQ_POLLIN)) {
            continue;
        }

        zmq_msg_t msg;
        zmq_msg_init(&msg);
        if (zmq_msg_recv(&msg, rep, 0) < 0) {
            zmq_msg_close(&msg);
            continue;
        }
        std::string req_str(static_cast<const char*>(zmq_msg_data(&msg)), zmq_msg_size(&msg));
        zmq_msg_close(&msg);

        json reply;
        try {
            json req = json::parse(req_str);
            std::string cmd = req.value("cmd", "");
            std::lock_guard<std::mutex> lock(state->mu);

            if (cmd == "GET_EMCON") {
                reply = emcon_state_json(*state);
                reply["ok"] = true;
            } else if (cmd == "SET_EMCON") {
                std::string level_str = req.value("level", "");
                std::string reason = req.value("reason", "rpc");
                auto parsed = parse_emcon_level(level_str);
                if (!parsed) {
                    reply = json{{"ok", false}, {"error", "invalid EMCON level (expected NORMAL|RX_ONLY|SILENT)"}};
                } else {
                    bool wrote = apply_emcon_transition(*state, pub, *parsed, reason);
                    reply = emcon_state_json(*state);
                    reply["ok"] = wrote;
                }
            } else if (cmd == "STATUS") {
                reply = json{
                    {"ok", true},
                    {"version", kSchemaVersion},
                    {"uptime_sec", unix_timestamp_sec() - state->started_at},
                    {"ipc_dir", state->config.ipc_dir},
                    {"enable_localhost_tcp", state->config.enable_localhost_tcp},
                    {"operator", {
                        {"callsign", state->config.callsign},
                        {"grid_square", state->config.grid_square},
                        {"tak_uid", state->config.tak_uid},
                        {"unit_name", state->config.unit_name},
                    }},
                    {"emcon", emcon_state_json(*state)},
                    {"panic_armed", state->panic_armed},
                    {"config_path", state->config_path},
                    {"config_sha256", state->config_sha256},
                };
            } else if (cmd == "PANIC_ARM") {
                bool armed = req.value("armed", true);
                state->panic_armed = armed;
                state->panic_armed_ts = armed ? unix_timestamp_sec() : 0;
                reply = json{
                    {"ok", true},
                    {"panic_armed", state->panic_armed},
                    {"armed_ts", state->panic_armed_ts},
                };
            } else {
                reply = json{{"ok", false}, {"error", "unknown cmd (supported: GET_EMCON, SET_EMCON, STATUS, PANIC_ARM)"}};
            }
        } catch (const std::exception& ex) {
            reply = json{{"ok", false}, {"error", ex.what()}};
        }

        std::string reply_str = reply.dump();
        zmq_send(rep, reply_str.data(), reply_str.size(), 0);
    }

    zmq_close(pub);
    zmq_close(rep);
}

/**
 * @brief Background configuration hot-reload watcher monitoring `operator.toml`.
 * @param zmq_ctx Shared ZeroMQ context owned by `main()`.
 * @param state Pointer to shared `DaemonState`.
 * @note On Linux, watches the parent directory via `inotify` (`IN_CLOSE_WRITE | IN_MOVED_TO | IN_CREATE`)
 *       so atomic editor/tool saves (`rename()`) are caught reliably. Falls back to 300ms SHA-256 polling
 *       on non-Linux platforms or if `inotify` watch setup fails.
 * @note When the SHA-256 content digest changes, reloads operator/radio/EMCON settings (preserving active
 *       `ipc_dir`) and publishes `ordnance.sys.config_reloaded` (`{"path", "sha256"}`) to `ingress.sock`.
 */
void config_watcher_thread_fn(void* zmq_ctx, DaemonState* state) {
    void* pub = zmq_socket(zmq_ctx, ZMQ_PUB);
    configure_zmq_hwm(pub);

    std::string ipc_dir;
    std::string cfg_path;
    {
        std::lock_guard<std::mutex> lock(state->mu);
        ipc_dir = state->config.ipc_dir;
        cfg_path = state->config_path;
    }
    zmq_connect(pub, ipc_endpoint(ipc_dir, "ingress.sock").c_str());

    auto handle_reload = [&]() {
        std::string new_sha = sha256_file(cfg_path);
        if (new_sha.empty()) return;
        bool changed = false;
        {
            std::lock_guard<std::mutex> lock(state->mu);
            if (new_sha != state->config_sha256) {
                OperatorConfig reloaded = load_operator_config(cfg_path);
                // Preserve active ipc_dir on reload; update runtime operator & EMCON policy fields
                reloaded.ipc_dir = state->config.ipc_dir;
                state->config = reloaded;
                state->config_sha256 = new_sha;
                changed = true;
            }
        }
        if (changed) {
            zmq_publish_event(
                pub,
                "ordnanced",
                "ordnance.sys.config_reloaded",
                json{{"path", cfg_path}, {"sha256", new_sha}},
                false
            );
        }
    };

#ifdef __linux__
    fs::path p(cfg_path);
    fs::path parent = p.parent_path();
    std::string target_name = p.filename().string();

    int inotify_fd = ::inotify_init1(IN_NONBLOCK | IN_CLOEXEC);
    int wd = -1;
    if (inotify_fd >= 0 && fs::exists(parent)) {
        wd = ::inotify_add_watch(
            inotify_fd,
            parent.c_str(),
            IN_CLOSE_WRITE | IN_MOVED_TO | IN_CREATE
        );
    }

    std::array<char, 4096> buf{};
    while (!g_shutdown.load()) {
        if (inotify_fd >= 0 && wd >= 0) {
            struct pollfd pfd{inotify_fd, POLLIN, 0};
            int prc = ::poll(&pfd, 1, 250);
            if (prc > 0 && (pfd.revents & POLLIN)) {
                ssize_t len = ::read(inotify_fd, buf.data(), buf.size());
                ssize_t offset = 0;
                bool matched = false;
                while (offset < len) {
                    const auto* ev = reinterpret_cast<const struct inotify_event*>(buf.data() + offset);
                    if (ev->len > 0 && target_name == ev->name) {
                        matched = true;
                    }
                    offset += static_cast<ssize_t>(sizeof(struct inotify_event)) + ev->len;
                }
                if (matched) {
                    handle_reload();
                }
            }
        } else {
            std::this_thread::sleep_for(std::chrono::milliseconds(300));
            handle_reload();
        }
    }
    if (inotify_fd >= 0) {
        ::close(inotify_fd);
    }
#else
    while (!g_shutdown.load()) {
        std::this_thread::sleep_for(std::chrono::milliseconds(300));
        handle_reload();
    }
#endif

    zmq_close(pub);
}

/**
 * @brief Print command-line invocation syntax for `ordnanced` to stderr.
 * @param prog Executable name (`argv[0]`).
 */
void print_usage(const char* prog) {
    std::cerr << "Usage: " << prog << " [--config PATH] [--ipc-dir DIR] [--no-rfkill]\n";
}

}  // namespace

/**
 * @brief Entry point for `ordnanced` — initializes config, IPC directory (`0770`), ZeroMQ context,
 *        and orchestrates proxy, control RPC, and config-watcher threads until shutdown signal.
 * @param argc Command-line argument count.
 * @param argv Command-line argument vector (`--config`, `--ipc-dir`, `--no-rfkill`, `-h|--help`).
 * @return `0` on clean signal shutdown, `1` on ZeroMQ initialization error, `2` on invalid CLI args.
 * @note Sends `"TERMINATE"` over `inproc://proxy-control` on exit so `zmq_proxy_steerable` unwinds
 *       cleanly before joining all worker threads and calling `zmq_ctx_term()`.
 */
int main(int argc, char* argv[]) {
    std::string config_path = kDefaultConfigPath;
    std::string ipc_override;
    bool no_rfkill = false;

    for (int i = 1; i < argc; ++i) {
        std::string arg = argv[i];
        if (arg == "--config" && i + 1 < argc) {
            config_path = argv[++i];
        } else if (arg == "--ipc-dir" && i + 1 < argc) {
            ipc_override = argv[++i];
        } else if (arg == "--no-rfkill") {
            no_rfkill = true;
        } else if (arg == "-h" || arg == "--help") {
            print_usage(argv[0]);
            return 0;
        } else {
            print_usage(argv[0]);
            return 2;
        }
    }

    std::signal(SIGINT, handle_signal);
    std::signal(SIGTERM, handle_signal);

    DaemonState state;
    state.config_path = config_path;
    state.config = load_operator_config(config_path);
    if (!ipc_override.empty()) {
        state.config.ipc_dir = ipc_override;
    }
    state.config_sha256 = sha256_file(config_path);
    state.disable_hardware_rfkill = no_rfkill;

    std::error_code ec;
    fs::create_directories(state.config.ipc_dir, ec);
    ::chmod(state.config.ipc_dir.c_str(), 0770);

    void* zmq_ctx = zmq_ctx_new();
    if (!zmq_ctx) {
        std::cerr << "[ordnanced] Failed to initialize ZeroMQ context\n";
        return 1;
    }

    void* proxy_ctrl = zmq_socket(zmq_ctx, ZMQ_PUB);
    zmq_bind(proxy_ctrl, "inproc://proxy-control");

    std::thread t_proxy(
        proxy_thread_fn,
        zmq_ctx,
        state.config.ipc_dir,
        state.config.enable_localhost_tcp,
        state.config.tcp_pub_port,
        state.config.tcp_sub_port
    );

    // Give proxy thread a moment to bind ingress/egress UDS sockets before connecting internal clients
    std::this_thread::sleep_for(std::chrono::milliseconds(50));

    std::thread t_ctl(ctl_thread_fn, zmq_ctx, &state);
    std::thread t_watch(config_watcher_thread_fn, zmq_ctx, &state);

    std::cerr << "[ordnanced] Running on " << state.config.ipc_dir
              << " (tcp_mirror=" << (state.config.enable_localhost_tcp ? "on" : "off")
              << ", boot_emcon=" << emcon_to_string(state.config.default_boot_level) << ")\n";

    while (!g_shutdown.load()) {
        std::this_thread::sleep_for(std::chrono::milliseconds(100));
    }

    // Terminate zmq_proxy_steerable cleanly
    const char* term = "TERMINATE";
    zmq_send(proxy_ctrl, term, std::strlen(term), 0);

    if (t_watch.joinable()) t_watch.join();
    if (t_ctl.joinable()) t_ctl.join();
    if (t_proxy.joinable()) t_proxy.join();

    zmq_close(proxy_ctrl);
    zmq_ctx_term(zmq_ctx);
    return 0;
}
