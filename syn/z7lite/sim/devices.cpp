#include "timer.h"
#include "input.h"
#include "ide.h"
#include "floppy.h"
#include "pc.h"
#include "rows.h"
#include "shared.h"
#include "bands.h"
#include <cassert>
#include <cstdio>

static void test_timer() {
    Interrupts pic;
    Timer wall;
    for(u64 us=0;us<1000000;us+=17) wall.advance(wall.due(us),pic);
    wall.advance(wall.due(1000000),pic);
    assert(wall.ticks==Timer::hz && wall.due(999999)==0);
    assert(wall.due(2000000)==2048);
    while(auto dt=wall.due(2000000)) wall.advance(dt,pic);
    assert(wall.ticks==2*Timer::hz);
    pic.master.mask=pic.slave.mask=0;
    pic.raise(14);
    pic.raise(1);
    assert(pic.vector()==9);
    pic.ack();
    assert(pic.vector()==-1);
    pic.master.write(false,0x20);
    assert(pic.vector()==0x76);
    pic.ack();
    assert(pic.slave.isr==0x40 && pic.master.isr==4);
    pic.slave.write(false,0x20);
    pic.master.write(false,0x20);
    Timer timer;
    timer.write(0x43,0x34);
    timer.write(0x40,0x01);
    timer.write(0x40,0x02);
    timer.advance(0x100,pic);
    timer.write(0x43,0);
    timer.advance(0x100,pic);
    assert(timer.read(0x40)==1 && timer.read(0x40)==1);
    assert(pic.vector()==-1);
    timer.advance(1,pic);
    assert(pic.vector()==8);
    Rtc rtc;
    rtc.setup(32,true,1024,16,63);
    assert(rtc.ram[0x17]==0 && rtc.ram[0x18]==124 && rtc.ram[0x35]==1);
    rtc.ram[11]|=0x40;
    rtc.advance(1200,pic);
    rtc.index=12;
    assert(rtc.read()==0xc0 && rtc.read()==0);
}

static void test_vbe() {
    PC pc(4);
    auto &v=pc.video;
    auto &m=pc.mem;
    auto set=[&](u16 i,u16 d) { pc.out(0x1ce,2,i); pc.out(0x1cf,2,d); };
    auto get=[&](u16 i) { pc.out(0x1ce,2,i); return pc.in(0x1cf,2); };
    assert(get(0)==0xffff && m.get(v,Vbe::base,4)==0xffffffff);
    assert(m.readonly(0xc0000) && m.readonly(0xf0000));
    m.video_shadow=true;
    assert(!m.readonly(0xc0000) && m.readonly(0xd0000) && m.readonly(0xf0000));
    v.vbe.ram.resize(Vbe::size);
    set(0,0xb0c0);
    assert(get(0)==0xb0c0 && get(10)==128);
    set(4,2);
    assert(get(1)==1600 && get(2)==1200 && get(3)==32 && get(5)==4096);
    set(4,0); set(3,16); set(1,800); set(2,600); set(4,0x51);
    assert(v.vbe.active() && get(7)==Vbe::size/1600);
    set(6,1024); set(8,224); set(9,600);
    set(6,800); set(8,225); set(9,0xffff);
    assert(get(6)==1024 && get(8)==224 && get(9)==600);
    // 读写分开切页. A000:0000 写的内容要能从高端物理地址读出来.
    set(5,0x4002);
    m.put(v,0xa0000,4,0x12345678);
    assert(m.get(v,Vbe::base+65536,4)==0x12345678 && !m.get(v,0xa0000,4));
    set(5,0x8002);
    assert(m.get(v,0xa0000,4)==0x12345678);
    set(5,255);
    m.put(v,0xafffc,4,0x55555555);
    assert(m.get(v,0xafffc,4)==0xffffffff);
    set(4,0); set(4,0xc1);
    assert(m.get(v,Vbe::base+65536,4)==0x12345678);
    set(4,0); set(4,0x41);
    assert(!m.get(v,Vbe::base+65536,4));
    u64 value=0x76543210;
    m.direct=true;
    assert(m.cycle(v,Store|(4<<3)|Mapping|Write,0,Vbe::base+4094,value)==4);
    assert(m.get(v,Vbe::base+4094,4)==value);
}

