#pragma once

#include <algorithm>
#include <array>
#include <cerrno>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <fcntl.h>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <nlohmann/json.hpp>
#include <optional>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <sys/stat.h>
#include <unistd.h>
#include <zmq.h>

namespace ordnance {

using json = nlohmann::json;

inline constexpr int kSchemaVersion = 1;
inline constexpr int kDefaultHwm = 1000;
inline constexpr const char* kDefaultConfigPath = "/etc/ordnance/operator.toml";
inline constexpr const char* kDefaultIpcDir = "/run/ordnance";

enum class EmconLevel {
    NORMAL,
    RX_ONLY,
    SILENT,
};

inline std::string emcon_to_string(EmconLevel level) {
    switch (level) {
        case EmconLevel::NORMAL:
            return "NORMAL";
        case EmconLevel::RX_ONLY:
            return "RX_ONLY";
        case EmconLevel::SILENT:
            return "SILENT";
    }
    return "NORMAL";
}

inline std::optional<EmconLevel> parse_emcon_level(std::string raw) {
    std::transform(raw.begin(), raw.end(), raw.begin(), [](unsigned char c) {
        return static_cast<char>(std::toupper(c));
    });
    std::replace(raw.begin(), raw.end(), '-', '_');
    if (raw == "NORMAL") {
        return EmconLevel::NORMAL;
    }
    if (raw == "RX_ONLY" || raw == "RECEIVE_ONLY") {
        return EmconLevel::RX_ONLY;
    }
    if (raw == "SILENT" || raw == "BLACKOUT") {
        return EmconLevel::SILENT;
    }
    return std::nullopt;
}

inline int64_t unix_timestamp_sec() {
    using namespace std::chrono;
    return duration_cast<seconds>(system_clock::now().time_since_epoch()).count();
}

struct OperatorConfig {
    std::string callsign = "KD8UFZ";
    std::string grid_square = "EM79";
    std::string tak_uid = "ORDNANCE-KD8UFZ-01";
    std::string unit_name = "BASE-1";

    int default_sidetone_hz = 500;
    int default_cw_wpm = 18;

    std::string ipc_dir = kDefaultIpcDir;
    bool enable_localhost_tcp = false;
    int tcp_pub_port = 5556;
    int tcp_sub_port = 5557;

    EmconLevel default_boot_level = EmconLevel::NORMAL;
    bool enforce_rfkill = true;
};

inline std::string trim_ws(std::string_view sv) {
    size_t start = 0;
    while (start < sv.size() && std::isspace(static_cast<unsigned char>(sv[start]))) {
        ++start;
    }
    size_t end = sv.size();
    while (end > start && std::isspace(static_cast<unsigned char>(sv[end - 1]))) {
        --end;
    }
    return std::string(sv.substr(start, end - start));
}

inline std::string strip_toml_comment(std::string_view line) {
    bool in_quotes = false;
    bool escaped = false;
    for (size_t i = 0; i < line.size(); ++i) {
        char c = line[i];
        if (escaped) {
            escaped = false;
            continue;
        }
        if (c == '\\' && in_quotes) {
            escaped = true;
            continue;
        }
        if (c == '"') {
            in_quotes = !in_quotes;
        } else if (c == '#' && !in_quotes) {
            return std::string(line.substr(0, i));
        }
    }
    return std::string(line);
}

inline std::string unquote_toml_string(std::string val) {
    val = trim_ws(val);
    if (val.size() >= 2 && val.front() == '"' && val.back() == '"') {
        return val.substr(1, val.size() - 2);
    }
    return val;
}

inline OperatorConfig load_operator_config(const std::string& path) {
    OperatorConfig cfg;
    std::ifstream in(path);
    if (!in.is_open()) {
        return cfg;
    }

    std::string section;
    std::string line;
    while (std::getline(in, line)) {
        std::string cleaned = trim_ws(strip_toml_comment(line));
        if (cleaned.empty()) {
            continue;
        }
        if (cleaned.front() == '[' && cleaned.back() == ']') {
            section = trim_ws(cleaned.substr(1, cleaned.size() - 2));
            continue;
        }
        auto eq = cleaned.find('=');
        if (eq == std::string::npos) {
            continue;
        }
        std::string key = trim_ws(cleaned.substr(0, eq));
        std::string val = trim_ws(cleaned.substr(eq + 1));

        auto parse_int = [](const std::string& s, int fallback) {
            try {
                return std::stoi(s);
            } catch (...) {
                return fallback;
            }
        };
        auto parse_bool = [](const std::string& s, bool fallback) {
            if (s == "true") return true;
            if (s == "false") return false;
            return fallback;
        };

        if (section == "operator") {
            if (key == "callsign") cfg.callsign = unquote_toml_string(val);
            else if (key == "grid_square") cfg.grid_square = unquote_toml_string(val);
            else if (key == "tak_uid") cfg.tak_uid = unquote_toml_string(val);
            else if (key == "unit_name") cfg.unit_name = unquote_toml_string(val);
        } else if (section == "radio") {
            if (key == "default_sidetone_hz") cfg.default_sidetone_hz = parse_int(val, cfg.default_sidetone_hz);
            else if (key == "default_cw_wpm") cfg.default_cw_wpm = parse_int(val, cfg.default_cw_wpm);
        } else if (section == "bus") {
            if (key == "ipc_dir") cfg.ipc_dir = unquote_toml_string(val);
            else if (key == "enable_localhost_tcp") cfg.enable_localhost_tcp = parse_bool(val, cfg.enable_localhost_tcp);
            else if (key == "tcp_pub_port") cfg.tcp_pub_port = parse_int(val, cfg.tcp_pub_port);
            else if (key == "tcp_sub_port") cfg.tcp_sub_port = parse_int(val, cfg.tcp_sub_port);
        } else if (section == "emcon") {
            if (key == "default_boot_level") {
                if (auto parsed = parse_emcon_level(unquote_toml_string(val))) {
                    cfg.default_boot_level = *parsed;
                }
            } else if (key == "enforce_rfkill") {
                cfg.enforce_rfkill = parse_bool(val, cfg.enforce_rfkill);
            }
        }
    }
    return cfg;
}

// Pure C++20 FIPS 180-4 SHA-256 (zero external OpenSSL link dependency)
class Sha256 {
public:
    Sha256() { reset(); }

