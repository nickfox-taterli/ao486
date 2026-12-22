#include "bus.h"
#include "pc.h"
#include <chrono>
#include <fstream>

// 文件放在内存里. 两次用相同的命令和数据, 去掉 SD 卡本身的速度波动.
struct Machine : PC {
    u32 sectors, result=0, words=0;
    Machine(u32 count,const char *rom) : PC(4), sectors(count) {
        this->rom(rom,0xf0000,65536);
        char path[]="/dev/shm/ao486-pio.XXXXXX";
        int fd=mkstemp(path);
        if(fd<0) throw std::runtime_error("创建临时盘失败");
        hd.file=fd;
        unlink(path);
        hd.total=count;
        u32 value=0x13579bdf;
        for(u32 i=0;i<count;i++) {
            u32 data[128];
            for(auto &d:data) {
                d=value;
                value+=0x9e3779b9u;
            }
            if(write(fd,data,sizeof(data))!=sizeof(data)) throw std::runtime_error("临时盘没写完");
        }
    }
    u32 in(u16 p,u32 n) {
        if(p==0xe8) return sectors;
        if(p==0x1f0) ++words;
        return PC::in(p,n);
    }
    void out(u16 p,u32 n,u32 v) {
        if(p==0xf4) result=v;
        else PC::out(p,n,v);
    }
};

static void test(const char *rom,u32 sectors,bool cached) {
    auto machine=std::make_unique<Machine>(sectors,rom);
    auto &pc=*machine;
    Service service;
    service.reset(pc.mem);
    if(!service.hp || !(service.bus.read(0)&IdeRead)) throw std::runtime_error("需要带 IDE 缓冲的 HP0 位流");
    if(cached) service.ide.disk=&pc.hd;
    using clock=std::chrono::steady_clock;
    auto start=clock::now();
    for(u64 i=0;!pc.result && i<u64(sectors)*120000;++i) service.step(pc);
    double seconds=std::chrono::duration<double>(clock::now()-start).count();
    auto &ide=service.ide;
    // 按字读时 PS 接头两个和最后四个字节, 按双字读时接头尾各四个字节.
    u32 calls=sectors/2*(cached ? 3+2 : 256+128);
    if(pc.result!=0x4861de || pc.hd.reads!=sectors || pc.words!=calls ||
       ide.fills!=(cached ? sectors : 0) || ide.bytes!=(cached ? sectors*505 : 0) || ide.active) {
        service.trace();
        service.stats(pc.mem);
        fprintf(stderr,"result=%x reads=%llu calls=%u fills=%llu bytes=%llu active=%d\n",pc.result,
                (unsigned long long)pc.hd.reads,pc.words,(unsigned long long)ide.fills,
                (unsigned long long)ide.bytes,ide.active);
        throw std::runtime_error("连续读结果或 PS 交接计数不对");
    }
    service.halt();
    printf("IDE %u Hz sectors=%u buffer=%d words=%u calls=%u PL=%llu bytes %.6f s PASS\n",
           service.hz,sectors,cached,sectors*128,pc.words,(unsigned long long)ide.bytes,seconds);
    fflush(stdout);
}

int main(int argc,char **argv) try {
    if(argc!=4) return 2;
    int sectors=std::stoi(argv[2]), repeat=std::stoi(argv[3]);
    if(sectors<16 || sectors>32768 || sectors%16 || repeat<1 || repeat>9) return 2;
    for(int i=0;i<repeat;i++) {
        test(argv[1],sectors,i%2);
        test(argv[1],sectors,!(i%2));
    }
    return 0;
} catch(const std::exception &e) {
    fprintf(stderr,"%s\n",e.what());
    return 1;
}
