#pragma once
#include "timer.h"
#include <cstdio>
#include <deque>

struct Kbc {
    struct Byte { u8 data; bool aux; };
    std::deque<Byte> fifo;
    std::deque<u8> keys;
    u8 config=0x47, cmd=0, kparam=0, mparam=0, leds=0, scan_set=2, output=3;
    u8 mouse_status=0, resolution=2, sample_rate=100, last=0;
    bool is_cmd=false, reset=false, scan=true, raised=false;
    u32 key_wait=0;
    void put(u8 v,bool aux=false) { fifo.push_back({v,aux}); }
    void advance(u32 dt,Interrupts &pic) {
        if(key_wait>dt) key_wait-=dt;
        else {
            key_wait=0;
            if(scan && !(config&16) && fifo.empty() && !keys.empty()) {
                put(keys.front());
                keys.pop_front();
                // 跟着真实时钟走时, 给慢速 BIOS 留约 5 ms 消化一个扫描码.
                key_wait=6000;
            }
        }
        if(!raised && !fifo.empty()) {
            bool aux=fifo.front().aux;
            if(config&(aux ? 2 : 1)) { pic.raise(aux ? 12 : 1); raised=true; }
        }
    }
    void mouse(int dx,int dy,u8 buttons,bool poll=false) {
        if(!poll && (!(mouse_status&32) || (config&32))) return;
        dx=std::clamp(dx,-255,255);
        dy=std::clamp(dy,-255,255);
        mouse_status=(mouse_status&~7)|(buttons&7);
        put(8|(buttons&7)|((dx<0)<<4)|((dy<0)<<5),true);
        put(u8(dx),true);
        put(u8(dy),true);
    }
    u8 read(bool status) {
        if(status) return 16|(config&4)|(is_cmd<<3)|(fifo.empty() ? 0 : fifo.front().aux ? 33 : 1);
        if(!fifo.empty()) { last=fifo.front().data; fifo.pop_front(); raised=false; }
        return last;
    }
    void command(u8 v) {
        is_cmd=true;
        cmd=0;
        switch(v) {
            case 0x20: put(config); break;
            case 0x60: case 0xd1: case 0xd2: case 0xd3: case 0xd4: cmd=v; break;
            case 0xa7: config|=32; break;
            case 0xa8: config&=~32; break;
            case 0xa9: case 0xab: put(0); break;
            case 0xaa: fifo.clear(); raised=false; config|=4; put(0x55); break;
            case 0xad: config|=16; break;
            case 0xae: config&=~16; break;
            case 0xc0: put(0x80); break;
            case 0xd0: put(output); break;
            case 0xdd: output&=~2; break;
            case 0xdf: output|=2; break;
            case 0xfe: reset=true; break;
        }
    }
    void data(u8 v) {
        u8 c=cmd;
        cmd=0;
        is_cmd=false;
        if(c==0x60) { config=v; return; }
        if(c==0xd1) { output=v; reset=!(v&1); return; }
        if(c==0xd2 || c==0xd3) { put(v,c==0xd3); return; }
        if(c==0xd4) {
            config&=~32;
            put(0xfa,true);
            if(mparam) {
                if(mparam==0xe8) resolution=v;
                else sample_rate=v;
                mparam=0;
                return;
            }
            switch(v) {
                case 0xff: put(0xaa,true); put(0,true); [[fallthrough]];
                case 0xf6: mouse_status=0; sample_rate=100; resolution=2; break;
                case 0xf5: mouse_status&=~32; break;
                case 0xf4: mouse_status|=32; break;
                case 0xf3: case 0xe8: mparam=v; break;
                case 0xf2: put(0,true); break;
                case 0xf0: mouse_status|=64; break;
                case 0xeb: mouse(0,0,mouse_status,true); break;
                case 0xea: mouse_status&=~64; break;
                case 0xe9: put(mouse_status,true); put(resolution,true); put(sample_rate,true); break;
                case 0xe7: mouse_status|=16; break;
                case 0xe6: mouse_status&=~16; break;
            }
            return;
        }
        config&=~16;
        if(kparam) {
            put(0xfa);
            if(kparam==0xed) leds=v;
            if(kparam==0xf0) {
                if(!v) put(scan_set);
                else scan_set=v;
            }
            kparam=0;
        } else if(v==0xee) put(v);
        else {
            put(0xfa);
            switch(v) {
                case 0xff: put(0xaa); [[fallthrough]];
                case 0xf6: scan=true; scan_set=2; break;
                case 0xf5: scan=false; break;
                case 0xf4: scan=true; break;
                case 0xf2: put(0xab); put((config&64) ? 0x41 : 0x83); break;
                case 0xf3: case 0xf0: case 0xed: kparam=v; break;
            }
        }
    }
};

// COM1 支持环回和接收中断, Linux 探测 16550A 时会切换 DLAB 和 FIFO.
struct Serial {
    u8 dll=1, dlm=0, ier=0, fcr=0, lcr=3, mcr=0, scratch=0;
    bool tx=false, irq=false;
    std::deque<u8> rx;
    FILE *log=stdout;
    u8 reason() const {
        if((ier&1) && !rx.empty()) return 4;
        if((ier&2) && tx) return 2;
        return 1;
    }
    void advance(Interrupts &pic) {
        bool level=(mcr&8) && reason()!=1;
        if(level && !irq) pic.raise(4);
        irq=level;
    }
    u8 read(int reg) {
        if((lcr&128) && reg<2) return reg ? dlm : dll;
        switch(reg) {
            case 0: {
                if(rx.empty()) return 0;
                u8 v=rx.front(); rx.pop_front(); return v;
            }
            case 1: return ier;
            case 2: {
                u8 v=reason();
                if(v==2) tx=false;
                return v | ((fcr&1) ? 0xc0 : 0);
            }
            case 3: return lcr;
            case 4: return mcr;
            case 5: return 0x60|!rx.empty();
            case 6: return (mcr&16) ? ((mcr&12)<<4)|((mcr&2)<<3)|((mcr&1)<<5) : 0xb0;
            default: return scratch;
        }
    }
    void write(int reg,u8 v) {
        if((lcr&128) && reg<2) { (reg ? dlm : dll)=v; return; }
        switch(reg) {
            case 0:
                if(mcr&16) rx.push_back(v);
                else if(log) { fputc(v,log); if(v=='\n') fflush(log); }
                tx=true;
                irq=false;
                break;
            case 1: if((v&2) && !(ier&2)) tx=true; ier=v&15; break;
            case 2: fcr=v; if(v&2) rx.clear(); break;
            case 3: lcr=v; break;
            case 4: mcr=v; break;
            case 7: scratch=v; break;
        }
    }
};
