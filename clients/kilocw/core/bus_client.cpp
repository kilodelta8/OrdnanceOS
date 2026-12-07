#include "bus_client.hpp"

#include <algorithm>
#include <chrono>
#include <filesystem>
#include <fstream>
#include <string_view>

#ifdef ENABLE_ORDNANCE_BUS
#include <nlohmann/json.hpp>
#include <zmq.h>
#endif

namespace kilocw {

namespace {

#ifdef ENABLE_ORDNANCE_BUS
constexpr int kBusHwm = 1000;

int64_t now_epoch_sec() {
    using namespace std::chrono;
    return duration_cast<seconds>(system_clock::now().time_since_epoch()).count();
}
#endif

std::string trim_ws(std::string_view sv) {
    size_t s = 0;
    while (s < sv.size() && std::isspace(static_cast<unsigned char>(sv[s]))) ++s;
    size_t e = sv.size();
    while (e > s && std::isspace(static_cast<unsigned char>(sv[e - 1]))) --e;
    return std::string(sv.substr(s, e - s));
}

std::string unquote(std::string v) {
    v = trim_ws(v);
    if (v.size() >= 2 && v.front() == '"' && v.back() == '"') {
        return v.substr(1, v.size() - 2);
    }
    return v;
}

}  // namespace

OrdnanceBusClient::OrdnanceBusClient(std::string operator_toml_path, std::string ipc_dir_override)
    : operator_toml_path_(std::move(operator_toml_path)),
      ipc_dir_override_(std::move(ipc_dir_override)) {}

OrdnanceBusClient::~OrdnanceBusClient() {
    stop();
}

void OrdnanceBusClient::loadOperatorToml() {
    std::ifstream in(operator_toml_path_);
    if (!in.is_open()) {
        if (!ipc_dir_override_.empty()) {
            defaults_.ipc_dir = ipc_dir_override_;
        }
        return;
    }

    std::string section;
    std::string line;
    while (std::getline(in, line)) {
        auto hash = line.find('#');
        if (hash != std::string::npos) {
            line = line.substr(0, hash);
        }
        std::string cleaned = trim_ws(line);
        if (cleaned.empty()) continue;
        if (cleaned.front() == '[' && cleaned.back() == ']') {
            section = trim_ws(cleaned.substr(1, cleaned.size() - 2));
            continue;
        }
        auto eq = cleaned.find('=');
        if (eq == std::string::npos) continue;
        std::string key = trim_ws(cleaned.substr(0, eq));
        std::string val = trim_ws(cleaned.substr(eq + 1));

        if (section == "operator") {
            if (key == "callsign") defaults_.callsign = unquote(val);
            else if (key == "grid_square") defaults_.grid_square = unquote(val);
        } else if (section == "radio") {
            try {
                if (key == "default_sidetone_hz") defaults_.default_sidetone_hz = std::stoi(val);
                else if (key == "default_cw_wpm") defaults_.default_cw_wpm = std::stoi(val);
            } catch (...) {
            }
        } else if (section == "bus") {
            if (key == "ipc_dir") defaults_.ipc_dir = unquote(val);
        }
    }

    if (!ipc_dir_override_.empty()) {
        defaults_.ipc_dir = ipc_dir_override_;
    }
}

void OrdnanceBusClient::applyEmconState(const std::string& level) {
    std::string up = level;
    std::transform(up.begin(), up.end(), up.begin(), [](unsigned char c) {
        return static_cast<char>(std::toupper(c));
    });
    const bool locked = (up == "RX_ONLY" || up == "SILENT" || up == "RECEIVE_ONLY" || up == "BLACKOUT");
    const bool muted = (up == "SILENT" || up == "BLACKOUT");
    tx_locked_.store(locked, std::memory_order_release);
    audio_muted_.store(muted, std::memory_order_release);
}

void OrdnanceBusClient::syncInitialEmcon() {
    namespace fs = std::filesystem;
    fs::path state_path = fs::path(defaults_.ipc_dir) / "emcon.state";

#ifdef ENABLE_ORDNANCE_BUS
    // 1. Prefer atomic /run/ordnance/emcon.state for instant startup lock check
    if (std::ifstream in(state_path); in.is_open()) {
        try {
            nlohmann::json st = nlohmann::json::parse(in);
            applyEmconState(st.value("level", "NORMAL"));
            return;
        } catch (...) {
            // Fall through to synchronous GET_EMCON RPC
        }
    }

    // 2. Fallback: synchronous GET_EMCON RPC via ctl.sock
    if (!zmq_ctx_) return;
    void* req = zmq_socket(zmq_ctx_, ZMQ_REQ);
    if (!req) return;
    int hwm = kBusHwm;
    int timeout_ms = 1000;
    int linger = 50;
    zmq_setsockopt(req, ZMQ_SNDHWM, &hwm, sizeof(hwm));
    zmq_setsockopt(req, ZMQ_RCVHWM, &hwm, sizeof(hwm));
    zmq_setsockopt(req, ZMQ_RCVTIMEO, &timeout_ms, sizeof(timeout_ms));
    zmq_setsockopt(req, ZMQ_SNDTIMEO, &timeout_ms, sizeof(timeout_ms));
    zmq_setsockopt(req, ZMQ_LINGER, &linger, sizeof(linger));

    std::string ctl_ep = "ipc://" + (fs::path(defaults_.ipc_dir) / "ctl.sock").string();
    if (zmq_connect(req, ctl_ep.c_str()) == 0) {
        std::string payload = R"({"cmd":"GET_EMCON"})";
        if (zmq_send(req, payload.data(), payload.size(), 0) >= 0) {
            zmq_msg_t msg;
            zmq_msg_init(&msg);
            if (zmq_msg_recv(&msg, req, 0) >= 0) {
                std::string raw(static_cast<const char*>(zmq_msg_data(&msg)), zmq_msg_size(&msg));
                try {
                    nlohmann::json reply = nlohmann::json::parse(raw);
                    applyEmconState(reply.value("level", "NORMAL"));
                } catch (...) {
                }
            }
            zmq_msg_close(&msg);
        }
    }
    zmq_close(req);
#else
    (void)state_path;
#endif
}

bool OrdnanceBusClient::start() {
    loadOperatorToml();
#ifdef ENABLE_ORDNANCE_BUS
    if (running_.exchange(true)) {
        return true;
    }
    zmq_ctx_ = zmq_ctx_new();
    if (!zmq_ctx_) {
        running_.store(false);
        return false;
    }

    syncInitialEmcon();

    pub_sock_ = zmq_socket(zmq_ctx_, ZMQ_PUB);
    if (!pub_sock_) {
        stop();
        return false;
    }
    int hwm = kBusHwm;
    int linger = 50;
    zmq_setsockopt(pub_sock_, ZMQ_SNDHWM, &hwm, sizeof(hwm));
    zmq_setsockopt(pub_sock_, ZMQ_RCVHWM, &hwm, sizeof(hwm));
    zmq_setsockopt(pub_sock_, ZMQ_LINGER, &linger, sizeof(linger));

    std::string ingress_ep = "ipc://" + (std::filesystem::path(defaults_.ipc_dir) / "ingress.sock").string();
    zmq_connect(pub_sock_, ingress_ep.c_str());

    sub_thread_ = std::thread(&OrdnanceBusClient::subscriberLoop, this);
    return true;
#else
    return true;
#endif
}

void OrdnanceBusClient::stop() {
#ifdef ENABLE_ORDNANCE_BUS
    if (!running_.exchange(false)) {
        return;
    }
    if (sub_thread_.joinable()) {
        sub_thread_.join();
    }
    if (pub_sock_) {
        zmq_close(pub_sock_);
        pub_sock_ = nullptr;
    }
    if (zmq_ctx_) {
        zmq_ctx_term(zmq_ctx_);
        zmq_ctx_ = nullptr;
    }
#endif
}

bool OrdnanceBusClient::publishDecodedCW(const DecodedCWEvent& ev) noexcept {
#ifdef ENABLE_ORDNANCE_BUS
    if (!running_.load(std::memory_order_acquire) || !pub_sock_) {
        return false;
    }
    try {
        const std::string topic = "ordnance.rf.decoded";
        nlohmann::json envelope{
            {"v", 1},
            {"ts", now_epoch_sec()},
            {"src", "kilocw"},
            {"topic", topic},
            {"data", {
                {"mode", ev.mode},
                {"freq_hz", ev.freq_hz},
                {"wpm", ev.wpm},
                {"callsign", ev.callsign.empty() ? defaults_.callsign : ev.callsign},
                {"grid", ev.grid.empty() ? defaults_.grid_square : ev.grid},
                {"text", ev.text},
                {"snr_db", ev.snr_db},
            }},
        };
        std::string payload = envelope.dump();
        if (zmq_send(pub_sock_, topic.data(), topic.size(), ZMQ_SNDMORE | ZMQ_DONTWAIT) < 0) {
            return false;
        }
        return zmq_send(pub_sock_, payload.data(), payload.size(), ZMQ_DONTWAIT) >= 0;
    } catch (...) {
        return false;
    }
#else
    (void)ev;
    return false;
#endif
}

void OrdnanceBusClient::subscriberLoop() {
#ifdef ENABLE_ORDNANCE_BUS
    void* sub = zmq_socket(zmq_ctx_, ZMQ_SUB);
    if (!sub) return;
    int hwm = kBusHwm;
    int linger = 50;
    zmq_setsockopt(sub, ZMQ_SNDHWM, &hwm, sizeof(hwm));
    zmq_setsockopt(sub, ZMQ_RCVHWM, &hwm, sizeof(hwm));
    zmq_setsockopt(sub, ZMQ_LINGER, &linger, sizeof(linger));

    const std::string emcon_topic = "ordnance.sys.emcon";
    zmq_setsockopt(sub, ZMQ_SUBSCRIBE, emcon_topic.data(), emcon_topic.size());

    std::string egress_ep = "ipc://" + (std::filesystem::path(defaults_.ipc_dir) / "egress.sock").string();
    zmq_connect(sub, egress_ep.c_str());

    zmq_pollitem_t items[] = {{sub, 0, ZMQ_POLLIN, 0}};
    while (running_.load(std::memory_order_acquire)) {
        int rc = zmq_poll(items, 1, 150);
        if (rc <= 0 || !(items[0].revents & ZMQ_POLLIN)) {
            continue;
        }

        zmq_msg_t f_topic;
        zmq_msg_t f_body;
        zmq_msg_init(&f_topic);
        zmq_msg_init(&f_body);

        if (zmq_msg_recv(&f_topic, sub, 0) >= 0) {
            int more = 0;
            size_t more_sz = sizeof(more);
            zmq_getsockopt(sub, ZMQ_RCVMORE, &more, &more_sz);
            if (more && zmq_msg_recv(&f_body, sub, 0) >= 0) {
                std::string raw(static_cast<const char*>(zmq_msg_data(&f_body)), zmq_msg_size(&f_body));
                try {
                    nlohmann::json env = nlohmann::json::parse(raw);
                    if (env.contains("data") && env["data"].is_object()) {
                        applyEmconState(env["data"].value("level", "NORMAL"));
                    }
                } catch (...) {
                }
            }
        }
        zmq_msg_close(&f_topic);
        zmq_msg_close(&f_body);
    }

    zmq_close(sub);
#endif
}

}  // namespace kilocw
