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
        if(phase>=4) return mem.fast_video ? Memory::video_size : 0;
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
            const u8 *data=mem.lfb(a) ? mem.pixels+(a-Memory::video_base) : mem.ram.data()+a;
            memcpy(&v,data,4);
            if(v!=expected) {
                fprintf(stderr,"ARM 地址 %08x 应为 %08x 实为 %08x\n",a,expected,v);
                throw std::runtime_error("ARM 读回不符");
            }
        }
    }
};

int main(int argc,char **argv) try {
    bool video=argc==4 && std::string(argv[3])=="--vbe-hp";
    if(argc!=3 && !video) throw std::runtime_error("用法: ddr ddr.rom 内存MiB [--vbe-hp]");
    int mb=std::stoi(argv[2]);
    if(mb<2 || mb>128) throw std::runtime_error("内存超出 2 到 128 MiB 的范围");
    Ddr pc(mb);
    pc.mem.fast_video=video;
    std::ifstream f(argv[1],std::ios::binary);
    if(!f.read(reinterpret_cast<char*>(&pc.mem.ram[0xf0000]),65536) || f.peek()!=EOF)
        throw std::runtime_error("没有读到完整测试 ROM");
    Service service;
    service.reset(pc.mem);
    if(!pc.mem.direct) throw std::runtime_error("请先加载 HP0 位流");
    using Clock=std::chrono::steady_clock;
    auto start=Clock::now(), last=start;
    u32 prev=0;
    bool watch=video && (service.bus.read(14)>>16)==0x5642;
    while(pc.phase<(video ? 6u : 4u)) {
        service.step(pc);
        if(pc.phase!=prev) {
            u32 first=pc.phase<3 ? 0x100000 : 0;
            u32 end=pc.phase<3 ? pc.mem.ram.size() : 0x100000;
            if(pc.phase>4) {
                first=Memory::video_base;
                end=first+Memory::video_size;
            }
            auto now=Clock::now();
            printf("PL phase=%u [%08x,%08x) %s %.3f s\n", pc.phase,first,end,
                   pc.phase&1 ? "write" : "read",std::chrono::duration<double>(now-last).count());
            if(!(pc.phase&1)) {
                pc.check(first,end);
                if(video && pc.phase==4) {
                    auto p=pc.mem.pixels;
                    if(std::any_of(p,p+Memory::video_size,[](u8 b){return b!=0;}))
                        throw std::runtime_error("写普通内存时覆盖了显存");
                    if(watch && (service.bus.read(14)&2)) throw std::runtime_error("出现多余的画面刷新");
                }
                if(pc.phase==6) {
                    for(u32 a:{Memory::shadow,Memory::video_slot})
                        pc.check(a,std::min(u32(pc.mem.ram.size()),a+Memory::video_size));
                    if(watch) {
                        if(!(service.bus.read(14)&2)) throw std::runtime_error("没收到显存写入通知");
                        service.bus.write(14,0);
                        if(service.bus.read(14)&2) throw std::runtime_error("显存通知清除失败");
                    }
                    printf("VBE HP0 maps=%llu soft_ram=%llu watch=%d PASS\n",
                        (unsigned long long)pc.mem.video_maps,(unsigned long long)pc.mem.soft_ram,watch);
                }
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
    if(video) ok=ok && pc.mem.video_maps>0 && (mb<=int(Memory::shadow>>20) || pc.mem.soft_ram>0);
    service.halt();
    if(!ok) throw std::runtime_error("HP0 写入次数或缺页次数不对");
    printf("DDR + ao486 + ARM %d MiB, %.3f s PASS\n",mb,std::chrono::duration<double>(Clock::now()-start).count());
    return 0;
} catch(const std::exception &e) {
    fprintf(stderr,"%s\n",e.what());
    return 1;
}
