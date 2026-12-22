#pragma once
#include "timer.h"
#include <array>
#include <stdexcept>
#include <unordered_map>
#include <fcntl.h>
#include <unistd.h>

// 只有主通道的一块盘. 默认在内存里叠一层改动, 显式开写回才改镜像.
struct Ide {
    using Sector=std::array<u8,512>;
    std::unordered_map<u32,Sector> overlay;
    int file=-1;
    bool persist=false, irq=false;
    u32 total=0, cylinders=0, heads=16, spt=63;
    u8 count=1, lo=1, mid=0, hi=0, dev=0xa0, error=1, status=0x50, control=0;
    u8 multiple=0;
    enum Transfer { None, Identify, Read, Write } transfer=None;
    Sector buffer{};
    u32 pos=0, lba=0, left=0, block=0, group=1;
    u64 reads=0, writes=0;
    ~Ide() { if(file>=0) close(file); }
    void open(const char *path,bool writeback) {
        persist=writeback;
        file=::open(path,persist ? O_RDWR : O_RDONLY);
        off_t len=lseek(file,0,SEEK_END);
        if(len<=0 || len%512 || len/512>0x0fffffff)
            throw std::runtime_error("硬盘打不开或不是按扇区对齐的 LBA28 镜像");
        total=len/512;
        cylinders=std::min((total+heads*spt-1)/(heads*spt),65535u);
    }
    void sector(bool store) {
        if(!persist) {
            if(store) { overlay[lba]=buffer; return; }
            auto item=overlay.find(lba);
            if(item!=overlay.end()) { buffer=item->second; return; }
        }
        auto offset=off_t(lba)*512;
        ssize_t n=store ? pwrite(file,buffer.data(),512,offset) : pread(file,buffer.data(),512,offset);
        if(n!=512) throw std::runtime_error("硬盘读写失败");
    }
    void identify() {
        auto word=[&](int i,u32 v) { buffer[2*i]=v; buffer[2*i+1]=v>>8; };
        auto text=[&](int i,int n,const char *s) {
            for(int k=0;k<n;++k) buffer[2*i+(k^1)]=*s ? *s++ : ' ';
        };
        buffer.fill(0);
        u32 cyl=std::min(16383u,cylinders);
        word(0,0x40); word(1,cyl); word(3,heads); word(4,512*spt); word(5,512); word(6,spt);
        text(10,20,"Z7LITE-0001"); text(23,8,"1.0"); text(27,40,"ao486 Z7-Lite IDE");
        word(20,3); word(21,512); word(22,4);
        word(47,0x8010); word(48,1); word(49,0x200); word(51,0x200); word(53,3);
        word(54,cyl); word(55,heads); word(56,spt); word(59,0x100|multiple);
        word(57,cyl*heads*spt); word(58,cyl*heads*spt>>16);
        word(60,total); word(61,total>>16);
        word(64,3); word(67,120); word(68,120); word(80,0x3e);
        word(82,0x4000); word(83,0x5000); word(84,0x4000);
        word(85,0x4000); word(86,0x5000); word(87,0x4000); word(93,0x6001);
    }
    void signal(Interrupts &pic) {
        if(!(control&2) && !irq) pic.raise(14);
        irq=true;
    }
    void advance(Interrupts &pic) {
        pos=0;
        if(transfer==Identify) { transfer=None; status=0x50; return; }
        bool store=transfer==Write;
        if(store) { sector(true); ++writes; }
        else ++reads;
        ++lba;
        --count;
        if(dev&0x40) {
            lo=lba; mid=lba>>8; hi=lba>>16; dev=(dev&0xf0)|((lba>>24)&15);
        } else {
            lo=lba%spt+1;
            dev=(dev&0xf0)|((lba/spt)%heads);
            mid=lba/spt/heads; hi=(lba/spt/heads)>>8;
        }
        if(!--left) {
            transfer=None;
            status=0x50;
            if(store) signal(pic);
        } else {
            if(!store) sector(false);
            if(!--block) { block=group; signal(pic); }
        }
    }
    void command(u8 cmd,Interrupts &pic) {
        status=0x50;
        error=0;
        pos=0;
        transfer=None;
        irq=false;
        switch(cmd) {
            case 0xec:
                transfer=Identify; status=0x58;
                identify();
                break;
            case 0xc6:
                if(count>16 || (count&(count-1))) error=4;
                else multiple=count;
                break;
            case 0x20: case 0x21: case 0x30: case 0x31: case 0xc4: case 0xc5:
                group=(cmd==0xc4 || cmd==0xc5) ? multiple : 1;
                if(!group) { error=4; break; }
                block=group;
                left=count ? count : 256;
                if(dev&0x40) lba=((dev&15)<<24)|(hi<<16)|(mid<<8)|lo;
                else {
                    if(!lo || lo>spt || (dev&15)>=heads) { error=16; break; }
                    lba=(((hi<<8)+mid)*heads+(dev&15))*spt+lo-1;
                }
                if(lba>=total || total-lba<left) { error=16; break; }
                status=0x58;
                if(cmd==0x30 || cmd==0x31 || cmd==0xc5) { transfer=Write; return; }
                transfer=Read; sector(false);
                break;
            case 0x91: if(count) { heads=(dev&15)+1; spt=count; } break;
            case 0xe7: case 0xea:
                if(persist && fsync(file)) throw std::runtime_error("硬盘同步失败");
                break;
            case 0x90: error=1; signal(pic); return;
            case 0x10: case 0x40: case 0x41: case 0x70: case 0xef: break;
            default: error=4; break;
        }
        if(error) status=0x51;
        signal(pic);
    }
    u32 in(u16 p,u32 n,Interrupts &pic) {
        if(file<0) return 0xff;
        if(p==0x1f7) irq=false;
        if(dev&16) return p==0x1f6 ? dev : 0;
        switch(p) {
            case 0x1f0: {
                if(transfer!=Read && transfer!=Identify) return 0;
                u32 v=0;
                for(u32 i=0;i<n && transfer!=None;i++) {
                    v|=u32(buffer[pos++])<<(8*i);
                    if(pos==512) advance(pic);
                }
                return v;
            }
            case 0x1f1: return error;
            case 0x1f2: return count;
            case 0x1f3: return lo;
            case 0x1f4: return mid;
            case 0x1f5: return hi;
            case 0x1f6: return dev;
            default: return status;
        }
    }
    void out(u16 p,u32 n,u32 v,Interrupts &pic) {
        if(file<0) return;
        switch(p) {
            case 0x1f0:
                for(u32 i=0;i<n && transfer==Write;i++) {
                    buffer[pos++]=u8(v>>(8*i));
                    if(pos==512) advance(pic);
                }
                break;
            case 0x1f2: count=v; break;
            case 0x1f3: lo=v; break;
            case 0x1f4: mid=v; break;
            case 0x1f5: hi=v; break;
            case 0x1f6: dev=0xa0|v; break;
            case 0x1f7: if(!(dev&16)) command(v,pic); break;
            case 0x3f6:
                if(v&4) { status=0x80; transfer=None; irq=false; }
                else if(control&4) {
                    count=lo=error=1; mid=hi=multiple=0;
                    dev=0xa0; status=0x50;
                }
                control=v;
                break;
        }
    }
};

// 第一次读由 PS 回答, 顺带写入整扇区. 中间的 IN 在 PL 完成, 下次 IDE 请求才需要同步游标.
struct IdeBuffer {
    Ide *disk=nullptr;
    bool active=false;
    u64 fills=0, bytes=0;
    template<class Bus> void prepare(Bus &bus,u32 op,u32 port,u32 n) {
        if(!disk || ((port&0xfff8)!=0x1f0 && port!=0x3f6)) return;
        auto &d=*disk;
        if(active) {
            // 既可能到了扇区末尾, 也可能读到一半换设备或改了读取宽度.
            u32 pos=bus.read(3)&511;
            if(pos<d.pos || (pos&1)) throw std::runtime_error("IDE 扇区内的位置不对");
            bytes+=pos-d.pos;
            d.pos=pos;
            bus.write(10,0);
            active=false;
        }
        if(op!=In || port!=0x1f0 || (n!=2 && n!=4) || d.pos || (d.dev&16) || d.transfer!=Ide::Read)
            return;
        for(u32 i=0;i<512;i+=4) {
            u32 value;
            memcpy(&value,d.buffer.data()+i,4);
            bus.write(11,value);
        }
        ++fills;
        active=true;
    }
};
