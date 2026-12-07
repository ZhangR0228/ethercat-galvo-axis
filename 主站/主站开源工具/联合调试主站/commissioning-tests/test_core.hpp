#pragma once
#include <cmath>
#include <cstdint>
#include <limits>
#include <stdexcept>
#include <string>
#include <vector>

namespace commissioning {
enum class Kind { Galvo, Joint };
enum class Mode { DryRun, Scan, Monitor, Run };

struct Options {
    Kind kind = Kind::Galvo;
    Mode mode = Mode::DryRun;
    bool help = false, list_adapters = false, axis_dc = false;
    std::string ifname, log_path, pattern = "x", coupling = "split";
    int galvo_slave = 0, axis_slave = 0, cycles = 2, cycle_us = 1000;
    int galvo_limit = 1000, amplitude_code = 100, max_jitter_us = 1000;
    double period_s = 4.0;
    double axis_counts_per_mm = std::numeric_limits<double>::quiet_NaN();
    double galvo_codes_per_mm = std::numeric_limits<double>::quiet_NaN();
    double axis_amplitude_mm = 0.2, galvo_amplitude_mm = 0.1;
    double axis_limit_mm = 1.0, max_speed_mm_s = 1.0, following_error_mm = 0.1;
    uint32_t axis_vendor = 0, axis_product = 0;
    std::vector<std::string> supplied;
};

Options parse_options(Kind kind, int argc, char** argv);
void validate(const Options& o);
std::string help_text(Kind kind);
double shape(double time_s, double period_s, int cycles);
int16_t checked_code(double value, int limit);
int32_t checked_position(int32_t origin, double mm, double counts_per_mm);
void check_axis(double command_mm, double actual_mm, const Options& o);
bool operation_enabled(uint16_t status);
uint16_t enable_controlword(uint16_t status, int8_t mode);

struct Command {
    int16_t x = 0, y = 0;
    double axis_mm = 0, galvo_x_mm = 0, galvo_y_mm = 0;
};
Command sample(const Options& o, double time_s, double actual_axis_mm = 0);

// PDO offsets are discovered from 1C12/1C13, never assumed from byte count.
struct Entry {
    uint16_t index;
    uint8_t sub, bits;
    size_t bit_offset;
};
struct Mapping {
    std::vector<Entry> entries;
    size_t bits = 0;
    Entry require(uint16_t index, uint8_t sub, uint8_t width) const;
};
void validate_axis_output(const Mapping& mapping);
void validate_galvo(const Mapping& rx, const Mapping& tx);
uint32_t read_bits(const uint8_t* data, size_t size, const Entry& e);
void write_bits(uint8_t* data, size_t size, const Entry& e, uint32_t value);
int32_t signed32(uint32_t raw);

class AckWatch {
    double last_progress_ = 0;
    uint16_t previous_ = 0;
    bool started_ = false;
public:
    void update(double time_s, uint16_t sent, uint16_t ack, int cycle_us);
};
} // namespace commissioning
