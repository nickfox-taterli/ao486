// 物理 DDR 按 RTL 发出的地址读写, 另外留一份未经压缩的客机数据做对照.
#include "Vpacked_disk.h"
#include <array>
#include <cstring>
#include <iostream>
#include <map>
#include <random>
#include <set>
#include <stdexcept>
#include <vector>

extern "C" int LZ4_compress_HC(const char *, char *, int, int, int);
using Line = std::array<uint8_t, 16>;
using Page = std::array<uint8_t, 4096>;
static std::mt19937 rng(0x80486);
static std::vector<uint8_t> ddr(256<<20);
static Vpacked_disk d;
static constexpr unsigned table = (32<<20)+4096, last = 0x4000f;
static constexpr unsigned lower = 0x2102, first = lower+32;

static void check(bool ok, const char* why) {
    if (!ok) throw std::runtime_error(why);
}
static void tick() {
    d.clk = 1;
    d.eval();
    d.clk = 0;
    d.eval();
}
static unsigned fault() { return (d.info[2]>>8)&255; }
static unsigned cursor() { return d.info[1]&65535; }
static void reset(unsigned next=first, unsigned base=lower) {
    d.rst_n = 0;
    d.done = 0;
    d.req = 0;
    tick();
    d.rst_n = 1;
    d.ram_mib = 32;
    d.enable = 1;
    d.config_data[0] = base|(first<<16);
    d.config_data[1] = next|(last<<16);
    d.config_data[2] = last>>16;
    d.config_wr = 1;
    tick();
    d.config_wr = 0;
    check(d.info[3]==0x5041434b, "标记错误");
}
static void entry(unsigned page, uint32_t val) {
    std::memcpy(&ddr[table+page*4], &val, 4);
}
static uint32_t entry(unsigned page) {
    uint32_t val;
    std::memcpy(&val,&ddr[table+page*4],4);
    return val;
}
static Line transfer(unsigned addr, uint16_t mask=0, const Line &data={}, unsigned error=0) {
    d.vline = addr;
    d.vbe = mask;
    std::memcpy(d.vdata.data(),data.data(),16);
    d.req = 1;
    int delay = -1;
    unsigned line=0, be=0;
    Line out{}, held{};
    for (int cycle=0; cycle<50000; ++cycle) {
        d.done = 0;
        std::memset(d.rdata.data(),0xdb,16);
        d.eval();
        if (delay >= 0) {
            check(d.valid && d.line==line && d.be==be && !std::memcmp(held.data(),d.wdata.data(),16),
                  "DDR 在应答前改变了请求");
        } else if (d.valid) {
            delay = rng()%11;
            line = d.line;
            be = d.be;
            std::memcpy(held.data(),d.wdata.data(),16);
        }
        if (delay == 0) {
            size_t p = line*16;
            std::memcpy(d.rdata.data(), ddr.data()+p, 16);
            if (be && d.enable)
                check((p>=first*4096 && p<(0xf600u<<12)) ||
                      (p>=table && p<table+(last+1)*4) || p/4096==0xf7d0, "写坏客机或原始页");
            for (int i=0; i<16; ++i)
                if ((be>>i)&1) ddr[p+i]=held[i];
            d.done = 1;
            d.eval();
        }
        if (delay >= 0) --delay;
        bool ack = d.ack;
        if (ack) std::memcpy(out.data(), d.result.data(), 16);
        tick();
        if (fault() || ack) {
            check(fault()==error && ack==!error && delay==-1, "状态码或握手异常");
            d.req = d.done = 0;
            tick();
            return out;
        }
    }
    throw std::runtime_error("IDE 行请求超时");
}

int main() {
    reset();
    check(!fault() && cursor()==first, "分区设置错误");
    std::map<unsigned, Page> guest;
    std::set<unsigned> dirty;
    unsigned offset=lower*4096+16;
    const unsigned pages[]={0,1,2,3,4,5,6,7,8,9,10,0xffff,0x10000,0x3ffff,0x40000,last};
    for (unsigned page:pages) {
        auto &p=guest[page];
        if (page==0 || page==0x40000) continue;
        if (page==3 || page==5) {
            p=guest[page-1];
            entry(page, entry(page-1));
            continue;
        }
        for (unsigned i=0;i<4096;i++)
            p[i]=page==1 ? 0x38 : page==2 ? rng() : (i%231<21 ? rng() : i%17);
        char compressed[4352];
        unsigned bytes=LZ4_compress_HC((char*)p.data(), compressed,4096,sizeof(compressed),10);
        check(bytes>0, "生成测试输入失败");
        unsigned lines=(bytes+15)/16;
        if (lines<256) {
            entry(page, (offset>>4)|(lines<<24));
            std::memcpy(&ddr[offset],compressed,bytes);
            offset+=16*lines;
        } else {
            entry(page, offset>>4);
            std::memcpy(&ddr[offset],p.data(),4096);
            offset+=4096;
        }
    }
    check(entry(2)>>24==0 && entry(4)>>24!=0, "需要原样页和压缩页");
    auto original = std::vector<uint8_t>(ddr.begin()+lower*4096, ddr.begin()+first*4096);
    auto read_page = [&](unsigned page){
        for (int i=0;i<256;++i) {
            auto got=transfer(page*256+i);
            check(!std::memcmp(got.data(),&guest[page][i*16],16),"整页核对失败");
        }
    };
    for (unsigned page:pages) read_page(page);
    // 随机修改, 包含同一原始块的不同副本, 全零页, 局部字节使能和跨 256 MiB 访问.
    for (int i=0;i<1000;++i) {
        unsigned page=pages[rng()%std::size(pages)], row=rng()%256;
        Line data;
        for (auto &x:data) x=rng();
        unsigned mask=1+rng()%65535;
        transfer(page*256+row,mask,data);
        dirty.insert(page);
        for (int j=0;j<16;++j) if ((mask>>j)&1) guest[page][row*16+j]=data[j];
        check(cursor()==first+dirty.size(), "重复写又分配了新页");
        if (i<60) for (unsigned other:pages) read_page(other);
        if (i==500) reset(cursor());
    }
    for (unsigned page:pages) read_page(page);
    check(std::equal(original.begin(), original.end(), ddr.begin()+lower*4096),"原始数据被改动");
    d.enable=0;
    Line bypass{};
    bypass.fill(0x7a);
    transfer(0xf60001,0xffff,bypass);
    check(transfer(0xf60001)==bypass,"软盘直通失败");
    reset(first,lower+1);
    check(fault()==1, "配置越界没有停下");
    reset();
    transfer((last+1)*256,0,{},2);
    reset();
    entry(0,0xf60000);
    transfer(0,0,{},3);
    reset(0xf600);
    entry(0,0);
    transfer(0,0xffff,{},4);
    reset();
    entry(0,(1u<<24)|(lower<<8));
    transfer(0,0,{},5);
    reset();
    ddr[lower*4096]=0xf0;
    transfer(0,0,{},6);
    std::cout<<"16 页, 随机停顿, 1000 次改写, 重启, 软盘和 6 组异常通过\n";
}
