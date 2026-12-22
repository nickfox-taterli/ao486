#pragma once
#include "floppy.h"
#include "ide.h"
#include "input.h"
#include "ne2000.h"
#include "vga.h"
#include "row.h"
#include <chrono>

struct PC {
    Memory mem;
    Vga video;
    Interrupts pic;
    Timer pit;
    Rtc rtc;
    Kbc kbc;
    Serial serial;
    Floppy fd;
    Ide hd;
    Ne2000 nic;
    EscapeRow draw;
    bool io_log=false, http_ready=false;
    u8 port92=2;
    u32 loopback=0, exchanges=0;
    // 给客机留一组试验端口. 时间来自 ARM 的单调时钟, 不受客机 PIT 分频影响.
    u32 link(u16 port) const {
        using namespace std::chrono;
        if(port==0x4860) return 0x3031375a;
        if(port==0x4864) return loopback;
        if(port==0x4868) return u32(duration_cast<milliseconds>(steady_clock::now().time_since_epoch()).count());
        return exchanges;
    }
    explicit PC(int mb) : mem(mb) {}
    void rom(const char *file,u32 addr,u32 size) {
        std::ifstream f(file,std::ios::binary);
        if(!f.read(reinterpret_cast<char*>(mem.ram.data()+addr),size) || f.peek()!=EOF)
            throw std::runtime_error(std::string("ROM 缺失或长度错误, ")+file);
    }
    void option_rom(const char *path) {
        constexpr u32 addr=0xc0000;
        auto data=mem.ram.data()+addr;
        std::ifstream f(path,std::ios::binary);
        if(!f.read(reinterpret_cast<char*>(data),3) || data[0]!=0x55 || data[1]!=0xaa ||
           !data[2] || data[2]>128) throw std::runtime_error("扩展 ROM 的头不对");
        u32 n=data[2]*512;
        if(!f.read(reinterpret_cast<char*>(data+3),n-3) || f.peek()!=EOF)
            throw std::runtime_error("扩展 ROM 长度和头里的记录不符");
        u8 sum=0;
        for(u32 i=0;i<n;i++) sum+=data[i];
        if(sum) throw std::runtime_error("扩展 ROM 校验不通过");
        // SeaVGABIOS 上电时会把显存大小和有效模式写回 C 段, 系统 ROM 仍然只读.
        mem.video_shadow=true;
        video.vbe.ram.resize(Vbe::size);
    }
    bool dispi(u16 port,u32 n) const {
        return n==2 && port>=0x1ce && port<=0x1d0 && video.vbe.present();
    }
    void load_linux(const char *path) {
        std::ifstream f(path,std::ios::binary);
        auto word=[&]() {
            u32 x;
            if(!f.read(reinterpret_cast<char*>(&x),4)) throw std::runtime_error("启动包没读完整");
            return x;
        };
        if(word()!=0x31375a41 || word()!=(mem.ram.size()>>20))
            throw std::runtime_error("启动包格式或内存大小不符");
        for(;;) {
            u32 addr=word(), n=word();
            if(!addr) {
                if(n!=1474560) throw std::runtime_error("缺少 Linux 启动盘");
                fd.image.resize(n);
                if(!f.read(reinterpret_cast<char*>(fd.image.data()),n)) throw std::runtime_error("软盘没读完整");
                break;
            }
            if(addr<0x100000 || addr>=mem.ram.size() || n>mem.ram.size()-addr ||
               !f.read(reinterpret_cast<char*>(mem.ram.data()+addr),n))
                throw std::runtime_error("内核映像位置或长度不对");
        }
    }
    int interrupt() {
        if(!(pic.master.irr|pic.slave.irr)) return -1;
        return pic.vector();
    }
    void ack() { pic.ack(); }
    void advance(u32 ticks) {
        pit.advance(ticks,pic);
        rtc.advance(ticks,pic);
        kbc.advance(ticks,pic);
        serial.advance(pic);
    }
    u8 input(u16 p) {
        if(p<16 || p==0x81) return fd.dma.read(p);
        if(p==0x20 || p==0x21) return pic.master.read(p&1);
        if(p==0xa0 || p==0xa1) return pic.slave.read(p&1);
        if((p>=0x40 && p<=0x43) || p==0x61) return pit.read(p);
        if(p==0x60 || p==0x64) return kbc.read(p==0x64);
        if(p==0x70) return rtc.index;
        if(p==0x71) return rtc.read();
        if(p==0x92) return port92;
        if(p>=0x3b0 && p<=0x3df) return video.in(p,pit.ticks);
        if(p>=0x3f0 && p<=0x3f7) return fd.read(p);
        if(p>=0x3f8 && p<=0x3ff) return serial.read(p&7);
        if(p==0x88e || p==0x888e) return 1;
        return 0xff;
    }
    void output(u16 p,u8 v) {
        if(p<16 || p==0x81) fd.dma.write(p,v);
        else if(p==0x20 || p==0x21) pic.master.write(p&1,v);
        else if(p==0xa0 || p==0xa1) pic.slave.write(p&1,v);
        else if((p>=0x40 && p<=0x43) || p==0x61) pit.write(p,v);
        else if(p==0x60 || p==0x64) {
            if(p==0x60) kbc.data(v);
            else kbc.command(v);
            port92=(port92&~2)|(kbc.output&2);
            mem.a20(port92&2);
        } else if(p==0x70) rtc.index=v&127;
        else if(p==0x71 && rtc.index!=12 && rtc.index!=13) rtc.ram[rtc.index]=v;
        else if(p==0x92) {
            port92=v;
            kbc.output=(kbc.output&~2)|(v&2);
            mem.a20(v&2);
            if(v&1) kbc.reset=true;
        } else if(p>=0x3b0 && p<=0x3df) video.out(p,v);
        else if(p>=0x3f0 && p<=0x3f7) fd.write(p,v,mem,pic);
        else if(p>=0x3f8 && p<=0x3ff) serial.write(p&7,v);
        else if(p==0xe9 || p==0x8888 || p==0x402 || p==0x403) fputc(v,stderr);
    }
    // x86 的 outw 常把 VGA 索引和数据一起写, 按低字节在前拆开.
    u32 in(u16 port,u32 n) {
        u32 v=0;
        if(dispi(port,n)) v=video.vbe.read(port);
        else if((port&0xfff0)==0x4860 && n==4) v=link(port);
        else if((port&0xfff0)==0x4870 && n==4) v=draw.in(port);
        else if(nic.link && (port&0xffe0)==0x300) {
            v=nic.read(port-0x300,n);
            nic.sync(pic);
        }
        else if((port&0xfff8)==0x1f0 || port==0x3f6) v=hd.in(port,n,pic);
        else for(u32 i=0;i<n;++i) v |= u32(input(port+i)) << (i*8);
        if(io_log && port!=0x1f0) fprintf(stderr,"in%u %04x %08x\n",n,port,v);
        return v;
    }
    void out(u16 port,u32 n,u32 v) {
        if(io_log && port!=0x1f0) fprintf(stderr,"out%u %04x %08x\n",n,port,v);
        if(dispi(port,n)) {
            auto &fb=video.vbe;
            bool was_active=fb.active();
            fb.write(port,v);
            if(mem.pixels && port!=0x1ce) {
                mem.bank_offset=fb.active() ? fb.wr*fb.granularity() : Vbe::size;
                // 切模式时 ROM 可能要求清空整屏, 不能留下上个画面的缓存副本.
                if(!was_active && fb.active() && !(fb.enable&128)) mem.flush=true;
            }
            if(port!=0x1ce && video.vbe.index!=5) ++video.changes;
        } else if((port&0xfff0)==0x4870 && n==4) {
            draw.out(port,v);
        } else if(port==0x4860 && n==4) {
            // 两个系统都在 listen 成功后写 HTTP, 读端仍然返回板卡标识.
            http_ready=v==0x48545450;
        } else if(port==0x4864 && n==4) {
            loopback=((v<<7)|(v>>25))+0x01048610u;
            ++exchanges;
        } else if(nic.link && (port&0xffe0)==0x300) {
            nic.write(port-0x300,n,v);
            nic.sync(pic);
        } else if((port&0xfff8)==0x1f0 || port==0x3f6) hd.out(port,n,v,pic);
        else for(u32 i=0;i<n;++i) output(port+i,u8(v>>(i*8)));
    }
};
