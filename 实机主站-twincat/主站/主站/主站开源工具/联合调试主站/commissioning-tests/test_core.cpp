#include "test_core.hpp"
#include <algorithm>
#include <cstring>
#include <iomanip>
#include <sstream>

namespace commissioning {
namespace {
double number(const std::string& s) {
    size_t used = 0;
    double v = std::stod(s, &used);
    if (used != s.size() || !std::isfinite(v)) throw std::runtime_error("Invalid finite number: " + s);
    return v;
}
int integer(const std::string& s) {
    const double v = number(s);
    if (v != std::floor(v) || v < INT32_MIN || v > INT32_MAX)
        throw std::runtime_error("Invalid integer: " + s);
    return static_cast<int>(v);
}
uint32_t identifier(const std::string& s) {
    if (s.empty() || s[0] == '-' || s[0] == '+') throw std::runtime_error("Invalid ID: " + s);
    size_t used = 0;
    const auto v = std::stoull(s, &used, s.rfind("0x", 0) == 0 ? 16 : 10);
    if (used != s.size() || v > UINT32_MAX) throw std::runtime_error("Invalid ID: " + s);
    return static_cast<uint32_t>(v);
}
bool supplied(const Options& o, const std::string& s) {
    return std::find(o.supplied.begin(), o.supplied.end(), s) != o.supplied.end();
}
void need(bool condition, const std::string& why) {
    if (!condition) throw std::runtime_error(why);
}
} // namespace

Options parse_options(Kind kind, int argc, char** argv) {
    Options o; o.kind = kind; o.help = argc == 1;
    bool mode_seen = false;
    for (int i = 1; i < argc; ++i) {
        const std::string a = argv[i];
        need(!supplied(o, a), "Duplicate option: " + a);
        o.supplied.push_back(a);
        auto value = [&]() -> std::string {
            if (++i >= argc) throw std::runtime_error("Missing value for " + a);
            return argv[i];
        };
        if (a == "--help") o.help = true;
        else if (a == "--list-adapters") o.list_adapters = true;
        else if (a == "--dry-run" || a == "--scan" || a == "--monitor" || a == "--run") {
            need(!mode_seen, "Select exactly one of --dry-run/--scan/--monitor/--run");
            mode_seen = true;
            o.mode = a == "--scan" ? Mode::Scan : a == "--monitor" ? Mode::Monitor :
                a == "--run" ? Mode::Run : Mode::DryRun;
        } else if (a == "--ifname") o.ifname = value();
        else if (a == "--log") o.log_path = value();
        else if (a == "--galvo-slave") o.galvo_slave = integer(value());
        else if (a == "--axis-slave") o.axis_slave = integer(value());
        else if (a == "--cycles") o.cycles = integer(value());
        else if (a == "--cycle-us") o.cycle_us = integer(value());
        else if (a == "--period-s") o.period_s = number(value());
        else if (a == "--pattern") o.pattern = value();
        else if (a == "--amplitude-code") o.amplitude_code = integer(value());
        else if (a == "--galvo-limit-code") o.galvo_limit = integer(value());
        else if (a == "--max-jitter-us") o.max_jitter_us = integer(value());
        else if (a == "--coupling") o.coupling = value();
        else if (a == "--axis-counts-per-mm") o.axis_counts_per_mm = number(value());
        else if (a == "--galvo-codes-per-mm") o.galvo_codes_per_mm = number(value());
        else if (a == "--axis-amplitude-mm") o.axis_amplitude_mm = number(value());
        else if (a == "--galvo-amplitude-mm") o.galvo_amplitude_mm = number(value());
        else if (a == "--axis-limit-mm") o.axis_limit_mm = number(value());
        else if (a == "--max-speed-mm-s") o.max_speed_mm_s = number(value());
        else if (a == "--max-following-error-mm") o.following_error_mm = number(value());
        else if (a == "--axis-vendor") o.axis_vendor = identifier(value());
        else if (a == "--axis-product") o.axis_product = identifier(value());
        else if (a == "--axis-dc") o.axis_dc = true;
        else throw std::runtime_error("Unknown option: " + a);
    }
    if (kind == Kind::Joint && (o.mode == Mode::Run || o.mode == Mode::Monitor)) o.axis_dc = true;
    validate(o);
    return o;
}

void validate(const Options& o) {
    if (o.help || o.list_adapters) return;
    need(o.cycle_us >= 1000 && o.cycle_us <= 10000, "--cycle-us must be 1000..10000");
    need(o.period_s >= 1 && o.period_s <= 120 && std::isfinite(o.period_s), "--period-s must be 1..120");
    need(o.cycles >= 1 && o.cycles <= 100 && o.cycles * o.period_s <= 300, "Test duration must be <= 300 seconds");
    need(o.galvo_limit >= 1 && o.galvo_limit <= 32767, "--galvo-limit-code must be 1..32767");
    need(o.max_jitter_us >= 50 && o.max_jitter_us <= 100000, "Invalid --max-jitter-us (50..100000)");
    need(o.galvo_slave >= 0 && o.galvo_slave < 200 && o.axis_slave >= 0 && o.axis_slave < 200, "Invalid slave index");
    need(o.mode == Mode::DryRun || !o.ifname.empty(), "Hardware modes require --ifname");
    if (o.kind == Kind::Galvo) {
        for (const auto& a : o.supplied)
            need(a.rfind("--axis-", 0) != 0 && a != "--coupling" && a != "--galvo-codes-per-mm" &&
                 a != "--galvo-amplitude-mm" && a != "--max-speed-mm-s" && a != "--max-following-error-mm",
                 "Joint-only option in galvo_test: " + a);
        need(o.pattern == "x" || o.pattern == "y" || o.pattern == "circle", "--pattern must be x, y or circle");
        need(o.amplitude_code >= 0 && o.amplitude_code <= o.galvo_limit, "Amplitude exceeds galvo code limit");
        if (o.mode == Mode::Run) need(supplied(o, "--amplitude-code"), "--run requires explicit --amplitude-code");
    } else {
        need(!supplied(o, "--pattern") && !supplied(o, "--amplitude-code"), "Use joint motion parameters, not --pattern/--amplitude-code");
        need(o.coupling == "split" || o.coupling == "hold-world", "--coupling must be split or hold-world");
        if (o.mode == Mode::Scan) return;
        need(o.cycle_us % 250 == 0, "CL3B cycle must be a multiple of 250 us");
        if (o.mode != Mode::DryRun) need(o.axis_slave > 0 && o.axis_slave != o.galvo_slave, "Select a distinct --axis-slave");
        if (o.mode == Mode::Monitor) return;
        need(std::isfinite(o.axis_counts_per_mm) && o.axis_counts_per_mm != 0, "Supply calibrated --axis-counts-per-mm (signed, nonzero)");
        need(std::isfinite(o.galvo_codes_per_mm) && o.galvo_codes_per_mm != 0, "Supply calibrated --galvo-codes-per-mm (signed, nonzero)");
        need(std::isfinite(o.axis_limit_mm) && o.axis_limit_mm > 0 && o.max_speed_mm_s > 0 && o.following_error_mm > 0,
             "Travel, speed and following-error limits must be positive");
        need(std::isfinite(o.max_speed_mm_s) && std::isfinite(o.following_error_mm), "Limits must be finite");
        need(std::isfinite(o.axis_amplitude_mm) && std::isfinite(o.galvo_amplitude_mm), "Amplitudes must be finite");
        need(std::abs(o.axis_amplitude_mm) + o.following_error_mm <= o.axis_limit_mm, "Axis amplitude + following-error margin exceeds travel limit");
        need(6 * std::abs(o.axis_amplitude_mm) / o.period_s <= o.max_speed_mm_s, "Conservative peak speed bound (6*A/period) exceeds --max-speed-mm-s");
        checked_position(0, o.axis_amplitude_mm, o.axis_counts_per_mm);
        const double g = o.coupling == "hold-world" ? o.axis_limit_mm : std::abs(o.galvo_amplitude_mm);
        checked_code(std::abs(g * o.galvo_codes_per_mm), o.galvo_limit);
        if (o.mode == Mode::Run) {
            need(o.max_jitter_us <= o.cycle_us, "CSP lateness limit must not exceed one bus cycle");
            need(o.axis_dc, "CL3B CSP requires DC Sync0");
            for (const std::string a : {"--axis-vendor", "--axis-product", "--axis-amplitude-mm",
                 "--axis-limit-mm", "--max-speed-mm-s", "--max-following-error-mm", "--galvo-limit-code"})
                need(supplied(o, a), "--run requires explicit " + a);
            if (o.coupling == "split") need(supplied(o, "--galvo-amplitude-mm"), "Split run requires --galvo-amplitude-mm");
        }
    }
}

std::string help_text(Kind kind) {
    std::string s = kind == Kind::Galvo ? "galvo_test" : "galvo_axis_test";
    s += R"( --dry-run|--scan|--monitor|--run [options]
No arguments: show help. Default mode with options: dry-run (NO network).
--list-adapters              List Npcap adapters without sending EtherCAT frames
--ifname <Npcap name>        Required for hardware modes
--galvo-slave <index>        1-based; default auto-detect exact original identity
--cycles <N>                Full out-and-back periods, default 2
--period-s <seconds>        Period >=1, default 4 (total <=300 s)
--cycle-us <us>             1000..10000, default 1000
--galvo-limit-code <N>      Signed command magnitude limit, default 1000
--max-jitter-us <us>        Abort if host lateness exceeds limit, default 1000
--log <path.csv>            New file only; default timestamped file under logs/
Scan requests INIT/PREOP; monitor requests OP but keeps application outputs disabled.
Only --run enables motion. Use an idle, isolated test bus.
)";
    if (kind == Kind::Galvo) s += R"(--pattern x|y|circle        Default x; smooth zero-start/zero-end trajectory
--amplitude-code <N>        Default 100 offline; mandatory with --run
)";
    else s += R"(--axis-slave <index>        Required for monitor/run
