#pragma once

#include <atomic>
#include <cstdint>
#include <string>
#include <thread>

namespace kilocw {

struct DecodedCWEvent {
    std::string mode = "CW";
    int64_t freq_hz = 0;
    int wpm = 18;
    std::string callsign;
    std::string grid;
    std::string text;
    double snr_db = 0.0;
};

struct StationDefaults {
    std::string callsign = "N0CALL";
    std::string grid_square = "EM79";
    int default_sidetone_hz = 500;
    int default_cw_wpm = 18;
    std::string ipc_dir = "/run/ordnance";
};

class OrdnanceBusClient {
public:
    explicit OrdnanceBusClient(
        std::string operator_toml_path = "/etc/ordnance/operator.toml",
        std::string ipc_dir_override = ""
    );
    ~OrdnanceBusClient();

    OrdnanceBusClient(const OrdnanceBusClient&) = delete;
    OrdnanceBusClient& operator=(const OrdnanceBusClient&) = delete;

    // Reads /etc/ordnance/operator.toml and checks EMCON state BEFORE TX hardware init.
    // Spawns background ZMQ_SUB thread listening to ordnance.sys.emcon.
    bool start();
    void stop();

    // Non-blocking ZMQ_PUB publish safe to call from real-time CW decoder thread.
    bool publishDecodedCW(const DecodedCWEvent& ev) noexcept;

    [[nodiscard]] bool isTxLocked() const noexcept { return tx_locked_.load(std::memory_order_acquire); }
    [[nodiscard]] bool isAudioMuted() const noexcept { return audio_muted_.load(std::memory_order_acquire); }
    [[nodiscard]] const StationDefaults& defaults() const noexcept { return defaults_; }

private:
    void loadOperatorToml();
    void syncInitialEmcon();
    void applyEmconState(const std::string& level);
    void subscriberLoop();

    std::string operator_toml_path_;
    std::string ipc_dir_override_;
    StationDefaults defaults_;

    std::atomic<bool> running_{false};
    std::atomic<bool> tx_locked_{false};
    std::atomic<bool> audio_muted_{false};

    void* zmq_ctx_{nullptr};
    void* pub_sock_{nullptr};
    std::thread sub_thread_;
};

}  // namespace kilocw
