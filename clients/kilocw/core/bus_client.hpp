//==========================================
// @author: John S. Durham
// @date: 2026-12-09
// @file: bus_client.hpp
// @description: C++20 header declaring KiloCW's lock-free EMCON-aware OrdnanceBus client interface, decoded CW event payload structure, and shared station defaults loaded from operator.toml.
// @andMore: Part of clients/kilocw (OrdnanceOS). Connects to ipc:///run/ordnance/{ingress.sock,egress.sock,ctl.sock} when compiled with ENABLE_ORDNANCE_BUS=1; safe to include and link as a zero-dependency no-op when disabled. Publishes ordnance.rf.decoded non-blockingly and enforces TX lock + audio mute from emcon.state and ordnance.sys.emcon. Offline-first, GPLv3.
//==========================================

#pragma once

#include <atomic>
#include <cstdint>
#include <string>
#include <thread>

/**
 * @namespace kilocw
 * @brief KiloCW Morse decoder/keyer integration layer for OrdnanceBus IPC and EMCON safety locks.
 */
namespace kilocw {

/**
 * @struct DecodedCWEvent
 * @brief Payload representing a decoded RF Morse/CW transmission published on `ordnance.rf.decoded`.
 * @note Empty `callsign` or `grid` fields fall back to `StationDefaults` loaded from `operator.toml`.
 */
struct DecodedCWEvent {
    std::string mode = "CW";  /**< Modulation/mode identifier (e.g., `"CW"`). */
    int64_t freq_hz = 0;      /**< Center RF frequency in Hertz. */
    int wpm = 18;             /**< Estimated Morse speed in words per minute. */
    std::string callsign;     /**< Decoded station callsign (defaults to local callsign if empty). */
    std::string grid;         /**< Maidenhead grid locator (defaults to local grid if empty). */
    std::string text;         /**< Decoded message text string. */
    double snr_db = 0.0;      /**< Estimated signal-to-noise ratio in dB. */
};

/**
 * @struct StationDefaults
 * @brief Operator and CW radio defaults parsed from `/etc/ordnance/operator.toml`.
 */
struct StationDefaults {
    std::string callsign = "N0CALL";       /**< Station callsign from `[operator]`. */
    std::string grid_square = "EM79";      /**< Maidenhead locator from `[operator]`. */
    int default_sidetone_hz = 500;         /**< Default CW sidetone pitch in Hz from `[radio]`. */
    int default_cw_wpm = 18;               /**< Default CW speed in WPM from `[radio]`. */
    std::string ipc_dir = "/run/ordnance"; /**< Runtime OrdnanceBus UDS directory from `[bus]`. */
};

/**
 * @class OrdnanceBusClient
 * @brief Thread-safe ZeroMQ UDS client integrating KiloCW with `ordnanced`.
 * @note Lifecycle invariants:
 *       - `start()` MUST be called BEFORE initializing RF TX hardware so `syncInitialEmcon()`
 *         populates `tx_locked_` and `audio_muted_` from `/run/ordnance/emcon.state` (or `GET_EMCON` RPC).
 *       - `publishDecodedCW()` is `noexcept` and uses `ZMQ_DONTWAIT` so real-time audio/DSP decoder
 *         threads never stall on broker backpressure (`HWM=1000`).
 *       - `isTxLocked()` and `isAudioMuted()` are lock-free atomic acquire loads safe from audio/keyer ISRs.
 */
class OrdnanceBusClient {
public:
    /**
     * @brief Construct an `OrdnanceBusClient` targeting an `operator.toml` file and optional IPC dir override.
     * @param operator_toml_path Path to `operator.toml` (default `/etc/ordnance/operator.toml`).
     * @param ipc_dir_override Optional directory overriding `[bus].ipc_dir` (useful in tests).
     */
    explicit OrdnanceBusClient(
        std::string operator_toml_path = "/etc/ordnance/operator.toml",
        std::string ipc_dir_override = ""
    );

