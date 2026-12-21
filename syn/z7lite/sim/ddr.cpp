#include "bus.h"
#include <chrono>
#include <fstream>

struct Ddr {
    Memory mem;
    struct Video {
        u8 read(u32) { throw std::runtime_error("验收时不应访问 VGA"); }
        void write(u32,u8) { throw std::runtime_error("验收时不应访问 VGA"); }
    } video;
    unsigned phase=0;
    explicit Ddr(unsigned mb) : mem(mb) {
        mem.flat=true;
        mem.protect_rom=false;
    }
    int interrupt() const { return -1; }
    void ack() { throw std::runtime_error("没开中断"); }
    u32 in(u32 p,u32 n) {
        if(p!=0xe8 || n!=4) throw std::runtime_error("未知的输入端口");
        return mem.ram.size();
    }
    void out(u32 p,u32 n,u32 v) {
        if(p==0xea) {
            fprintf(stderr,"x86 读回错误, 地址 %08x\n",v);
            throw std::runtime_error("x86 读回不符");
        }
        if(p!=0xe9 || n!=4 || v!=phase+1) throw std::runtime_error("测试顺序不对");
        phase=v;
    }
    // 等 x86 用 OUT 报告反向校验完成, ARM 再从头扫一遍同一块物理内存.
    void check(u32 start,u32 end) const {
        __sync_synchronize();
        for(u32 a=start;a<end;a+=4) {
            u32 t=a*0x9e3779b9u;
            u32 expected=((t>>13)|(t<<19))^a^0x7a37a55au;
            u32 v;
            memcpy(&v,mem.ram.data()+a,4);
            if(v!=expected) {
                fprintf(stderr,"ARM 地址 %08x 应为 %08x 实为 %08x\n",a,expected,v);
                throw std::runtime_error("ARM 读回不符");
            }
        }
    }
};

int main(int argc,char **argv) try {
    if(argc!=3) throw std::runtime_error("用法: ddr ddr.rom 内存MiB");
    int mb=std::stoi(argv[2]);
    if(mb<2 || mb>128) throw std::runtime_error("内存超出 2 到 128 MiB 的范围");
    Ddr pc(mb);
    std::ifstream f(argv[1],std::ios::binary);
    if(!f.read(reinterpret_cast<char*>(&pc.mem.ram[0xf0000]),65536) || f.peek()!=EOF)
        throw std::runtime_error("没有读到完整测试 ROM");
    Service service;
    service.reset(pc.mem);
    if(!pc.mem.direct) throw std::runtime_error("请先加载 HP0 位流");
    using Clock=std::chrono::steady_clock;
    auto start=Clock::now(), last=start;
    u32 prev=0;
    while(pc.phase<4) {
        service.step(pc);
        if(pc.phase!=prev) {
            u32 first=pc.phase<3 ? 0x100000 : 0;
            u32 end=pc.phase<3 ? pc.mem.ram.size() : 0x100000;
            auto now=Clock::now();
            printf("PL phase=%u [%08x,%08x) %s %.3f s\n", pc.phase,first,end,
                   pc.phase&1 ? "write" : "read",std::chrono::duration<double>(now-last).count());
            if(!(pc.phase&1)) {
                pc.check(first,end);
                printf("PS phase=%u %u bytes PASS %.3f s\n",pc.phase,end-first,
                       std::chrono::duration<double>(Clock::now()-now).count());
            }
            fflush(stdout);
            last=Clock::now();
            prev=pc.phase;
        }
        if(!(service.polls&0x3fffff) && Clock::now()-last>std::chrono::minutes(20)) {
            service.trace();
            throw std::runtime_error("DDR 等待超时");
        }
    }
    service.stats(pc.mem);
    bool ok=service.bus.read(13)>=pc.mem.ram.size()/4 && pc.mem.faults==0;
    service.halt();
    if(!ok) throw std::runtime_error("HP0 写入次数或缺页次数不对");
    printf("DDR + ao486 + ARM %d MiB, %.3f s PASS\n",mb,std::chrono::duration<double>(Clock::now()-start).count());
    return 0;
} catch(const std::exception &e) {
    fprintf(stderr,"%s\n",e.what());
    return 1;
}