--axis-vendor <0x...>       Mandatory exact identity check with --run
--axis-product <0x...>      Mandatory exact identity check with --run
--axis-counts-per-mm <v>    Calibrated signed scale, mandatory for dry-run/run
--galvo-codes-per-mm <v>    Calibrated signed X scale, mandatory for dry-run/run
--axis-amplitude-mm <v>    Relative excursion; mandatory with --run
--galvo-amplitude-mm <v>   Split-mode excursion; mandatory with split --run
--coupling split|hold-world  Default split; hold-world uses previous valid axis feedback
--axis-limit-mm <v>        Relative travel limit about captured start; required with --run
--max-speed-mm-s <v>       Planned axis speed limit; required with --run
--max-following-error-mm <v>  Required with --run
--axis-dc                  Automatic in joint monitor/run (CL3B CSP requires DC)
Axis PDO: 6040:00/607A:00/6060:00 out; 6041:00/6064:00/6061:00 in.
Only padding may accompany these axis OUTPUT objects; arbitrary input extras allowed.
No PDO remapping, homing, EEPROM writes or automatic fault reset.
)";
    return s;
}

double shape(double time_s, double period_s, int cycles) {
    if (time_s <= 0 || time_s >= period_s * cycles) return 0;
    const int turn = static_cast<int>(time_s / period_s);
    const double u = (time_s - turn * period_s) / period_s;
    // C2 smooth at every period boundary; amplitude = 1 at u=0.5.
    const double b = 64 * u*u*u * (1-u)*(1-u)*(1-u);
    return (turn % 2 == 0) ? b : -b;
}
int16_t checked_code(double value, int limit) {
    need(std::isfinite(value) && limit > 0 && limit <= 32767 && std::abs(value) <= limit,
         "Galvo command exceeds code limit; refusing saturation");
    return static_cast<int16_t>(std::llround(value));
}
int32_t checked_position(int32_t origin, double mm, double counts_per_mm) {
    const double delta = mm * counts_per_mm;
    need(std::isfinite(delta) && delta >= -4294967295.0 && delta <= 4294967295.0, "Axis conversion overflow");
    const int64_t target = static_cast<int64_t>(origin) + std::llround(delta);
    need(target >= INT32_MIN && target <= INT32_MAX, "Axis target overflows INT32");
    return static_cast<int32_t>(target);
}
void check_axis(double command_mm, double actual_mm, const Options& o) {
    need(std::isfinite(command_mm) && std::isfinite(actual_mm), "Nonfinite axis position");
    need(std::abs(command_mm) <= o.axis_limit_mm && std::abs(actual_mm) <= o.axis_limit_mm,
         "Axis relative travel limit exceeded");
    need(std::abs(command_mm - actual_mm) <= o.following_error_mm, "Axis following error exceeded");
}
bool operation_enabled(uint16_t status) { return (status & 0x006f) == 0x0027; }
uint16_t enable_controlword(uint16_t status, int8_t mode) {
    need((status & 0x0008) == 0, "Axis fault/fault reaction: manual diagnosis required; no automatic fault reset");
    switch (status & 0x006f) {
        case 0x0040: return 0x0006;
        case 0x0021: return 0x0007;
        case 0x0023: return mode == 8 ? 0x000f : 0x0007;
        case 0x0027: need(mode == 8, "Axis mode display is not CSP (8)"); return 0x000f;
        case 0x0000: return 0x0000;
        default: throw std::runtime_error("Unexpected CiA402 state (including quick-stop); refusing automatic recovery");
    }
}
Command sample(const Options& o, double time_s, double actual_axis_mm) {
    Command c;
    const double b = shape(time_s, o.period_s, o.cycles);
    if (o.kind == Kind::Galvo) {
        const double a = b * o.amplitude_code;
        if (o.pattern == "x") c.x = checked_code(a, o.galvo_limit);
        else if (o.pattern == "y") c.y = checked_code(a, o.galvo_limit);
        else {
            const double phase = 6.283185307179586 * time_s / o.period_s;
            c.x = checked_code(a * std::cos(phase), o.galvo_limit);
            c.y = checked_code(a * std::sin(phase), o.galvo_limit);
        }
    } else {
        c.axis_mm = o.axis_amplitude_mm * b;
        c.galvo_x_mm = o.coupling == "hold-world" ? -actual_axis_mm : o.galvo_amplitude_mm * b;
        c.x = checked_code(c.galvo_x_mm * o.galvo_codes_per_mm, o.galvo_limit);
    }
    return c;
}