    /** @brief Destructor guaranteeing clean subscriber thread join and ZeroMQ teardown via `stop()`. */
    ~OrdnanceBusClient();

    OrdnanceBusClient(const OrdnanceBusClient&) = delete;
    OrdnanceBusClient& operator=(const OrdnanceBusClient&) = delete;

    /**
     * @brief Load `operator.toml`, synchronize initial EMCON posture, connect `ZMQ_PUB` to
     *        `ingress.sock`, and launch the background `ordnance.sys.emcon` subscriber thread.
     * @return `true` if started (or already running); `false` if ZeroMQ context/socket creation fails.
     * @warning MUST be invoked before opening or keying any RF transmitter hardware.
     */
    bool start();

    /**
     * @brief Stop the background subscriber thread and release all ZeroMQ sockets and context cleanly.
     * @note Idempotent; safe to invoke multiple times or from destructor.
     */
    void stop();

    /**
     * @brief Publish a decoded CW event to `ingress.sock` on topic `ordnance.rf.decoded` (2-frame schema v1).
     * @param ev Decoded CW event data to serialize and enqueue.
     * @return `true` if both multipart frames were queued without blocking; `false` otherwise.
     * @note Non-blocking (`ZMQ_DONTWAIT`) and `noexcept`, safe for real-time CW decoder threads.
     */
    bool publishDecodedCW(const DecodedCWEvent& ev) noexcept;

    /**
     * @brief Query whether RF transmission is currently inhibited by EMCON (`RX_ONLY` or `SILENT`).
     * @return `true` when TX hardware keying MUST remain inhibited.
     */
    [[nodiscard]] bool isTxLocked() const noexcept { return tx_locked_.load(std::memory_order_acquire); }

    /**
     * @brief Query whether sidetone/audio output is currently muted by EMCON (`SILENT`).
     * @return `true` when local audio output MUST remain muted.
     */
    [[nodiscard]] bool isAudioMuted() const noexcept { return audio_muted_.load(std::memory_order_acquire); }

    /**
     * @brief Access station defaults loaded from `operator.toml`.
     * @return Const reference to `StationDefaults`.
     */
    [[nodiscard]] const StationDefaults& defaults() const noexcept { return defaults_; }

private:
    /** @brief Parse `[operator]`, `[radio]`, and `[bus]` keys from `operator_toml_path_`. */
    void loadOperatorToml();

    /** @brief Synchronize initial EMCON state from atomic `emcon.state`, falling back to `GET_EMCON` RPC. */
    void syncInitialEmcon();

    /**
     * @brief Update atomic `tx_locked_` and `audio_muted_` latches from an EMCON level string.
     * @param level Case-insensitive EMCON level (`NORMAL`, `RX_ONLY`, `RECEIVE_ONLY`, `SILENT`, `BLACKOUT`).
     */
    void applyEmconState(const std::string& level);

    /** @brief Background `ZMQ_SUB` loop consuming `ordnance.sys.emcon` frames from `egress.sock`. */
    void subscriberLoop();

    std::string operator_toml_path_; /**< Path to `operator.toml` parsed on `start()`. */
    std::string ipc_dir_override_;   /**< Optional IPC directory override taking precedence over TOML. */
    StationDefaults defaults_;       /**< Parsed operator, radio, and IPC directory defaults. */

    std::atomic<bool> running_{false};     /**< Lifecycle latch controlling `subscriberLoop()` exit. */
    std::atomic<bool> tx_locked_{false};   /**< Atomic TX inhibit flag (`RX_ONLY` / `SILENT`). */
    std::atomic<bool> audio_muted_{false}; /**< Atomic audio mute flag (`SILENT`). */

    void* zmq_ctx_{nullptr};   /**< Owned ZeroMQ context (when `ENABLE_ORDNANCE_BUS` is defined). */
    void* pub_sock_{nullptr};  /**< Connected `ZMQ_PUB` socket targeting `ingress.sock`. */
    std::thread sub_thread_;   /**< Background thread executing `subscriberLoop()`. */
};

}  // namespace kilocw