    void reset() {
        state_ = {0x6a09e667u, 0xbb67ae85u, 0x3c6ef372u, 0xa54ff53au,
                  0x510e527fu, 0x9b05688cu, 0x1f83d9abu, 0x5be0cd19u};
        bit_len_ = 0;
        buf_len_ = 0;
    }

    void update(const uint8_t* data, size_t len) {
        for (size_t i = 0; i < len; ++i) {
            buf_[buf_len_++] = data[i];
            if (buf_len_ == 64) {
                transform(buf_.data());
                bit_len_ += 512;
                buf_len_ = 0;
            }
        }
    }

    std::string final_hex() {
        uint64_t total_bits = bit_len_ + static_cast<uint64_t>(buf_len_) * 8u;
        buf_[buf_len_++] = 0x80u;
        if (buf_len_ > 56) {
            while (buf_len_ < 64) buf_[buf_len_++] = 0x00u;
            transform(buf_.data());
            buf_len_ = 0;
        }
        while (buf_len_ < 56) buf_[buf_len_++] = 0x00u;
        for (int i = 7; i >= 0; --i) {
            buf_[buf_len_++] = static_cast<uint8_t>((total_bits >> (i * 8)) & 0xffu);
        }
        transform(buf_.data());

        std::ostringstream oss;
        oss << std::hex << std::setfill('0');
        for (uint32_t word : state_) {
            oss << std::setw(8) << word;
        }
        return oss.str();
    }

private:
    static constexpr std::array<uint32_t, 64> kK = {
        0x428a2f98u, 0x71374491u, 0xb5c0fbcfu, 0xe9b5dba5u, 0x3956c25bu, 0x59f111f1u, 0x923f82a4u, 0xab1c5ed5u,
        0xd807aa98u, 0x12835b01u, 0x243185beu, 0x550c7dc3u, 0x72be5d74u, 0x80deb1feu, 0x9bdc06a7u, 0xc19bf174u,
        0xe49b69c1u, 0xefbe4786u, 0x0fc19dc6u, 0x240ca1ccu, 0x2de92c6fu, 0x4a7484aau, 0x5cb0a9dcu, 0x76f988dau,
        0x983e5152u, 0xa831c66du, 0xb00327c8u, 0xbf597fc7u, 0xc6e00bf3u, 0xd5a79147u, 0x06ca6351u, 0x14292967u,
        0x27b70a85u, 0x2e1b2138u, 0x4d2c6dfcu, 0x53380d13u, 0x650a7354u, 0x766a0abbu, 0x81c2c92eu, 0x92722c85u,
        0xa2bfe8a1u, 0xa81a664bu, 0xc24b8b70u, 0xc76c51a3u, 0xd192e819u, 0xd6990624u, 0xf40e3585u, 0x106aa070u,
        0x19a4c116u, 0x1e376c08u, 0x2748774cu, 0x34b0bcb5u, 0x391c0cb3u, 0x4ed8aa4au, 0x5b9cca4fu, 0x682e6ff3u,
        0x748f82eeu, 0x78a5636fu, 0x84c87814u, 0x8cc70208u, 0x90befffau, 0xa4506cebu, 0xbef9a3f7u, 0xc67178f2u};

    static inline uint32_t rotr(uint32_t x, uint32_t n) { return (x >> n) | (x << (32u - n)); }

