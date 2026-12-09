//==========================================
// @author: John S. Durham
// @date: 2026-12-09
// @file: ordnance_common.hpp
// @description: Shared header-only utilities for OrdnanceBus C++20 components (ordnanced and ordnance-ctl), providing EMCON posture types, operator.toml parsing, FIPS 180-4 SHA-256 hashing, atomic file persistence, and ZeroMQ 2-frame envelope helpers.
// @andMore: Part of packages/ordnance-core (OrdnanceOS). Enforces ZeroMQ HWM=1000, LINGER=100ms, schema v1 JSON envelopes over UDS (ingress.sock, egress.sock, ctl.sock), zero OpenSSL link dependency, offline-first operation, and GPLv3 licensing.
//==========================================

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

/**
 * @namespace ordnance
 * @brief Core types, configuration parsers, cryptographic hashing, atomic I/O,
 *        and ZeroMQ IPC framing primitives shared across the OrdnanceBus daemon
 *        and control utilities.
 */
namespace ordnance {

/** @brief Convenience alias for nlohmann JSON objects used in IPC envelopes and RPCs. */
using json = nlohmann::json;

/** @brief Wire schema version stamped into every OrdnanceBus JSON envelope (`"v"`). */
inline constexpr int kSchemaVersion = 1;

/** @brief Default ZeroMQ send/receive High-Water Mark (messages) to prevent OOM under burst load. */
inline constexpr int kDefaultHwm = 1000;

/** @brief Default filesystem path to the shared, non-secret operator configuration TOML. */
inline constexpr const char* kDefaultConfigPath = "/etc/ordnance/operator.toml";

/** @brief Default runtime directory hosting OrdnanceBus UDS sockets and `emcon.state`. */
inline constexpr const char* kDefaultIpcDir = "/run/ordnance";

/**
 * @enum EmconLevel
 * @brief Emissions Control (EMCON) operational posture governing RF TX, kernel rfkill,
 *        audio output, and red-light night vision state.
 * @note State transitions:
 *       - `NORMAL`: TX permitted, rfkill unblocked, audio unmuted, red-light off.
 *       - `RX_ONLY`: TX locked (`tx_lock=true`), rfkill enforced if configured, RX/GPS permitted.
 *       - `SILENT`: Full radio and signature blackout (`tx_lock=true`, rfkill blocked, audio muted, red-light on).
 */
enum class EmconLevel {
    NORMAL,  /**< Standard RF transmit and receive operations permitted. */
    RX_ONLY, /**< Receive-only posture; RF transmission locked and rfkill enforced. */
    SILENT,  /**< Full emissions blackout; rfkill blocked, audio muted, red-light night vision enabled. */
};

/**
 * @brief Convert an `EmconLevel` enumerator to its canonical uppercase wire string.
 * @param level Target EMCON posture enum value.
 * @return Canonical string representation (`"NORMAL"`, `"RX_ONLY"`, or `"SILENT"`).
 * @note Defaults defensively to `"NORMAL"` if an out-of-range cast value is supplied.
 */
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

/**
 * @brief Parse a user- or RPC-supplied EMCON posture string into an `EmconLevel`.
 * @param raw Input string (case-insensitive; hyphens are normalized to underscores).
 * @return Matching `EmconLevel`, or `std::nullopt` if unrecognized.
 * @note Accepts legacy/tactical aliases: `"RECEIVE_ONLY"` / `"receive-only"` -> `RX_ONLY`,
 *       and `"BLACKOUT"` / `"blackout"` -> `SILENT`.
 */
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

/**
 * @brief Return the current wall-clock UTC Unix timestamp in whole seconds.
 * @return Seconds since 1970-01-01T00:00:00Z as a signed 64-bit integer.
 */
inline int64_t unix_timestamp_sec() {
    using namespace std::chrono;
    return duration_cast<seconds>(system_clock::now().time_since_epoch()).count();
}

/**
 * @struct OperatorConfig
 * @brief In-memory representation of `/etc/ordnance/operator.toml`.
 * @note Holds non-secret station identity, CW defaults, ZeroMQ IPC/TCP bus routing,
 *       and EMCON boot/rfkill enforcement policy.
 * @warning Private keys, PSKs, and passphrases MUST NEVER be stored in `operator.toml`;
 *          secrets belong under `/etc/ordnance/keys/` (`0600 root:ordnanced`).
 */
struct OperatorConfig {
    std::string callsign = "KD8UFZ";                /**< Amateur/tactical station callsign. */
    std::string grid_square = "EM79";               /**< Maidenhead grid locator (4- or 6-char). */
    std::string tak_uid = "ORDNANCE-KD8UFZ-01";     /**< Cursor-on-Target (CoT) / OpenTAKServer UID. */
    std::string unit_name = "BASE-1";               /**< Human-readable tactical unit callout. */

