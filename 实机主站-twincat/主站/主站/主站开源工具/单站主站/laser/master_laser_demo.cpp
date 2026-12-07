#include <atomic>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <csignal>

extern "C" {
#include "soem/soem.h"
}

namespace {

constexpr int kCycleUs = 1000;
constexpr int kIoMapSize = 4096;
constexpr uint16_t kSegmentMark = 0x0001;
constexpr uint16_t kSegmentDwell = 0x0002;
constexpr uint16_t kLaserRequest = 0x0100;
constexpr uint16_t kRunActive = 0x0200;
constexpr uint16_t kFaultReset = 0x8000;
constexpr uint16_t kStatusOperational = 0x0001;
constexpr uint16_t kStatusFresh = 0x0002;
constexpr uint16_t kStatusEmitting = 0x0010;
constexpr uint16_t kStatusSequenceFault = 0x0100;
constexpr uint16_t kStatusTimeoutFault = 0x0200;

#pragma pack(push, 1)
struct LaserRxPdo {
    uint16_t duty_permille;  // 0x7010:01, 0..1000
    uint16_t segment_id;     // 0x7010:02, nonzero permits MARK
    uint16_t sequence;       // 0x7010:03, increment by one
    uint16_t control_flags;  // 0x7010:04
};

struct LaserTxPdo {
    uint16_t status;         // 0x6000:01
    uint16_t last_sequence;  // 0x6000:02
    uint16_t frame_counter;  // 0x6000:03
};
#pragma pack(pop)

static_assert(sizeof(LaserRxPdo) == 8, "Laser RxPDO must be 8 bytes");
static_assert(sizeof(LaserTxPdo) == 6, "Laser TxPDO must be 6 bytes");

ecx_contextt g_ctx{};
char g_iomap[kIoMapSize]{};
std::atomic_bool g_stop{false};

void on_signal(int)
{
    g_stop.store(true);
}

void list_adapters()
{
    std::puts("Available Npcap adapters:");
    ec_adaptert* adapters = ec_find_adapters();
    for (ec_adaptert* p = adapters; p != nullptr; p = p->next) {
        std::printf("  %s\n      %s\n", p->name, p->desc);
    }
    ec_free_adapters(adapters);
}

bool enter_operational()
{
    g_ctx.slavelist[0].state = EC_STATE_SAFE_OP;
    ecx_writestate(&g_ctx, 0);
    ecx_statecheck(&g_ctx, 0, EC_STATE_SAFE_OP, EC_TIMEOUTSTATE * 4);

    ecx_send_processdata(&g_ctx);
    ecx_receive_processdata(&g_ctx, EC_TIMEOUTRET);
    g_ctx.slavelist[0].state = EC_STATE_OPERATIONAL;
    ecx_writestate(&g_ctx, 0);

    for (int retry = 0; retry < 80; ++retry) {
        ecx_send_processdata(&g_ctx);
        ecx_receive_processdata(&g_ctx, EC_TIMEOUTRET);
        ecx_statecheck(&g_ctx, 0, EC_STATE_OPERATIONAL, 50000);
        if (g_ctx.slavelist[0].state == EC_STATE_OPERATIONAL) {
            return true;
        }
    }

    ecx_readstate(&g_ctx);
    for (int slave = 1; slave <= g_ctx.slavecount; ++slave) {
        std::printf("slave %d state=0x%02X AL=0x%04X (%s)\n",
                    slave, g_ctx.slavelist[slave].state,
                    g_ctx.slavelist[slave].ALstatuscode,
                    ec_ALstatuscode2string(g_ctx.slavelist[slave].ALstatuscode));
    }
    return false;
}

bool send_frame(LaserRxPdo* rx, const LaserTxPdo* tx, uint16_t& sequence,
                int expected_wkc, bool light_on, uint16_t duty, uint16_t flags)
{
    rx->duty_permille = light_on ? duty : 0;
    rx->segment_id = light_on ? 1 : 0;
    rx->sequence = ++sequence;
    rx->control_flags = flags;

    ecx_send_processdata(&g_ctx);
    const int wkc = ecx_receive_processdata(&g_ctx, EC_TIMEOUTRET);
    if (wkc < expected_wkc) {
        std::printf("WKC error: %d < %d; forcing laser OFF.\n", wkc, expected_wkc);
        return false;
    }
    if ((tx->status & (kStatusSequenceFault | kStatusTimeoutFault)) != 0) {
        std::printf("Slave fault status=0x%04X; forcing laser OFF.\n", tx->status);
        return false;
    }
    osal_usleep(kCycleUs);
    return true;
}

bool send_phase(LaserRxPdo* rx, const LaserTxPdo* tx, uint16_t& sequence,
                int expected_wkc, bool light_on, uint16_t duty,
                int phase_ms, int repeat_index)
{
    const uint16_t flags = light_on
        ? static_cast<uint16_t>(kSegmentMark | kLaserRequest | kRunActive)
        : 0;

    std::printf("repeat=%d phase=%s duration=%d ms duty=%u/1000\n",
                repeat_index, light_on ? "ON" : "OFF", phase_ms,
                light_on ? duty : 0);
    for (int frame = 0; frame < phase_ms && !g_stop.load(); ++frame) {
        if (!send_frame(rx, tx, sequence, expected_wkc, light_on, duty, flags)) {
            return false;
        }
        if ((frame % 100) == 0) {
            std::printf("  frame=%d status=0x%04X ack=%u count=%u%s%s%s\n",
                        frame, tx->status, tx->last_sequence, tx->frame_counter,
                        (tx->status & kStatusOperational) ? " OP" : "",
                        (tx->status & kStatusFresh) ? " FRESH" : "",
                        (tx->status & kStatusEmitting) ? " EMITTING" : "");
        }
    }
    return !g_stop.load();
}

bool send_oled_phase(LaserRxPdo* rx, const LaserTxPdo* tx,
                     uint16_t& sequence, int expected_wkc,
                     uint16_t duty, uint16_t segment_id, uint16_t flags,
                     const char* name, int phase_ms, int repeat_index)
{
    std::printf("repeat=%d OLED=%s duration=%d ms duty=%u segment=%u flags=0x%04X\n",
                repeat_index, name, phase_ms, duty, segment_id, flags);
    for (int frame = 0; frame < phase_ms && !g_stop.load(); ++frame) {
        rx->duty_permille = duty;
        rx->segment_id = segment_id;
        rx->sequence = ++sequence;
        rx->control_flags = flags;
        ecx_send_processdata(&g_ctx);
        const int wkc = ecx_receive_processdata(&g_ctx, EC_TIMEOUTRET);
        if (wkc < expected_wkc) {
            std::printf("WKC error: %d < %d; forcing laser OFF.\n",
                        wkc, expected_wkc);
            return false;
        }
        if ((tx->status & (kStatusSequenceFault | kStatusTimeoutFault)) != 0) {
            std::printf("Slave fault status=0x%04X; forcing laser OFF.\n",
                        tx->status);
            return false;
        }
        if ((frame % 100) == 0) {
            std::printf("  frame=%d status=0x%04X ack=%u count=%u\n",
                        frame, tx->status, tx->last_sequence,
                        tx->frame_counter);
        }
        osal_usleep(kCycleUs);
    }
    return !g_stop.load();
}

bool run_frame_script(LaserRxPdo* rx, const LaserTxPdo* tx,
                      uint16_t& sequence, int expected_wkc,
                      bool fire, uint16_t duty, int repeat_index)
{
    const uint16_t segment_base =
        static_cast<uint16_t>((repeat_index - 1) * 10 + 1);

    /* Frames 0..299: travel with laser safely off. */
    if (!send_oled_phase(rx, tx, sequence, expected_wkc,
                         0, 0, 0, "F000-299 RAPID OFF",
                         300, repeat_index)) {
        return false;
    }

    /* Frames 300..599: MARK data is prepared, but request remains clear. */
    if (!send_oled_phase(rx, tx, sequence, expected_wkc,
                         duty, segment_base,
                         static_cast<uint16_t>(kSegmentMark | kRunActive),
                         "F300-599 MARK READY",
                         300, repeat_index)) {
        return false;
    }

    /* Frames 600..999: the scripted light window. In safe mode Duty is
       forced to zero, so REQUEST is visible but emission is impossible. */
    if (!send_oled_phase(
            rx, tx, sequence, expected_wkc,
            fire ? duty : 0,
            segment_base,
            static_cast<uint16_t>(kSegmentMark | kRunActive | kLaserRequest),
            fire ? "F600-999 LASER ON" : "F600-999 REQUEST SAFE",
            400, repeat_index)) {
        return false;
    }

    /* Frames 1000..1199: explicit blanking gap between mark segments. */
    if (!send_oled_phase(rx, tx, sequence, expected_wkc,
                         0, 0, kRunActive, "F1000-1199 BLANK",
                         200, repeat_index)) {
        return false;
    }

    /* Frames 1200..1499: second, lower-power mark window. */
    if (!send_oled_phase(
            rx, tx, sequence, expected_wkc,
            fire ? static_cast<uint16_t>(duty / 2U) : 0,
            static_cast<uint16_t>(segment_base + 1U),
            static_cast<uint16_t>(kSegmentMark | kRunActive | kLaserRequest),
            fire ? "F1200-1499 LASER ON 2" : "F1200-1499 REQUEST 2",
            300, repeat_index)) {
        return false;
    }

    /* Frames 1500..1799: DWELL is deliberately non-emitting because the
       firmware only permits laser output for MARK segments. */
    if (!send_oled_phase(
            rx, tx, sequence, expected_wkc,
            duty,
            static_cast<uint16_t>(segment_base + 2U),
            static_cast<uint16_t>(kSegmentDwell | kRunActive | kLaserRequest),
            "F1500-1799 DWELL OFF",
            300, repeat_index)) {
        return false;
    }

    /* Frames 1800..1999: finish the cycle in an explicit safe state. */
    return send_oled_phase(rx, tx, sequence, expected_wkc,
                           0, 0, 0, "F1800-1999 END OFF",
                           200, repeat_index);
}

void send_off_frames(LaserRxPdo* rx, uint16_t& sequence)
{
    for (int i = 0; i < 20; ++i) {
        rx->duty_permille = 0;
        rx->segment_id = 0;
        rx->sequence = ++sequence;
        rx->control_flags = 0;
        ecx_send_processdata(&g_ctx);
        ecx_receive_processdata(&g_ctx, EC_TIMEOUTRET);
        osal_usleep(kCycleUs);
    }
}

} // namespace

