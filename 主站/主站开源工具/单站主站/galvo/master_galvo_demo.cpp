#include <atomic>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <csignal>
#include <string>

extern "C" {
#include "soem/soem.h"
}

namespace {

constexpr int kIoMapSize = 4096;
constexpr int kCycleUs = 1000;
constexpr uint32_t kGalvoProductCode = 0x26483052;
constexpr uint16_t kControlEnable = 0x0001;
constexpr uint16_t kStatusEnabled = 0x0001;
constexpr uint16_t kStatusStale = 0x0002;

#pragma pack(push, 1)
struct GalvoRxPdo {
    int16_t x_code;          // 0x7010:01
    int16_t y_code;          // 0x7010:02
    uint16_t sequence;       // 0x7010:03
    uint16_t control_flags;  // 0x7010:04
};

struct GalvoTxPdo {
    uint16_t status;         // 0x6000:01
    uint16_t last_sequence;  // 0x6000:02
    uint16_t frame_counter;  // 0x6000:03
};
#pragma pack(pop)

static_assert(sizeof(GalvoRxPdo) == 8, "Galvo RxPDO must be 8 bytes");
static_assert(sizeof(GalvoTxPdo) == 6, "Galvo TxPDO must be 6 bytes");

std::atomic_bool g_stop{false};
char g_iomap[kIoMapSize]{};
ecx_contextt g_ctx{};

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

bool enter_operational(int target_slave)
{
    g_ctx.slavelist[0].state = EC_STATE_SAFE_OP;
    ecx_writestate(&g_ctx, 0);
    ecx_statecheck(&g_ctx, 0, EC_STATE_SAFE_OP, EC_TIMEOUTSTATE * 4);

    for (int i = 0; i < 10; ++i) {
        ecx_send_processdata(&g_ctx);
        ecx_receive_processdata(&g_ctx, EC_TIMEOUTRET);
        osal_usleep(kCycleUs);
    }
    g_ctx.slavelist[target_slave].state = EC_STATE_OPERATIONAL;
    ecx_writestate(&g_ctx, static_cast<uint16_t>(target_slave));

    for (int retry = 0; retry < 2000; ++retry) {
        ecx_send_processdata(&g_ctx);
        ecx_receive_processdata(&g_ctx, EC_TIMEOUTRET);
        if ((retry % 10) == 0) {
            const uint16_t state = ecx_statecheck(
                &g_ctx, static_cast<uint16_t>(target_slave),
                EC_STATE_OPERATIONAL, 1000);
            if (state == EC_STATE_OPERATIONAL) return true;
            ecx_readstate(&g_ctx);
            auto& target = g_ctx.slavelist[target_slave];
            if (target.state == EC_STATE_SAFE_OP &&
                target.ALstatuscode == 0) {
                target.state = EC_STATE_OPERATIONAL;
                ecx_writestate(&g_ctx, static_cast<uint16_t>(target_slave));
            }
        }
        osal_usleep(kCycleUs);
    }

    ecx_readstate(&g_ctx);
    for (int slave = 1; slave <= g_ctx.slavecount; ++slave) {
        std::printf("slave %d state=0x%02X AL=0x%04X (%s)\n",
                    slave, g_ctx.slavelist[slave].state, g_ctx.slavelist[slave].ALstatuscode,
                    ec_ALstatuscode2string(g_ctx.slavelist[slave].ALstatuscode));
    }
    return false;
}

int16_t triangle_position(uint32_t cycle, int amplitude)
{
    constexpr uint32_t period = 2000; // 2 seconds at 1 kHz
    const uint32_t phase = cycle % period;
    const int32_t span = amplitude * 2;
    const int32_t value = phase < period / 2
        ? -amplitude + (span * static_cast<int32_t>(phase)) / (period / 2)
        : amplitude - (span * static_cast<int32_t>(phase - period / 2)) / (period / 2);
    return static_cast<int16_t>(value);
}

} // namespace

