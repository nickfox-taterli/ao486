#include "bus.h"
#include "timer.h"
#include <fstream>
#include <string>

struct Probe {
    Memory mem{8};
    struct Video {
        u8 read(u32) { return 0; }
        void write(u32,u8) {}
    } video;
    u32 code=0, latch=0, delay=0;
    std::string text;
    Interrupts pic;
    void out(u32 port,u32,u32 data) {
        if(port == 0x20 || port == 0x21) pic.master.write(port&1,data);
        if(port == 0xe9) { text.push_back(char(data)); fputc(data,stderr); }
        if(port == 0xf4) code=data;
        if(port == 0xe8) {
            latch=data;
            if(data == 0x28) { pic.master.mask=0xfe; pic.raise(0); }
            if(data == 0x20) delay=200;
        }
    }
    u32 in(u32 port,u32) { return port == 0xe8 ? latch^255 : 0xff; }
    int interrupt() {
        if(delay && !--delay) pic.raise(0);
        return pic.vector();
    }
    void ack() { pic.ack(); }
};
int main(int argc,char **argv) try {
    if(argc < 2) return 2;
    if(std::string(argv[1])=="--info") {
        Service service;
        u32 id=service.identify();
        printf("{\"id\":\"%08x\",\"hz\":%u,\"hp\":%d,\"run\":%d}\n", id,service.hz,
            service.hp,!!(service.bus.read(0)&Running));
        return 0;
    }
    Probe pc;
    std::ifstream file(argv[1], std::ios::binary);
    if(!file.read(reinterpret_cast<char*>(&pc.mem.ram[0xf0000]),65536)) return 2;
    Service service;
    service.verbose=argc>2 && std::string(argv[2])=="--trace";
    service.reset(pc.mem,argc<3 || std::string(argv[2])!="--no-cache");
    for(int i=0;!pc.code && i<500000;++i) service.step(pc);
    fprintf(stderr," code=%08x\n",pc.code);
#ifdef MODEL
    // 包括复位和 PS 回包在内的实际时钟数. 轮询一次可能走过多个周期.
    fprintf(stderr,"cycles=%llu\n",(unsigned long long)service.bus.cycles);
#endif
    service.trace();
    service.stats(pc.mem);
    bool pass=pc.text=="RPVFMCI" && pc.code==0xa048600d && service.irqs==1 && pc.mem.faults==1 &&
        pc.mem.pte(0x3ffe)==0x12345678 && pc.mem.pte(0x5000)==1 && pc.mem.pte(0x5004)==1;
    if(pc.mem.cache) pass=pass && service.bus.read(9)>1000 && service.bus.read(10)>1000;
    if(pc.mem.direct) pass=pass && pc.mem.maps>0 && service.bus.read(13)>1000;
    service.halt();
    puts(pass ? "Z7 x86 PASS" : "Z7 x86 FAIL");
    return pass ? 0 : 1;
} catch(const std::exception &e) {
    fprintf(stderr,"%s\n",e.what());
    return 1;
}