static void test_layout() {
    constexpr u32 slot=Memory::video_slot, size=Memory::video_size;
    // 同时看 ARM 的客机地址和 HP0 端的实际内容, 还要覆盖内存刚好截在显存中间的情况.
    constexpr u32 hole=Memory::shadow;
    for(u32 mb:{8,32,36,40,64,68,72,128}) {
        FILE *f=tmpfile();
        assert(f && !ftruncate(fileno(f),128u<<20));
        Memory m(mb);
        Shared ddr;
        m.fast_video=true;
        m.ram[0]=42;
        m.ram[m.ram.size()-1]=99;
        assert(ddr.map(m,fileno(f),0));
        assert(m.pixels && m.ram[0]==42 && m.ram[m.ram.size()-1]==99);
        auto byte=[&](u32 address) {
            u8 value;
            assert(pread(fileno(f),&value,1,address)==1);
            return value;
        };
        assert(byte(0)==42 && !byte(slot) && !byte(slot+size-1));
        m.pixels[0]=0xa5;
        m.pixels[size-1]=0x5a;
        if(mb>=32) m.ram[hole-1]=12;
        if(mb>32) {
            assert(!m.ram[hole] && m.ram[m.ram.size()-1]==99);
            m.ram[hole]=33;
        }
        if(mb>=64) m.ram[slot-1]=13;
        if(mb>64) {
            assert(!m.ram[slot] && m.ram[m.ram.size()-1]==99);
            m.ram[slot]=0xff;
        }
        if(mb>72) m.ram[slot+size]=14;
        assert(byte(slot)==0xa5 && byte(slot+size-1)==0x5a);
        if(mb>=32) assert(byte(hole-1)==12);
        if(mb>=64) assert(byte(slot-1)==13);
        if(mb>64) assert(byte(hole)==0xff && m.ram[hole]==33);
        if(mb>72) assert(byte(slot+size)==14 && byte(m.ram.size()-1)==99);
        fclose(f);
    }
}