Entry Mapping::require(uint16_t index, uint8_t sub, uint8_t width) const {
    const Entry* found = nullptr;
    for (const auto& e : entries) if (e.index == index && e.sub == sub) {
        need(found == nullptr, "Duplicate required PDO entry");
        need(e.bits == width, "Required PDO entry has incorrect bit width");
        found = &e;
    }
    if (!found) {
        std::ostringstream m; m << "Missing PDO entry 0x" << std::hex << index << ":" << int(sub);
        throw std::runtime_error(m.str());
    }
    return *found;
}
void validate_axis_output(const Mapping& m) {
    m.require(0x6040,0,16); m.require(0x607a,0,32); m.require(0x6060,0,8);
    for (const auto& e : m.entries)
        need(e.index == 0 || (e.sub == 0 && (e.index == 0x6040 || e.index == 0x607a || e.index == 0x6060)),
             "Unsupported extra axis OUTPUT PDO entry; configure a dedicated CSP mapping first");
}
void validate_galvo(const Mapping& rx, const Mapping& tx) {
    need(rx.bits == 64 && tx.bits == 48 && rx.entries.size() == 4 && tx.entries.size() == 3,
         "Galvo requires exactly original 8-byte Rx / 6-byte Tx mapping");
    for (uint8_t sub = 1; sub <= 4; ++sub)
        need(rx.require(0x7010,sub,16).bit_offset == size_t(sub-1)*16, "Wrong galvo Rx field order");
    for (uint8_t sub = 1; sub <= 3; ++sub)
        need(tx.require(0x6000,sub,16).bit_offset == size_t(sub-1)*16, "Wrong galvo Tx field order");
}
uint32_t read_bits(const uint8_t* p, size_t size, const Entry& e) {
    need(p && e.bits >= 1 && e.bits <= 32 && e.bit_offset <= size*8 && e.bits <= size*8-e.bit_offset,
         "PDO read outside buffer");
    uint32_t v = 0;
    for (size_t i=0; i<e.bits; ++i) v |= uint32_t((p[(e.bit_offset+i)/8] >> ((e.bit_offset+i)%8)) & 1u) << i;
    return v;
}
void write_bits(uint8_t* p, size_t size, const Entry& e, uint32_t v) {
    need(p && e.bits >= 1 && e.bits <= 32 && e.bit_offset <= size*8 && e.bits <= size*8-e.bit_offset,
         "PDO write outside buffer");
    for (size_t i=0; i<e.bits; ++i) {
        const size_t b=e.bit_offset+i;
        const uint8_t mask=static_cast<uint8_t>(1u << (b%8));
        p[b/8]=static_cast<uint8_t>((p[b/8] & ~mask) | (((v >> i)&1u) ? mask : 0));
    }
}
int32_t signed32(uint32_t raw) { int32_t result; std::memcpy(&result,&raw,4); return result; }
void AckWatch::update(double t, uint16_t sent, uint16_t ack, int cycle_us) {
    if (!started_) { started_=true; previous_=ack; last_progress_=t; }
    if (ack != previous_) { previous_=ack; last_progress_=t; }
    const auto lag=static_cast<uint16_t>(sent-ack);
    need(t-last_progress_ <= 0.1, "Galvo acknowledgement frozen for >100 ms");
    if (t > 0.1) need(lag <= 100000/cycle_us+4, "Galvo acknowledgement outside recent sequence window");
}
} // namespace commissioning
