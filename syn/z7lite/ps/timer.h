#pragma once
#include "memory.h"
#include <ctime>

// 两片 8259 级联. 请求先记在 IRR 里, 等 PL 真正接收中断再转到 ISR.
struct Pic {
    u8 irr=0, isr=0, mask=0xff, base=8, init=0;
    bool auto_eoi=false, read_service=false;
    int next() const {
        u32 ready=irr & ~mask;
        if(isr) ready &= (isr & -isr)-1;
        return ready ? __builtin_ctz(ready) : -1;
    }
    void raise(int line) { irr |= 1 << line; }
    void ack(unsigned line) {
        irr &= ~(1 << line);
        if(!auto_eoi) isr |= 1 << line;
    }
    u8 read(bool data) const { return data ? mask : (read_service ? isr : irr); }
    void write(bool data,u8 v) {
        if(data) {
            if(init==1) { base=v & 0xf8; ++init; }
            else if(init==2) ++init;
            else if(init==3) { auto_eoi=v&2; init=0; }
            else mask=v;
        } else if(v & 0x10) {
            irr=isr=mask=0;
            init=1;
            read_service=auto_eoi=false;
        } else if(v & 8) {
            if(v & 2) read_service=v&1;
        } else if(v & 0x20) {
            if(v & 0x40) isr &= ~(1 << (v&7));
            else isr &= isr-1;
        }
    }
};

struct Interrupts {
    Pic master, slave;
    int current=-1;
    Interrupts() { slave.base=0x70; }
    void raise(int line) {
        if(line<8) master.raise(line);
        else slave.raise(line-8);
    }
    int vector() {
        if(slave.next() >= 0) master.raise(2);
        else master.irr&=~4;
        int a=master.next();
        if(a<0) return -1;
        if(a==2) {
            int b=slave.next();
            if(b>=0) { current=b+8; return slave.base+b; }
        }
        current=a;
        return master.base+a;
    }
    void ack() {
        if(current<0) return;
        if(current>=8) { slave.ack(current-8); master.ack(2); }
        else master.ack(current);
        current=-1;
    }
};

struct Counter {
    u32 reload=65536, left=65536;
    u16 latched=0, temp=0;
    u8 ctrl=0x36;
    bool loaded=false, low_sent=false, low_recv=false, has_latch=false, has_status=false;
    bool gate=true;
    u8 mode() const { int m=(ctrl>>1)&7; return m>=6 ? m-4 : m; }
    bool high() const {
        if(mode()==3) return !gate || left > reload/2;
        if(mode()==2) return !gate || left != 1;
        return left==0;
    }
    u16 count() const {
        if(mode()!=3) return left;
        return left > reload/2 ? (left*2-reload) : (left*2);
    }
    void latch() { if(!has_latch) { latched=count(); has_latch=true; } }
    void control(u8 v) {
        if(!(v&0x30)) { latch(); return; }
        ctrl=v&63;
        loaded=low_sent=low_recv=has_latch=has_status=false;
    }
    void write(u8 v) {
        switch((ctrl>>4)&3) {
            case 1: temp=v; break;
            case 2: temp=v<<8; break;
            default:
                if(!low_recv) { temp=v; low_recv=true; return; }
                temp |= u16(v)<<8;
                low_recv=false;
        }
        reload=temp ? temp : 65536;
        left=reload;
        loaded=true;
    }
    u8 read() {
        if(has_status) { has_status=false; return ctrl | (!loaded<<6) | (high()<<7); }
        u16 v=has_latch ? latched : count();
        if((ctrl & 0x30)==0x30 && !low_sent) { low_sent=true; return v; }
        low_sent=has_latch=false;
        return (ctrl & 0x20) ? v>>8 : v;
    }
    bool advance(u32 ticks) {
        if(!loaded || !gate || !left) return false;
        if(left>ticks) { left-=ticks; return false; }
        if(mode()==2 || mode()==3) left=reload-(ticks-left)%reload;
        else left=0;
        return true;
    }
};