static void test_linear() {
    // 同一个槽位借给显卡以后, 原来的 8 MiB 还得能像普通内存那样读写.
    PC pc(80);
    auto &m=pc.mem;
    auto &v=pc.video;
    auto &fb=v.vbe;
    std::vector<u8> screen(Memory::video_size,0x55);
    fb.attach(screen.data());
    m.direct=true;
    m.pixels=screen.data();
    constexpr u32 slot=Memory::shadow;
    constexpr u32 fbaddr=Memory::video_slot;
    constexpr u32 base=Memory::video_base;
    constexpr u32 size=Memory::video_size;
    u64 value=0;
    auto read=[&](u32 a) {return m.cycle(v,Load|(4<<3)|Mapping,0,a,value);};
    auto write=[&](u32 a,u32 val) {
        value=val;
        return m.cycle(v,Store|(4<<3)|Mapping|Write,0,a,value);
    };
    assert(read(slot-4)==Mapped && value==(slot-4)/4096);
    assert(read(slot+size)==Mapped && value==(slot+size)/4096);
    assert(write(slot,0x11223344)==4 && write(slot+size-4,0xaabbccdd)==4);
    assert(read(slot)==4 && value==0x11223344);
    assert(read(slot+size-4)==4 && value==0xaabbccdd && m.soft_ram==4);
    assert(m.edits==0 && m.get(v,base,4)==0x55555555);
    assert(read(fbaddr)==Mapped && value==slot/4096);
    assert(write(fbaddr+size-4,0x77)==Mapped && value==(slot+size-4)/4096);
    assert(read(base)==Mapped && value==fbaddr/4096);
    assert(write(base+size-4,1)==Mapped && value==(fbaddr+size-4)/4096 && m.video_maps==2);
    assert(read(base+size)==4 && value==0xffffffff);
    assert(write(base+4094,0x55667788)==4);
    assert(m.edits==2 && m.dirty[0]==fbaddr+4094 && m.dirty[1]==fbaddr+4096);
    assert(m.get(v,base+4094,4)==0x55667788);
    auto set=[&](u16 i,u16 d){pc.out(0x1ce,2,i);pc.out(0x1cf,2,d);};
    set(1,640);set(2,480);set(3,32);set(4,0x51);
    assert(m.flush && m.get(v,base,4)==0 && m.get(v,slot,4)==0x11223344);
    m.flush=false;
    set(5,0x4002);
    assert(write(0xa0000,0x88887777)==4 && m.edits==3 && m.dirty[2]==fbaddr+65536);
    assert(m.get(v,base+65536,4)==0x88887777 && !m.get(v,0xa0000,4));
    set(5,0x8002);
    assert(m.get(v,0xa0000,4)==0x88887777);
    set(4,0);set(4,0xc1);
    assert(!m.flush && m.get(v,base+65536,4)==0x88887777);
    std::vector<u8> view;
    fb.frame(view,v.dac,v.mask);
    assert(view[16+65536]==0x77 && view[16+65539]==0x88);
    // 扫过 128 KiB 边界, 测试非整行, 横向偏移, 行尾空隙和完全不可见的改动.
    set(6,701);set(8,27);set(9,41);
    std::vector<u8> full;
    view.clear();
    assert(fb.frame(view,v.dac,v.mask,1,2)==640*480*4);
    for(u32 i=0;i<size;i+=1u<<17) {
        for(u32 j=0;j<(1u<<17);++j) screen[i+j]^=u8(i/4096+j);
        auto before=view;
        u32 top=UINT32_MAX;
        u32 copied=fb.frame(view,v.dac,v.mask,i,i+(1u<<17),&top);
        if(copied) {
            assert(top<480 && top*640*4+copied<=640*480*4);
            u32 off=16+top*640*4;
            memcpy(before.data()+off,view.data()+off,copied);
        }
        assert(before==view);
        fb.frame(full,v.dac,v.mask);
        assert(view==full);
        if(!i) assert(copied && copied<32768);
        if(i>=size/2) assert(!copied);
    }
}

static void test_vga() {
    Vga v;
    v.write(0xb8000,'A'); v.write(0xb8001,7);
    assert(v.read(0xb8000)=='A' && v.read(0xb8001)==7 && v.text().front()=='A');
    v.seq[2]=15; v.seq[4]=6;
    v.gfx[6]=5; v.gfx[5]=2;
    v.write(0xa0020,10);
    v.read(0xa0020);
    v.gfx[5]=1;
    v.write(0xa0100,0);
    for(int i=0;i<4;++i) assert(v.plane[i][256]==((i&1) ? 255 : 0));
    v.seq[4]=14; v.gfx[5]=0;
    for(int i=0;i<16;++i) v.write(0xa0000+i,5*i);
    for(int i=0;i<16;++i) assert(v.read(0xa0000+i)==5*i);
}

static void test_input() {
    Interrupts pic;
    Kbc k;
    k.data(0xff);
    assert(k.read(false)==0xfa && k.read(false)==0xaa);
    k.command(0xd4);
    k.data(0xf4);
    k.advance(16,pic);
    assert(k.read(true)&32);
    assert(k.read(false)==0xfa && pic.slave.irr==16);
    k.mouse(-10,20,1);
    assert(k.read(false)==25 && k.read(false)==246 && k.read(false)==20);
    k.keys.push_back(0x1e);
    k.advance(2400,pic);
    assert(k.read(false)==0x1e && pic.master.irr==2);
    k.keys.push_back(0x9e);
    k.advance(5999,pic);
    assert(k.fifo.empty());
    k.advance(1,pic);
    assert(k.read(false)==0x9e);
    Serial s;
    s.write(4,0x1a);
    assert(s.read(6)==0x90);
    s.write(1,1);
    s.write(0,'A');
    s.advance(pic);
    assert(s.read(2)==4 && s.read(0)=='A' && s.read(2)==1);
}

