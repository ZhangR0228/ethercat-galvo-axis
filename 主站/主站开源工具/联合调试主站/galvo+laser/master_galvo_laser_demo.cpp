#include <atomic>
#include <chrono>
#include <conio.h>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <csignal>
#include <limits>
#include <string>
#include <vector>

extern "C" {
#include "soem/soem.h"
}

namespace {

constexpr int kCycleUs = 1000;
constexpr int kIoMapSize = 8192;
constexpr uint32_t kGalvoProductCode = 0x26483052;
constexpr uint32_t kLaserProductCode = 0x4C415352;

constexpr uint16_t kGalvoEnable = 0x0001;
constexpr uint16_t kGalvoStale = 0x0002;
constexpr uint16_t kSegmentRapid = 0x0000;
constexpr uint16_t kSegmentMark = 0x0001;
constexpr uint16_t kLaserRequest = 0x0100;
constexpr uint16_t kRunActive = 0x0200;
constexpr uint16_t kLaserFaultReset = 0x8000;
constexpr uint16_t kLaserEmitting = 0x0010;
constexpr uint16_t kLaserFaultMask = 0x0300;

#pragma pack(push, 1)
struct GalvoRxPdo {
    int16_t x_code;
    int16_t y_code;
    uint16_t sequence;
    uint16_t control_flags;
};
struct GalvoTxPdo {
    uint16_t status;
    uint16_t last_sequence;
    uint16_t frame_counter;
};
struct LaserRxPdo {
    uint16_t duty_permille;
    uint16_t segment_id;
    uint16_t sequence;
    uint16_t control_flags;
};
struct LaserTxPdo {
    uint16_t status;
    uint16_t last_sequence;
    uint16_t frame_counter;
};
#pragma pack(pop)

static_assert(sizeof(GalvoRxPdo) == 8 && sizeof(LaserRxPdo) == 8);
static_assert(sizeof(GalvoTxPdo) == 6 && sizeof(LaserTxPdo) == 6);

ecx_contextt g_ctx{};
char g_iomap[kIoMapSize]{};
std::atomic_bool g_stop{false};

void on_signal(int) { g_stop.store(true); }

struct CycleStats {
    using Clock = std::chrono::steady_clock;

    Clock::time_point previous{};
    uint64_t samples = 0;
    uint64_t total_us = 0;
    uint64_t min_us = (std::numeric_limits<uint64_t>::max)();
    uint64_t max_us = 0;
    uint64_t over_2ms = 0;
    uint64_t over_5ms = 0;
    uint64_t over_10ms = 0;
    uint64_t wkc_errors = 0;

    void sample_cycle_start()
    {
        const auto now = Clock::now();
        if (previous != Clock::time_point{}) {
            const auto us = static_cast<uint64_t>(
                std::chrono::duration_cast<std::chrono::microseconds>(
                    now - previous).count());
            ++samples;
            total_us += us;
            if (us < min_us) min_us = us;
            if (us > max_us) max_us = us;
            if (us > 2000) ++over_2ms;
            if (us > 5000) ++over_5ms;
            if (us > 10000) ++over_10ms;
        }
        previous = now;
    }

