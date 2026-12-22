#include "bus.h"
#include "timer.h"
#include "rows.h"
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
// 反向也走一次完整的 GP0 通道. ARM 给出原数, PL 运算, 每次都核对结果和计数.
void ports(Service &service) {
    auto &b=service.bus;
    if(!service.hp || (b.read(0)&Running) || b.read(10)!=0x3031375a)
        throw std::runtime_error("请先停止 PL 客机并装入支持实验端口的 HP0 位流");
    b.write(10,0);
    b.write(13,1);
    if(b.read(11) || b.read(12) || b.read(13)!=1) throw std::runtime_error("初始化实验端口失败");
    u32 x=0x12345678;
    for(u32 i=0;i<1024;i++) {
        x^=i*1777;
        b.write(11,x);
        x=((x<<7)|(x>>25))+0x01048610u;
        if(b.read(11)!=x || b.read(12)!=i+1) throw std::runtime_error("PL 计算结果或计数不对");
    }
    b.write(10,0);
    if(b.read(11) || b.read(12) || b.read(13)) throw std::runtime_error("实验端口清除失败");
    printf("Z7 GP0 1024 %08x PASS\n",x);
}

int main(int argc,char **argv) try {
    if(argc < 2) return 2;
    if(std::string(argv[1])=="--info") {
        Service service;
        u32 id=service.identify();
        auto &b=service.bus;
        u32 status=b.read(0);
        bool run=status&Running;
        bool ports=service.hp && !run && b.read(10)==0x3031375a;
        printf("{\"id\":\"%08x\",\"hz\":%u,\"hp\":%d,\"run\":%d,\"ports\":%d,"
               "\"ide_buffer\":%d,\"rows\":%d,\"http\":%u,\"exchanges\":%u}\n",id,service.hz,service.hp,run,ports,!!(status&IdeRead),
               ports && (b.read(1)&~1u)==0x4d424c30,ports ? b.read(13) : 0,ports ? b.read(12) : 0);
        return 0;
    }
    if(std::string(argv[1])=="--ports") {
        Service service;
        service.identify();
        ports(service);
        return 0;
    }
    if(std::string(argv[1])=="--rows") {
        Service service;
        service.identify();
        if(!service.hp || (service.bus.read(0)&Running))
            throw std::runtime_error("请停下 PL 核, 装入带分形单元的 HP0 位流");
        verify_rows(service.bus);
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
    for(int i=0x6400;i<0x6800;i+=4) pass=pass && pc.mem.pte(i)==0x69696969;
#ifdef MODEL_HP
    if(pc.mem.direct) {
        fprintf(stderr,"queued=%llu\n",(unsigned long long)service.bus.stacked);
        pass=pass && service.bus.stacked!=0;
    }
#endif
    if(pc.mem.cache) pass=pass && service.bus.read(9)>1000 && service.bus.read(10)>1000;
    if(pc.mem.direct) pass=pass && pc.mem.maps>0 && service.bus.read(13)>1000;
    service.halt();
#ifdef MODEL_HP
    ports(service);
    if(service.bus.read(1)!=0x4d424c30 || verify_line(service.bus,-9589,-4213,22)==0)
        throw std::runtime_error("通过 GP0 回读分形失败");
#endif
    puts(pass ? "Z7 x86 PASS" : "Z7 x86 FAIL");
    return pass ? 0 : 1;
} catch(const std::exception &e) {
    fprintf(stderr,"%s\n",e.what());
    return 1;
}
