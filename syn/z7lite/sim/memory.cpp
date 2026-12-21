#include "memory.h"
#include <cassert>
#include <cstdio>

struct Video {
    u8 x=0;
    void write(u32,u8 v) { x=v; }
    u8 read(u32) { return x; }
};

int main() {
    Memory mem(4);
    mem.cache=true;
    Video vga;
    auto entry=[&](u32 a,u32 value) { memcpy(&mem.ram[a],&value,4); };
    u64 value=0;
    auto request=[&](u32 status,u32 a,u32 n) {
        mem.bypass=false;
        return mem.cycle(vga,status|(n<<3),0x1000,a,value);
    };
    entry(0x1000,0x2007);
    entry(0x201c,0xb007);
    entry(0x2024,0xb007);
    entry(0xb000,0x87654321);
    constexpr u32 user=Paging|Front|User;
    assert(request(Paging|Fetch,0x7000,8)==Retry);
    assert(mem.pte(0x1000)==0x2007 && mem.pte(0x201c)==0xb007);
    assert(request(user|Fetch,0x7000,8)==8 && value==0x87654321);
    assert(mem.pte(0x1000)==0x2027 && mem.pte(0x201c)==0xb027);
    assert(request(user|Fetch,0x7ffe,8)==2);
    mem.flush=false;
    entry(0x2024,0xb067);
    value=0x55;
    assert(request(user|Write|Store,0x9002,1)==1);
    assert(mem.flush && mem.pte(0xb000)==0x87554321);

    // 两级权限要同时满足. 内核保护写和用户读触发的错误码不同.
    entry(0x1000,0x2005);
    assert(request(Paging|Front|Protect|Write|Check,0x7000,1)==(Page|(3<<7)));
    assert(request(Paging|Front|Write|Check,0x7000,1)==0);
    assert(request(user|Write|Load,0x7000,4)==(Page|(7<<7)));
    entry(0x1000,0x2003);
    assert(request(user|Load,0x7000,4)==(Page|(5<<7)));
    entry(0x1000,0x2007);
    assert(request(user|Align|Load,0x7001,2)==Alignment);
    assert(request(user|Load,0x7fff,4)==(Page|(4<<7)) && value==0x8000);
    value=0x11223344;
    assert(request(user|Write|Store,0x7fff,4)==(Page|(6<<7)) && value==0x8000);
    assert(!mem.ram[0xbfff]);
    entry(0x2020,0xc007);
    value=0x11223344;
    assert(request(user|Write|Store,0x7fff,4)==4 && mem.bypass);
    assert(mem.ram[0xbfff]==0x44 && mem.ram[0xc002]==0x11);
    assert(request(user|Load,0x7fff,4)==4 && value==0x11223344);
    assert(mem.pte(0x2020)==0xc067);

    mem.flush=false;
    mem.a20(false);
    assert(mem.flush);
    value=0x41;
    assert(request(Write|Store,0x1b8000,1)==1 && vga.x==0x41 && mem.bypass);
    entry(0xffff0,0x0badf00d);
    assert(request(Fetch,0xfffffff0,4)==4 && value==0x0badf00d);
    value=0;
    assert(request(Write|Store,0xffff0,4)==4 && mem.bypass && mem.pte(0xffff0)==0x0badf00d);
    assert(request(Load,0x500000,4)==4 && mem.bypass && value==0xffffffffu);

    mem.direct=true;
    mem.a20(true);
    mem.flush=false;
    entry(0x1000,0x2007);
    entry(0x201c,0xb007);
    assert(request(Mapping|user|Fetch,0x7000,8)==Mapped && value==11);
    assert(mem.edits==2 && mem.dirty[0]==0x1000 && mem.dirty[1]==0x201c);
    assert(request(Mapping|user|Write|Store,0x7000,4)==Mapped && value==11);
    assert(mem.edits==3 && mem.dirty[2]==0x201c);
    assert(mem.pte(0xb000)==0x87554321 && !mem.flush);
    assert(request(Mapping|Fetch,0xfffffff0,8)==Mapped && value==0xff);
    assert(request(Mapping|Write|Load,0xffff0,4)==4 && value==0x0badf00d);
    assert(request(Mapping|Write|Store,0xffff0,4)==4 && mem.maps==3);
    assert(request(Mapping|Load,0xa0000,1)==1 && value==0x41);
    assert(request(Mapping|Load,0x500000,4)==4 && value==0xffffffffu);
    value=0x76543210;
    assert(request(user|Write|Store,0x7ffe,4)==4 && !mem.flush);
    assert(mem.edits==5 && mem.dirty[3]==0xbffe && mem.dirty[4]==0xc000);
    assert(request(user|Load,0x7ffe,4)==4 && value==0x76543210);
    assert(request(Mapping|user|Load,0xa000,1)==(Page|(4<<7)));
    assert(mem.maps==3);
    puts("486 paging PASS");
}