int main(int argc, char** argv)
{
    if (argc < 2) {
        std::printf("Usage: %s <Npcap adapter> [--fire] [--duty 0..1000]"
                    " [--off-ms N] [--on-ms N] [--repeat N]\n",
                    argv[0]);
        std::puts("Without --fire the program verifies PDO communication but never requests light.");
        list_adapters();
        return 1;
    }

    const char* adapter = argv[1];
    bool fire = false;
    int duty = 100;
    int off_ms = 1000;
    int on_ms = 1000;
    int repeats = 3;
    for (int i = 2; i < argc; ++i) {
        if (std::strcmp(argv[i], "--fire") == 0) {
            fire = true;
        } else if (std::strcmp(argv[i], "--duty") == 0 && i + 1 < argc) {
            duty = std::atoi(argv[++i]);
        } else if (std::strcmp(argv[i], "--off-ms") == 0 && i + 1 < argc) {
            off_ms = std::atoi(argv[++i]);
        } else if (std::strcmp(argv[i], "--on-ms") == 0 && i + 1 < argc) {
            on_ms = std::atoi(argv[++i]);
        } else if (std::strcmp(argv[i], "--repeat") == 0 && i + 1 < argc) {
            repeats = std::atoi(argv[++i]);
        } else {
            std::printf("Unknown argument: %s\n", argv[i]);
            return 1;
        }
    }
    if (duty <= 0 || duty > 1000 ||
        off_ms <= 0 || off_ms > 60000 ||
        on_ms <= 0 || on_ms > 60000 ||
        repeats <= 0 || repeats > 1000) {
        std::puts("Invalid parameters: duty=1..1000, off/on=1..60000 ms, repeat=1..1000.");
        return 1;
    }

    std::signal(SIGINT, on_signal);
    if (!ecx_init(&g_ctx, adapter)) {
        std::printf("ecx_init failed: %s\n", adapter);
        list_adapters();
        return 2;
    }
    if (ecx_config_init(&g_ctx) <= 0) {
        std::puts("No EtherCAT slave found.");
        ecx_close(&g_ctx);
        return 3;
    }

    ecx_config_map_group(&g_ctx, g_iomap, 0);
    ecx_configdc(&g_ctx);
    std::printf("Found %d slave(s). Slave 1: %s, Rx=%u bits, Tx=%u bits\n",
                g_ctx.slavecount, g_ctx.slavelist[1].name,
                g_ctx.slavelist[1].Obits, g_ctx.slavelist[1].Ibits);

    if (g_ctx.slavelist[1].Obits != 64 || g_ctx.slavelist[1].Ibits != 48) {
        std::puts("PDO mismatch: expected laser RxPDO=64 bits and TxPDO=48 bits.");
        ecx_close(&g_ctx);
        return 4;
    }

    auto* rx = reinterpret_cast<LaserRxPdo*>(g_ctx.slavelist[1].outputs);
    const auto* tx = reinterpret_cast<const LaserTxPdo*>(g_ctx.slavelist[1].inputs);
    std::memset(rx, 0, sizeof(*rx));

    if (!enter_operational()) {
        std::puts("Failed to enter OP.");
        ecx_close(&g_ctx);
        return 5;
    }

    const int expected_wkc =
        g_ctx.grouplist[0].outputsWKC * 2 + g_ctx.grouplist[0].inputsWKC;
    uint16_t sequence = 0;
    std::printf("OP reached, WKC=%d, mode=%s, OFF=%d ms, ON=%d ms, repeat=%d\n",
                expected_wkc, fire ? "FIRE" : "SAFE", off_ms, on_ms, repeats);

    /* Clear a fault left by an interrupted previous run while explicitly OFF. */
    send_frame(rx, tx, sequence, expected_wkc, false, 0, kFaultReset);

    bool healthy = true;
    for (int repeat = 1; repeat <= repeats && healthy && !g_stop.load(); ++repeat) {
        healthy = run_frame_script(rx, tx, sequence, expected_wkc, fire,
                                   static_cast<uint16_t>(duty), repeat);
    }

    send_off_frames(rx, sequence);
    g_ctx.slavelist[0].state = EC_STATE_SAFE_OP;
    ecx_writestate(&g_ctx, 0);
    ecx_close(&g_ctx);
    std::puts("Laser OFF; master closed.");
    return 0;
}
