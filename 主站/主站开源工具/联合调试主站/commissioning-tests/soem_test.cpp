#include "soem_test.hpp"
#include <algorithm>
#include <atomic>
#include <chrono>
#include <cstdio>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <memory>
#include <sstream>
#include <thread>
#include <windows.h>
#include <mmsystem.h>
extern "C" {
#include "soem/soem.h"
}

namespace commissioning {
namespace {
using Clock = std::chrono::steady_clock;
using namespace std::chrono;
std::atomic_bool interrupted{false};
BOOL WINAPI console_signal(DWORD event) {
    if (event == CTRL_C_EVENT || event == CTRL_BREAK_EVENT) { interrupted = true; return TRUE; }
    return FALSE;
}
void require(bool ok, const std::string& message) {
    if (!ok) throw std::runtime_error(message);
}
void cancel_check() { require(!interrupted, "Interrupted; requesting stop"); }
std::string hex(uint32_t n) {
    std::ostringstream s; s << "0x" << std::hex << std::uppercase << n; return s.str();
}
struct TimerResolution {
    bool active = timeBeginPeriod(1) == TIMERR_NOERROR;
    ~TimerResolution() { if (active) timeEndPeriod(1); }
};
// Absolute host deadlines, with bounded DC phase correction. Never skip trajectory
// points to catch up. This is a Windows commissioning loop, not a realtime task.
class Pacer {
    Clock::time_point next_ = Clock::now();
    int us_, limit_;
    int64_t integral_ = 0;
public:
    Pacer(int us, int limit) : us_(us), limit_(limit) {}
    double wait(int64_t dc = 0) {
        int64_t correction = 0;
        if (dc) {
            const int64_t period = int64_t(us_) * 1000;
            // Aim for process data halfway between Sync0 events.
            int64_t delta = (dc - period/2) % period;
            if (delta > period/2) delta -= period;
            if (delta < -period/2) delta += period;
            integral_ = std::clamp(integral_ + (delta > 0 ? 1 : delta < 0 ? -1 : 0), int64_t(-10000), int64_t(10000));
            correction = std::clamp(-delta/100 - integral_/20, -period/100, period/100);
        }
        next_ += microseconds(us_) + nanoseconds(correction);
        const auto coarse = next_ - microseconds(150);
        if (Clock::now() < coarse) std::this_thread::sleep_until(coarse);
        while (Clock::now() < next_) { if (interrupted) cancel_check(); std::this_thread::yield(); }
        cancel_check();
        const double late = duration<double, std::micro>(Clock::now()-next_).count();
        require(late <= limit_, "Host deadline missed (" + std::to_string(late) + " us); stopping without catch-up burst");
        // Rebase after lateness so the following interval is not shortened to
        // recover lost host time. DC correction remains limited to 1% per cycle.
        next_=Clock::now();
        return late;
    }
};

struct Feedback {
    uint16_t status = 0, ack = 0, frames = 0, axis_status = 0;
    int32_t position = 0;
    int8_t mode = 0;
};
struct Row {
    const char* stage = "trajectory";
    double plan = 0, wall = 0, late = 0;
    Command command;
    Feedback feedback;
    int wkc = 0;
    bool valid = false;
    uint16_t seq = 0, cw = 0;
    int32_t target = 0;
    double actual_mm = 0, galvo_mm = 0, world_estimate = 0;
};
// Reserve before OP; flush after stopping, keeping disk I/O out of the cyclic loop.
class Log {
    std::filesystem::path path_;
    FILE* file_ = nullptr;
    bool joint_, simulated_;
public:
    std::vector<Row> rows;
    explicit Log(const Options& o) : joint_(o.kind == Kind::Joint), simulated_(o.mode == Mode::DryRun) {
        if (!o.log_path.empty()) path_ = o.log_path;
        else {
            const auto ticks = duration_cast<microseconds>(system_clock::now().time_since_epoch()).count();
            path_ = std::filesystem::path("logs") / ((joint_ ? "joint_" : "galvo_") +
                std::to_string(ticks) + "_" + std::to_string(GetCurrentProcessId()) + ".csv");
        }
        if (!path_.parent_path().empty()) std::filesystem::create_directories(path_.parent_path());
        // 'x' makes file creation exclusive, including competing processes.
        require(_wfopen_s(&file_, path_.c_str(), L"wx") == 0 && file_, "Cannot create NEW log file: " + path_.string());
        rows.reserve(static_cast<size_t>((o.period_s * o.cycles + 15) * 1e6 / o.cycle_us) + 10);
        std::cout << "CSV: " << std::filesystem::absolute(path_).string() << '\n';
    }
    ~Log() { if (file_) std::fclose(file_); }
    void save() {
        std::ostringstream s;
#ifdef COMMISSIONING_FAKE_NETWORK
        const char* source="fake_network";
#else
        const char* source=simulated_?"simulation":"hardware";
#endif
        s << "source,stage,plan_s,wall_s,lateness_us,wkc,valid,x_code,y_code,sequence,galvo_status,ack,frame_counter,controlword,axis_status,axis_mode,target_counts,actual_counts,command_axis_mm,actual_axis_mm,galvo_command_x_mm,world_x_estimate_mm\n";
        s << std::setprecision(12);
        for (const auto& r : rows) {
            s << source << ',' << r.stage << ',' << r.plan << ',' << r.wall << ',' << r.late
              << ',' << r.wkc << ',' << r.valid << ',' << r.command.x << ',' << r.command.y << ',' << r.seq
              << ',' << r.feedback.status << ',' << r.feedback.ack << ',' << r.feedback.frames << ',' << r.cw
              << ',' << r.feedback.axis_status << ',' << int(r.feedback.mode) << ',' << r.target << ',' << r.feedback.position
              << ',' << r.command.axis_mm << ',' << r.actual_mm << ',' << r.galvo_mm << ',' << r.world_estimate << '\n';
        }
        const auto data = s.str();
        require(std::fwrite(data.data(), 1, data.size(), file_) == data.size() && std::fflush(file_) == 0, "Cannot write CSV log");
        std::cout << "Saved " << rows.size() << " samples. World estimate uses commanded galvo position, not optical feedback.\n";
    }
};

class Bus {
    const Options& o_;
    std::unique_ptr<ecx_contextt> ctx_ = std::make_unique<ecx_contextt>();
    // Mapping preflight caps every slave to 4096 bits per direction and requires <=2 slaves.
    std::vector<uint8_t> iomap_ = std::vector<uint8_t>(1024*1024, 0);
    Mapping gr_, gt_, ar_, at_;
    int galvo_ = 0, axis_ = 0;
    bool open_ = false, mapped_ = false, dc_ = false, axis_owned_ = false;
    uint16_t seq_ = 0;
    int8_t output_mode_ = 0;
    int32_t target_ = 0;
    Command last_command_;
    uint32_t sdo(int slave, uint16_t index, uint8_t sub, int width = 0) {
        uint8_t data[4]{}; int size = 4;
        const int wkc = ecx_SDOread(ctx_.get(), static_cast<uint16_t>(slave), index, sub, FALSE, &size, data, EC_TIMEOUTRXM);
        require(wkc > 0 && size >= 1 && size <= 4 && (!width || size == width),
            "SDO read failed or size mismatch: slave " + std::to_string(slave) + " " + hex(index) + ":" + hex(sub));
        uint32_t value = 0;
        for (int i=0; i<size; ++i) value |= uint32_t(data[i]) << (8*i);
        return value;
    }
    Mapping mapping(int slave, uint16_t assignment) {
        Mapping m;
        const uint32_t count = sdo(slave, assignment, 0);
        require(count > 0 && count <= 16, "Invalid PDO assignment count");
        for (uint32_t p=1; p<=count; ++p) {
            const auto index = static_cast<uint16_t>(sdo(slave, assignment, static_cast<uint8_t>(p), 2));
            require(assignment == 0x1c12 ? index >= 0x1600 && index <= 0x17ff : index >= 0x1a00 && index <= 0x1bff,
                "Unexpected PDO mapping object");
            const uint32_t entries = sdo(slave, index, 0);
            require(entries <= 64, "Excessive PDO entry count");
            for (uint32_t n=1; n<=entries; ++n) {
                const uint32_t raw = sdo(slave, index, static_cast<uint8_t>(n), 4);
                Entry e{static_cast<uint16_t>(raw >> 16), static_cast<uint8_t>(raw >> 8), static_cast<uint8_t>(raw), m.bits};
                require(e.bits > 0 && m.bits + e.bits <= 4096, "Invalid/excessive PDO bit length");
                m.entries.push_back(e); m.bits += e.bits;
            }
        }
        require(m.bits > 0 && m.bits % 8 == 0, "This test requires byte-aligned total PDO size");
        return m;
    }
    static void print_map(const char* name, const Mapping& m) {
        std::cout << "  " << name << " " << m.bits << " bits:";
        for (const auto& e : m.entries)
            std::cout << ' ' << hex(e.index) << ':' << int(e.sub) << '/' << int(e.bits) << "@" << e.bit_offset;
        std::cout << '\n';
    }
    void put(int slave, const Mapping& m, uint16_t index, uint8_t sub, uint8_t bits, uint32_t v) {
        auto& s = ctx_->slavelist[slave]; write_bits(s.outputs, s.Obytes, m.require(index,sub,bits), v);
    }
    uint32_t get(int slave, const Mapping& m, uint16_t index, uint8_t sub, uint8_t bits) {
        auto& s = ctx_->slavelist[slave]; return read_bits(s.inputs, s.Ibytes, m.require(index,sub,bits));
    }
    bool galvo_identity(int i) const {
        const auto& s = ctx_->slavelist[i];
        return s.eep_man == 0xe0000002 && s.eep_id == 0x26483052 && s.eep_rev == 0x00010000;
    }
public:
    int expected_wkc = 0;
    int32_t origin = 0;
    explicit Bus(const Options& o) : o_(o) {}
    ~Bus() { stop(true); }
    void states() {
        if (!open_) return;
        ecx_readstate(ctx_.get());
        for (int i=1; i<=ctx_->slavecount; ++i) {
            const auto& s = ctx_->slavelist[i];
            std::cerr << "slave " << i << " state=" << hex(s.state) << " AL=" << hex(s.ALstatuscode)
                      << " " << ec_ALstatuscode2string(s.ALstatuscode) << '\n';
        }
        while (ecx_iserror(ctx_.get())) std::cerr << ecx_elist2string(ctx_.get());
    }
    void discover() {
        std::cout << "SOEM requests INIT/PREOP. Stop other masters on this test bus first.\n";
        require(ecx_init(ctx_.get(), o_.ifname.c_str()) > 0, "Cannot open Npcap adapter"); open_ = true;
        require(ecx_config_init(ctx_.get()) > 0, "No EtherCAT slave found");
        ecx_readstate(ctx_.get());
        for (int i=1; i<=ctx_->slavecount; ++i) {
            const auto& s = ctx_->slavelist[i];
            std::cout << '[' << i << "] " << s.name << " vendor=" << hex(s.eep_man) << " product=" << hex(s.eep_id)
                      << " revision=" << hex(s.eep_rev) << " state=" << hex(s.state) << " AL=" << hex(s.ALstatuscode) << '\n';
        }
    }
    void wait_for_preop() {
        // SOEM opens the mailbox only when the cached state of that slave is PREOP or higher.
        for (int i = 1; i <= ctx_->slavecount; ++i) {
            cancel_check();
            ecx_statecheck(ctx_.get(), static_cast<uint16_t>(i), EC_STATE_PRE_OP, EC_TIMEOUTSTATE);
            require(ctx_->slavelist[i].state == EC_STATE_PRE_OP,
                    "Slave " + std::to_string(i) + " must reach PREOP before reading CoE");
        }
    }
    void scan() {
        discover();
        wait_for_preop();
        bool failed = false;
        for (int i=1; i<=ctx_->slavecount; ++i) {
            try {
                print_map("Rx", mapping(i,0x1c12)); print_map("Tx", mapping(i,0x1c13));
                if (!galvo_identity(i)) {
                    std::cout << "  6041=" << hex(sdo(i,0x6041,0,2)) << " 6061=" << sdo(i,0x6061,0,1)
                              << " 6092:01 counts/rev=" << sdo(i,0x6092,1,4) << '\n';
                }
            } catch (const std::exception& e) { std::cerr << "slave " << i << ": " << e.what() << '\n'; failed = true; }
        }
        states();
        require(!failed, "Scan found slaves but some CoE reads failed; no OP or motion was requested");
    }
    void configure() {
        discover();
        require(ctx_->slavecount == (o_.kind == Kind::Galvo ? 1 : 2), "Use an isolated bus: exactly one galvo, or one galvo plus one axis");
        if (o_.galvo_slave) { galvo_ = o_.galvo_slave; require(galvo_ <= ctx_->slavecount && galvo_identity(galvo_), "Galvo identity does not match original 8/6-byte firmware"); }
        else for (int i=1; i<=ctx_->slavecount; ++i) if (galvo_identity(i)) { require(!galvo_, "Ambiguous galvo identity"); galvo_=i; }
        require(galvo_ != 0, "Original galvo identity not found (Vendor/ Product/ Revision must all match)");
        if (o_.kind == Kind::Joint) {
            axis_=o_.axis_slave;
            require(axis_ > 0 && axis_ <= ctx_->slavecount && axis_ != galvo_, "Invalid axis selection");
            const auto& s=ctx_->slavelist[axis_];
            if (o_.mode == Mode::Run) require(s.eep_man == o_.axis_vendor && s.eep_id == o_.axis_product, "Axis identity mismatch");
        }
        wait_for_preop();
        gr_=mapping(galvo_,0x1c12); gt_=mapping(galvo_,0x1c13);
        print_map("Galvo Rx",gr_); print_map("Galvo Tx",gt_); validate_galvo(gr_,gt_);
        if (axis_) {
            ar_=mapping(axis_,0x1c12); at_=mapping(axis_,0x1c13);
            print_map("Axis Rx",ar_); print_map("Axis Tx",at_); validate_axis_output(ar_);
            at_.require(0x6041,0,16); at_.require(0x6064,0,32); at_.require(0x6061,0,8);
            const auto state=static_cast<uint16_t>(sdo(axis_,0x6041,0,2));
            require(!operation_enabled(state), "Axis is already enabled; stop the existing controller before this test");
            origin=target_=signed32(sdo(axis_,0x6064,0,4));
            output_mode_=static_cast<int8_t>(sdo(axis_,0x6061,0,1));
            if (o_.mode == Mode::Run) {
                require((state & 0x0008) == 0, "Axis is faulted; diagnose/reset externally before running");
                require(signed32(sdo(axis_,0x60b0,0,4)) == 0, "Clear/resolve existing 60B0 position offset before testing");
                const auto stop_option=sdo(axis_,0x605a,0,2), deceleration=sdo(axis_,0x6085,0,4);
                std::cout << "Axis initial position=" << origin << " counts; 6092:01=" << sdo(axis_,0x6092,1,4)
                          << " counts/rev; 605A=" << stop_option << "; 6085=" << deceleration << " counts/s^2\n";
                require((stop_option == 2 || stop_option == 6) && deceleration > 0,
                    "This test requires quick-stop option 605A=2 or 6 and nonzero 6085; configure the drive first");
                require(o_.max_speed_mm_s * std::abs(o_.axis_counts_per_mm) / deceleration <= 1.0,
                    "Configured quick-stop ramp exceeds the test's one-second budget");
                checked_position(origin, std::abs(o_.axis_amplitude_mm), o_.axis_counts_per_mm);
                checked_position(origin,-std::abs(o_.axis_amplitude_mm), o_.axis_counts_per_mm);
                output_mode_=8;
            }
        }
        // Keep PREOP until safe output values and optional Sync0 have been prepared.
        ctx_->manualstatechange=1;
        const int bytes=ecx_config_map_group(ctx_.get(),iomap_.data(),0);
        require(bytes > 0 && static_cast<size_t>(bytes) <= iomap_.size(), "Invalid SOEM IO map size");
        auto verify=[&](int i, const Mapping& rx, const Mapping& tx) {
            const auto& s=ctx_->slavelist[i];
            require(s.Obits==rx.bits && s.Ibits==tx.bits && s.Ostartbit==0 && s.Istartbit==0 &&
                s.Obytes==rx.bits/8 && s.Ibytes==tx.bits/8 && s.outputs && s.inputs, "SOEM process image differs from inspected CoE mapping");
        };
        verify(galvo_,gr_,gt_); if (axis_) verify(axis_,ar_,at_);
        mapped_=true;
        output(Command{},false,0,target_);
        expected_wkc=ctx_->grouplist[0].outputsWKC*2+ctx_->grouplist[0].inputsWKC;
        require(expected_wkc>0,"Invalid expected WKC");
        if (o_.axis_dc) {
            require(axis_ && ctx_->slavelist[axis_].hasdc, "Axis does not advertise distributed clocks");
            require(ecx_configdc(ctx_.get()) != 0, "Cannot configure distributed clocks");
            ecx_dcsync0(ctx_.get(),static_cast<uint16_t>(axis_),TRUE,static_cast<uint32_t>(o_.cycle_us*1000),0);
            dc_=true;
            uint8_t active=0; uint32_t period=0;
            const auto address=ctx_->slavelist[axis_].configadr;
            require(ecx_FPRD(&ctx_->port,address,ECT_REG_DCSYNCACT,sizeof(active),&active,EC_TIMEOUTRET)>0 &&
                ecx_FPRD(&ctx_->port,address,ECT_REG_DCCYCLE0,sizeof(period),&period,EC_TIMEOUTRET)>0 &&
                (active&3)==3 && etohl(period)==static_cast<uint32_t>(o_.cycle_us*1000), "DC Sync0 register verification failed");
        }
        ctx_->slavelist[0].state=EC_STATE_SAFE_OP; ecx_writestate(ctx_.get(),0);
        require(ecx_statecheck(ctx_.get(),0,EC_STATE_SAFE_OP,EC_TIMEOUTSTATE*3)==EC_STATE_SAFE_OP, "SAFEOP transition failed");
        // SAFEOP inputs may be valid while the output contribution to WKC is absent.
        for (int i=0;i<20;++i) { cancel_check(); exchange(); std::this_thread::sleep_for(microseconds(o_.cycle_us)); }
        if (axis_) {
            origin=target_=signed32(sdo(axis_,0x6064,0,4));
            output(Command{},false,0,target_);
        }
        ctx_->slavelist[0].state=EC_STATE_OPERATIONAL; ecx_writestate(ctx_.get(),0);
        const auto deadline=Clock::now()+seconds(3);
        bool ready=false;
        while (Clock::now()<deadline) {
            cancel_check(); exchange();
            if (ecx_statecheck(ctx_.get(),0,EC_STATE_OPERATIONAL,1000)==EC_STATE_OPERATIONAL) { ready=true; break; }
            std::this_thread::sleep_for(microseconds(o_.cycle_us));
        }
        require(ready,"OP transition failed; see per-slave AL status");
        require(exchange()==expected_wkc,"Initial OP WKC mismatch");
        if (axis_) {
            auto f=feedback(); require(!operation_enabled(f.axis_status),"Unexpectedly enabled axis before test ownership");
            origin=target_=f.position; output(Command{},false,0,target_);
            if (o_.mode==Mode::Run) {
                checked_position(origin,std::abs(o_.axis_amplitude_mm),o_.axis_counts_per_mm);
                checked_position(origin,-std::abs(o_.axis_amplitude_mm),o_.axis_counts_per_mm);
            }
        }
        std::cout << "OP; expected WKC=" << expected_wkc << "; galvo=" << galvo_ << "; axis=" << axis_ << "; origin=" << origin << '\n';
    }
    uint16_t output(const Command& c, bool enabled, uint16_t cw, int32_t target) {
        ++seq_; target_=target; last_command_=c;
        put(galvo_,gr_,0x7010,1,16,static_cast<uint16_t>(c.x));
        put(galvo_,gr_,0x7010,2,16,static_cast<uint16_t>(c.y));
        put(galvo_,gr_,0x7010,3,16,seq_); put(galvo_,gr_,0x7010,4,16,enabled?1:0);
        if (axis_) {
            put(axis_,ar_,0x6040,0,16,cw); put(axis_,ar_,0x607a,0,32,static_cast<uint32_t>(target));
            put(axis_,ar_,0x6060,0,8,static_cast<uint8_t>(output_mode_));
            if (cw==0x000f) axis_owned_=true;
        }
        return seq_;
    }
    int exchange() {
        // Windows capture can exceed EC_TIMEOUTRET during a disabled-output link test.
        const int timeout = o_.mode == Mode::Monitor ? 10000 : EC_TIMEOUTRET;
        ecx_send_processdata(ctx_.get());
        return ecx_receive_processdata(ctx_.get(), timeout);
    }
    int64_t dc_time() const { return dc_ ? ctx_->DCtime : 0; }
    Feedback feedback() {
        Feedback f;
        f.status=static_cast<uint16_t>(get(galvo_,gt_,0x6000,1,16));
        f.ack=static_cast<uint16_t>(get(galvo_,gt_,0x6000,2,16));
        f.frames=static_cast<uint16_t>(get(galvo_,gt_,0x6000,3,16));
        if (axis_) {
            f.axis_status=static_cast<uint16_t>(get(axis_,at_,0x6041,0,16));
            f.position=signed32(get(axis_,at_,0x6064,0,32));
            f.mode=static_cast<int8_t>(get(axis_,at_,0x6061,0,8));
        }
        return f;
    }
    // Preserve the last target on abort; never command absolute zero or a return move.
    // Network/host failure can prevent this request from reaching the drive.
    bool stop(bool fault) noexcept {
        if (!open_) return true;
        bool confirmed=!mapped_;
        try {
            if (mapped_) {
                if (axis_owned_ && fault) {
                    std::cerr << "Requesting axis quick-stop (6040=2); galvo disabled.\n";
                    const auto end=Clock::now()+seconds(2);
                    auto anchor=feedback().position;
                    int stable=0;
                    while (Clock::now()<end) {
                        output(last_command_,false,2,target_);
                        if (exchange()==expected_wkc) {
                            const auto f=feedback();
                            if (std::abs(int64_t(f.position)-anchor)<=1) ++stable;
                            else { stable=0; anchor=f.position; }
                            if (stable*o_.cycle_us>=200000) break;
                        } else stable=0;
                        std::this_thread::sleep_for(microseconds(o_.cycle_us));
                    }
                }
                for (int i=0;i<20;++i) {
                    output(last_command_,false,0,target_);
                    if (exchange()==expected_wkc) {
                        const auto f=feedback();
                        confirmed=(f.status&1)==0 && (!axis_ || (f.axis_status&0x006f)==0x0040);
                    } else confirmed=false;
                    std::this_thread::sleep_for(microseconds(o_.cycle_us));
                }
                if (fault) states();
                ctx_->slavelist[0].state=EC_STATE_SAFE_OP; ecx_writestate(ctx_.get(),0);
                const bool safe=ecx_statecheck(ctx_.get(),0,EC_STATE_SAFE_OP,EC_TIMEOUTSTATE)==EC_STATE_SAFE_OP;
                confirmed=confirmed && safe;
            } else if (fault) states();
            if (dc_) ecx_dcsync0(ctx_.get(),static_cast<uint16_t>(axis_),FALSE,0,0);
        } catch (...) { confirmed=false; }
        if (!confirmed) std::cerr << "Stop/SAFEOP not confirmed; check external stop and actual drive state.\n";
        ecx_close(ctx_.get()); open_=false; mapped_=false;
        return confirmed;
    }
};

double relative_mm(const Feedback& f, const Bus& bus, const Options& o) {
    return (static_cast<double>(f.position)-bus.origin)/o.axis_counts_per_mm;
}
void dry_run(const Options& o, Log& log) {
    const double dt=o.cycle_us/1e6, duration_s=o.period_s*o.cycles;
    const size_t samples=static_cast<size_t>(std::ceil(duration_s/dt));
    double previous_axis=0;
    for (size_t i=0;i<=samples;++i) {
        Row r; r.plan=std::min(i*dt,duration_s); r.wall=r.plan;
        r.command=sample(o,r.plan,previous_axis); r.seq=static_cast<uint16_t>(i+1); r.valid=true;
        if (o.kind==Kind::Joint) {
            r.target=checked_position(0,r.command.axis_mm,o.axis_counts_per_mm);
            // Ideal one-cycle delay, quantized to drive counts. NOT a motor model.
            r.feedback.position=checked_position(0,previous_axis,o.axis_counts_per_mm);
            r.actual_mm=static_cast<double>(r.feedback.position)/o.axis_counts_per_mm;
            r.galvo_mm=r.command.x/o.galvo_codes_per_mm;
            r.world_estimate=r.actual_mm+r.galvo_mm;
            check_axis(r.command.axis_mm,r.actual_mm,o);
            previous_axis=static_cast<double>(r.target)/o.axis_counts_per_mm;
        }
        log.rows.push_back(r);
    }
    std::cout << "Dry-run complete: trajectory/limits only, no EtherCAT frames sent.\n";
}

void hardware(const Options& o, Log& log) {
    Bus bus(o);
    TimerResolution timer;
    bool normal=false;
    try {
        bus.configure();
        Pacer pacer(o.cycle_us,o.max_jitter_us);
        const auto start=Clock::now();
        AckWatch ack;
        auto f=bus.feedback();
        const bool joint=o.kind==Kind::Joint, motion=o.mode==Mode::Run;
        uint16_t last_frames=f.frames;
        double frame_progress=0, enabled_at=-1;
        int64_t previous_dc=bus.dc_time();
        auto tick=[&](const char* stage,double plan,const Command& c,bool galvo_on,uint16_t cw) {
            Row r; r.stage=stage; r.plan=plan; r.command=c; r.cw=cw;
            r.late=pacer.wait(bus.dc_time());
            r.wall=duration<double>(Clock::now()-start).count();
            r.target=joint && motion ? checked_position(bus.origin,c.axis_mm,o.axis_counts_per_mm) : bus.origin;
            r.seq=bus.output(c,galvo_on,cw,r.target);
            r.wkc=bus.exchange(); r.valid=r.wkc==bus.expected_wkc;
            // Never interpret a failed exchange as fresh axis feedback.
            if (r.valid) {
                r.feedback=bus.feedback();
                if (joint && motion) {
                    r.actual_mm=relative_mm(r.feedback,bus,o);
                    r.galvo_mm=c.x/o.galvo_codes_per_mm;
                    r.world_estimate=r.actual_mm+r.galvo_mm;
                }
            }
            log.rows.push_back(r);
            require(r.valid,"Process-data WKC mismatch: " + std::to_string(r.wkc) + " expected " + std::to_string(bus.expected_wkc));
            f=r.feedback;
            if (o.axis_dc) {
                const int64_t current_dc=bus.dc_time();
                require(current_dc>previous_dc,"DC reference time stopped or moved backwards");
                previous_dc=current_dc;
            }
            ack.update(r.wall,r.seq,f.ack,o.cycle_us);
            if (galvo_on) {
                if (enabled_at<0) { enabled_at=r.wall; frame_progress=r.wall; last_frames=f.frames; }
                if (f.frames!=last_frames) { last_frames=f.frames; frame_progress=r.wall; }
                require(r.wall-frame_progress<=0.25,"Galvo frame counter stopped for >250 ms");
                if (r.wall-enabled_at>0.1) require((f.status&1)!=0,"Galvo did not report enabled");
            }
            if (joint && motion) {
                require((f.axis_status&0x0008)==0,"Axis fault reported");
                require((f.axis_status&0x0800)==0,"Axis limit active (6041 bit 11)");
                check_axis(c.axis_mm,r.actual_mm,o);
            }
        };
        // Disabled warmup also provides DC phase convergence and sequence checking.
        for (int i=0;i<1000000/o.cycle_us;++i) tick("warmup",0,Command{},false,0);
        if (joint && motion) {
            const auto deadline=Clock::now()+seconds(5);
            while (!operation_enabled(f.axis_status)) {
                require(Clock::now()<deadline,"Axis CSP enable timed out");
                tick("enable",0,Command{},false,enable_controlword(f.axis_status,f.mode));
            }
            require(f.mode==8,"Axis mode display must be CSP (8)");
        }
        const double dt=o.cycle_us/1e6, total=o.period_s*o.cycles;
        const size_t count=static_cast<size_t>(std::ceil(total/dt));
        for (size_t i=0;i<=count;++i) {
            const double t=std::min(i*dt,total);
            Command c;
            if (motion) c=sample(o,t,joint?relative_mm(f,bus,o):0);
            tick(motion?"trajectory":"monitor",t,c,motion,joint&&motion?0x000f:0);
            if (joint && motion) require(operation_enabled(f.axis_status)&&f.mode==8,"Axis left Operation Enabled/CSP");
        }
        if (motion) {
            // Settle at the captured origin before disabling; hold-world continues
            // compensating the measured axis displacement during settling.
            const auto deadline=Clock::now()+seconds(2);
            int settled=0;
            do {
                const auto c=sample(o,total,joint?relative_mm(f,bus,o):0);
                tick("settle",total,c,true,joint?0x000f:0);
                if (joint) require(operation_enabled(f.axis_status)&&f.mode==8,"Axis left CSP while settling");
                const bool at_origin=!joint || std::abs(relative_mm(f,bus,o))<=std::min(0.01,o.following_error_mm/2);
                settled=at_origin?settled+1:0;
            } while (settled*o.cycle_us<100000 && Clock::now()<deadline);
            require(settled*o.cycle_us>=100000,"Axis did not settle at captured origin");
        }
        normal=true;
    } catch (...) {
        // Stop before mailbox/state diagnostics, which can block for timeouts.
        bus.stop(true); throw;
    }
    require(bus.stop(!normal),"Test ended but disabled outputs/SAFEOP could not be confirmed");
    std::cout << "Hardware test completed; outputs disabled and SAFEOP requested.\n";
}
} // namespace

int run_test(Kind kind, int argc, char** argv) {
    SetConsoleCtrlHandler(console_signal,TRUE);
    std::unique_ptr<Log> log;
    int result=0;
    try {
        const auto o=parse_options(kind,argc,argv);
        if (o.help) { std::cout << help_text(kind); return 0; }
        if (o.list_adapters) {
            auto* adapters=ec_find_adapters();
            for (auto* p=adapters;p;p=p->next) std::cout << p->name << "\n  " << p->desc << '\n';
            ec_free_adapters(adapters); return 0;
        }
        if (o.mode==Mode::Scan) { Bus bus(o); bus.scan(); return 0; }
        log=std::make_unique<Log>(o);
        if (o.mode==Mode::DryRun) dry_run(o,*log); else hardware(o,*log);
    } catch (const std::exception& e) { std::cerr << "ERROR: " << e.what() << '\n'; result=1; }
    if (log) { try { log->save(); } catch (const std::exception& e) { std::cerr << "LOG ERROR: " << e.what() << '\n'; result=1; } }
    SetConsoleCtrlHandler(console_signal,FALSE);
    return result;
}
} // namespace commissioning