int main(int argc, char** argv)
{
    if (argc < 2) {
        std::printf("Usage: %s <Npcap adapter> [--enable] [--cycles N] [--amplitude N]\n", argv[0]);
        std::puts("Without --enable the demo communicates with the slave but keeps XY2 disabled.");
        list_adapters();
        return 1;
    }

    const char* adapter = argv[1];
    bool enable = false;
    int cycles = 10000;
    int amplitude = 1000;
    for (int i = 2; i < argc; ++i) {
        if (std::strcmp(argv[i], "--enable") == 0) {
            enable = true;
        } else if (std::strcmp(argv[i], "--cycles") == 0 && i + 1 < argc) {
            cycles = std::atoi(argv[++i]);
        } else if (std::strcmp(argv[i], "--amplitude") == 0 && i + 1 < argc) {
            amplitude = std::atoi(argv[++i]);
        } else {
            std::printf("Unknown argument: %s\n", argv[i]);
            return 1;
        }
    }
    if (cycles <= 0 || amplitude < 0 || amplitude > 32767) {
        std::puts("Invalid cycles/amplitude.");
        return 1;
    }

    std::signal(SIGINT, on_signal);
    if (!ecx_init(&g_ctx, adapter)) {
        std::printf("ec_init failed: %s\n", adapter);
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
    int galvo = 0;
    std::printf("Found %d slave(s):\n", g_ctx.slavecount);
    for (int i = 1; i <= g_ctx.slavecount; ++i) {
        const auto& slave = g_ctx.slavelist[i];
        std::printf("  slave %d: %s product=0x%08X Rx=%u Tx=%u\n",
                    i, slave.name, slave.eep_id, slave.Obits, slave.Ibits);
        if (slave.eep_id == kGalvoProductCode) galvo = i;
    }
    if (galvo == 0) {
        std::puts("Galvo slave product 0x26483052 was not found.");
        ecx_close(&g_ctx);
        return 4;
    }

    if (g_ctx.slavelist[galvo].Obits != 64 ||
        g_ctx.slavelist[galvo].Ibits != 48) {
        std::printf("PDO mismatch: expected RxPDO=64 bits and TxPDO=48 bits.\n");
        ecx_close(&g_ctx);
        return 4;
    }

    auto* rx = reinterpret_cast<GalvoRxPdo*>(g_ctx.slavelist[galvo].outputs);
    const auto* tx =
        reinterpret_cast<const GalvoTxPdo*>(g_ctx.slavelist[galvo].inputs);
    std::memset(rx, 0, sizeof(*rx));

    if (!enter_operational(galvo)) {
        std::puts("Failed to enter OP.");
        ecx_close(&g_ctx);
        return 5;
    }

    const int expected_wkc =
        g_ctx.grouplist[0].outputsWKC * 2 + g_ctx.grouplist[0].inputsWKC;
    uint16_t sequence = 0;
    std::printf("OP reached, expected WKC=%d, output=%s\n",
                expected_wkc, enable ? "ENABLED" : "SAFE/DISABLED");

    for (int cycle = 0; cycle < cycles && !g_stop.load(); ++cycle) {
        const int16_t x = triangle_position(static_cast<uint32_t>(cycle), amplitude);
        const int16_t y = triangle_position(static_cast<uint32_t>(cycle + 500), amplitude);
        rx->x_code = x;
        rx->y_code = y;
        rx->sequence = ++sequence;
        rx->control_flags = enable ? kControlEnable : 0;

        ecx_send_processdata(&g_ctx);
        const int wkc = ecx_receive_processdata(&g_ctx, EC_TIMEOUTRET);
        if (wkc < expected_wkc) {
            std::printf("WKC error at cycle %d: %d < %d\n", cycle, wkc, expected_wkc);
        }

        if ((cycle % 200) == 0) {
            std::printf("cycle=%d cmd=(%d,%d) seq=%u status=0x%04X ack=%u frame=%u%s%s\n",
                        cycle, x, y, sequence, tx->status, tx->last_sequence,
                        tx->frame_counter,
                        (tx->status & kStatusEnabled) ? " ENABLED" : "",
                        (tx->status & kStatusStale) ? " STALE" : "");
        }
        osal_usleep(kCycleUs);
    }

    // Send several explicit disable frames before leaving OP.
    for (int i = 0; i < 10; ++i) {
        rx->x_code = 0;
        rx->y_code = 0;
        rx->sequence = ++sequence;
        rx->control_flags = 0;
        ecx_send_processdata(&g_ctx);
        ecx_receive_processdata(&g_ctx, EC_TIMEOUTRET);
        osal_usleep(kCycleUs);
    }

    g_ctx.slavelist[0].state = EC_STATE_SAFE_OP;
    ecx_writestate(&g_ctx, 0);
    ecx_close(&g_ctx);
    std::puts("Galvo disabled; master closed.");
    return 0;
}