    int default_sidetone_hz = 500;                  /**< Default CW sidetone pitch in Hertz. */
    int default_cw_wpm = 18;                        /**< Default CW sending speed in WPM. */

    std::string ipc_dir = kDefaultIpcDir;           /**< Runtime UDS socket directory (default `/run/ordnance`). */
    bool enable_localhost_tcp = false;              /**< Optional localhost-only TCP XSUB/XPUB mirror toggle. */
    int tcp_pub_port = 5556;                        /**< Localhost TCP XSUB ingress port when TCP mirror is enabled. */
    int tcp_sub_port = 5557;                        /**< Localhost TCP XPUB egress port when TCP mirror is enabled. */

    EmconLevel default_boot_level = EmconLevel::NORMAL; /**< EMCON posture applied by `ordnanced` on startup. */
    bool enforce_rfkill = true;                     /**< Whether `ordnanced` invokes `rfkill` on EMCON lock transitions. */
};

/**
 * @brief Strip leading and trailing ASCII whitespace characters from a string view.
 * @param sv Input view to trim.
 * @return Newly allocated trimmed `std::string`.
 */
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

/**
 * @brief Strip an unquoted `#` TOML trailing comment from a single configuration line.
 * @param line Raw line read from a TOML file.
 * @return Line content preceding the first unquoted `#`, preserving `#` inside `"..."` literals.
 * @note Handles backslash-escaped quotes (`\"`) inside double-quoted values.
 */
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

/**
 * @brief Remove surrounding double quotes from a trimmed TOML string scalar value.
 * @param val Raw TOML value token.
 * @return Unquoted string content if enclosed in `"..."`, otherwise the trimmed input.
 */
inline std::string unquote_toml_string(std::string val) {
    val = trim_ws(val);
    if (val.size() >= 2 && val.front() == '"' && val.back() == '"') {
        return val.substr(1, val.size() - 2);
    }
    return val;
}

/**
 * @brief Parse `/etc/ordnance/operator.toml` (or an alternate path) into an `OperatorConfig`.
 * @param path Filesystem path to the TOML configuration file.
 * @return Populated `OperatorConfig`; missing files or malformed keys gracefully retain defaults.
 * @note Intentionally zero-dependency lightweight TOML subset parser covering `[operator]`,
 *       `[radio]`, `[bus]`, and `[emcon]` sections so `ordnance-core` requires no extra TOML library.
 * @warning Unrecognized sections or invalid integer/boolean scalars are silently ignored to
 *          keep daemon startup resilient in field/offline environments.
 */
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

/**
 * @class Sha256
 * @brief Self-contained pure C++20 FIPS 180-4 SHA-256 incremental hasher.
 * @note Used by `ordnanced` to compute content digests of `operator.toml` during `inotify`
 *       hot-reload detection without introducing an OpenSSL or libcrypto link dependency.
 */
class Sha256 {
public:
    /** @brief Construct and initialize a SHA-256 context with FIPS 180-4 initial hash values. */
    Sha256() { reset(); }

