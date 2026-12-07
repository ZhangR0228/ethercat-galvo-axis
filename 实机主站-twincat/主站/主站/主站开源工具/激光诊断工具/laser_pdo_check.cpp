#include <cstdio>
#include <cstdint>
#include <cstring>
#define WIN32_LEAN_AND_MEAN
#include <winsock2.h>
#include <windows.h>
#include <mmsystem.h>
extern "C" {
#include "soem/soem.h"
}
static ecx_contextt ctx{};
static char iomap[4096]{};
#pragma pack(push,1)
struct Rx { uint16_t duty, segment, sequence, flags; };
struct Tx { uint16_t status, ack, counter; };
#pragma pack(pop)
static_assert(sizeof(Rx)==8 && sizeof(Tx)==6,"PDO size");
static bool read_sdo(uint16_t index, uint8_t sub, void* value, int size) {
    int actual=size;
    int w=ecx_SDOread(&ctx,1,index,sub,FALSE,&actual,value,EC_TIMEOUTRXM);
    if(w<=0 || actual!=size) {
        std::printf("SDO FAIL %04X:%02X WKC=%d size=%d expected=%d\n",index,sub,w,actual,size);
        while(ecx_iserror(&ctx)) std::printf("SOEM: %s",ecx_elist2string(&ctx));
        return false;
    }
    return true;
}
static void states() {
    ecx_readstate(&ctx);
    for(int s=1;s<=ctx.slavecount;++s)
        std::printf("STATE slave=%d state=0x%02X AL=0x%04X %s\n",s,ctx.slavelist[s].state,
            ctx.slavelist[s].ALstatuscode,ec_ALstatuscode2string(ctx.slavelist[s].ALstatuscode));
}
static int close_with(int code) {
    ctx.slavelist[0].state=EC_STATE_PRE_OP;
    ecx_writestate(&ctx,0);
    ecx_close(&ctx);
    return code;
}
int main(int argc,char** argv) {
    setvbuf(stdout,nullptr,_IONBF,0);
    if(argc!=2 && argc!=3) return 1;
    const int receive_timeout=argc==3?5000:EC_TIMEOUTRET;
    std::printf("Adapter: %s\nSAFE PDO test: RUN=0 REQUEST=0 at all times.\n",argv[1]);
    if(!ecx_init(&ctx,argv[1])) { std::puts("OPEN FAILED"); return 2; }
    int count=ecx_config_init(&ctx);
    std::printf("Discovered slaves=%d\n",count);
    for(int s=1;s<=ctx.slavecount;++s) {
        auto& d=ctx.slavelist[s];
        std::printf("SLAVE %d name=%s vendor=0x%08X product=0x%08X revision=0x%08X\n",
            s,d.name,d.eep_man,d.eep_id,d.eep_rev);
    }
    if(count!=1) { std::puts("Expected exactly one laser slave; no PDO written."); return close_with(3); }
    auto& d=ctx.slavelist[1];
    ecx_statecheck(&ctx,1,EC_STATE_PRE_OP,EC_TIMEOUTSTATE*4);
    states();
    std::printf("Mailbox write=0x%04X/%u read=0x%04X/%u protocols=0x%04X CoE=0x%02X\n",
        d.mbx_wo,d.mbx_l,d.mbx_ro,d.mbx_rl,d.mbx_proto,d.CoEdetails);
    if(d.eep_man!=0x000FDFFF || d.eep_id!=0x4C415352 || d.eep_rev!=0x00020000) {
        std::puts("Laser identity mismatch; no PDO written."); return close_with(4);
    }
    const uint16_t assigns[]={0x1C12,0x1C13};
    const uint16_t maps[]={0x1601,0x1A00};
    const uint32_t entries[2][4]={{0x70100110,0x70100210,0x70100310,0x70100410},
                                 {0x60000110,0x60000210,0x60000310,0}};
    bool valid=true;
    for(int dir=0;dir<2;++dir) {
        uint8_t n=0; uint16_t map=0;
        if(!read_sdo(assigns[dir],0,&n,1) || !read_sdo(assigns[dir],1,&map,2)) { valid=false; continue; }
        std::printf("ASSIGN %04X count=%u map=%04X\n",assigns[dir],n,map);
        if(n!=1 || map!=maps[dir]) {valid=false; continue;}
        n=0;
        if(!read_sdo(map,0,&n,1)) {valid=false;continue;}
        if(n!=(dir==0?4:3)) {valid=false;continue;}
        for(uint8_t sub=1;sub<=n;++sub) {
            uint32_t entry=0;
            bool ok=read_sdo(map,sub,&entry,4);
            std::printf("MAP %04X:%02X = 0x%08X\n",map,sub,entry);
            if(!ok || entry!=entries[dir][sub-1]) valid=false;
        }
    }
    if(!valid) {std::puts("PDO map validation FAILED; no PDO written.");return close_with(5);}
    int mapped=ecx_config_map_group(&ctx,iomap,0);
    std::printf("Process image=%d bytes Rx=%u bits Tx=%u bits\n",mapped,d.Obits,d.Ibits);
    if(d.Obits!=64 || d.Ibits!=48 || !d.outputs || !d.inputs) return close_with(6);
    auto* rx=reinterpret_cast<Rx*>(d.outputs);
    auto* tx=reinterpret_cast<Tx*>(d.inputs);
    std::memset(rx,0,sizeof(*rx));
    ecx_configdc(&ctx);
    ctx.slavelist[0].state=EC_STATE_SAFE_OP;
    ecx_writestate(&ctx,0);
    ecx_statecheck(&ctx,0,EC_STATE_SAFE_OP,EC_TIMEOUTSTATE*4);
    ecx_send_processdata(&ctx);ecx_receive_processdata(&ctx,EC_TIMEOUTRET);
    ctx.slavelist[0].state=EC_STATE_OPERATIONAL;ecx_writestate(&ctx,0);
    for(int i=0;i<80;++i) {
        ecx_send_processdata(&ctx);ecx_receive_processdata(&ctx,EC_TIMEOUTRET);
        if(ecx_statecheck(&ctx,0,EC_STATE_OPERATIONAL,50000)==EC_STATE_OPERATIONAL) break;
    }
    states();
    if(d.state!=EC_STATE_OPERATIONAL) return close_with(7);
    const int expected=ctx.grouplist[0].outputsWKC*2+ctx.grouplist[0].inputsWKC;
    std::printf("OP reached. Expected WKC=%d receive timeout=%d us\n",expected,receive_timeout);
    timeBeginPeriod(1);
    uint16_t seq=0,lastack=0,lastcounter=0;
    int badwkc=0,badstatus=0,stale=0,updates=0,counterupdates=0,minwkc=999,maxwkc=0,maxlag=0,done=0;
    int consecutive=0;
    for(int i=-20;i<5000;++i) {
        rx->duty=i<0?0:static_cast<uint16_t>((i/100)%1001);
        rx->segment=i<0?0:static_cast<uint16_t>(1+i/1000);
        rx->sequence=++seq;rx->flags=i<0?0x8000:0;
        ecx_send_processdata(&ctx);
        int w=ecx_receive_processdata(&ctx,receive_timeout);
        if(i>=0) {
            ++done;
            if(w<minwkc) minwkc=w;if(w>maxwkc) maxwkc=w;
            if(w!=expected) { ++badwkc; ++consecutive; }
            else consecutive=0;
            if(tx->ack!=lastack) ++updates;
            if(tx->counter!=lastcounter) ++counterupdates;
            int lag=static_cast<uint16_t>(seq-tx->ack);
            if(lag>maxlag) maxlag=lag;
            if(i>100 && lag>100) ++stale;
            if(i>20 && ((tx->status&0x0314)!=0 || (tx->status&3)!=3)) ++badstatus;
            if(i%1000==0 || i==4999)
                std::printf("PDO cycle=%d WKC=%d sent=%u ack=%u counter=%u status=0x%04X duty=%u segment=%u flags=0\n",
                    i,w,seq,tx->ack,tx->counter,tx->status,rx->duty,rx->segment);
            lastack=tx->ack;lastcounter=tx->counter;
            if(badstatus || stale || consecutive>=5) break;
        }
        osal_usleep(1000);
    }
    for(int i=0;i<20;++i) {
        *rx=Rx{0,0,++seq,0};ecx_send_processdata(&ctx);ecx_receive_processdata(&ctx,EC_TIMEOUTRET);osal_usleep(1000);
    }
    timeEndPeriod(1);
    states();
    std::printf("RESULT cycles=%d WKCmin=%d WKCmax=%d badWKC=%d badStatus=%d stale=%d ackUpdates=%d counterUpdates=%d maxAckLag=%d\n",
        done,minwkc,maxwkc,badwkc,badstatus,stale,updates,counterupdates,maxlag);
    bool pass=done==5000 && !badwkc && !badstatus && !stale && updates>4500 && counterupdates>4500;
    std::printf("PDO CHECK %s. Zero/off frames sent; returning slave to PREOP.\n",pass?"PASS":"FAIL");
    return close_with(pass?0:8);
}
