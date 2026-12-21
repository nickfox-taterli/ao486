#pragma once
#include "timer.h"
#include <cstdio>
#include <deque>
#include <fstream>
#include <stdexcept>

// BIOS 和 DOS 用 DMA 通道 2 搬软盘扇区. 地址低 16 位绕回时页寄存器不变.
struct Dma {
    u16 base[8]{}, reg[8]{};
    u8 page=0, mask=15, mode=0, tc=0;
    bool high=false;
    u8 read(u16 p) {
        if(p==0x81) return page;
        if(p<8) { high=!high; return high ? reg[p] : reg[p]>>8; }
        if(p==8) { u8 r=tc; tc=0; return r; }
        if(p==15) return mask;
        return 0;
    }
    void write(u16 p,u8 v) {
        if(p==0x81) page=v;
        else if(p<8) {
            base[p]=high ? (base[p]&255)|(u16(v)<<8) : (base[p]&0xff00)|v;
            reg[p]=base[p];
            high=!high;
        } else if(p==10) {
            u8 bit=1<<(v&3);
            if(v&4) mask|=bit; else mask&=~bit;
        } else if(p==11 && (v&3)==2) mode=v;
        else if(p==12) high=false;
        else if(p==13) { high=false; tc=0; mask=15; }
        else if(p==14) mask=0;
        else if(p==15) mask=v;
    }
    bool transfer(Memory &mem,u8 *data,u32 n,bool store) {
        if((mask&4) || n>u32(reg[5])+1 || (u32(page)<<16)>=mem.ram.size()) return false;
        if(!store) mem.flush=true;
        for(u32 i=0;i<n;++i) {
            u8 &b=mem.ram[(u32(page)<<16)|reg[4]];
            if(store) data[i]=b;
            else b=data[i];
            reg[4]+=(mode&0x20) ? -1 : 1;
        }
        reg[5]-=n;
        if(reg[5]==65535) {
            tc|=4;
            if(mode&16) { reg[4]=base[4]; reg[5]=base[5]; }
            else mask|=4;
        }
        return true;
    }
};

struct Floppy {
    std::vector<u8> image;
    Dma dma;
    u8 dor=12, cylinder=0, st=0, sense=0, pos=0, command[16]{};
    std::deque<u8> reply;
    u64 reads=0, writes=0;
    void open(const char *path) {
        image.resize(1474560);
        std::ifstream f(path,std::ios::binary);
        if(!f.read(reinterpret_cast<char*>(image.data()),image.size()) || f.peek()!=EOF)
            throw std::runtime_error("需要 1.44 MiB 的软盘镜像");
    }
    void irq(Interrupts &pic) { if(dor&8) pic.raise(6); }
    void reset(Interrupts &pic) {
        pos=0;
        reply.clear();
        sense=4;
        st=0xc0;
        irq(pic);
    }
    u8 read(u16 p) {
        switch(p) {
            case 0x3f2: return dor;
            case 0x3f4: return !(dor&4) ? 0 : !reply.empty() ? 0xd0 : pos ? 0x90 : 0x80;
            case 0x3f5: {
                if(reply.empty()) return 0xff;
                u8 b=reply.front();
                reply.pop_front();
                return b;
            }
            case 0x3f7: return image.empty() ? 0x80 : 0;
            default: return 0xff;
        }
    }
    void write(u16 p,u8 v,Memory &mem,Interrupts &pic) {
        if(p==0x3f2) {
            bool rising=!(dor&4) && (v&4);
            dor=v;
            if(rising) reset(pic);
            return;
        }
        if(p==0x3f4 && (v&128)) { reset(pic); return; }
        if(p!=0x3f5 || !(dor&4)) return;
        command[pos++]=v;
        u8 op=command[0]&31;
        static const u8 sizes[32]={1,1,9,3,2,9,9,2,1,9,2,1,9,6,1,3,1,9,2,4,1,1,9,1,1,9,1,1,1,9,1,1};
        if(pos<sizes[op]) return;
        pos=0;
        u8 drive=command[1]&3;
        switch(op) {
            case 3: case 18: case 19: break;
            case 4: reply={u8(0x28|(command[1]&7)|(!cylinder<<4))}; break;
            case 7: case 15:
                cylinder=op==7 ? 0 : command[2];
                st=0x20|(command[1]&7);
                sense=0;
                irq(pic);
                break;
            case 8:
                if(sense) { reply={u8(0xc0| (4-sense)),0}; --sense; }
                else { reply={st,cylinder}; st=0x80; }
                break;
            case 10:
                reply={u8(command[1]&7),0,0,cylinder,u8((command[1]>>2)&1),1,2};
                irq(pic);
                break;
            case 5: case 6: case 12: {
                bool store=op==5;
                u8 c=command[2],h=command[3],r=command[4],eot=command[6];
                u32 count=u32(dma.reg[5])+1;
                bool ok=!drive && command[5]==2 && eot && eot<=18;
                while(ok && count) {
                    if(c>=80 || h>=2 || !r || r>18) { ok=false; break; }
                    u32 off=((c*2+h)*18+r-1)*512;
                    u32 n=std::min(count,512u);
                    if(off+n>image.size() || !dma.transfer(mem,image.data()+off,n,store)) { ok=false; break; }
                    if(store) ++writes; else ++reads;
                    count-=n;
                    if(++r>eot) {
                        r=1;
                        if(command[0]&128) { h^=1; if(!h) ++c; }
                        else ++c;
                    }
                }
                cylinder=c;
                st=drive|(h<<2)|(ok ? 0 : 0x40);
                reply={st,u8(ok ? 0 : 4),0,c,h,r,2};
                irq(pic);
                break;
            }
            case 16: reply={0x90}; break;
            case 20: reply={u8(command[0]&128 ? 16 : 0)}; break;
            default: reply={0x80}; break;
        }
    }
};
