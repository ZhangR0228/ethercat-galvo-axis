#include "test_core.hpp"
#include <algorithm>
#include <iostream>
#include <functional>
using namespace commissioning;
namespace {
int tests=0;
void check(bool yes,const char* name) { ++tests; if(!yes) throw std::runtime_error(name); }
void rejects(const std::function<void()>& fn,const char* name) {
    bool rejected=false; try { fn(); } catch(const std::exception&) { rejected=true; } check(rejected,name);
}
Options options(Kind kind,std::initializer_list<const char*> args) {
    std::vector<char*> argv;
    for(auto a:args) argv.push_back(const_cast<char*>(a));
    return parse_options(kind,static_cast<int>(argv.size()),argv.data());
}
Mapping make(std::initializer_list<Entry> entries) {
    Mapping m; m.entries=entries;
    for(const auto& e:entries) m.bits=std::max(m.bits,e.bit_offset+e.bits);
    return m;
}
}
int main() {
    try {
        check(shape(0,4,2)==0 && shape(4,4,2)==0 && shape(8,4,2)==0,"return at every endpoint");
        check(shape(2,4,2)==1 && shape(6,4,2)==-1,"alternating signed excursions");
        const double h=1e-4;
        check(std::abs(shape(h,4,2)/h)<1e-6,"zero start velocity");
        check(std::abs(shape(h,4,2)/(h*h))<0.001,"zero start acceleration");
        for(int i=1;i<8000;++i) {
            const double t=i/1000.0;
            check(std::abs(shape(t,4,2))<=1,"trajectory amplitude");
            check(std::abs(shape(t,4,2)-shape(t-0.001,4,2))/0.001<=6.0/4,"speed bound");
        }
        auto galvo=options(Kind::Galvo,{"test","--dry-run","--pattern","circle","--amplitude-code","100"});
        for(int i=0;i<=8000;++i) {
            const auto c=sample(galvo,i/1000.0);
            check(std::hypot(c.x,c.y)<=101,"circle envelope including quantization");
        }
        rejects([]{checked_code(32768,32767);},"signed code overflow");
        rejects([]{checked_code(NAN,100);},"NaN code");
        rejects([]{checked_position(INT32_MAX,1,1);},"positive absolute overflow");
        rejects([]{checked_position(INT32_MIN,-1,1);},"negative absolute overflow");
        check(checked_position(1000,0.5,-2000)==0,"signed scale with nonzero origin");
        uint8_t bytes[8]={0xaa,0x55,0xf0,0,0,0,0x80,0x01};
        Entry e{0x607a,0,32,5};
        write_bits(bytes,8,e,static_cast<uint32_t>(-1234567));
        check(signed32(read_bits(bytes,8,e))==-1234567,"unaligned signed PDO roundtrip");
        check((bytes[0]&0x1f)==0x0a && bytes[6]==0x80 && bytes[7]==1,"neighbor bits preserved");
        rejects([&]{read_bits(bytes,4,e);},"read bounds");
        rejects([&]{write_bits(bytes,4,e,0);},"write bounds");
        auto axis=make({{0x607a,0,32,0},{0x6040,0,16,32},{0x6060,0,8,48},{0,0,8,56}});
        validate_axis_output(axis);
        auto bad=axis; bad.entries.push_back({0x60fe,1,32,64});
        rejects([&]{validate_axis_output(bad);},"unknown axis output");
        bad=axis; bad.entries.push_back({0x6040,0,16,64});
        rejects([&]{validate_axis_output(bad);},"duplicate controlword");
        bad=axis; bad.entries.erase(bad.entries.begin()+2);
        rejects([&]{validate_axis_output(bad);},"missing CSP mode output");
        auto rx=make({{0x7010,1,16,0},{0x7010,2,16,16},{0x7010,3,16,32},{0x7010,4,16,48}});
        auto tx=make({{0x6000,1,16,0},{0x6000,2,16,16},{0x6000,3,16,32}});
        validate_galvo(rx,tx); rx.bits=96;
        rejects([&]{validate_galvo(rx,tx);},"reject 12-byte compensation firmware");
        check(enable_controlword(0x0250,8)==6,"CL3B switch-on-disabled");
        check(enable_controlword(0x0231,8)==7,"CL3B ready-to-switch-on");
        check(enable_controlword(0x0233,1)==7,"wait for mode display before enabling");
        check(enable_controlword(0x0233,8)==15,"enable after mode acknowledgement");
        check(operation_enabled(0x1237),"CL3B Operation Enabled with mode bits");
        rejects([]{enable_controlword(0x0008,8);},"do not auto-reset fault");
        rejects([]{enable_controlword(0x0007,8);},"do not re-enable quick-stop");
        rejects([]{enable_controlword(0x0027,1);},"reject mode loss");
        AckWatch ack;
        for(int i=0;i<70000;++i) ack.update(i/1000.0,static_cast<uint16_t>(i),static_cast<uint16_t>(i-1),1000);
        rejects([&]{ack.update(70.2,static_cast<uint16_t>(70200),static_cast<uint16_t>(69998),1000);},"frozen acknowledgement");
        auto joint=options(Kind::Joint,{"test","--dry-run","--axis-counts-per-mm","-2000","--galvo-codes-per-mm","1000","--coupling","hold-world"});
        const auto c=sample(joint,2,0.15);
        check(c.x==-150 && c.axis_mm==0.2,"world hold cancels measured rather than commanded axis position");
        check_axis(0.2,0.18,joint);
        rejects([&]{check_axis(0,0.2,joint);},"following error interlock");
        rejects([&]{check_axis(1.1,1.1,joint);},"travel interlock");
        rejects([]{options(Kind::Joint,{"test","--dry-run"});},"missing calibration");
        rejects([]{options(Kind::Galvo,{"test","--dry-run","--run"});},"exclusive mode");
        rejects([]{options(Kind::Galvo,{"test","--dry-run","--amplitude-code","NaN"});},"nonfinite CLI");
        rejects([]{options(Kind::Galvo,{"test","--dry-run","--cycles","1.1"});},"integer CLI");
        rejects([]{options(Kind::Galvo,{"test","--dry-run","--cycles","1","--cycles","2"});},"duplicate flag");
        rejects([]{options(Kind::Galvo,{"test","--run","--ifname","invalid"});},"explicit run amplitude");
        rejects([]{options(Kind::Joint,{"test","--run","--ifname","invalid","--axis-slave","2","--axis-counts-per-mm","2000","--galvo-codes-per-mm","1000"});},"explicit run limits and identity");
        rejects([]{options(Kind::Joint,{"test","--dry-run","--axis-counts-per-mm","2000","--galvo-codes-per-mm","1000","--cycle-us","1100"});},"CL3B cycle multiple");
        rejects([]{options(Kind::Joint,{"test","--dry-run","--axis-counts-per-mm","2000","--galvo-codes-per-mm","1000","--period-s","1","--max-speed-mm-s","0.5"});},"planned speed limit");
        std::cout << "PASS " << tests << " invariant checks\n";
        return 0;
    } catch(const std::exception& e) { std::cerr << "FAIL: " << e.what() << '\n'; return 1; }
}
