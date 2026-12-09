//==========================================
// @author: John S. Durham
// @date: 2026-12-09
// @file: ordnance-ctl.cpp
// @description: Command-line client utility for interacting with the OrdnanceBus ZeroMQ UDS broker (ordnanced), managing EMCON state, streaming bus topics, publishing events, arming panic erasure, and invoking desktop theme switches.
// @andMore: Part of packages/ordnance-core (OrdnanceOS). Communicates over ipc:///run/ordnance/{ingress.sock,egress.sock,ctl.sock} using schema v1 2-frame multipart messages and HWM=1000. Offline-first, GPLv3.
//==========================================

#include "ordnance_common.hpp"

#include <csignal>
#include <iostream>
#include <string>
#include <sys/wait.h>
#include <thread>
#include <vector>

namespace {

using namespace ordnance;

/** @brief Async-signal-safe flag set by `SIGINT`/`SIGTERM` to exit `monitor` cleanly. */
volatile std::sig_atomic_t g_stop = 0;

/**
 * @brief Signal handler setting `g_stop` to interrupt blocking monitor loops.
 * @param sig POSIX signal number (unused).
 */
void on_sig(int) {
    g_stop = 1;
}

/**
 * @brief Print command-line usage summary and supported subcommands to stderr.
 * @param prog Executable name (`argv[0]`).
 */
void usage(const char* prog) {
    std::cerr
        << "Usage: " << prog << " [--ipc-dir DIR] <command> [args]\n\n"
        << "Commands:\n"
        << "  monitor [prefix] [--count N] [--timeout-ms MS]  Stream OrdnanceBus events\n"
        << "  emcon <normal|rx_only|silent> [--reason TEXT]   Set EMCON level via ctl.sock\n"
        << "  get-emcon                                       Query current EMCON state\n"
        << "  pub <topic> <json> [--src NAME]                 Publish 2-frame event to ingress.sock\n"
        << "  status                                          Query ordnanced daemon status\n"
        << "  panic-arm <on|off>                              Arm or disarm panic erasure latch\n"
        << "  theme <list|status|apply <theme-id>>            Manage proprietary low-glare desktop themes\n";
}

/**
 * @brief Send a single synchronous JSON-RPC request to `ordnanced` over `ctl.sock` (`ZMQ_REQ`).
 * @param ipc_dir Runtime UDS directory containing `ctl.sock`.
 * @param request JSON command object (must contain `"cmd"`).
 * @param out_reply Output parameter populated with the parsed JSON reply object on success.
 * @param timeout_ms Send and receive timeout in milliseconds (default `3000`).
 * @return `0` if RPC succeeded and `out_reply["ok"] == true`; `1` on transport, timeout, parse, or daemon error.
 * @note Configures `HWM=1000`, `ZMQ_LINGER=100ms`, and bounded `ZMQ_SNDTIMEO`/`ZMQ_RCVTIMEO` so CLI
 *       invocations never hang indefinitely if `ordnanced` is stopped.
 */
int send_ctl_rpc(const std::string& ipc_dir, const json& request, json& out_reply, int timeout_ms = 3000) {
    void* ctx = zmq_ctx_new();
    void* req = zmq_socket(ctx, ZMQ_REQ);
    configure_zmq_hwm(req);
    zmq_setsockopt(req, ZMQ_RCVTIMEO, &timeout_ms, sizeof(timeout_ms));
    zmq_setsockopt(req, ZMQ_SNDTIMEO, &timeout_ms, sizeof(timeout_ms));

    std::string ep = ipc_endpoint(ipc_dir, "ctl.sock");
    if (zmq_connect(req, ep.c_str()) != 0) {
        std::cerr << "error: cannot connect to " << ep << ": " << zmq_strerror(errno) << "\n";
        zmq_close(req);
        zmq_ctx_term(ctx);
        return 1;
    }

    std::string body = request.dump();
    if (zmq_send(req, body.data(), body.size(), 0) < 0) {
        std::cerr << "error: failed to send RPC: " << zmq_strerror(errno) << "\n";
        zmq_close(req);
        zmq_ctx_term(ctx);
        return 1;
    }

    zmq_msg_t msg;
    zmq_msg_init(&msg);
    if (zmq_msg_recv(&msg, req, 0) < 0) {
        std::cerr << "error: timed out waiting for ordnanced reply on " << ep << "\n";
        zmq_msg_close(&msg);
        zmq_close(req);
        zmq_ctx_term(ctx);
        return 1;
    }
    std::string reply_str(static_cast<const char*>(zmq_msg_data(&msg)), zmq_msg_size(&msg));
    zmq_msg_close(&msg);
    zmq_close(req);
    zmq_ctx_term(ctx);

    try {
        out_reply = json::parse(reply_str);
    } catch (const std::exception& ex) {
        std::cerr << "error: invalid JSON reply: " << ex.what() << "\n";
        return 1;
    }
    return out_reply.value("ok", false) ? 0 : 1;
}

/**
 * @brief Subcommand handler for `ordnance-ctl monitor` — streams 2-frame bus events from `egress.sock`.
 * @param ipc_dir Runtime UDS directory containing `egress.sock`.
 * @param args Optional `[prefix]`, `--count N`, and `--timeout-ms MS` arguments.
 * @return `0` on clean exit or reaching `--count`; `1` if socket connect fails or `--count` was not met before timeout/signal.
 * @note Outputs one `<topic> <json_envelope>` line per received multipart message and flushes stdout immediately.
 */
int cmd_monitor(const std::string& ipc_dir, const std::vector<std::string>& args) {
    std::string prefix;
    int max_count = 0;
    int timeout_ms = 0;

    for (size_t i = 0; i < args.size(); ++i) {
        if (args[i] == "--count" && i + 1 < args.size()) {
            max_count = std::stoi(args[++i]);
        } else if (args[i] == "--timeout-ms" && i + 1 < args.size()) {
            timeout_ms = std::stoi(args[++i]);
        } else if (prefix.empty() && args[i].rfind("--", 0) != 0) {
            prefix = args[i];
        }
    }

    std::signal(SIGINT, on_sig);
    std::signal(SIGTERM, on_sig);

    void* ctx = zmq_ctx_new();
    void* sub = zmq_socket(ctx, ZMQ_SUB);
    configure_zmq_hwm(sub);
    zmq_setsockopt(sub, ZMQ_SUBSCRIBE, prefix.data(), prefix.size());

    std::string ep = ipc_endpoint(ipc_dir, "egress.sock");
    if (zmq_connect(sub, ep.c_str()) != 0) {
        std::cerr << "error: cannot connect to " << ep << ": " << zmq_strerror(errno) << "\n";
        zmq_close(sub);
        zmq_ctx_term(ctx);
        return 1;
    }

    int received = 0;
    auto start_tp = std::chrono::steady_clock::now();
    zmq_pollitem_t items[] = {{sub, 0, ZMQ_POLLIN, 0}};

    while (!g_stop) {
        int rc = zmq_poll(items, 1, 100);
        if (rc > 0 && (items[0].revents & ZMQ_POLLIN)) {
            zmq_msg_t f_topic;
            zmq_msg_t f_body;
            zmq_msg_init(&f_topic);
            zmq_msg_init(&f_body);

            if (zmq_msg_recv(&f_topic, sub, 0) >= 0) {
                std::string topic(static_cast<const char*>(zmq_msg_data(&f_topic)), zmq_msg_size(&f_topic));
                int more = 0;
                size_t more_sz = sizeof(more);
                zmq_getsockopt(sub, ZMQ_RCVMORE, &more, &more_sz);
                std::string payload;
                if (more && zmq_msg_recv(&f_body, sub, 0) >= 0) {
                    payload.assign(static_cast<const char*>(zmq_msg_data(&f_body)), zmq_msg_size(&f_body));
                }
                std::cout << topic << " " << payload << std::endl;
                ++received;
            }
            zmq_msg_close(&f_topic);
            zmq_msg_close(&f_body);

            if (max_count > 0 && received >= max_count) {
                break;
            }
        }
        if (timeout_ms > 0) {
            auto elapsed = std::chrono::duration_cast<std::chrono::milliseconds>(
                               std::chrono::steady_clock::now() - start_tp
                           )
                               .count();
            if (elapsed >= timeout_ms) {
                break;
            }
        }
    }

    zmq_close(sub);
    zmq_ctx_term(ctx);
    return (max_count > 0 && received < max_count) ? 1 : 0;
}

/**
 * @brief Subcommand handler for `ordnance-ctl pub` — publishes a schema-v1 2-frame event to `ingress.sock`.
 * @param ipc_dir Runtime UDS directory containing `ingress.sock`.
 * @param args `<topic> <json> [--src NAME]`.
 * @return `0` on publish success, `1` on ZeroMQ connect/send failure, `2` on invalid arguments or malformed JSON.
 * @note Inserts a 150ms pre-send settle delay and 50ms post-send flush window to accommodate ZeroMQ's
 *       asynchronous XPUB/XSUB slow-joiner subscription handshake for short-lived CLI publishers.
 */
int cmd_pub(const std::string& ipc_dir, const std::vector<std::string>& args) {
    if (args.size() < 2) {
        std::cerr << "error: pub requires <topic> <json>\n";
        return 2;
    }
    std::string topic = args[0];
    std::string data_str = args[1];
    std::string src = "ordnance-ctl";
    for (size_t i = 2; i < args.size(); ++i) {
        if (args[i] == "--src" && i + 1 < args.size()) {
            src = args[++i];
        }
    }

    json data;
    try {
        data = json::parse(data_str);
    } catch (const std::exception& ex) {
        std::cerr << "error: invalid JSON data payload: " << ex.what() << "\n";
        return 2;
    }

    void* ctx = zmq_ctx_new();
    void* pub = zmq_socket(ctx, ZMQ_PUB);
    configure_zmq_hwm(pub);

    std::string ep = ipc_endpoint(ipc_dir, "ingress.sock");
    if (zmq_connect(pub, ep.c_str()) != 0) {
        std::cerr << "error: cannot connect to " << ep << ": " << zmq_strerror(errno) << "\n";
        zmq_close(pub);
        zmq_ctx_term(ctx);
        return 1;
    }

    // Brief settle window so ZMQ XPUB/XSUB subscription handshake completes before sending
    std::this_thread::sleep_for(std::chrono::milliseconds(150));
    bool ok = zmq_publish_event(pub, src, topic, data, false);
    std::this_thread::sleep_for(std::chrono::milliseconds(50));

    zmq_close(pub);
    zmq_ctx_term(ctx);
    if (!ok) {
        std::cerr << "error: publish failed: " << zmq_strerror(errno) << "\n";
        return 1;
    }
    return 0;
}

/**
 * @brief Subcommand handler for `ordnance-ctl theme` — delegates to `ordnance-theme` and announces changes on OrdnanceBus.
 * @param ipc_dir Runtime UDS directory checked for `ingress.sock` when broadcasting `ordnance.sys.theme_changed`.
 * @param args Arguments forwarded verbatim to `ordnance-theme` (`list`, `status`, `apply <theme-id> [...]`).
 * @return Exit code from `ordnance-theme`, `1` on fork/wait failure, or `2` if no subcommand is provided.
 * @note On a successful non-dry-run `apply <theme-id>`, publishes `ordnance.sys.theme_changed`
 *       (`{"theme_id": "<id>"}`) to `ingress.sock` if the broker socket exists.
 */
int cmd_theme(const std::string& ipc_dir, const std::vector<std::string>& args) {
    if (args.empty()) {
        std::cerr << "error: theme requires <list|status|apply <theme-id>>\n";
        return 2;
    }
    pid_t pid = ::fork();
    if (pid < 0) {
        std::cerr << "error: fork failed\n";
        return 1;
    }
    if (pid == 0) {
        std::vector<std::string> cmd_args;
        cmd_args.emplace_back("ordnance-theme");
        for (const auto& a : args) {
            cmd_args.push_back(a);
        }
        std::vector<char*> argv;
        argv.reserve(cmd_args.size() + 1);
        for (auto& s : cmd_args) {
            argv.push_back(s.data());
        }
        argv.push_back(nullptr);
        ::execvp(argv[0], argv.data());
        ::_exit(127);
    }
    int status = 0;
    if (::waitpid(pid, &status, 0) < 0) {
        return 1;
    }
    int rc = WIFEXITED(status) ? WEXITSTATUS(status) : 1;

    // Broadcast ordnance.sys.theme_changed on OrdnanceBus when a theme is applied cleanly
    if (rc == 0 && args[0] == "apply" && args.size() >= 2) {
        bool dry_run = false;
        for (const auto& a : args) {
            if (a == "--dry-run") dry_run = true;
        }
        if (!dry_run) {
            std::filesystem::path ingress = std::filesystem::path(ipc_dir) / "ingress.sock";
            if (std::filesystem::exists(ingress)) {
                void* ctx = zmq_ctx_new();
                void* pub = zmq_socket(ctx, ZMQ_PUB);
                configure_zmq_hwm(pub);
                if (zmq_connect(pub, ipc_endpoint(ipc_dir, "ingress.sock").c_str()) == 0) {
                    std::this_thread::sleep_for(std::chrono::milliseconds(100));
                    zmq_publish_event(
                        pub,
                        "ordnance-ctl",
                        "ordnance.sys.theme_changed",
                        json{{"theme_id", args[1]}},
                        false
                    );
                    std::this_thread::sleep_for(std::chrono::milliseconds(50));
                }
                zmq_close(pub);
                zmq_ctx_term(ctx);
            }
        }
    }
    return rc;
}

}  // namespace

