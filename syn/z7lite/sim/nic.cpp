#include "pc.h"
#include <cassert>

struct Capture : Ne2000::Link {
    std::vector<u8> frame;
    void send(const u8 *data,size_t n) override { frame.assign(data,data+n); }
    void poll() override {}
};

int main() {
    PC pc(4);
    Capture net;
    assert(pc.in(0x300,1)==255);
    pc.nic.link=&net;
    auto wr=[&](u16 reg,u32 v) { pc.out(0x300+reg,1,v); };
    auto rd=[&](u16 reg) { return pc.in(0x300+reg,1); };
    auto dma=[&](u16 start,u16 size,u8 cmd) {
        wr(0,0x22); wr(7,0x40);
        wr(8,u8(start)); wr(9,start>>8);
        wr(10,u8(size)); wr(11,size>>8);
        wr(0,cmd);
    };
    // 驱动初始化时先读成对出现的 MAC 地址, 再从 0x57 识别板型.
    wr(31,rd(31));
    assert(rd(7)==0x80);
    dma(0,32,0xa);
    const u8 station[]={2,0x48,0x60,0x70,0x10,1};
    for(int i=0;i<16;i++) {
        u32 x=rd(16);
        assert(x==rd(16));
        if(i<6) assert(x==station[i]);
        if(i>=14) assert(x==0x57);
    }
    assert(rd(7)==0x40);
    wr(7,0xff); wr(1,0x4c); wr(2,0x80); wr(3,0x51);
    wr(12,4); wr(13,0); wr(14,0x49); wr(15,0x3f);
    wr(0,0x62); wr(7,0x7f); wr(0,0x22);
    std::vector<u8> packet(513);
    for(size_t i=0;i<packet.size();i++) packet[i]=u8(i*3);
    memcpy(packet.data(),station,6);
    pc.nic.receive(packet.data(),packet.size()); pc.nic.sync(pc.pic);
    assert(rd(7)==1 && (pc.pic.slave.irr&4));
    wr(0,0x62); assert(rd(7)==0x4e); wr(0,0x22);
    dma(0x7f00,517,0xa);
    assert(pc.in(0x310,2)==0x4e01);
    assert(pc.in(0x310,2)==517);
    // 最后一个字节也走 INW, 不能从下一包多搬一字节.
    for(size_t i=0;i<packet.size();i+=2) {
        unsigned v=pc.in(0x310,2);
        assert((v&255)==packet[i]);
        if(i+1<packet.size()) assert(v>>8==packet[i+1]);
    }
    assert(rd(8)==5 && rd(9)==0x4d && rd(7)==0x41);
    wr(7,0xff);
    dma(0x4000,packet.size(),0x12);
    for(size_t i=0;i<packet.size();i+=2) {
        unsigned v=packet[i]|((i+1<packet.size() ? packet[i+1] : 0xaf)<<8);
        pc.out(0x310,2,v);
    }
    wr(4,0x40); wr(5,1); wr(6,2); wr(0,0x26);
    assert(rd(4)==1 && rd(7)==0x42 && net.frame==packet);
    wr(7,0xff);
    // 剩下不到一页时不能覆盖驱动还没读走的内容.
    wr(3,0x4e);
    pc.nic.receive(packet.data(),packet.size());
    assert(rd(7)==16 && pc.nic.dropped==1);
    wr(7,0xff);
    packet[0]=0x22;
    pc.nic.receive(packet.data(),packet.size());
    assert(rd(7)==0 && pc.nic.received==1 && pc.nic.sent==1);
    puts("NE2000 + IRQ10 PASS");
}