static void test_floppy() {
    Floppy f;
    f.image.resize(1474560);
    for(int i=0;i<1024;i++) f.image[17*512+i]=u8(i*7+1);
    Interrupts pic;
    Memory mem(2);
    f.dma.write(4,0); f.dma.write(4,0xfe);
    f.dma.write(5,0xff); f.dma.write(5,3);
    f.dma.write(0x81,1);
    f.dma.write(10,2);
    for(u8 x:{0xe6,0,0,0,18,2,18,27,255}) f.write(0x3f5,x,mem,pic);
    assert(f.reads==2 && pic.master.irr==64 && f.read(0x3f4)==0xd0);
    assert(f.read(0x3f5)==4 && f.read(0x3f5)==0);
    for(int i=0;i<1024;i++) assert(mem.ram[65536+u16(0xfe00+i)]==u8(i*7+1));
}

static void test_ide() {
    char path[]="build/test-disk-XXXXXX";
    int file=mkstemp(path);
    assert(file>=0 && ftruncate(file,1008*512)==0);
    Interrupts pic;
    Ide ide;
    ide.open(path,false);
    ide.out(0x1f7,1,0xec,pic);
    assert(ide.in(0x1f7,1,pic)==0x58 && pic.slave.irr==64);
    for(int i=0;i<256;++i) {
        u32 w=ide.in(0x1f0,2,pic);
        if(i==60) assert(w==1008);
    }
    ide.out(0x1f2,1,2,pic);
    ide.out(0x1f7,1,0x30,pic);
    for(int i=0;i<256;++i) ide.out(0x1f0,4,i+1,pic);
    assert(ide.writes==2 && ide.in(0x1f7,1,pic)==0x50);
    ide.out(0x1f6,1,0xe0,pic);
    ide.out(0x1f3,1,0,pic);
    ide.out(0x1f2,1,2,pic);
    ide.out(0x1f7,1,0x20,pic);
    for(u32 i=0;i<256;++i) assert(ide.in(0x1f0,4,pic)==i+1);
    // 再读同样的两扇区. 第一扇区按字读, 第二扇区中间换设备, 其余部分从 PS 继续.
    struct Gp {
        u32 pos=0;
        std::vector<u32> words;
        void write(u32 reg,u32 value) {
            if(reg==10 && !value) words.clear();
            else { assert(reg==11); words.push_back(value); }
        }
        u32 read(u32 reg) { assert(reg==3); return 0xc0000000|pos; }
    } gp;
    IdeBuffer cached;
    cached.disk=&ide;
    ide.out(0x1f3,1,0,pic);
    ide.out(0x1f2,1,2,pic);
    ide.out(0x1f7,1,0x20,pic);
    cached.prepare(gp,In,0x1f0,2);
    assert(cached.active && gp.words.size()==128 && ide.in(0x1f0,2,pic)==1);
    for(u32 k=0;k<128;++k) assert(gp.words[k]==k+1);
    cached.prepare(gp,Out,0x20,1);
    assert(cached.active);
    gp.pos=508;
    cached.prepare(gp,In,0x1f0,2);
    assert(!cached.active && gp.words.empty() && ide.in(0x1f0,2,pic)==128);
    cached.prepare(gp,In,0x1f0,2);
    assert(!ide.in(0x1f0,2,pic) && ide.pos==0);
    cached.prepare(gp,In,0x1f0,4);
    assert(cached.active && gp.words.size()==128 && ide.in(0x1f0,4,pic)==129);
    for(u32 k=0;k<128;++k) assert(gp.words[k]==k+129);
    gp.pos=256;
    cached.prepare(gp,Out,0x1f6,1);
    ide.out(0x1f6,1,0xf0,pic);
    cached.prepare(gp,In,0x1f0,4);
    assert(!cached.active && !ide.in(0x1f0,4,pic));
    ide.out(0x1f6,1,0xe0,pic);
    for(u32 k=0;k<64;++k) {
        cached.prepare(gp,In,0x1f0,4);
        assert(ide.in(0x1f0,4,pic)==193+k);
    }
    assert(ide.reads==4 && cached.bytes==506+252 && cached.fills==2);
    u32 data=1;
    assert(pread(file,&data,4,0)==4 && data==0);
    close(file);
    unlink(path);
}