/**
 * @brief Entry point for `ordnance-ctl` — parses global flags (`--ipc-dir`) and dispatches subcommands.
 * @param argc Command-line argument count.
 * @param argv Command-line argument vector.
 * @return `0` on success, `1` on runtime/RPC failure, `2` on usage/validation error.
 */
int main(int argc, char* argv[]) {
    std::string ipc_dir = kDefaultIpcDir;
    int idx = 1;
    while (idx < argc) {
        std::string a = argv[idx];
        if (a == "--ipc-dir" && idx + 1 < argc) {
            ipc_dir = argv[idx + 1];
            idx += 2;
        } else if (a == "-h" || a == "--help") {
            usage(argv[0]);
            return 0;
        } else {
            break;
        }
    }

    if (idx >= argc) {
        usage(argv[0]);
        return 2;
    }

    std::string cmd = argv[idx++];
    std::vector<std::string> rest;
    for (; idx < argc; ++idx) {
        rest.emplace_back(argv[idx]);
    }

    if (cmd == "monitor") {
        return cmd_monitor(ipc_dir, rest);
    }
    if (cmd == "pub") {
        return cmd_pub(ipc_dir, rest);
    }
    if (cmd == "status") {
        json reply;
        int rc = send_ctl_rpc(ipc_dir, json{{"cmd", "STATUS"}}, reply);
        std::cout << reply.dump(2) << "\n";
        return rc;
    }
    if (cmd == "get-emcon") {
        json reply;
        int rc = send_ctl_rpc(ipc_dir, json{{"cmd", "GET_EMCON"}}, reply);
        std::cout << reply.dump(2) << "\n";
        return rc;
    }
    if (cmd == "emcon") {
        if (rest.empty()) {
            std::cerr << "error: emcon requires <normal|rx_only|silent>\n";
            return 2;
        }
        auto lvl = parse_emcon_level(rest[0]);
        if (!lvl) {
            std::cerr << "error: invalid EMCON level '" << rest[0] << "'\n";
            return 2;
        }
        std::string reason = "ordnance-ctl";
        for (size_t i = 1; i < rest.size(); ++i) {
            if (rest[i] == "--reason" && i + 1 < rest.size()) {
                reason = rest[++i];
            }
        }
        json reply;
        int rc = send_ctl_rpc(
            ipc_dir,
            json{{"cmd", "SET_EMCON"}, {"level", emcon_to_string(*lvl)}, {"reason", reason}},
            reply
        );
        std::cout << reply.dump(2) << "\n";
        return rc;
    }
    if (cmd == "panic-arm") {
        if (rest.empty() || (rest[0] != "on" && rest[0] != "off")) {
            std::cerr << "error: panic-arm requires <on|off>\n";
            return 2;
        }
        json reply;
        int rc = send_ctl_rpc(ipc_dir, json{{"cmd", "PANIC_ARM"}, {"armed", rest[0] == "on"}}, reply);
        std::cout << reply.dump(2) << "\n";
        return rc;
    }
    if (cmd == "theme") {
        return cmd_theme(ipc_dir, rest);
    }

    usage(argv[0]);
    return 2;
}