    void transform(const uint8_t block[64]) {
        uint32_t w[64];
        for (int i = 0; i < 16; ++i) {
            w[i] = (static_cast<uint32_t>(block[i * 4]) << 24) |
                   (static_cast<uint32_t>(block[i * 4 + 1]) << 16) |
                   (static_cast<uint32_t>(block[i * 4 + 2]) << 8) |
                   static_cast<uint32_t>(block[i * 4 + 3]);
        }
        for (int i = 16; i < 64; ++i) {
            uint32_t s0 = rotr(w[i - 15], 7) ^ rotr(w[i - 15], 18) ^ (w[i - 15] >> 3);
            uint32_t s1 = rotr(w[i - 2], 17) ^ rotr(w[i - 2], 19) ^ (w[i - 2] >> 10);
            w[i] = w[i - 16] + s0 + w[i - 7] + s1;
        }
        uint32_t a = state_[0], b = state_[1], c = state_[2], d = state_[3];
        uint32_t e = state_[4], f = state_[5], g = state_[6], h = state_[7];
        for (int i = 0; i < 64; ++i) {
            uint32_t S1 = rotr(e, 6) ^ rotr(e, 11) ^ rotr(e, 25);
            uint32_t ch = (e & f) ^ ((~e) & g);
            uint32_t t1 = h + S1 + ch + kK[static_cast<size_t>(i)] + w[i];
            uint32_t S0 = rotr(a, 2) ^ rotr(a, 13) ^ rotr(a, 22);
            uint32_t maj = (a & b) ^ (a & c) ^ (b & c);
            uint32_t t2 = S0 + maj;
            h = g; g = f; f = e; e = d + t1;
            d = c; c = b; b = a; a = t1 + t2;
        }
        state_[0] += a; state_[1] += b; state_[2] += c; state_[3] += d;
        state_[4] += e; state_[5] += f; state_[6] += g; state_[7] += h;
    }

    std::array<uint32_t, 8> state_{};
    std::array<uint8_t, 64> buf_{};
    uint64_t bit_len_ = 0;
    size_t buf_len_ = 0;
};

inline std::string sha256_file(const std::string& path) {
    std::ifstream in(path, std::ios::binary);
    if (!in.is_open()) {
        return "";
    }
    Sha256 hasher;
    std::array<uint8_t, 8192> chunk{};
    while (in.good()) {
        in.read(reinterpret_cast<char*>(chunk.data()), static_cast<std::streamsize>(chunk.size()));
        std::streamsize got = in.gcount();
        if (got > 0) {
            hasher.update(chunk.data(), static_cast<size_t>(got));
        }
    }
    return hasher.final_hex();
}

inline bool write_file_atomic(const std::filesystem::path& target, const std::string& content, mode_t mode = 0644) {
    namespace fs = std::filesystem;
    std::error_code ec;
    fs::create_directories(target.parent_path(), ec);

    fs::path tmp = target;
    tmp += ".tmp." + std::to_string(getpid());

    int fd = ::open(tmp.c_str(), O_WRONLY | O_CREAT | O_TRUNC, mode);
    if (fd < 0) {
        return false;
    }

    size_t total = 0;
    while (total < content.size()) {
        ssize_t written = ::write(fd, content.data() + total, content.size() - total);
        if (written < 0) {
            if (errno == EINTR) continue;
            ::close(fd);
            ::unlink(tmp.c_str());
            return false;
        }
        total += static_cast<size_t>(written);
    }

    if (::fsync(fd) != 0) {
        ::close(fd);
        ::unlink(tmp.c_str());
        return false;
    }
    if (::close(fd) != 0) {
        ::unlink(tmp.c_str());
        return false;
    }
    ::chmod(tmp.c_str(), mode);
    if (::rename(tmp.c_str(), target.c_str()) != 0) {
        ::unlink(tmp.c_str());
        return false;
    }

    int dir_fd = ::open(target.parent_path().c_str(), O_RDONLY);
    if (dir_fd >= 0) {
        ::fsync(dir_fd);
        ::close(dir_fd);
    }
    return true;
}

inline void configure_zmq_hwm(void* sock, int hwm = kDefaultHwm) {
    zmq_setsockopt(sock, ZMQ_SNDHWM, &hwm, sizeof(hwm));
    zmq_setsockopt(sock, ZMQ_RCVHWM, &hwm, sizeof(hwm));
    int linger = 100;
    zmq_setsockopt(sock, ZMQ_LINGER, &linger, sizeof(linger));
}

inline json make_envelope(const std::string& src, const std::string& topic, const json& data) {
    return json{
        {"v", kSchemaVersion},
        {"ts", unix_timestamp_sec()},
        {"src", src},
        {"topic", topic},
        {"data", data},
    };
}

inline bool zmq_publish_event(void* pub_sock, const std::string& src, const std::string& topic, const json& data, bool dontwait = false) {
    std::string payload = make_envelope(src, topic, data).dump();
    int flags_first = ZMQ_SNDMORE | (dontwait ? ZMQ_DONTWAIT : 0);
    int flags_last = dontwait ? ZMQ_DONTWAIT : 0;
    if (zmq_send(pub_sock, topic.data(), topic.size(), flags_first) < 0) {
        return false;
    }
    if (zmq_send(pub_sock, payload.data(), payload.size(), flags_last) < 0) {
        return false;
    }
    return true;
}

inline std::string ipc_endpoint(const std::string& ipc_dir, const std::string& sock_name) {
    std::filesystem::path p = std::filesystem::path(ipc_dir) / sock_name;
    return "ipc://" + p.string();
}

}  // namespace ordnance
