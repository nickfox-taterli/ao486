#pragma once
#include "memory.h"

// Bochs DISPI 接口. 没选扩展 ROM 时连探测端口也不应答, 老 VGA 路径照常用.
struct Vbe {
    static constexpr u32 base=Memory::video_base, size=Memory::video_size;
    static constexpr u16 max_x=1600, max_y=1200;
    std::vector<u8> ram;
    u8 *shared=nullptr;
    u8 *data() { return shared ? shared : ram.data(); }
    const u8 *data() const { return shared ? shared : ram.data(); }
    void attach(u8 *p) {
        shared=p;
        if(p) std::vector<u8>().swap(ram);
    }
    u16 index=0, id=0xb0c5, width=0, height=0, depth=0, enable=0;
    u16 virt=0, x=0, y=0, bank=0, rd=0, wr=0;
    bool present() const { return shared || !ram.empty(); }
    bool active() const { return enable&1; }
    u32 bytes() const { return (depth+7)/8; }
    u32 stride() const { return virt*bytes(); }
    u32 rows() const { return stride() ? std::min(65535u,size/stride()) : 0; }
    u32 granularity() const { return enable&16 ? 32768 : 65536; }
    u16 read(u16 port) const {
        if(port==0x1ce) return index;
        if(enable&2) {
            switch(index) {
                case 1: return max_x;
                case 2: return max_y;
                case 3: return 32;
                case 5: return 0x1000;
            }
        }
        switch(index) {
            case 0: return id;
            case 1: return width;
            case 2: return height;
            case 3: return depth;
            case 4: return enable;
            case 5: return bank;
            case 6: return virt;
            case 7: return rows();
            case 8: return x;
            case 9: return y;
            case 10: return size>>16;
            default: return 0;
        }
    }
    void write(u16 port,u16 value) {
        if(port==0x1ce) { index=value; return; }
        switch(index) {
            case 0:
                if(value>=0xb0c0 && value<=0xb0c5) id=value;
                break;
            case 1:
                if(!active() && value && value<=max_x) width=virt=value;
                break;
            case 2:
                if(!active() && value && value<=max_y) height=value;
                break;
            case 3:
                if(!active()) depth=(value==8 || value==15 || value==16 || value==24 || value==32) ? value : 0;
                break;
            case 4:
                if((value&1) && !active()) {
                    if(!width || !height || !depth) return;
                    x=y=0; virt=width;
                    if(!(value&128)) memset(data(),0,height*stride());
                }
                enable=value&0xf3;
                if(!active()) rd=wr=bank=0;
                break;
            case 5: {
                // 新版 ROM 可以分开切读写窗口. 老程序两个方向一起换.
                u16 part=value&0xfff;
                if(part>=size/granularity()) break;
                bank=part;
                if((value&0xc000)!=0x4000) rd=part;
                if((value&0xc000)!=0x8000) wr=part;
                break;
            }
            case 6:
                if(value>=width+x && value && depth && height+y<=size/(value*bytes())) virt=value;
                break;
            case 8: if(value+width<=virt) x=value; break;
            case 9: if(value+height<=rows()) y=value; break;
        }
    }
    // 快照只传可见矩形. 先在 PS 消掉滚屏偏移和行尾留白, 浏览器不用猜显卡设置.
    u32 frame(std::vector<u8> &buf,const u8 *dac,u8 mask,u32 first=0,u32 end=size,u32 *top=nullptr) const {
        const u32 colors=depth==8 ? 768 : 0, line=width*bytes();
        const u32 header[]={0x31454256,width,height,depth};
        if(buf.size()!=sizeof(header)+colors+line*height) {
            buf.resize(sizeof(header)+colors+line*height);
            first=0;
            end=size;
        }
        memcpy(buf.data(),header,sizeof(header));
        auto pixels=buf.data()+sizeof(header);
        for(u32 i=0;i<colors;i++) {
            u8 v=dac[(i/3&mask)*3+i%3];
            pixels[i]=(enable&32) ? v : ((v&63)*255+31)/63;
        }
        // 区间按显存字节算, 窗口可能滚过屏, 也可能只有一部分可见. 整行拷贝保持对齐.
        u32 offset=y*stride()+x*bytes(), copied=0;
        for(u32 i=0;i<height;i++,offset+=stride()) {
            if(offset+line<=first) continue;
            if(offset>=end) break;
            if(!copied && top) *top=i;
            memcpy(pixels+colors+i*line,data()+offset,line);
            copied+=line;
        }
        return copied;
    }
    u8 load(u32 a) const {
        u32 off=a>=base ? a-base : rd*granularity()+(a-0xa0000);
        return present() && off<size ? data()[off] : 0xff;
    }
    void store(u32 a,u8 value) {
        u32 off=a>=base ? a-base : wr*granularity()+(a-0xa0000);
        if(present() && off<size) data()[off]=value;
    }
};