static void test_rows() {
    // 实轴上有不少长短不一的循环. 把 16 位的实部走一遍, 再加一批容易在边界逃逸的点.
    unsigned state=7010;
    auto next=[&]() { state=state*1664525+1013904223; return int(state>>18)-8192; };
    for(int a=-32768;a<32768;a++) {
        assert(EscapeRow::point(a,0)==sample(a,0));
        int x=next(),y=next();
        assert(EscapeRow::point(x,y)==sample(x,y));
    }
    PC pc(8);
    assert(pc.in(0x4870,4)==0x41395257 && pc.in(0x4878,4)==UINT32_MAX);
    pc.out(0x4870,4,0);
    pc.draw.prepare();
    assert(!pc.draw.due && !pc.in(0x487c,4));
    pc.out(0x487c,4,0);
    assert(pc.in(0x4878,4)==UINT32_MAX);
    for(int i=-1;i<384;i++) {
        int base=i<0 ? 32767 : -9589, imag=i<0 ? -32768 : 22*i-4213;
        int stride=i<0 ? -1097 : 22;
        pc.out(0x4874,4,uint16_t(stride));
        pc.out(0x4870,4,uint16_t(base)|(u32(uint16_t(imag))<<16));
        for(unsigned j=0;j<640;j++) {
            if(j==1) pc.out(0x4870,4,1);
            assert(pc.draw.due);
            if(j%3) {
                pc.draw.prepare();
                pc.draw.prepare();
                assert(!pc.draw.due && pc.in(0x487c,4)==unsigned(i+1)*640+j);
            }
            assert(pc.in(0x4878,4)==((j<<22)|sample(int16_t(base+int(j)*stride),imag)));
        }
        assert(!pc.draw.due);
        assert(pc.in(0x4874,4)==unsigned(i+2));
        assert(pc.in(0x487c,4)==unsigned(i+2)*640 && pc.in(0x4878,4)==UINT32_MAX);
    }
}

static void test_bands() {
    char path[]="/tmp/z7-bands-XXXXXX";
    int tmp=mkstemp(path);
    assert(tmp>=0);
    close(tmp);
    Bands bands;
    std::vector<u8> pixels(256,23);
    // 刚连上时要拿整屏, 之后只发布用户指定的两行.
    bands.update(path,pixels.data(),8,8,3,1);
    int fd=open(path,O_RDONLY);
    assert(fd>=0);
    u32 header[8];
    auto check=[&](int f,unsigned seq,unsigned top,unsigned n) {
        assert(pread(f,header,32,0)==32);
        assert(header[0]==0x31524256 && header[3]==32 && header[4]==seq && !header[5]);
        assert(header[6]==top && header[7]==n);
    };
    check(fd,1,0,8);
    std::fill(pixels.begin(),pixels.end(),198);
    bands.update(path,pixels.data(),8,8,5,2);
    check(fd,2,5,2);
    u8 data[256];
    assert(pread(fd,data,256,32)==256);
    for(int i=0;i<256;i++) assert(data[i]==(i>=160 && i<224 ? 198 : 23));
    // 新尺寸走新文件. 旧读者只看到之前那次已经完成的内容.
    bands.update(path,pixels.data(),4,16,5,2);
    check(fd,2,5,2);
    close(fd);
    fd=open(path,O_RDONLY);
    check(fd,3,0,16);
    assert(header[1]==4 && header[2]==16);
    close(fd);
    unlink(path);
}

int main() {
    test_bands();
    test_rows();
    test_ide();
    test_floppy();
    test_input();
    test_vga();
    test_vbe();
    test_layout();
    test_linear();
    test_timer();
    puts("PS devices PASS");
}
