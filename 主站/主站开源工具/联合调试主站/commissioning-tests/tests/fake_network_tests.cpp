// This target deliberately does NOT link SOEM, Packet or wpcap. All transport
// symbols below are simulated; even --run in this test cannot access a NIC.
#include "soem_test.hpp"
#include <cstring>
#include <iostream>
#include <vector>
extern "C" {
#include "soem/soem.h"
}
using namespace commissioning;
namespace {
std::string scenario;
bool is_joint=true, injected=false, enabled=false, quickstop=false, closed=false;
bool disabled_after_enable=false, unsafe_target=false, dc_active=false, galvo_enabled=false;
int enabled_cycles=0;
uint32_t dc_period=0;
constexpr int32_t start_position=123456;
int32_t position=start_position;
uint16_t sw=0x0250, frame=0;
int8_t displayed_mode=8;
uint32_t descriptor(uint16_t index,uint8_t sub,uint8_t bits) { return uint32_t(index)<<16 | uint32_t(sub)<<8 | bits; }
std::vector<uint32_t> entries(bool galvo,bool output) {
    if(galvo) {
        if(output) return {descriptor(0x7010,1,16),descriptor(0x7010,2,16),descriptor(0x7010,3,16),descriptor(0x7010,4,16)};
        return {descriptor(0x6000,1,16),descriptor(0x6000,2,16),descriptor(0x6000,3,16)};
    }
    // Reordered fields and padding exercise actual object/bit-offset discovery.
    if(output) return {descriptor(0x607a,0,32),descriptor(0x6040,0,16),descriptor(0x6060,0,8),8};
    auto result=std::vector<uint32_t>{descriptor(0x6064,0,32),descriptor(0x6041,0,16),descriptor(0x6061,0,8),8,descriptor(0x606c,0,32)};
    if(scenario=="bad_mapping") { result[2]=descriptor(0x603f,0,8); injected=true; }
    return result;
}
void put(uint8_t* p,size_t size,size_t offset,uint8_t bits,uint32_t value) {
    write_bits(p,size,Entry{0,0,bits,offset},value);
}
uint32_t get(const uint8_t* p,size_t size,size_t offset,uint8_t bits) {
    return read_bits(p,size,Entry{0,0,bits,offset});
}
}
extern "C" {
ec_adaptert* ec_find_adapters(void) { return nullptr; }
void ec_free_adapters(ec_adaptert*) {}
boolean ecx_iserror(ecx_contextt*) { return FALSE; }
char* ecx_elist2string(ecx_contextt*) { static char s[]="mock"; return s; }
char* ec_ALstatuscode2string(uint16) { static char s[]="mock AL status"; return s; }
int ecx_init(ecx_contextt*,const char* name) { return std::strcmp(name,"FAKE_ONLY")==0; }
void ecx_close(ecx_contextt*) { closed=true; }
int ecx_config_init(ecx_contextt* c) {
    c->slavecount=is_joint?2:1;
    c->slavelist[0].state=EC_STATE_PRE_OP;
    auto& g=c->slavelist[1]; std::strcpy(g.name,"fake original galvo");
    g.eep_man=0xe0000002; g.eep_id=0x26483052; g.eep_rev=0x10000; g.state=EC_STATE_INIT;
    if(is_joint) {
        auto& a=c->slavelist[2]; std::strcpy(a.name,"fake CL3B");
        a.eep_man=0x1234; a.eep_id=0x507; a.eep_rev=1; a.hasdc=TRUE; a.state=EC_STATE_INIT;
        if(scenario=="wrong_identity") { a.eep_id=0xdead; injected=true; }
    }
    return c->slavecount;
}
int ecx_readstate(ecx_contextt* c) { return c->slavelist[0].state; }
int ecx_writestate(ecx_contextt* c,uint16 slave) {
    if(!slave) for(int i=1;i<=c->slavecount;++i) c->slavelist[i].state=c->slavelist[0].state;
    if(scenario=="op_failure" && c->slavelist[0].state==EC_STATE_OPERATIONAL) {
        c->slavelist[0].state=EC_STATE_SAFE_OP; c->slavelist[1].state=EC_STATE_SAFE_OP; injected=true;
    }
    return 1;
}
uint16 ecx_statecheck(ecx_contextt* c,uint16 slave,uint16 requested,int) {
    if (slave != 0 && requested == EC_STATE_PRE_OP && c->slavelist[0].state == EC_STATE_PRE_OP) {
        c->slavelist[slave].state = EC_STATE_PRE_OP;
    }
    return c->slavelist[slave].state;
}
int ecx_SDOread(ecx_contextt* c,uint16 slave,uint16 index,uint8 sub,boolean,int* size,void* output,int) {
    if (c->slavelist[slave].state < EC_STATE_PRE_OP) return 0;
    uint32_t value=0; int bytes=4;
    if(index==0x1c12 || index==0x1c13) {
        bytes=2; value=sub==0?1:(index==0x1c12?0x1600:0x1a00);
    } else if(index==0x1600 || index==0x1a00) {
        const auto list=entries(slave==1,index==0x1600);
        if(sub==0) { bytes=1; value=static_cast<uint32_t>(list.size()); }
        else if(sub<=list.size()) value=list[sub-1]; else return 0;
    } else if(index==0x6041) { bytes=2; value=sw; }
    else if(index==0x6061) { bytes=1; value=static_cast<uint8_t>(displayed_mode); }
    else if(index==0x6064) value=static_cast<uint32_t>(position);
    else if(index==0x60b0) value=0;
    else if(index==0x605a) { bytes=2; value=2; }
    else if(index==0x6085) value=100000;
    else if(index==0x6092 && sub==1) value=10000;
    else return 0;
    if(*size<bytes) return 0;
    *size=bytes; std::memcpy(output,&value,bytes); return 1;
}
int ecx_config_map_group(ecx_contextt* c,void* data,uint8) {
    auto* p=static_cast<uint8_t*>(data); size_t offset=0;
    for(int i=1;i<=c->slavecount;++i) {
        auto& s=c->slavelist[i];
        s.Obits=64; s.Obytes=8; s.outputs=p+offset; offset+=8;
        s.Ibits=i==1?48:96; s.Ibytes=s.Ibits/8; s.inputs=p+offset; offset+=s.Ibytes;
    }
    c->grouplist[0].outputsWKC=static_cast<uint16>(c->slavecount);
    c->grouplist[0].inputsWKC=static_cast<uint16>(c->slavecount);
    return static_cast<int>(offset);
}
boolean ecx_configdc(ecx_contextt*) { return TRUE; }
void ecx_dcsync0(ecx_contextt*,uint16,boolean act,uint32 cycle,int32) { dc_active=act!=0; dc_period=cycle; }
int ecx_FPRD(ecx_portt*,uint16,uint16 address,uint16 length,void* data,int) {
    if(address==ECT_REG_DCSYNCACT && length==1) { *static_cast<uint8_t*>(data)=dc_active?3:0; return 1; }
    if(address==ECT_REG_DCCYCLE0 && length==4) { std::memcpy(data,&dc_period,4); return 1; }
    return 0;
}
int ecx_send_processdata(ecx_contextt*) { return 1; }
int ecx_receive_processdata(ecx_contextt* c,int) {
    if(dc_active) {
        if(scenario=="dc_loss" && enabled_cycles>5) injected=true;
        else {
            if(!c->DCtime) c->DCtime=dc_period/2;
            c->DCtime+=dc_period;
        }
    }
    auto& g=c->slavelist[1];
    const auto seq=get(g.outputs,8,32,16);
    const bool g_on=get(g.outputs,8,48,16)!=0;
    if(g_on) galvo_enabled=true;
    if(galvo_enabled && !g_on) disabled_after_enable=true;
    if(g_on) frame=static_cast<uint16_t>(frame+100);
    put(g.inputs,6,0,16,g_on?1:0); put(g.inputs,6,16,16,seq); put(g.inputs,6,32,16,frame);
    if(is_joint) {
        auto& a=c->slavelist[2];
        const auto cw=get(a.outputs,8,32,16);
        const auto target=signed32(get(a.outputs,8,0,32));
        displayed_mode=static_cast<int8_t>(get(a.outputs,8,48,8));
        if(!enabled && cw==15 && target!=start_position) unsafe_target=true;
        if(cw==6) sw=0x0231;
        else if(cw==7) sw=0x0233;
        else if(cw==15) {
            enabled=true; ++enabled_cycles; sw=0x1237; position=target;
        } else if(cw==2) { quickstop=true; sw=0x0207; }
        else if(cw==0) { sw=0x0250; if(enabled) disabled_after_enable=true; }
        if(!injected && enabled_cycles>5 && cw==15) {
            if(scenario=="wkc_loss") { injected=true; return 0; }
            if(scenario=="mode_loss") { displayed_mode=1; injected=true; }
            if(scenario=="following_error") { position=start_position+2000; injected=true; }
            if(scenario=="axis_fault") { sw=0x0008; injected=true; }
        }
        put(a.inputs,12,0,32,static_cast<uint32_t>(position));
        put(a.inputs,12,32,16,sw); put(a.inputs,12,48,8,static_cast<uint8_t>(displayed_mode));
    }
    return c->slavecount*3;
}
}
int main(int argc,char** argv) {
    scenario=argc>1?argv[1]:"joint_ok";
    is_joint=scenario!="galvo_ok";
    std::vector<std::string> args={"fake_test","--run","--ifname","FAKE_ONLY","--cycles","1","--period-s","1",
        "--cycle-us","10000","--max-jitter-us","10000","--galvo-limit-code","1000"};
    if(is_joint) {
        const std::vector<std::string> more={"--axis-slave","2","--axis-vendor","0x1234","--axis-product","0x507",
            "--axis-counts-per-mm","2000","--galvo-codes-per-mm","1000","--axis-amplitude-mm","0.01",
            "--galvo-amplitude-mm","0.01","--axis-limit-mm","0.1","--max-speed-mm-s","0.1","--max-following-error-mm","0.02"};
        args.insert(args.end(),more.begin(),more.end());
    } else { args.push_back("--amplitude-code"); args.push_back("20"); }
    std::vector<char*> raw; for(auto& a:args) raw.push_back(a.data());
    const int code=run_test(is_joint?Kind::Joint:Kind::Galvo,static_cast<int>(raw.size()),raw.data());
    const bool ok=scenario=="joint_ok" || scenario=="galvo_ok";
    bool pass=closed && !unsafe_target && !dc_active;
    if(ok) pass=pass && code==0 && galvo_enabled && disabled_after_enable && !quickstop && (!is_joint || position==start_position);
    else {
        pass=pass && code==1 && injected;
        if(scenario=="wrong_identity" || scenario=="bad_mapping" || scenario=="op_failure") pass=pass && !enabled && !galvo_enabled;
        else pass=pass && enabled && quickstop && disabled_after_enable;
    }
    std::cout << (pass?"PASS":"FAIL") << " fake network scenario " << scenario << '\n';
    return pass?0:1;
}