struct Timer {
    Counter ch[3];
    u8 speaker=0;
    u64 ticks=0;
    static constexpr u32 hz=1193182;
    // 用启动后的总时间算目标滴答, 每轮的不足一拍不会累计成误差.
    // PS 被 Linux 暂停过时分批补上, 让 CPU 有机会接收中断.
    u32 due(u64 elapsed_us) const {
        u64 target=elapsed_us/1000000*hz+elapsed_us%1000000*hz/1000000;
        return target>ticks ? u32(std::min<u64>(2048,target-ticks)) : 0;
    }
    Timer() { ch[2].gate=false; }
    void advance(u32 t, Interrupts &pic) {
        ticks+=t;
        if(ch[0].advance(t)) pic.raise(0);
        ch[1].advance(t);
        ch[2].advance(t);
    }
    u8 read(u16 port) {
        if(port==0x61) return speaker | (u32(ticks)&16) | (ch[2].high()<<5);
        return port<0x43 ? ch[port-0x40].read() : 0;
    }
    void write(u16 port,u8 v) {
        if(port==0x61) {
            speaker=v&15;
            if((v&1) && !ch[2].gate) ch[2].left=ch[2].reload;
            ch[2].gate=v&1;
        } else if(port<0x43) ch[port-0x40].write(v);
        else if(v < 0xc0) ch[v>>6].control(v);
        else {
            for(int i=0;i<3;++i) if(v&(2<<i)) {
                if(!(v&0x20)) ch[i].latch();
                if(!(v&0x10)) ch[i].has_status=true;
            }
        }
    }
};

// CMOS 的盘参数, 校验和沿用仓库里 Bochs BIOS 的约定.
struct Rtc {
    u8 index=0, ram[128]{};
    u32 phase=0, period=0;
    time_t now=std::time(nullptr);
    u8 bcd(int x) const { return (ram[11]&4) ? x : (x/10*16+x%10); }
    void update() {
        struct tm t{};
        localtime_r(&now,&t);
        ram[0]=bcd(t.tm_sec);
        ram[2]=bcd(t.tm_min);
        ram[4]=bcd(t.tm_hour);
        ram[6]=bcd(t.tm_wday+1);
        ram[7]=bcd(t.tm_mday);
        ram[8]=bcd(t.tm_mon+1);
        ram[9]=bcd(t.tm_year%100);
        ram[0x32]=ram[0x37]=bcd(19+t.tm_year/100);
    }
    void word(int i,int x) { ram[i]=x; ram[i+1]=x>>8; }
    void setup(int mb,bool floppy,int cyl,int heads,int spt) {
        ram[10]=0x26; ram[11]=2; ram[13]=0x80;
        update();
        ram[0x10]=floppy ? 0x40 : 0;
        ram[0x14]=0x0c|floppy;
        word(0x15,640);
        word(0x17,std::min(0xfc00,(mb-1)*1024));
        word(0x30,std::min(0xfc00,(mb-1)*1024));
        word(0x34,std::max(0,(mb-16)*16));
        if(cyl) {
            ram[0x12]=0xf0; ram[0x19]=47;
            word(0x1b,cyl); ram[0x1d]=heads;
            word(0x1e,0xffff); ram[0x20]=heads>8 ? 0xc8 : 0xc0;
            word(0x21,cyl); ram[0x23]=spt;
            ram[0x39]=cyl<=1024 ? 0 : (cyl*heads<=131072 ? 1 : 2);
        }
        ram[0x2d]=floppy ? 0x20 : 0;
        int sum=0;
        for(int i=0x10;i<0x2e;i++) sum+=ram[i];
        ram[0x2e]=sum>>8;
        ram[0x2f]=sum;
    }
    void advance(u32 dt, Interrupts &pic) {
        phase+=dt;
        if(phase >= Timer::hz) {
            phase-=Timer::hz;
            if(!(ram[11]&0x80)) {
                ++now; update(); ram[12]|=0x10;
                if((ram[1]>=0xc0 || ram[1]==ram[0]) && (ram[3]>=0xc0 || ram[3]==ram[2]) &&
                   (ram[5]>=0xc0 || ram[5]==ram[4])) ram[12]|=0x20;
            }
        }
        int rate=ram[10]&15;
        if(rate) {
            if(rate<3) rate+=7;
            period+=dt*(32768>>(rate-1));
            if(period>=Timer::hz) { period%=Timer::hz; ram[12]|=0x40; }
        }
        if(!(ram[12]&0x80) && (ram[12]&ram[11]&0x70)) { ram[12]|=0x80; pic.raise(8); }
    }
    u8 read() {
        u8 v=ram[index];
        if(index==12) ram[12]=0;
        if(index==10 && phase>Timer::hz-290 && !(ram[11]&0x80)) v|=0x80;
        return v;
    }
};
