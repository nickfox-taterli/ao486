#pragma once
#include "bus.h"
#include "bands.h"
#include <cstdlib>
#include "pc.h"
#include <array>
#include <cerrno>
#include <fstream>
#include <memory>
#include <string>
#include <sys/file.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/un.h>

// ARM 本地只收 Unix 数据报. 主机工具通过 SSH 拿快照, PS 不用开 HTTP 端口.
class Control {
    std::string dir;
    int sock=-1, lock=-1;
    u32 changes=~0u;
    Bands bands;
    bool local=getenv("Z7_VBE_ROWS")!=nullptr;
    std::vector<u8> visible;
    u64 pixel_bytes=0, frames=0, partial=0;
    // 小片子只放得下 32 位计数. ARM 定期取差值, 挂一晚上也不会把命中率算反.
    u64 counters[5]{};
    u64 sample(Service &s,u32 reg) {
        if(!s.accelerated || (reg>10 && !s.hp)) return 0;
        auto &total=counters[reg-9];
        total+=u32(s.bus.read(reg)-u32(total));
        return total;
    }
    void publish(const std::string &name,const void *ptr,size_t n) const {
        auto file=dir+"/"+name;
        auto temp=file+".tmp";
        std::ofstream out(temp,std::ios::binary);
        out.write(static_cast<const char*>(ptr),n);
        out.close();
        if(!out || rename(temp.c_str(),file.c_str())) throw std::runtime_error("发布客机快照失败");
    }
public:
    void start(const std::string &path) {
        if(path.empty()) return;
        dir=path;
        if(mkdir(dir.c_str(),0700) && errno!=EEXIST) throw std::runtime_error("创建会话目录失败");
        lock=open((dir+"/lock").c_str(),O_WRONLY|O_CREAT,0600);
        if(lock<0 || flock(lock,LOCK_EX|LOCK_NB)) throw std::runtime_error("已有一个 PC 在运行");
        sockaddr_un addr{};
        addr.sun_family=AF_UNIX;
        auto name=dir+"/input";
        if(name.size()>=sizeof(addr.sun_path)) throw std::runtime_error("会话目录路径太长");
        strcpy(addr.sun_path,name.c_str());
        unlink(addr.sun_path);
        sock=socket(AF_UNIX,SOCK_DGRAM|SOCK_NONBLOCK,0);
        if(sock<0 || bind(sock,reinterpret_cast<sockaddr*>(&addr),sizeof(addr)))
            throw std::runtime_error("打开键鼠接口失败");
    }
    ~Control() {
        if(sock>=0) { close(sock); unlink((dir+"/input").c_str()); }
        if(lock>=0) close(lock);
    }
    bool commands(PC &pc,bool &input,bool &moving) {
        if(sock<0) return true;
        auto &kbd=pc.kbc;
        for(int i=0;i<32;++i) {
            u8 data[4096];
            ssize_t len=recv(sock,data,sizeof(data),0);
            if(len<=0) break;
            if(data[0]=='Q') return false;
            input=true;
            if(data[0]=='S') {
                pc.serial.rx.insert(pc.serial.rx.end(),data+1,data+len);
            } else if(data[0]=='M' && len==4) {
                if(data[1] || data[2]) moving=true;
                kbd.mouse(int8_t(data[1]),-int8_t(data[2]),data[3]);
            } else if(data[0]=='K') {
                // 每个事件带上两套扫描码. 控制器开了翻译就发第一套.
                for(ssize_t j=1;j+2<len;j+=3) {
                    if(data[j+2]&2) kbd.keys.push_back(0xe0);
                    bool up=data[j+2]&1;
                    if((kbd.config&64) || kbd.scan_set==1) kbd.keys.push_back(data[j]|(up<<7));
                    else {
                        if(up) kbd.keys.push_back(0xf0);
                        kbd.keys.push_back(data[j+1]);
                    }
                }
            }
        }
        return true;
    }
    bool can_refresh_rows(const Vbe &v) const {
        return local && v.shared && v.active() && v.depth==32;
    }
    void snapshot(PC &pc,Service &s,double sec,bool running,bool status) {
        if(sock<0) return;
        auto &ext=pc.video.vbe;
        bool watch=false;
        u32 first=0, end=Vbe::size;
        if(ext.shared && ext.active()) {
            u32 state=s.bus.read(14);
            watch=(state>>16)==0x5642;
            // 新版先清标志再复制, 复制期间来的写入会留下下一帧标志. 老版按状态轮询刷新.
            if(watch && (state&2)) {
                s.bus.write(14,0);
                __sync_synchronize();
                // 清除动作会把旧范围锁住. PS 也动过显卡或显存时, 仍得重读整个可见窗口.
                if((state&0x8000) && changes==pc.video.changes) {
                    u32 span=s.bus.read(14);
                    u32 lo=(span>>3)&63, hi=(span>>9)&63;
                    if((span&4) && lo<=hi) {
                        first=lo<<17;
                        end=(hi+1)<<17;
                    }
                }
                ++pc.video.changes;
            } else if(!watch && status) ++pc.video.changes;
        }
        if(changes!=pc.video.changes && ext.active()) {
            changes=pc.video.changes;
            u32 top=0;
            u32 copied=ext.frame(visible,pc.video.dac,pc.video.mask,first,end,&top);
            if(copied) {
                pixel_bytes+=copied;
                ++frames;
                if(copied<ext.width*ext.height*ext.bytes()) ++partial;
                // 只有 Go 管理台会请求行更新. 命令行和其他色深仍拿原来的整帧快照.
                if(local && ext.depth==32) {
                    bands.update(dir+"/vga",visible.data()+16,ext.width,ext.height,top,copied/(ext.width*4));
                } else {
                    bands.reset();
                    publish("vga",visible.data(),visible.size());
                }
                publish("text","",0);
            }
        } else if(changes!=pc.video.changes) {
            bands.reset();
            changes=pc.video.changes;
            // 帧格式固定, 不把 C++ 结构填充或指针扔进文件里.
            struct Frame {
                u8 plane[4][65536], seq[8], crtc[32], gfx[16], attr[32], dac[768], mask;
            };
            auto frame=std::make_unique<Frame>();
            auto &v=pc.video;
            memcpy(frame->plane,v.plane,sizeof(v.plane));
            memcpy(frame->seq,v.seq,sizeof(v.seq));
            memcpy(frame->crtc,v.crtc,sizeof(v.crtc));
            memcpy(frame->gfx,v.gfx,sizeof(v.gfx));
            memcpy(frame->attr,v.attr,sizeof(v.attr));
            memcpy(frame->dac,v.dac,sizeof(v.dac));
            frame->mask=v.mask;
            publish("vga",frame.get(),sizeof(*frame));
            auto text=v.text();
            publish("text",text.data(),text.size());
        }
        if(!status) return;
        char buf[1536];
        using ll=unsigned long long;
        auto &b=s.bus;
        u32 ip=b.read(4), mode=b.read(5), ax=b.read(6), sp=b.read(7);
        int len=snprintf(buf,sizeof(buf),
            "{\"pid\":%d,\"run\":%d,\"ram\":%u,\"hz\":%u,\"cs\":%u,\"ip\":%u,"
            "\"eax\":%u,\"esp\":%u,\"mode\":%u,\"mouse\":%d,\"keyboard\":%u,"
            "\"seconds\":%.3f,\"polls\":%llu,\"fetch\":%llu,\"reads\":%llu,\"writes\":%llu,"
            "\"irq\":%llu,\"pf\":%llu,\"ide_read\":%llu,\"ide_write\":%llu,"
            "\"fd_read\":%llu,\"fd_write\":%llu,\"exchanges\":%u,\"cache\":%u,"
            "\"ide_fills\":%llu,\"ide_bytes\":%llu,"
            "\"ihit\":%llu,\"dhit\":%llu,\"flush\":%llu,\"video\":%u,"
            "\"hp\":%d,\"maps\":%llu,\"ifill\":%llu,\"dfill\":%llu,\"hp_store\":%llu,"
            "\"vbe_hp\":%d,\"vbe_watch\":%d,\"video_maps\":%llu,\"soft_ram\":%llu,"
            "\"vbe_frames\":%llu,\"vbe_partial\":%llu,\"vbe_bytes\":%llu,"
            "\"nic\":%d,\"rx\":%llu,\"tx\":%llu,\"drops\":%llu,\"pit_ticks\":%llu,\"http\":%d,\"vbe\":%d,\"width\":%u,\"height\":%u,\"bpp\":%u}\n",
            getpid(),running,unsigned(pc.mem.ram.size()>>20),s.hz,
            mode&65535,ip,ax,sp,mode>>16,!!(pc.kbc.mouse_status&32),unsigned(pc.kbc.keys.size()),
            sec,ll(s.polls),ll(s.counts[1]),ll(s.counts[2]),ll(s.counts[3]),ll(s.irqs),ll(pc.mem.faults),
            ll(pc.hd.reads),ll(pc.hd.writes),ll(pc.fd.reads),ll(pc.fd.writes),pc.exchanges,unsigned(pc.mem.cache),
            ll(s.ide.fills),ll(s.ide.bytes),
            ll(sample(s,9)),ll(sample(s,10)),ll(s.purges),pc.video.changes,
            pc.mem.direct,ll(pc.mem.maps),ll(sample(s,11)),ll(sample(s,12)),ll(sample(s,13)),
            ext.shared!=nullptr,watch,ll(pc.mem.video_maps),ll(pc.mem.soft_ram),
            ll(frames),ll(partial),ll(pixel_bytes),
            pc.nic.link!=nullptr,ll(pc.nic.received),ll(pc.nic.sent),ll(pc.nic.dropped),ll(pc.pit.ticks),
            pc.http_ready,ext.active(),unsigned(ext.width),unsigned(ext.height),unsigned(ext.depth));
        if(len<0 || size_t(len)>=sizeof(buf)) throw std::runtime_error("状态太长");
        publish("status",buf,len);
    }
};