    /** @brief Reset internal chaining state, bit counter, and partial block buffer. */
    void reset() {
        state_ = {0x6a09e667u, 0xbb67ae85u, 0x3c6ef372u, 0xa54ff53au,
                  0x510e527fu, 0x9b05688cu, 0x1f83d9abu, 0x5be0cd19u};
        bit_len_ = 0;
        buf_len_ = 0;
    }

    /**
     * @brief Absorb a contiguous byte buffer into the running SHA-256 digest.
     * @param data Pointer to input bytes.
     * @param len Number of bytes to hash.
     */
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

    /**
     * @brief Finalize FIPS 180-4 padding and return the lowercase 64-character hex digest.
     * @return 64-character lowercase hexadecimal SHA-256 digest string.
     * @warning Mutates internal state; invoke `reset()` before reusing the instance.
     */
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
    /** @brief FIPS 180-4 SHA-256 round constants (first 32 bits of fractional parts of cube roots of first 64 primes). */
    static constexpr std::array<uint32_t, 64> kK = {
        0x428a2f98u, 0x71374491u, 0xb5c0fbcfu, 0xe9b5dba5u, 0x3956c25bu, 0x59f111f1u, 0x923f82a4u, 0xab1c5ed5u,
        0xd807aa98u, 0x12835b01u, 0x243185beu, 0x550c7dc3u, 0x72be5d74u, 0x80deb1feu, 0x9bdc06a7u, 0xc19bf174u,
        0xe49b69c1u, 0xefbe4786u, 0x0fc19dc6u, 0x240ca1ccu, 0x2de92c6fu, 0x4a7484aau, 0x5cb0a9dcu, 0x76f988dau,
        0x983e5152u, 0xa831c66du, 0xb00327c8u, 0xbf597fc7u, 0xc6e00bf3u, 0xd5a79147u, 0x06ca6351u, 0x14292967u,
        0x27b70a85u, 0x2e1b2138u, 0x4d2c6dfcu, 0x53380d13u, 0x650a7354u, 0x766a0abbu, 0x81c2c92eu, 0x92722c85u,
        0xa2bfe8a1u, 0xa81a664bu, 0xc24b8b70u, 0xc76c51a3u, 0xd192e819u, 0xd6990624u, 0xf40e3585u, 0x106aa070u,
        0x19a4c116u, 0x1e376c08u, 0x2748774cu, 0x34b0bcb5u, 0x391c0cb3u, 0x4ed8aa4au, 0x5b9cca4fu, 0x682e6ff3u,
        0x748f82eeu, 0x78a5636fu, 0x84c87814u, 0x8cc70208u, 0x90befffau, 0xa4506cebu, 0xbef9a3f7u, 0xc67178f2u};

    /**
     * @brief 32-bit circular right rotation (`ROTR^n(x)`).
     * @param x 32-bit input word.
     * @param n Rotation count in bits (1..31).
     * @return Rotated 32-bit word.
     */
    static inline uint32_t rotr(uint32_t x, uint32_t n) { return (x >> n) | (x << (32u - n)); }

    /**
     * @brief Execute the 64-round SHA-256 compression function on one 512-bit block.
     * @param block Pointer to a 64-byte big-endian message block.
     */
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