    void print() const
    {
        const double average =
            samples == 0 ? 0.0 : static_cast<double>(total_us) / samples;
        std::printf(
            "\nCycle jitter statistics (target=%d us):\n"
            "  samples=%llu min=%llu us avg=%.2f us max=%llu us\n"
            "  >2 ms=%llu  >5 ms=%llu  >10 ms=%llu  WKC errors=%llu\n",
            kCycleUs,
            static_cast<unsigned long long>(samples),
            static_cast<unsigned long long>(samples == 0 ? 0 : min_us),
            average,
            static_cast<unsigned long long>(max_us),
            static_cast<unsigned long long>(over_2ms),
            static_cast<unsigned long long>(over_5ms),
            static_cast<unsigned long long>(over_10ms),
            static_cast<unsigned long long>(wkc_errors));
    }
};

void list_adapters()
{
    std::puts("Available Npcap adapters:");
    ec_adaptert* adapters = ec_find_adapters();
    for (ec_adaptert* p = adapters; p != nullptr; p = p->next) {
        std::printf("  %s\n      %s\n", p->name, p->desc);
    }
    ec_free_adapters(adapters);
}

std::vector<std::string> get_adapters()
{
    std::vector<std::string> names;
    ec_adaptert* adapters = ec_find_adapters();
    int index = 1;
    std::puts("Available Npcap adapters:");
    for (ec_adaptert* p = adapters; p != nullptr; p = p->next, ++index) {
        names.emplace_back(p->name);
        std::printf("  [%d] %s\n      %s\n", index, p->name, p->desc);
    }
    ec_free_adapters(adapters);
    return names;
}

void wait_before_exit(bool interactive)
{
    if (!interactive) return;
    std::puts("\nPress any key to close...");
    _getch();
}

bool enter_operational()
{
    g_ctx.slavelist[0].state = EC_STATE_SAFE_OP;
    ecx_writestate(&g_ctx, 0);
    const uint16_t safe_state =
        ecx_statecheck(&g_ctx, 0, EC_STATE_SAFE_OP, EC_TIMEOUTSTATE * 4);
    if (safe_state != EC_STATE_SAFE_OP) {
        std::printf("Not all slaves reached SAFE-OP (aggregate state=0x%02X).\n",
                    safe_state);
    }

    // EtherCAT requires valid output process data before requesting OP.
    // Send several safe zero-output frames to cover slower slave application
    // startup and to establish a valid WKC before the transition.
    int transition_wkc = 0;
    for (int i = 0; i < 10; ++i) {
        ecx_send_processdata(&g_ctx);
        transition_wkc = ecx_receive_processdata(&g_ctx, EC_TIMEOUTRET);
        osal_usleep(kCycleUs);
    }

    g_ctx.slavelist[0].state = EC_STATE_OPERATIONAL;
    ecx_writestate(&g_ctx, 0);

    // Keep PDO traffic alive while the application layers acknowledge OP.
    // A long blocking statecheck here can itself trip the laser's 10 ms PDO
    // watchdog. Poll states periodically and re-request OP individually for
    // any healthy slave that remains in SAFE-OP.
    for (int retry = 0; retry < 2000; ++retry) {
        ecx_send_processdata(&g_ctx);
        transition_wkc = ecx_receive_processdata(&g_ctx, EC_TIMEOUTRET);
        if ((retry % 10) == 0) {
            ecx_readstate(&g_ctx);
            bool all_operational = true;
            for (int i = 1; i <= g_ctx.slavecount; ++i) {
                auto& slave = g_ctx.slavelist[i];
                if (slave.state != EC_STATE_OPERATIONAL) {
                    all_operational = false;
                    if (slave.state == EC_STATE_SAFE_OP &&
                        slave.ALstatuscode == 0) {
                        slave.state = EC_STATE_OPERATIONAL;
                        ecx_writestate(&g_ctx, static_cast<uint16_t>(i));
                    }
                }
            }
            if (all_operational) return true;
        }
        osal_usleep(kCycleUs);
    }

    ecx_readstate(&g_ctx);
    std::printf("OP transition failed; last WKC=%d. Slave diagnostics:\n",
                transition_wkc);
    for (int i = 1; i <= g_ctx.slavecount; ++i) {
        const auto& slave = g_ctx.slavelist[i];
        std::printf(
            "  slave %d: state=0x%02X AL=0x%04X (%s) "
            "islost=%u group=%u\n",
            i, slave.state, slave.ALstatuscode,
            ec_ALstatuscode2string(slave.ALstatuscode),
            slave.islost, slave.group);
    }
    return false;
}

int16_t triangle(uint32_t cycle, int amplitude)
{
    constexpr uint32_t period = 2000;
    const uint32_t phase = cycle % period;
    const int32_t span = amplitude * 2;
    const int32_t value = phase < period / 2
        ? -amplitude + span * static_cast<int32_t>(phase) / (period / 2)
        : amplitude - span * static_cast<int32_t>(phase - period / 2) / (period / 2);
    return static_cast<int16_t>(value);
}

bool locate_slaves(int& galvo, int& laser)
{
    galvo = 0;
    laser = 0;
    for (int i = 1; i <= g_ctx.slavecount; ++i) {
        const auto& s = g_ctx.slavelist[i];
        std::printf("slave %d: %s product=0x%08X Rx=%u Tx=%u\n",
                    i, s.name, s.eep_id, s.Obits, s.Ibits);
        if (s.eep_id == kGalvoProductCode) galvo = i;
        if (s.eep_id == kLaserProductCode) laser = i;
    }

    // The current laser SII has a fixed identity. Allow one legacy galvo SII
    // only when its PDO size is exactly the expected 8/6-byte layout.
    if (laser != 0 && galvo == 0) {
        for (int i = 1; i <= g_ctx.slavecount; ++i) {
            if (i != laser && g_ctx.slavelist[i].Obits == 64 &&
                g_ctx.slavelist[i].Ibits == 48) {
                galvo = i;
                std::printf("WARNING: using slave %d as legacy galvo by PDO size.\n", i);
                break;
            }
        }
    }
    return galvo != 0 && laser != 0 && galvo != laser;
}

void set_joint_frame(GalvoRxPdo* grx, LaserRxPdo* lrx, uint16_t sequence,
                     int16_t x, int16_t y, bool galvo_enable,
                     bool mark, bool fire, uint16_t duty, uint16_t segment)
{
    grx->x_code = x;
    grx->y_code = y;
    grx->sequence = sequence;
    grx->control_flags = galvo_enable ? kGalvoEnable : 0;

    lrx->duty_permille = fire ? duty : 0;
    lrx->segment_id = mark ? segment : 0;
    lrx->sequence = sequence;
    lrx->control_flags = mark
        ? static_cast<uint16_t>(kSegmentMark | kRunActive |
                                (fire ? kLaserRequest : 0))
        : static_cast<uint16_t>(kSegmentRapid | (galvo_enable ? kRunActive : 0));
}

} // namespace

