#pragma once
#include "timer.h"
#include <array>
#include <algorithm>
#include <cstring>

// 模拟一块 16 位 ISA NE2000. 驱动从 0x310 搬字, 网卡的 16 KiB RAM 跟客机内存分开.
struct Ne2000 {
    struct Link {
        virtual void send(const u8 *,size_t)=0;
        virtual void poll()=0;
        virtual ~Link() = default;
    };
    Link *link=nullptr;
    std::array<u8,16384> ram{};
    u8 prom[32]{}, page1[16]{};
    u8 cmd=0x21, isr=0x80, imr=0, tx=0, tsr=0, rsr=0, rcr=0x20, tcr=2, dcr=0;
    u8 begin=0, end=0, boundary=0;
    u16 remote=0, count=0, length=0;
    bool level=false;
    u64 received=0, sent=0, dropped=0;
    Ne2000() {
        const u8 addr[]={0x02,0x48,0x60,0x70,0x10,0x01};
        for(u32 i=0;i<6;i++) page1[i+1]=prom[i*2]=prom[i*2+1]=addr[i];
        std::fill(prom+28,prom+32,0x57);
    }
    void sync(Interrupts &pic) {
        bool next=imr & isr & 0x7f;
        if(next && !level) pic.raise(10);
        level=next;
    }
    bool ring() const { return begin>=0x40 && begin<end && end<=0x80; }
    u16 next(u16 a) const {
        ++a;
        if(ring() && a==u16(end<<8)) return u16(begin<<8);
        return a;
    }
    void advance() {
        remote=next(remote);
        if(!--count) isr|=0x40;
    }
    // 环形缓冲区的头四字节由 8390 生成. 长度含帧尾四个字节, 不含这个头.
    void receive(const u8 *p,size_t n) {
        if(n<14 || n>1518 || (cmd&1) || (rcr&0x20) || !ring()) return;
        if(!(rcr&0x10)) {
            if(p[0]&1) {
                if(!(rcr & (p[0]==0xff ? 4 : 8))) return;
            } else if(memcmp(page1+1,p,6)) return;
        }
        u8 &cur=page1[7];
        if(cur<begin || cur>=end) return;
        int size=std::max<int>(60,n)+4;
        int pages=(size+4+255)>>8;
        int limit=boundary>=begin && boundary<end ? boundary : end-1;
        int space=limit-cur;
        if(space<0) space+=end-begin;
        if(space<pages) { ++dropped; isr|=0x10; return; }
        u16 pos=u16(cur<<8);
        auto put=[&](u8 v) { ram[pos-0x4000]=v; pos=next(pos); };
        cur+=pages;
        if(cur>=end) cur-=end-begin;
        rsr=(p[0]&1) ? 0x21 : 1;
        put(rsr); put(cur); put(u8(size)); put(u8(size>>8));
        for(int i=0;i<size;i++) put(size_t(i)<n ? p[i] : 0);
        ++received;
        isr|=1;
    }
    void transmit() {
        unsigned a=unsigned(tx)<<8;
        if(!link || a<0x4000 || a+length>0x8000 || length<14 || length>1518) {
            tsr=8;
            isr|=8;
            return;
        }
        auto data=ram.data()+(a-0x4000);
        if(tcr&6) receive(data,length);
        else link->send(data,length);
        ++sent;
        tsr=1;
        isr|=2;
    }
    u32 read(unsigned reg,unsigned n) {
        if(reg==0) return cmd;
        if(reg==0x1f) {
            cmd=0x21; isr=0x80; imr=0; count=0; level=false;
            return 0;
        }
        if(reg==0x10) {
            u32 v=0;
            for(unsigned i=0;i<n;i++) {
                u8 x=0xff;
                if(count) {
                    if(remote<32) x=prom[remote];
                    else if(remote>=0x4000 && remote<0x8000) x=ram[remote-0x4000];
                    advance();
                }
                v|=u32(x)<<(i*8);
            }
            return v;
        }
        if(reg>=16) return 0xff;
        if((cmd>>6)==1) return page1[reg];
        if((cmd>>6)==2) {
            switch(reg) {
                case 1: return begin;
                case 2: return end;
                case 4: return tx;
                case 12: return rcr;
                case 13: return tcr;
                case 14: return dcr;
                case 15: return imr;
            }
        }
        switch(reg) {
            case 3: return boundary;
            case 4: return tsr;
            case 7: return isr;
            case 8: return u8(remote);
            case 9: return remote>>8;
            case 12: return rsr;
            default: return 0;
        }
    }
    void write(unsigned reg,unsigned n,u32 v) {
        if(reg==0) {
            cmd=v&~4u;
            if(cmd&1) isr|=0x80;
            else if(cmd&2) {
                isr&=0x7f;
                if(!count && (cmd&0x18)) isr|=0x40;
                if(v&4) transmit();
            }
            return;
        }
        if(reg==0x10) {
            for(unsigned i=0;i<n && count;i++) {
                if(remote>=0x4000 && remote<0x8000) ram[remote-0x4000]=u8(v>>(i*8));
                advance();
            }
            return;
        }
        if(reg>=16) return;
        if((cmd>>6)==1) { page1[reg]=u8(v); return; }
        if((cmd>>6)!=0) return;
        switch(reg) {
            case 1: begin=v; break;
            case 2: end=v; break;
            case 3: boundary=v; break;
            case 4: tx=v; break;
            case 5: length=(length&0xff00)|u8(v); break;
            case 6: length=(length&255)|(v<<8); break;
            case 7: isr&=~(v&0x7f); break;
            case 8: remote=(remote&0xff00)|u8(v); break;
            case 9: remote=(remote&255)|(v<<8); break;
            case 10: count=(count&0xff00)|u8(v); break;
            case 11: count=(count&255)|(v<<8); break;
            case 12: rcr=v; break;
            case 13: tcr=v; break;
            case 14: dcr=v; break;
            case 15: imr=v&0x7f; break;
        }
    }
};