    std::array<uint32_t, 8> state_{}; /**< Current 256-bit chaining hash state. */
    std::array<uint8_t, 64> buf_{};   /**< Partial 64-byte message block accumulator. */
    uint64_t bit_len_ = 0;            /**< Total full-block bits processed so far. */
    size_t buf_len_ = 0;              /**< Valid byte count currently buffered in `buf_`. */
};

/**
 * @brief Compute the lowercase hex SHA-256 digest of a file in 8 KiB streaming chunks.
 * @param path Filesystem path to hash.
 * @return 64-character hex SHA-256 digest, or empty string if the file cannot be opened.
 */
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

/**
 * @brief Atomically persist a file using temp-file + `write` + `fsync` + `chmod` + `rename` + dir `fsync`.
 * @param target Destination file path (e.g., `/run/ordnance/emcon.state`).
 * @param content Exact byte content to write.
 * @param mode POSIX permission mode applied to the temporary file prior to rename (default `0644`).
 * @return `true` if the atomic replacement succeeded; `false` on I/O error (temp file is unlinked).
 * @note Guarantees concurrent readers (such as KiloCW or OrdnanceMesh checking `emcon.state` before
 *       radio TX initialization) never observe truncated or partially written JSON state.
 */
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

/**
 * @brief Apply standard OrdnanceBus ZeroMQ backpressure and shutdown socket options.
 * @param sock Active ZeroMQ socket handle.
 * @param hwm Send and receive High-Water Mark in messages (defaults to `kDefaultHwm = 1000`).
 * @note Also sets `ZMQ_LINGER = 100` ms so daemon and CLI teardown never hangs waiting on
 *       disconnected peers while still allowing brief flush of queued control events.
 */
inline void configure_zmq_hwm(void* sock, int hwm = kDefaultHwm) {
    zmq_setsockopt(sock, ZMQ_SNDHWM, &hwm, sizeof(hwm));
    zmq_setsockopt(sock, ZMQ_RCVHWM, &hwm, sizeof(hwm));
    int linger = 100;
    zmq_setsockopt(sock, ZMQ_LINGER, &linger, sizeof(linger));
}

/**
 * @brief Build a schema-v1 OrdnanceBus JSON event envelope.
 * @param src Originating component identifier (e.g., `"ordnanced"`, `"kilocw"`, `"ordnance-ctl"`).
 * @param topic Dot-delimited topic string matching Frame 0 (e.g., `"ordnance.sys.emcon"`).
 * @param data Event-specific JSON payload object stored under `"data"`.
 * @return Populated `json` envelope containing `"v"`, `"ts"`, `"src"`, `"topic"`, and `"data"`.
 */
inline json make_envelope(const std::string& src, const std::string& topic, const json& data) {
    return json{
        {"v", kSchemaVersion},
        {"ts", unix_timestamp_sec()},
        {"src", src},
        {"topic", topic},
        {"data", data},
    };
}

/**
 * @brief Publish a 2-frame ZeroMQ multipart event (`[topic_frame, envelope_json_frame]`).
 * @param pub_sock Connected `ZMQ_PUB` socket (typically connected to `ipc:///run/ordnance/ingress.sock`).
 * @param src Originating component name stamped into the envelope `"src"` field.
 * @param topic ZeroMQ subscription prefix frame (Frame 0) and envelope `"topic"` field.
 * @param data Event payload object wrapped into the schema-v1 envelope (Frame 1).
 * @param dontwait If `true`, passes `ZMQ_DONTWAIT` to avoid blocking real-time threads when HWM is full.
 * @return `true` if both multipart frames were queued successfully; `false` on ZeroMQ send error.
 * @note Subscribers filter on Frame 0 via `ZMQ_SUBSCRIBE` prefix matching and parse Frame 1 as JSON.
 */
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

/**
 * @brief Construct a ZeroMQ `ipc://` Unix Domain Socket endpoint URI.
 * @param ipc_dir Runtime socket directory (e.g., `/run/ordnance`).
 * @param sock_name Socket filename (e.g., `"ingress.sock"`, `"egress.sock"`, `"ctl.sock"`).
 * @return Fully qualified ZeroMQ endpoint string (`"ipc://<ipc_dir>/<sock_name>"`).
 */
inline std::string ipc_endpoint(const std::string& ipc_dir, const std::string& sock_name) {
    std::filesystem::path p = std::filesystem::path(ipc_dir) / sock_name;
    return "ipc://" + p.string();
}

}  // namespace ordnance
