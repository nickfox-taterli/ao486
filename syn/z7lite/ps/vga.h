#pragma once
#include "vbe.h"
#include <string>

// PS 留一份完整的四平面显存. 文字, 字体和图形都是客机自己写进来的.
struct Vga {
    Vbe vbe;
    u8 plane[4][65536]{};
    u8 seq[8]{}, crtc[32]{}, gfx[16]{}, attr[32]{}, dac[768]{};
    u8 latch[4]{};
    u8 s=0,c=0,g=0,a=0,misc=1, mask=255, dac_mode=0, feature=0;
    u16 rd=0, wr=0;
    bool next=false;
    u32 changes=0;

    Vga() {
        seq[2]=3; seq[4]=2;
        gfx[6]=14; gfx[8]=255;
        for(int i=0;i<16;i++) attr[i]=i;
    }
    void out(u16 p,u8 v) {
        ++changes;
        switch(p) {
            case 0x3c0:
                if(next) attr[a&31]=v;
                else a=v&63;
                next=!next;
                break;
            case 0x3c2: misc=v; break;
            case 0x3c4: s=v&7; break;
            case 0x3c5: seq[s]=v; break;
            case 0x3c6: mask=v; break;
            case 0x3c7: rd=v*3; dac_mode=3; break;
            case 0x3c8: wr=v*3; dac_mode=0; break;
            case 0x3c9: dac[wr]=vbe.enable&32 ? v : (v&63); wr=(wr+1)%768; break;
            case 0x3ce: g=v&15; break;
            case 0x3cf: gfx[g]=v; break;
            case 0x3b4: case 0x3d4: c=v&31; break;
            case 0x3b5: case 0x3d5:
                if((crtc[17]&128) && c<8) {
                    if(c==7) crtc[7]=(crtc[7]&~16)|(v&16);
                } else crtc[c]=v;
                break;
            case 0x3ba: case 0x3da: feature=v; break;
        }
    }
    u8 in(u16 p,u32 ticks) {
        switch(p) {
            case 0x3c0: return a;
            case 0x3c1: return attr[a&31];
            case 0x3c2: return 0x10;
            case 0x3c3: return 1;
            case 0x3c4: return s;
            case 0x3c5: return seq[s];
            case 0x3c6: return mask;
            case 0x3c7: return dac_mode;
            case 0x3c8: return wr/3;
            case 0x3c9: { u8 v=dac[rd]; rd=(rd+1)%768; return v; }
            case 0x3ca: return feature;
            case 0x3cc: return misc;
            case 0x3ce: return g;
            case 0x3cf: return gfx[g];
            case 0x3b4: case 0x3d4: return c;
            case 0x3b5: case 0x3d5: return crtc[c];
            case 0x3ba: case 0x3da:
                next=false;
                return ticks%19886<1000 ? 9 : (ticks%38)<9;
            default: return 0xff;
        }
    }
    // 先选 A000/B000/B800 窗口, 再处理奇偶寻址和 256 色的 chain-4.
    int offset(u32 addr) const {
        switch((gfx[6]>>2)&3) {
            case 0: return addr & 65535;
            case 1: return addr<0xb0000 ? int(addr-0xa0000) : -1;
            case 2: return addr>=0xb0000 && addr<0xb8000 ? int(addr-0xb0000) : -1;
            default: return addr>=0xb8000 ? int(addr-0xb8000) : -1;
        }
    }
    bool packed(u32 addr) const {
        return addr>=Vbe::base || (vbe.active() && addr<0xb0000);
    }
    u8 read(u32 addr) {
        if(packed(addr)) return vbe.load(addr);
        int off=offset(addr);
        if(off<0) return 0xff;
        int map=gfx[4]&3;
        if(seq[4]&8) { map=off&3; off>>=2; }
        else if(!(seq[4]&4)) { map=(map&2)|(off&1); off>>=1; }
        u8 diff=0;
        for(int i=0;i<4;++i) {
            latch[i]=plane[i][off];
            if(gfx[7]&(1<<i)) diff|=latch[i]^((gfx[2]&(1<<i)) ? 0xff : 0);
        }
        return (gfx[5]&8) ? ~diff : latch[map];
    }
    void write(u32 addr,u8 value) {
        if(packed(addr)) {
            if(vbe.present()) { vbe.store(addr,value); ++changes; }
            return;
        }
        int off=offset(addr);
        if(off<0) return;
        int maps=seq[2];
        if(seq[4]&8) { maps&=1<<(off&3); off>>=2; }
        else if(!(seq[4]&4)) { maps&=(off&1) ? 10 : 5; off>>=1; }
        int rotate=gfx[3]&7;
        u8 rotated=(value>>rotate)|(value<<(8-rotate));
        int mode=gfx[5]&3;
        u8 bits=(mode==3) ? gfx[8]&rotated : gfx[8];
        for(int i=0;i<4;++i) if(maps&(1<<i)) {
            u8 v=rotated;
            if(mode==2) v=(value&(1<<i)) ? 255 : 0;
            else if(mode==3 || (gfx[1]&(1<<i))) v=(gfx[0]&(1<<i)) ? 255 : 0;
            switch((gfx[3]>>3)&3) {
                case 1: v&=latch[i]; break;
                case 2: v|=latch[i]; break;
                case 3: v^=latch[i]; break;
            }
            plane[i][off]=mode==1 ? latch[i] : ((latch[i]&~bits)|(v&bits));
        }
        ++changes;
    }
    u16 start() const { return (crtc[12]<<8) | crtc[13]; }
    std::string text() const {
        std::string buf;
        int width=crtc[1]==39 ? 40 : 80;
        for(int y=0;y<25;y++) {
            for(int x=0;x<width;x++) {
                u8 v=plane[0][u16(start()+y*width+x)];
                buf+=v>=32 && v<127 ? char(v) : ' ';
            }
            while(!buf.empty() && buf.back()==' ') buf.pop_back();
            buf+='\n';
        }
        return buf;
    }
};
