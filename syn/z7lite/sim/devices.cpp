#include "timer.h"
#include <cassert>
#include <cstdio>

static void test_timer() {
    Interrupts pic;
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

int main() {
    test_timer();
    puts("PS devices PASS");
}