int main(int argc, char** argv)
{
    bool interactive = argc < 2;
    bool oled_demo = false;
    bool xy2_demo = false;
    std::string selected_adapter;
    if (interactive) {
        std::printf("Usage: %s <Npcap adapter> [--run] [--fire] "
                    "[--oled-demo] [--xy2-demo] [--duty 0..1000] [--ms N] "
                    "[--amplitude N]\n", argv[0]);
        std::puts("Interactive mode is SAFE: laser off, galvo disabled.");
        const auto adapters = get_adapters();
        if (adapters.empty()) {
            std::puts("No Npcap adapter was found. Check the Npcap installation.");
            wait_before_exit(true);
            return 1;
        }
        std::printf("Select adapter [1..%zu]: ", adapters.size());
        int selection = 0;
        if (scanf_s("%d", &selection) != 1 ||
            selection < 1 || selection > static_cast<int>(adapters.size())) {
            std::puts("Invalid adapter selection.");
            wait_before_exit(true);
            return 1;
        }
        selected_adapter = adapters[static_cast<size_t>(selection - 1)];
        std::puts(
            "\nMode:\n"
            "  [1] SAFE communication test (laser off, galvo disabled)\n"
            "  [2] OLED coordinated demo (galvo moves; laser request toggles)\n"
            "  [3] XY2-100 + laser demo (held square targets + laser toggle)\n"
            "      WARNING: modes 2/3 toggle physical control outputs.");
        std::printf("Select mode [1..3]: ");
        int mode = 0;
        if (scanf_s("%d", &mode) != 1 || mode < 1 || mode > 3) {
            std::puts("Invalid mode selection.");
            wait_before_exit(true);
            return 1;
        }
        oled_demo = mode == 2;
        xy2_demo = mode == 3;
    }

    const char* adapter = interactive ? selected_adapter.c_str() : argv[1];
    const auto finish = [interactive](int code) {
        wait_before_exit(interactive);
        return code;
    };
    bool run = false;
    bool fire = false;
    int duty = 100;
    int mark_ms = 3000;
    int amplitude = 1000;
    for (int i = 2; i < argc; ++i) {
        if (std::strcmp(argv[i], "--run") == 0) run = true;
        else if (std::strcmp(argv[i], "--fire") == 0) fire = true;
        else if (std::strcmp(argv[i], "--oled-demo") == 0) oled_demo = true;
        else if (std::strcmp(argv[i], "--xy2-demo") == 0) xy2_demo = true;
        else if (std::strcmp(argv[i], "--duty") == 0 && i + 1 < argc)
            duty = std::atoi(argv[++i]);
        else if (std::strcmp(argv[i], "--ms") == 0 && i + 1 < argc)
            mark_ms = std::atoi(argv[++i]);
        else if (std::strcmp(argv[i], "--amplitude") == 0 && i + 1 < argc)
            amplitude = std::atoi(argv[++i]);
        else {
            std::printf("Unknown argument: %s\n", argv[i]);
            return 1;
        }
    }
    if (oled_demo) {
        run = true;
        fire = true;
        mark_ms = 6000;
    }
    if (xy2_demo) {
        run = true;
        fire = true;
        mark_ms = 8000;
    }
    if (fire && !run) {
        std::puts("--fire requires --run.");
        return 1;
    }
    if (duty < 0 || duty > 1000 || mark_ms < 1 || mark_ms > 60000 ||
        amplitude < 0 || amplitude > 32767) {
        std::puts("Invalid duty/time/amplitude.");
        return 1;
    }

    std::signal(SIGINT, on_signal);
    if (!ecx_init(&g_ctx, adapter)) {
        std::puts("Failed to open adapter.");
        list_adapters();
        return finish(2);
    }
    if (ecx_config_init(&g_ctx) < 2) {
        std::puts("Two EtherCAT slaves were not found.");
        ecx_close(&g_ctx);
        return finish(3);
    }

    ecx_config_map_group(&g_ctx, g_iomap, 0);
    ecx_configdc(&g_ctx);
    int galvo = 0;
    int laser = 0;
    if (!locate_slaves(galvo, laser)) {
        std::puts("Could not identify one galvo and one laser slave.");
        ecx_close(&g_ctx);
        return finish(4);
    }
    if (g_ctx.slavelist[galvo].Obits != 64 || g_ctx.slavelist[galvo].Ibits != 48 ||
        g_ctx.slavelist[laser].Obits != 64 || g_ctx.slavelist[laser].Ibits != 48) {
        std::puts("PDO layout mismatch; refusing to run.");
        ecx_close(&g_ctx);
        return finish(5);
    }

    auto* grx = reinterpret_cast<GalvoRxPdo*>(g_ctx.slavelist[galvo].outputs);
    auto* lrx = reinterpret_cast<LaserRxPdo*>(g_ctx.slavelist[laser].outputs);
    const auto* gtx =
        reinterpret_cast<const GalvoTxPdo*>(g_ctx.slavelist[galvo].inputs);
    const auto* ltx =
        reinterpret_cast<const LaserTxPdo*>(g_ctx.slavelist[laser].inputs);
    std::memset(grx, 0, sizeof(*grx));
    std::memset(lrx, 0, sizeof(*lrx));

    if (!enter_operational()) {
        std::puts("Failed to put both slaves into OP.");
        ecx_close(&g_ctx);
        return finish(6);
    }

    const int expected_wkc =
        g_ctx.grouplist[0].outputsWKC * 2 + g_ctx.grouplist[0].inputsWKC;
    uint16_t sequence = 0;
    bool fault = false;
    CycleStats stats;
    int consecutive_wkc_errors = 0;

    // READY/RAPID: one second to move to the start point with laser forced off.
    // During OP transition, Windows/SOEM state checks can exceed the slave's
    // 10 ms PDO watchdog. Clear that pre-existing, latched timeout using safe
    // frames (no laser request) before treating the fault bits as fatal.
    constexpr int reset_cycles = 20;
    const int ready_cycles = run ? 1000 : 1000;
    for (int cycle = 0; cycle < ready_cycles && !g_stop.load(); ++cycle) {
        stats.sample_cycle_start();
        const int16_t x = run
            ? static_cast<int16_t>(-amplitude * cycle / ready_cycles) : 0;
        set_joint_frame(grx, lrx, ++sequence, x, 0, run, false, false, 0, 0);
        if (cycle < reset_cycles) {
            lrx->control_flags =
                static_cast<uint16_t>(lrx->control_flags | kLaserFaultReset);
        }
        ecx_send_processdata(&g_ctx);
        const int wkc = ecx_receive_processdata(&g_ctx, EC_TIMEOUTRET);
        if (wkc < expected_wkc) {
            ++stats.wkc_errors;
            ++consecutive_wkc_errors;
        } else {
            consecutive_wkc_errors = 0;
        }
        const bool reset_complete =
            cycle >= reset_cycles &&
            (ltx->status & kLaserFaultMask) == 0;
        const bool wkc_fatal = wkc < expected_wkc &&
            (!xy2_demo || consecutive_wkc_errors >= 5);
        if (wkc_fatal ||
            (cycle >= reset_cycles &&
             (ltx->status & kLaserFaultMask) != 0)) {
            std::printf(
                "READY FAULT cycle=%d seq=%u WKC=%d/%d "
                "G{status=0x%04X ack=%u frames=%u} "
                "L{status=0x%04X ack=%u frames=%u faults=%s%s}\n",
                cycle, sequence, wkc, expected_wkc,
                gtx->status, gtx->last_sequence, gtx->frame_counter,
                ltx->status, ltx->last_sequence, ltx->frame_counter,
                (ltx->status & 0x0100) ? "SEQUENCE " : "",
                (ltx->status & 0x0200) ? "TIMEOUT" : "");
            fault = true;
            break;
        }
        if (cycle == reset_cycles && reset_complete) {
            std::printf(
                "Laser startup fault reset complete: status=0x%04X "
                "ack=%u frames=%u WKC=%d/%d\n",
                ltx->status, ltx->last_sequence, ltx->frame_counter,
                wkc, expected_wkc);
        }
        osal_usleep(kCycleUs);
    }

    // MARK: same sequence and trajectory point are written to both slaves
    // before the single process-data send.
    for (int cycle = 0; run && !fault && cycle < mark_ms && !g_stop.load(); ++cycle) {
        stats.sample_cycle_start();
        int16_t x = triangle(static_cast<uint32_t>(cycle), amplitude);
        int16_t y = triangle(static_cast<uint32_t>(cycle + 500), amplitude);
        bool cycle_fire = fire;
        uint16_t cycle_duty = static_cast<uint16_t>(duty);
        uint16_t segment = 1;
        if (oled_demo) {
            // Six visible one-second phases:
            // OFF, 10%, OFF, 30%, OFF, 60%. The laser is not connected
            // during this commissioning demo; the PDO/status/OLED path is
            // exercised while the galvo follows the XY trajectory.
            const int phase = (cycle / 1000) % 6;
            cycle_fire = (phase & 1) != 0;
            cycle_duty = static_cast<uint16_t>(
                phase == 1 ? 100 : phase == 3 ? 300 : phase == 5 ? 600 : 0);
            segment = static_cast<uint16_t>(phase + 1);
        }
        if (xy2_demo) {
            // The restored galvo firmware generates an interpolation burst
            // when the command sequence changes. Hold each corner for 1 s
            // and change sequence only at a new corner; toggling the laser
            // halfway through the hold does not restart the XY2 burst.
            constexpr int hold_cycles = 1000;
            const int corner = (cycle / hold_cycles) & 3;
            static constexpr int8_t kCorners[4][2] = {
                {-1, -1}, {1, -1}, {1, 1}, {-1, 1}
            };
            x = static_cast<int16_t>(kCorners[corner][0] * amplitude);
            y = static_cast<int16_t>(kCorners[corner][1] * amplitude);
            if ((cycle % hold_cycles) == 0) ++sequence;
            cycle_fire = ((cycle % hold_cycles) >= hold_cycles / 2);
            cycle_duty = cycle_fire ? 300U : 0U;
            segment = static_cast<uint16_t>(corner + 1);
        } else {
            ++sequence;
        }
        set_joint_frame(grx, lrx, sequence, x, y, true, true, cycle_fire,
                        cycle_duty, segment);
        ecx_send_processdata(&g_ctx);
        const int wkc = ecx_receive_processdata(&g_ctx, EC_TIMEOUTRET);
        if (wkc < expected_wkc) {
            ++stats.wkc_errors;
            ++consecutive_wkc_errors;
        } else {
            consecutive_wkc_errors = 0;
        }
        const bool wkc_fatal = wkc < expected_wkc &&
            (!xy2_demo || consecutive_wkc_errors >= 5);
        if (wkc_fatal || (gtx->status & kGalvoStale) != 0 ||
            (ltx->status & kLaserFaultMask) != 0) {
            std::printf(
                "MARK FAULT cycle=%d seq=%u WKC=%d/%d "
                "G{status=0x%04X ack=%u frames=%u} "
                "L{status=0x%04X ack=%u frames=%u faults=%s%s}\n",
                cycle, sequence, wkc, expected_wkc,
                gtx->status, gtx->last_sequence, gtx->frame_counter,
                ltx->status, ltx->last_sequence, ltx->frame_counter,
                (ltx->status & 0x0100) ? "SEQUENCE " : "",
                (ltx->status & 0x0200) ? "TIMEOUT" : "");
            fault = true;
            break;
        }
        if ((cycle % 200) == 0) {
            std::printf("seq=%u xy=(%d,%d) G{0x%04X ack=%u} "
                        "L{0x%04X ack=%u duty=%d}%s\n",
                        sequence, x, y, gtx->status, gtx->last_sequence,
                        ltx->status, ltx->last_sequence,
                        cycle_fire ? cycle_duty : 0,
                        (ltx->status & kLaserEmitting) ? " EMITTING" : "");
        }
        osal_usleep(kCycleUs);
    }

    // STOPPING: first remove laser request while keeping galvo enabled.
    for (int i = 0; i < 50; ++i) {
        set_joint_frame(grx, lrx, ++sequence, 0, 0, true, false, false, 0, 0);
        ecx_send_processdata(&g_ctx);
        ecx_receive_processdata(&g_ctx, EC_TIMEOUTRET);
        if ((ltx->status & kLaserEmitting) == 0 && i >= 10) break;
        osal_usleep(kCycleUs);
    }
    // Only after light is off, disable the galvo command.
    for (int i = 0; i < 20; ++i) {
        set_joint_frame(grx, lrx, ++sequence, 0, 0, false, false, false, 0, 0);
        ecx_send_processdata(&g_ctx);
        ecx_receive_processdata(&g_ctx, EC_TIMEOUTRET);
        osal_usleep(kCycleUs);
    }

    g_ctx.slavelist[0].state = EC_STATE_SAFE_OP;
    ecx_writestate(&g_ctx, 0);
    ecx_close(&g_ctx);
    stats.print();
    std::printf("Laser OFF, galvo disabled. Result: %s\n", fault ? "FAULT" : "OK");
    return finish(fault ? 7 : 0);
}
