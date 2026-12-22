#pragma once

// 这个程序在两套客机中完全相同. 设备只算步数和模方, 着色和贴图都留给 486.
#ifndef Z7_MOCK_PORTS
static unsigned read_port(unsigned short port) {
    unsigned value;
    __asm__ volatile("inl %1,%0" : "=a"(value) : "d"(port) : "memory");
    return value;
}

static void write_port(unsigned short port,unsigned value) {
    __asm__ volatile("outl %0,%1" : : "a"(value),"d"(port) : "memory");
}
#endif

static const char *unit;

static int connect_unit(const char *vendor) {
    unsigned id=read_port(0x4870);
    if(id==0x41395257 && !lstrcmpA(vendor,"GeniuneAO486")) unit="A9";
    else if(id==0x504c5257 && !lstrcmpA(vendor,"GenuineIntel")) unit="PL";
    else return 0;
    write_port(0x487c,0);
    write_port(0x4874,22);
    return !read_port(0x4874) && !read_port(0x487c);
}

// 设备算完一行, TCG 客机可以连续收完再上色. 真 486 还走边收边算的那条路.
static void read_line(unsigned *p) {
#ifdef Z7_MOCK_PORTS
    for(unsigned x=0;x<WIDTH;x++) p[x]=read_port(0x4878);
#else
    unsigned n=WIDTH;
    __asm__ volatile("cld; rep insl" : "+D"(p),"+c"(n) : "d"(0x4878) : "memory","cc");
#endif
}

static int row_pixels(unsigned *dst,unsigned row,unsigned *steps,int real,int imag) {
    unsigned start=(unsigned short)real | ((unsigned)imag<<16);
    write_port(0x4870,start);
    for(unsigned i=0;;i++) {
        unsigned status=read_port(0x487c);
        if((status&0x7fffffff)!=row*WIDTH || i>=1000000) return 0;
        if(!(status>>31)) break;
    }
    int batch=unit[0]=='P';
    if(batch) read_line(dst);
    for(unsigned x=0;x<WIDTH;x++) {
        unsigned word=batch ? dst[x] : read_port(0x4878);
        unsigned n=(word>>12)&1023, q=word&4095;
        if((word>>22)!=x || !n || n>LIMIT || (n==LIMIT ? q!=0 : q<256)) return 0;
        *steps+=n;
        if(n==LIMIT) {
            dst[x]=0x091627;
        } else {
            dst[x]=color_at(n,q);
        }
    }
    return read_port(0x4874)==row+1 && read_port(0x487c)==(row+1)*WIDTH;
}
