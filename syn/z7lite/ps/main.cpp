#include "bus.h"
#include "pc.h"
#include "control.h"
#if __has_include(<libslirp.h>)
#include "network.h"
#endif
#include <chrono>
#include <csignal>
#include <memory>

static volatile sig_atomic_t stop=0;
static void interrupt(int) { stop=1; }

int main(int argc,char **argv) try {
    const char *bios="bochs_legacy", *vga="vgabios-lgpl", *floppy=nullptr, *linux_img=nullptr, *hdd=nullptr, *text=nullptr;
#ifdef MODEL
    std::string state;
    u32 step=8;
#else
    std::string state="/dev/shm/ao486";
    u32 step=0;
#endif
    std::string history;
    bool shadow=false, vbe=false, vbe_hp=false;
    int ram=32, http=0;
    u64 limit=0;
    bool cache=true, ide_buffer=true, writeback=false, trace=false, log=false;
    for(int i=1;i<argc;++i) {
        std::string arg=argv[i];
        auto next=[&] {
            if(++i==argc) throw std::runtime_error("选项缺参数");
            return argv[i];
        };
        if(arg=="--bios") bios=next();
        else if(arg=="--vga") { vga=next(); vbe=false; }
        else if(arg=="--vbe") { vga=next(); vbe=true; }
        else if(arg=="--vbe-hp") vbe_hp=true;
        else if(arg=="--linux") linux_img=next();
        else if(arg=="--fd") floppy=next();
        else if(arg=="--hdd") hdd=next();
        else if(arg=="--writeback") writeback=true;
        else if(arg=="--ram") ram=std::stoi(next());
        else if(arg=="--http") http=std::stoi(next());
        else if(arg=="--polls") limit=std::stoull(next());
        else if(arg=="--ticks") step=std::stoul(next());
        else if(arg=="--state") state=next();
        else if(arg=="--text") text=next();
        else if(arg=="--no-cache") cache=false;
        else if(arg=="--no-ide-buffer") ide_buffer=false;
        else if(arg=="--history") history=next();
        else if(arg=="--shadow") shadow=true;
        else if(arg=="--trace") trace=true;
        else if(arg=="--io") log=true;
        else throw std::runtime_error("不认识这个选项, "+arg);
    }
    if(ram<4 || ram>224 || step>128) throw std::runtime_error("内存或定时器步长超出范围");
    auto guest=std::make_unique<PC>(ram);
    auto &pc=*guest;
    pc.rom(bios,0xf0000,65536);
    if(vbe_hp && !vbe) throw std::runtime_error("--vbe-hp 还需要 --vbe 和显卡 ROM");
    pc.mem.fast_video=vbe_hp;
    if(vbe) pc.option_rom(vga);
    else pc.rom(vga,0xc0000,32768);
    if(floppy && linux_img) throw std::runtime_error("软盘和 Linux 启动包只能选一个");
    if(floppy) pc.fd.open(floppy);
    if(linux_img) pc.load_linux(linux_img);
    if(hdd) pc.hd.open(hdd,writeback);
    pc.rtc.setup(ram,!pc.fd.image.empty(),pc.hd.cylinders,pc.hd.heads,pc.hd.spt);
    pc.io_log=log;
    pc.mem.protect_rom=!shadow;
    Control remote;
    remote.start(state);
#if __has_include(<libslirp.h>)
    std::unique_ptr<Network> lan;
    if(http) lan=std::make_unique<Network>(pc.nic,http);
#else
    if(http) throw std::runtime_error("编译时缺少 libslirp-dev, 安装后重新编译 ao486");
#endif
    Service service;
    service.verbose=trace;
    // 追踪时保留完整的读端口记录.
    if(ide_buffer && !log && !trace && history.empty()) service.ide.disk=&pc.hd;
    if(!history.empty()) service.history=std::make_unique<History>(history);
    signal(SIGINT,interrupt);
    signal(SIGTERM,interrupt);
    using clock=std::chrono::steady_clock;
    auto start=clock::now(), last=start;
    auto frame=start, status=start, active_until=start, quick_until=start;
    service.reset(pc.mem,cache);
    if(vbe_hp) pc.video.vbe.attach(pc.mem.pixels);
    auto zero=clock::now();
    for(u64 i=0;!stop && !pc.kbc.reset && (!limit || i<limit);++i) {
        if(!(i&15)) {
            if(step) pc.advance(step);
            else pc.advance(pc.pit.due(std::chrono::duration_cast<std::chrono::microseconds>(clock::now()-zero).count()));
        }
        service.step(pc);
        // 上一个 IN 已经答复. 趁 486 检查列号和着色时, A9 先算一个像素.
        if(__builtin_expect(pc.draw.due,0)) pc.draw.prepare();
        if(!(i&2047)) {
            if(pc.nic.link) {
                pc.nic.link->poll();
                pc.nic.sync(pc.pic);
            }
            bool input=false;
            if(!remote.commands(pc,input)) break;
            auto now=clock::now();
            // 敲键盘和移动鼠标时勤看几眼显存. 开机和后台跑程序时少搬几次整屏.
            if(input) {
                active_until=now+std::chrono::milliseconds(950);
                quick_until=now+std::chrono::milliseconds(160);
            }
            int interval=now<active_until ? 30 : (pc.video.vbe.active() ? 125 : 66);
            // 输入刚到时先等光标. HP0 可以只抄改过的行, 旧显存和整帧输出仍按原来的节奏.
            if(now<quick_until && remote.can_refresh_rows(pc.video.vbe)) interval=8;
            if(!i || now-frame>std::chrono::milliseconds(interval)) {
                bool update=!i || now-status>std::chrono::milliseconds(400);
                remote.snapshot(pc,service,std::chrono::duration<double>(now-start).count(),true,update);
                if(update) status=now;
                frame=now;
            }
            if(now-last>std::chrono::seconds(3)) {
                double sec=std::chrono::duration<double>(now-start).count();
                fprintf(stderr,"t=%.2f rate=%.0f/s fd=%llu+%llu hd=%llu+%llu ticks=%llu ",sec,i/sec,
                        (unsigned long long)pc.fd.reads,(unsigned long long)pc.fd.writes,
                        (unsigned long long)pc.hd.reads,(unsigned long long)pc.hd.writes,
                        (unsigned long long)pc.pit.ticks);
                service.trace();
                if(text) std::ofstream(text)<<pc.video.text();
                fflush(stdout);
                last=now;
            }
        }
    }
    service.trace();
    service.stats(pc.mem);
    if(service.history) service.history->save();
    remote.snapshot(pc,service,std::chrono::duration<double>(clock::now()-start).count(),false,true);
    service.halt();
    if(text) std::ofstream(text)<<pc.video.text();
    fprintf(stderr,"%s",pc.video.text().c_str());
    if(pc.kbc.reset) fprintf(stderr,"guest reset\n");
    return pc.kbc.reset ? 3 : 0;
} catch(const std::exception &e) {
    fprintf(stderr,"%s\n",e.what());
    return 1;
}
